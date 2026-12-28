#!/usr/bin/env python3
"""Keep every Vanguard-related log source in its own file under one directory.

The launcher (tools/run-riot-client.sh) starts this detached when
RCLOL_VANGUARD_LOG_DIR is set or RCLOL_VANGUARD_LOGS=1. Each refresh rewrites
one file per source, so sources never mix:

  riot-client-vanguard.log   Vanguard lines from the Riot Client logs
  league-client-vanguard.log Vanguard lines from the League Client logs
  league-game-vanguard.log   Vanguard/Mvg lines from the newest game r3dlog
  vanguard-daemon-*.log      the prefix's Riot Vanguard daemon logs, one per file
  vanguard-proc.log          a snapshot of the host's Vanguard processes

The status tray's own output goes to tray.log through the launcher's redirect.
Reading is passive: no process is signalled and the daemon is not touched.
"""
import argparse
import os
import re
import sys
import time
from pathlib import Path

CLIENT_LINE = re.compile(r'vanguard|\bmvg', re.I)
DAEMON_NAME = re.compile(r'vanguard|vgc|vgk', re.I)
MAX_GAME_LINES = 5000
REFRESH_SECONDS = 5.0


def _read_lines(path):
    try:
        with open(path, 'r', errors='replace') as handle:
            return handle.read().splitlines()
    except OSError:
        return []


def riot_client_lines(prefix):
    """Vanguard lines from every Riot Client log file, one section per file."""
    sections = []
    base = prefix / 'Users'
    if not base.is_dir():
        return sections
    for logs_dir in sorted(base.glob('*/Library/Logs/Riot Games/Riot Client/*Logs')):
        for log in sorted(logs_dir.glob('*.log')):
            matched = [line for line in _read_lines(log) if CLIENT_LINE.search(line)]
            if matched:
                sections.append('== %s ==' % log.relative_to(prefix))
                sections.extend(matched)
    return sections


def league_client_lines(prefix):
    """Vanguard lines from every League Client log file, one section per file."""
    sections = []
    for logs_dir in sorted(prefix.glob('Applications/*/Contents/LoL/Logs/LeagueClient Logs')):
        for log in sorted(logs_dir.glob('*.log')):
            matched = [line for line in _read_lines(log) if CLIENT_LINE.search(line)]
            if matched:
                sections.append('== %s ==' % log.relative_to(prefix))
                sections.extend(matched)
    return sections


def game_lines(prefix):
    """Vanguard/Mvg lines from the newest game log directory's r3dlog."""
    sections = []
    candidates = [entry for entry in prefix.glob('Applications/*/Contents/LoL/Logs/GameLogs/*')
                  if entry.is_dir()]
    newest = sorted(candidates, key=lambda entry: entry.stat().st_mtime)[-1:]
    for game_dir in newest:
        r3d = game_dir / 'r3dlog.txt'
        matched = [line for line in _read_lines(r3d) if CLIENT_LINE.search(line)][-MAX_GAME_LINES:]
        if matched:
            sections.append('== %s ==' % r3d.relative_to(prefix))
            sections.extend(matched)
    return sections


def daemon_logs(prefix):
    """The Riot Vanguard daemon's own log files inside the prefix."""
    root = prefix / 'Library' / 'Application Support' / 'Riot Vanguard'
    if not root.is_dir():
        return []
    return sorted(entry for entry in root.rglob('*')
                  if entry.is_file() and entry.suffix.lower() in ('.log', '.txt'))


def proc_snapshot(proot='/proc'):
    """A passive snapshot of the host's Vanguard processes (read-only /proc scan).

    Matches the daemon by comm and also processes carrying the Vanguard
    framework mapped in memory: mvg.framework runs dlopen'ed inside the client,
    so those processes keep the client's name.
    """
    lines = []
    try:
        entries = list(Path(proot).iterdir())
    except OSError:
        return lines
    for entry in entries:
        if not entry.name.isdigit():
            continue
        comm = _read_lines(entry / 'comm')
        name = comm[0] if comm else ''
        mapped = ''
        if not DAEMON_NAME.search(name):
            try:
                maps = (entry / 'maps').read_text(errors='replace')
            except OSError:
                continue
            if 'mvg.framework' not in maps:
                continue
            mapped = ' (mvg.framework mapped)'
        try:
            cmdline = (entry / 'cmdline').read_bytes().decode('utf-8', 'replace')
            cmdline = cmdline.replace('\x00', ' ').strip()
        except OSError:
            cmdline = ''
        lines.append('%s %s%s %s' % (entry.name, name, mapped, cmdline))
    return sorted(lines)


def _write(out_dir, name, lines):
    """Atomically rewrite one source file; returns the file name."""
    target = out_dir / name
    temporary = target.with_name(target.name + '.tmp')
    body = '\n'.join(lines)
    if body:
        body += '\n'
    with open(temporary, 'w', encoding='utf-8') as handle:
        handle.write(body)
    os.replace(temporary, target)
    return name


def dump(prefix, out_dir):
    """Write one file per Vanguard source under out_dir; return the file names."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    riot = riot_client_lines(prefix)
    written.append(_write(out_dir, 'riot-client-vanguard.log', riot or [
        'no Vanguard lines found under %s/Users/*/Library/Logs/Riot Games/Riot Client' % prefix]))
    league = league_client_lines(prefix)
    written.append(_write(out_dir, 'league-client-vanguard.log', league or [
        'no Vanguard lines found under %s/Applications/*/Contents/LoL/Logs/LeagueClient Logs' % prefix]))
    game = game_lines(prefix)
    written.append(_write(out_dir, 'league-game-vanguard.log', game or [
        'no Vanguard lines found under %s/Applications/*/Contents/LoL/Logs/GameLogs' % prefix]))
    daemons = daemon_logs(prefix)
    if daemons:
        for log in daemons:
            written.append(_write(out_dir, 'vanguard-daemon-%s.log' % log.stem, _read_lines(log)))
    else:
        written.append(_write(out_dir, 'vanguard-daemon.log', [
            'no daemon logs found under %s/Library/Application Support/Riot Vanguard' % prefix]))
    written.append(_write(out_dir, 'vanguard-proc.log',
                          proc_snapshot() or ['no Vanguard process visible on the host']))
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', required=True, help='the Darling prefix directory')
    parser.add_argument('--out', required=True, help='the log directory to refresh')
    parser.add_argument('--watch-pid', type=int, default=0,
                        help='stop refreshing when this pid exits (0: one pass)')
    parser.add_argument('--interval', type=float, default=REFRESH_SECONDS)
    arguments = parser.parse_args()
    prefix = Path(arguments.prefix)
    out_dir = Path(arguments.out)
    while True:
        dump(prefix, out_dir)
        if not arguments.watch_pid:
            break
        try:
            os.kill(arguments.watch_pid, 0)
        except ProcessLookupError:
            break
        except PermissionError:
            pass
        except OSError:
            break
        time.sleep(arguments.interval)
    return 0


if __name__ == '__main__':
    sys.exit(main())