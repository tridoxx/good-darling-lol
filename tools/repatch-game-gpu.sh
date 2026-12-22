#!/bin/bash
# Re-aplica el parche de GPU (system.gpu.name/driver -> 'AMD Radeon Pro 5500M')
# al binario de League of Legends cada vez que el Riot Client lo revierta con
# una actualización/repair (patchline=live). Idempotente y barato: solo escribe
# si los stubs apuntan de vuelta a 'UNKNOWN'.
#
# Uso: tools/repatch-game-gpu.sh [intervalo_segundos]  (default 120)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PREFIX="${RCLOL_PREFIX:-$HOME/.darling}"
GAME="$PREFIX/Applications/League of Legends.app/Contents/LoL/Game/LeagueofLegends.app/Contents/MacOS/LeagueofLegends"
PATCH="$HERE/patch-game-gpu-name.py"
INTERVAL="${1:-120}"

# VMA de los dos stubs GPU (gpu.name + gpu.driver) y del string 'UNKNOWN'.
# Stub revertido = los 4 bytes de displacement apuntan a 0x10221f15c.
need_patch() {
	[ -r "$GAME" ] || return 1
	python3 - "$GAME" <<'PY'
import struct, sys
d = open(sys.argv[1], 'rb').read(0x4000 + 0x1446a90)
UNKNOWN = 0x10221f15c
reverted = False
for so in (0x1446a74, 0x1446a84):
    fo = 0x4000 + so
    disp = struct.unpack('<i', d[fo+3:fo+7])[0]
    if 0x100000000 + so + 7 + disp == UNKNOWN:
        reverted = True
        break
sys.exit(0 if reverted else 1)
PY
}

while true; do
	if need_patch; then
		python3 "$PATCH" --prefix "$PREFIX" >/dev/null 2>&1 && \
			echo "[$(date '+%F %T')] repatched GPU name -> 5500M" >&2
	fi
	sleep "$INTERVAL"
done