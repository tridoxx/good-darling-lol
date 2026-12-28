# Desktop improvements — 2026-12-27

Session follow-up to the Vanguard traceability report
(`vanguard-darling-traceability-REPORT.md`). Three desktop changes, all
opt-in or additive, none touching the client or game binaries.

## 1. Per-window icons (tools/desktop-entry.py)

The three window entries (LeagueClientUx, LeagueofLegends, Riot Client) used
to share `Icon=darling-launcher`. Each now gets its own original artwork in
the repository root, installed next to the launcher icon:

- `league-client.svg` — teal shield with a dot (Riot Client window entry uses
  `riot-client.svg`, the red hexagon).
- `league-game.svg` — crossed gold swords (LeagueofLegends game window).
- `riot-client.svg` — red hexagon with two bars.

`WINDOW_ENTRIES` tuples are now `(file, display, WM_CLASS, icon)`; a custom
`--icon` still overrides all of them. `install_icons` copies the three SVGs
into `~/.local/share/icons/hicolor/scalable/apps/` when they exist. The icons
are this project's own geometric artwork — no extracted Riot assets.

## 2. Vanguard status tray (tools/vanguard-tray.py)

Opt-in (`RCLOL_VANGUARD_TRAY=1`); `run-riot-client.sh` starts it detached with
`setsid`. It is a StatusNotifierItem on the session bus
(`org.kde.StatusNotifierItem-<pid>-1`, registered with the watcher when one is
present) built on dbus-python + GLib:

- Polls `/proc` every 5 s for a Vanguard process: exact `comm`/argv[0]
  basenames `vgc`/`vgm`/`vgk` (+ `_daemon` variants) or an argv[0] containing
  `vanguard`, `mvg.framework` or `mvg/`. Matching is on argv[0] only so the
  tray's own command line does not trip it.
- Active state: `security-high-symbolic`, Status `Active`; idle:
  `security-low-symbolic`, Status `Passive`. Emits `PropertiesChanged` on
  transition.
- Read-only: no injection, no client APIs, nothing written. Exits quietly
  without dbus-python/PyGObject/session bus.

Verified live: the item owned its bus name and answered
`org.freedesktop.DBus.Properties.GetAll` with the expected properties.

## 3. Host mixer name for guest audio (patches/darling/rclol-audio-app-name.patch)

`AudioHardwareImplPA.cpp` hardcoded the PulseAudio context as
`Darling CoreAudio` / `org.darlinghq.coreaudio`, so every guest stream showed
up in the host volume mixer under that generic name. One darlingserver serves
the whole prefix, so client and game share a single entry; the patch reads
`RCLOL_AUDIO_APP_NAME` / `RCLOL_AUDIO_APP_ID` when the context is created,
defaulting to the old strings. `run-riot-client.sh` exports
`RCLOL_AUDIO_APP_NAME="League of Legends (Darling)"` by default, so the mixer
now reads "League of Legends (Darling)" instead of "Darling CoreAudio".

The patch was authored in the `patchkit.py pq` worktree
(`build/pq/darling`), committed with the `Pq-Name: rclol-audio-app-name`
trailer and exported; the darling series is now 49 patches and
`scripts/validate.py` passes.

## 4. Per-source Vanguard log dump (tools/vanguard-log-dump.py)

Opt-in: `RCLOL_VANGUARD_LOG_DIR=<dir>` dumps to that directory,
`RCLOL_VANGUARD_LOGS=1` without one picks `build/vanguard-logs/<timestamp>`
in this checkout. `run-riot-client.sh` then starts a detached dumper that
refreshes every 5 s until the session supervisor exits (`--watch-pid $$`).
Every source stays in its own file — nothing mixes:

- `riot-client-vanguard.log` — Vanguard/`mvg` lines from every
  `Riot Client Logs`/`Riot Client Electron Logs` file, one `== path ==`
  section per source file.
- `league-client-vanguard.log` — the same for the League Client logs.
- `league-game-vanguard.log` — Vanguard/Mvg lines from the newest
  `GameLogs/<timestamp>/r3dlog.txt` (capped at the last 5000 matches).
- `vanguard-daemon-<name>.log` — the prefix's `Riot Vanguard` daemon logs,
  one file each; a single note file when the directory is absent.
- `vanguard-proc.log` — a passive `/proc` snapshot of host Vanguard
  processes; `tray.log` — the tray's own output, via the launcher's redirect
  (the tray no longer goes to `/dev/null` when a dump directory is active).

The tray now also resolves an interpreter that actually has `dbus` and `gi`:
the session default `python3` may be a venv without them (it was, on this
rig), in which case `/usr/bin/python3` is used instead.

Verified live 2026-12-27: the dumper ran for the whole session, today's Riot
Client Vanguard lines landed only in `riot-client-vanguard.log`, the League
files stayed separate, and the tray answered D-Bus `GetAll` with
`Title=Vanguard (Darling)`, `Status=Passive` (no daemon running).

## Tests

- `tests/test_vanguard_tray.py`: `/proc` detection (comm match, framework path
  in argv[0], near misses ignored, missing proc root) and the launcher hook.
- `tests/test_vanguard_log_dump.py`: one file per source, no cross-contamination
  between Riot Client / League Client / game / daemon / proc sources, note
  files for missing sources, refresh without mixing, and the launcher's
  log-dir block (explicit dir wins, `RCLOL_VANGUARD_LOGS=1` picks a
  timestamped dir under the project root, tray redirect and interpreter
  resolution).
- `tests/test_desktop_entry.py`: window entries now assert their per-entry
  icon; the custom-icon test still expects the override.

## Original client icons (follow-up, 2026-12-27)

The window entries used to point at this project's placeholder SVGs
(`Icon=riot-client`, `league-client`, `league-game`), which were never even
installed. `tools/desktop-entry.py` now extracts the real artwork from the
Darling prefix (`@DPREFIX@`, rendered by `scripts/configure.py`):

- `riot-client`: `Users/Shared/Riot Games/Riot Client.app/Contents/Resources/Icon.icns`
- `league-client`: `.../LoL/LeagueClient.app/Contents/Resources/Icon.icns`
- `league-game`: `.../LoL/League of Legends.app/Contents/Resources/Icon.icns`,
  falling back to `.../LoL/Game/LeagueofLegends.app/Contents/Resources/*.icns`
  and then `Applications/League of Legends.app/Contents/Resources/Icon.icns`.

Each `.icns` is converted with Pillow to
`~/.local/share/icons/hicolor/256x256/apps/darling-<entry>.png` (resized to
256x256 when needed) and referenced by the matching window entry; the launcher
keeps `darling-launcher`. A missing prefix, missing `.icns` or missing Pillow
leaves the placeholder SVG names in place, per entry. `gtk-update-icon-cache`
and `update-desktop-database` still run when available.

Verified live 2026-12-27: `bash scripts/create-desktop-entry.sh
--window-entries` regenerated the entries with `Icon=darling-{riot-client,
league-client,league-game}`, the three PNGs are 256x256 and pixel-identical to
the prefix `.icns` sources, and the icon cache was rebuilt. Tests: 238 OK
across `test_desktop_entry.py`, `test_install_native.py`,
`test_vanguard_log_dump.py`, `test_vanguard_tray.py`; `scripts/validate.py`
PASS; `bash -n` clean over all 41 shell scripts.