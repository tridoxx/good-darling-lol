#!/usr/bin/env python3
"""Run a command without the host file descriptors this launcher inherited (anything above stderr).

With RCLOL_FILTER_HOST_ENV=1 it also drops host desktop-session variables first (see
host_session_variable). RCLOL_KEEP_HOST_ENV lists names to keep anyway, separated by spaces or commas.
"""
import os
import sys

# Desktop-session, service-manager, terminal and packaging metadata that nothing in the guest reads.
# Everything Darling and the host libraries it loads need is kept: DISPLAY, XAUTHORITY, XCURSOR_*,
# XDG_RUNTIME_DIR, XDG_DATA_DIRS and the other XDG base directories (the Vulkan loader searches
# them), DBUS_SESSION_BUS_ADDRESS, PULSE_*, PIPEWIRE_*, ALSA_*, DRI_PRIME, MESA_*, mesa_glthread,
# __GL_*, __NV_*, __EGL_*, VK_*, LIBGL_*, LD_PRELOAD (gamemoderun) and LD_LIBRARY_PATH.
SESSION_PREFIXES = (
    'XDG_SESSION_', 'XDG_SEAT', 'XDG_VTNR', 'XDG_CURRENT_DESKTOP', 'XDG_MENU_PREFIX',
    'GNOME_', 'KDE_', 'GDM', 'SSH_', 'SYSTEMD_', 'MEMORY_PRESSURE_', 'QT_', 'GTK_', 'GDK_',
    'GIO_', 'GSETTINGS_', 'GJS_', 'FLATPAK_', 'SNAP_', 'KONSOLE_', 'TERM_PROGRAM', 'BASH_FUNC_',
    # Host shell, prompt and developer-tool metadata. None of it exists on a Mac and
    # several entries name Linux paths, so the guest must not inherit them.
    'STARSHIP_', 'ILLOGICAL_IMPULSE_', 'INIR_', 'PNPM_', 'YARN_', 'npm_config_', 'PIP_',
    'CARGO_', 'GIT_', 'LESS_TERMCAP_', '_P9K_', 'VSSCRIPT_', 'ORCA_', 'CLAUDE', 'TF_',
    'CUDA_', 'COMPOSER_', 'DEBIAN_', 'FZF_', 'BAT_', 'MYSQL_', 'AWS_', 'LESS',
    'CLOUDSDK_', 'GH_', 'GLAB_', 'HOMEBREW_', 'ELECTRON_', 'DELTA_', 'HIST', 'GPG_',
)
SESSION_NAMES = {
    'WAYLAND_DISPLAY', 'DESKTOP_SESSION', 'DESKTOP_STARTUP_ID', 'SESSION_MANAGER',
    'INVOCATION_ID', 'JOURNAL_STREAM', 'MANAGERPID', 'MANAGERPIDFDID', 'NOTIFY_SOCKET',
    'LISTEN_FDS', 'LISTEN_PID', 'LISTEN_FDNAMES', 'COLORTERM', 'VTE_VERSION', 'WINDOWID',
    'WINDOWPATH', 'CHROME_DESKTOP', 'NO_AT_BRIDGE', 'MOTD_SHOWN', 'SNAP', 'APPIMAGE', 'APPDIR',
    'OWD', 'VIRTUAL_ENV', 'DEBUGINFOD_URLS', 'LS_COLORS', 'COLORFGBG', 'OLDPWD', 'SHLVL',
    'AGENT', 'NO_COLOR', 'TERM', 'VISUAL', 'PROMPT_COMMAND', 'HISTFILE', 'HISTSIZE',
    'SAVEHIST', 'HISTORY_IGNORE', 'PYTHONUNBUFFERED', 'LINES', 'COLUMNS', '_',
    'CI', 'EDITOR', 'PAGER', 'GIT_PAGER', 'SYSTEMD_PAGER', 'MANPAGER',
}
GUEST_SHELL = '/bin/zsh'

# Host paths that leak the Linux account into guest-visible environment. The guest
# root is the Darling prefix, so /home/<user>/.darling maps to / and /home/<user>
# maps to /Users/<user>. Telemetry (datadog RUM, sentry) reads these verbatim, so
# a Mac reporting HOME=/Users/tridoxx next to __mldr_sockpath=/home/tridoxx/... is
# an immediate tamper signal.
def _host_paths(environ):
    """Derive the host home and prefix from the environment, best-effort."""
    home = environ.get('HOME', '')
    prefix = environ.get('DPREFIX', '')
    guest_home = environ.get('RIOT_GUEST_HOME', '')
    # HOME on the host is /home/<user>; inside a guest it is /Users/<user>.
    if not home.startswith('/home/'):
        # Fall back to RIOT_GUEST_HOME's parent-of-Users or DPREFIX.
        if guest_home:
            home = guest_home.rsplit('/Users/', 1)[0] + '/home/' + guest_home.rsplit('/Users/', 1)[-1] if '/Users/' in guest_home else home
        if not prefix and guest_home:
            prefix = guest_home.rsplit('/Users/', 1)[0]
    user = home.rsplit('/home/', 1)[-1] if '/home/' in home else ''
    return home, prefix, user, guest_home


def rewrite_guest_paths(environ):
    """Rewrite host Linux paths in environment values to their guest equivalents.

    Returns the list of names whose value changed. Never touches keys, only values.
    """
    home, prefix, user, guest_home = _host_paths(environ)
    guest_user_home = f'/Users/{user}' if user else guest_home or '/Users/tridoxx'
    # Cache root: the host XDG cache lives under /home/<user>; point it at /var/tmp
    # (persistent, world-writable, no account leak) so shader caches do not betray
    # the Linux home. run-riot-client.sh uses the same default.
    cache_host = f'{home}/.cache/darling-lol' if home else ''
    cache_guest = '/var/tmp/darling-lol'
    # The darling server socket lives under the prefix; relocate the visible path to
    # /var/tmp so the guest never sees /home/<user>/.darling/.darlingserver.sock.
    sock_host = f'{prefix}/.darlingserver.sock' if prefix else ''
    sock_guest = '/var/tmp/darlingserver.sock'
    # /Volumes/SystemRoot is the Darling host-root mount; the guest knows it as /.
    vsr_host = f'/Volumes/SystemRoot{home}' if home else ''

    changed = []
    for name, value in list(environ.items()):
        if not isinstance(value, str) or not value:
            continue
        new = value
        if prefix and guest_home:
            # /home/<u>/.darling/Users/<u> -> /Users/<u>
            new = new.replace(guest_home, guest_user_home)
        # Specific relocations BEFORE the generic prefix/home rewrite, which would
        # otherwise swallow the host path and leave a bare /.darlingserver.sock.
        if cache_host:
            new = new.replace(cache_host, cache_guest)
        if sock_host:
            new = new.replace(sock_host, sock_guest)
        if vsr_host:
            new = new.replace(vsr_host, guest_user_home)
        if prefix:
            # remaining prefix paths -> guest root
            new = new.replace(prefix + '/', '/')
            new = new.replace(prefix, '/')
        if home:
            # last resort: any remaining /home/<user> -> /Users/<user>
            new = new.replace(home, guest_user_home)
        if new != value:
            environ[name] = new
            changed.append(name)
    # RIOT_GUEST_HOME is a host-side launcher variable the guest never reads; drop it.
    if 'RIOT_GUEST_HOME' in environ:
        del environ['RIOT_GUEST_HOME']
        changed.append('RIOT_GUEST_HOME(dropped)')
    # __mldr_sockpath is re-derived by the loader from DPREFIX (the host prefix
    # path); pin the guest-visible value to the /var/tmp symlink run-riot-client.sh
    # creates, so the game never sees /home/<user>/.darling/.darlingserver.sock.
    environ['__mldr_sockpath'] = sock_guest
    changed.append('__mldr_sockpath(pinned)')
    # The darling loader reads DPREFIX host-side to locate the prefix and runs a
    # prefix-ownership check (stat(prefix).st_uid vs the real uid). The generic
    # prefix->/ rewrite above would turn DPREFIX into "/" (root-owned), aborting
    # the loader with "You do not own the prefix directory"; keep it the host path.
    # darling unsetenv()s it before the guest starts, so the guest never sees it.
    if prefix:
        environ['DPREFIX'] = prefix
        changed.append('DPREFIX(kept-host)')
    # XDG_DATA_DIRS: strip entries that name the host home (flatpak/snap under /home).
    if 'XDG_DATA_DIRS' in environ:
        parts = [p for p in environ['XDG_DATA_DIRS'].split(':') if p and '/home/' not in p]
        environ['XDG_DATA_DIRS'] = ':'.join(parts) or '/usr/share:/usr/local/share'
        changed.append('XDG_DATA_DIRS')
    return changed


def host_session_variable(name):
    return name in SESSION_NAMES or name.startswith(SESSION_PREFIXES)


def filter_host_environment(environ):
    """Return the names removed from environ (a mutable mapping), honoring RCLOL_KEEP_HOST_ENV."""
    keep = set(environ.get('RCLOL_KEEP_HOST_ENV', '').replace(',', ' ').split())
    removed = sorted(name for name in environ if host_session_variable(name) and name not in keep)
    for name in removed:
        del environ[name]
    # The host login shell (for example /bin/fish) does not exist in the guest.
    if 'SHELL' not in keep:
        environ['SHELL'] = GUEST_SHELL
    # A host PATH names Linux directories; the guest always has the Mac layout.
    if 'PATH' not in keep:
        environ['PATH'] = '/usr/bin:/bin:/usr/sbin:/sbin'
    environ.pop('RCLOL_KEEP_HOST_ENV', None)
    environ.pop('RCLOL_FILTER_HOST_ENV', None)
    return removed


def close_inherited_fds():
    """A terminal, IDE or service manager can leak descriptors; the guest must not inherit them."""
    try:
        names = os.listdir('/proc/self/fd')
    except OSError:
        os.closerange(3, 65536)
        return
    for name in names:
        if name.isdigit() and int(name) > 2:
            try:
                os.close(int(name))
            except OSError:
                pass  # the descriptor listdir used is already closed


def main(argv):
    if len(argv) < 2:
        sys.exit('usage: exec-guest.py COMMAND [ARGUMENT]...')
    if os.environ.get('RCLOL_FILTER_HOST_ENV') == '1':
        filter_host_environment(os.environ)
        # Rewrite host Linux paths (home, prefix, cache, socket) to guest equivalents
        # so telemetry never sees /home/<user>, /Volumes/SystemRoot/... or the prefix.
        rewrite_guest_paths(os.environ)
    close_inherited_fds()
    # Move the working directory off the host home: the launcher uses absolute paths,
    # so cwd is free, and getcwd() otherwise betrays /home/<user>/... to the guest.
    # /var/tmp exists on the host, is world-writable and names no account.
    for candidate in ('/var/tmp', '/tmp', '/'):
        if os.path.isdir(candidate):
            try:
                os.chdir(candidate)
                break
            except OSError:
                continue
    os.execvp(argv[1], argv[1:])


if __name__ == '__main__':
    main(sys.argv)
