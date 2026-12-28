#!/bin/sh
# Preserve diagnostics when a menu launcher has no terminal attached.
set -eu
umask 077
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
mkdir -p "$repo/build"
log="$repo/build/desktop-launch.log"
touch "$log"
chmod 600 "$log"
exec >>"$log" 2>&1
# The log is appended to across launches; mark where each one starts and when,
# so the time from the click to the client windows can be read back.
printf '==== desktop launch %s ====\n' "$(date '+%Y-%m-%dT%H:%M:%S%z' 2>/dev/null || echo unknown)"
# Desktop launches run inside a graphical session, so enable the Vanguard status
# tray by default while letting RCLOL_VANGUARD_TRAY=0 opt back out.
export RCLOL_VANGUARD_TRAY="${RCLOL_VANGUARD_TRAY:-1}"
exec "$repo/scripts/run.sh" "$@"
