#!/usr/bin/env bash
# Master telemetry/log capture for the Vanguard investigation. Dumps everything
# observable into a single run directory. Usage: capture-all.sh [RUN_DIR]
# Default RUN_DIR = build/telemetry-capture/phase-r-<ts>.
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX="/home/tridoxx/.darling"
LOL="$PREFIX/Applications/League of Legends.app/Contents/LoL"
RC_APP="$PREFIX/Users/Shared/Riot Games/Riot Client.app/Contents"
RUN="${1:-$REPO/build/telemetry-capture/phase-r-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$RUN"/{ioreg,environ,sentry,datadog,ekg,lcu,client-logs,rc-logs,game-logs,crash-dumps,mitm,sysprof,platform}
MANIFEST="$RUN/manifest.txt"
: > "$MANIFEST"
log(){ echo "[$(date +%H:%M:%S)] $*" | tee -a "$MANIFEST"; }

# ---------- ioreg ----------
log "ioreg full + NVRAM + platform + GPU"
darling exec $PREFIX/usr/sbin/ioreg -a -r -c IODTNVRAM        > "$RUN/ioreg/nvram.txt" 2>"$RUN/ioreg/nvram.err"
darling exec $PREFIX/usr/sbin/ioreg -r -c IOPlatformExpertDevice > "$RUN/ioreg/platform.txt" 2>/dev/null
darling exec $PREFIX/usr/sbin/ioreg -r -c IOAccelerator       > "$RUN/ioreg/gpu-accelerator.txt" 2>/dev/null
darling exec $PREFIX/usr/sbin/ioreg -r -c IOGraphicsAccelerator > "$RUN/ioreg/gpu-graphics.txt" 2>/dev/null
darling exec $PREFIX/usr/sbin/ioreg -a -r                    > "$RUN/ioreg/full.plist" 2>/dev/null
# host-side ioreg too (the real kernel tree Darling exposes)
/usr/sbin/ioreg -a -r -c IODTNVRAM                    > "$RUN/ioreg/host-nvram.txt" 2>/dev/null || true

# ---------- environ de todo proceso Riot ----------
log "environ de game/RC/LeagueClient/darlingserver/supervisor"
for pat in "LeagueofLegends.app/Contents/MacOS/LeagueofLegends" "RiotClientServices" "LeagueClient.app/Contents/MacOS/LeagueClient" "darlingserver" "session-supervisor" "LeagueClientUx"; do
  for pid in $(pgrep -f "$pat" 2>/dev/null | grep -v CrashHandler); do
    comm=$(cat /proc/$pid/comm 2>/dev/null | tr -d ' ')
    tr '\0' '\n' < /proc/$pid/environ 2>/dev/null | sort > "$RUN/environ/pid-${pid}-${comm}.txt"
    tr '\0' ' ' < /proc/$pid/cmdline 2>/dev/null > "$RUN/environ/pid-${pid}-${comm}.cmdline"
  done
done

# ---------- system_profiler / sysctl ----------
log "system_profiler + sysctl"
darling exec $PREFIX/usr/sbin/system_profiler SPHardwareDataType SPDisplaysDataType SPSoftwareDataType > "$RUN/sysprof/sp.txt" 2>/dev/null
sysctl -a 2>/dev/null | grep -iE "hw.model|hw.mem|machdep.cpu|hw.optional|kern.os" > "$RUN/sysprof/sysctl-host.txt"
darling exec $PREFIX/usr/sbin/sysctl -a 2>/dev/null | grep -iE "hw.model|hw.mem|machdep" > "$RUN/sysprof/sysctl-guest.txt"

# ---------- platform identity files ----------
log "platform identity (plist, prop, smbios)"
cp "$PREFIX/private/etc/darling-platform.plist"   "$RUN/platform/darling-platform.plist" 2>/dev/null
cp "$PREFIX/private/etc/darling-system.prop"      "$RUN/platform/darling-system.prop" 2>/dev/null
cp "$PREFIX/private/etc/darling-smbios.conf"      "$RUN/platform/darling-smbios.conf" 2>/dev/null

# ---------- LCU vanguard + lobby + gameflow ----------
log "LCU endpoints"
LOCK="$LOL/lockfile"
if [ -f "$LOCK" ]; then
  IFS=: read -r x1 x2 xport xtoken xproto < "$LOCK"
  PORT=$xport; ATOK=$xtoken
  for ep in "/lol-vanguard/v1/session" "/lol-vanguard/v1/config/enabled" "/lol-vanguard/v1/notification" "/lol-vanguard/v1/rpc-task" "/lol-vanguard/v1/mvg-rc" "/lol-vanguard/v1/mvg-rt" "/lol-vanguard/v1/service-session-check-failure" "/lol-chat/v1/conversations" "/lol-gameflow/v1/session" "/lol-lobby/v2/lobby" "/lol-login/v1/session" "/lol-honor-v2/v1/honor-profile" "/lol-match-history/v1/games/summonerId/4167451896087488"; do
    code=$(curl -s -o "$RUN/lcu/$(echo "$ep" | tr '/' '_').json" -w "%{http_code}" --max-time 6 -k -u "riot:$ATOK" "https://127.0.0.1:$PORT$ep" 2>/dev/null)
    echo "$code $ep" >> "$RUN/lcu/_index.txt"
  done
fi

# ---------- sentry events (cache + on-disk) ----------
log "sentry events"
find "$PREFIX/Users/tridoxx" -path "*sentry*" -name "*.json" -o -path "*Sentry*" -name "*.json" 2>/dev/null | head -50 | while read -r f; do
  cp "$f" "$RUN/sentry/$(basename "$f").$(date +%s)" 2>/dev/null
done
# sentry envelope DB / queue if present
find "$PREFIX/Users/tridoxx/Library" -iname "*sentry*" 2>/dev/null | head -20 | while read -r f; do
  [ -f "$f" ] && cp "$f" "$RUN/sentry/$(echo "$f" | tr '/' '_')" 2>/dev/null
done

# ---------- client / RC / game logs ----------
log "LeagueClient logs (últimos)"
ls -t "$LOL/Logs/LeagueClient Logs/"*.log 2>/dev/null | head -3 | while read -r f; do cp "$f" "$RUN/client-logs/" 2>/dev/null; done
ls -t "$LOL/Logs/"*.json 2>/dev/null | head -5 | while read -r f; do cp "$f" "$RUN/client-logs/tracing-$(basename "$f")" 2>/dev/null; done
log "RC logs"
RCL="$PREFIX/Users/tridoxx/Library/Logs/Riot Games/Riot Client"
find "$RCL" -name "*.log" -newermt "2026-12-19" 2>/dev/null | head -10 | while read -r f; do cp "$f" "$RUN/rc-logs/$(basename "$f")" 2>/dev/null; done
log "game logs (r3dlog, netlog, crash)"
GAMELOG="$LOL/Logs"
ls -t "$GAMELOG/GameLogs/" 2>/dev/null | head -2 | while read -r d; do
  mkdir -p "$RUN/game-logs/$d"; cp -r "$GAMELOG/GameLogs/$d/." "$RUN/game-logs/$d/" 2>/dev/null
done
ls -t "$GAMELOG/GameCrashes/" 2>/dev/null | head -5 | while read -r f; do cp -r "$GAMELOG/GameCrashes/$f" "$RUN/game-logs/crash-$f" 2>/dev/null; done

# ---------- crash dumps (Darling + Riot) ----------
log "crash dumps"
find "$PREFIX/Users/tridoxx/Library/Logs/DiagnosticReports" -name "*.ips" -o -name "*.crash" -o -name "*.diag" 2>/dev/null | head -30 | while read -r f; do cp "$f" "$RUN/crash-dumps/" 2>/dev/null; done
find "$PREFIX/Applications/League of Legends.app" -name "*.dmp" -o -name "*.crash" 2>/dev/null | head -10 | while read -r f; do cp "$f" "$RUN/crash-dumps/" 2>/dev/null; done

# ---------- sizes ----------
log "capture complete: $(du -sh "$RUN" | cut -f1) en $RUN"
find "$RUN" -type f | wc -l | xargs echo "archivos:" | tee -a "$MANIFEST"
echo "$RUN"