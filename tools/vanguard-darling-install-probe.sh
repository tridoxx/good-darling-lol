#!/usr/bin/env bash
# vanguard-darling-install-probe.sh — use Darling itself as the Vanguard macOS lab.
#
# No real Mac needed. The Mac Riot Client distributes Embedded Vanguard via
# clientconfig (anticheat.vanguard.url) and installs it under
# /Library/Application Support/Riot Vanguard + /Library/LaunchDaemons (helper: vgc/vgab).
# Under Darling those map to <prefix>/Library/... — so we:
#   1. snapshot the prefix,
#   2. run the RC under strace (Darling translates to host syscalls, so strace works),
#   3. capture clientconfig + CDN traffic with mitmproxy (gets anticheat.vanguard.url
#      and the actual macOS Vanguard package),
#   4. let the RC install Vanguard (or trigger it),
#   5. diff the prefix snapshot -> exactly what Vanguard wrote,
#   6. extract the .pkg with 7z -> payload tree + preinstall/postinstall scripts
#      (the scripts reveal the real install sequence: launchctl bootstrap,
#       systemextensionsctl, chmod, daemons).
#
# Usage: ./vanguard-darling-install-probe.sh [PREFIX]
# PREFIX defaults to /home/tridoxx/.darling
# Output: build/telemetry-capture/vanguard-install-probe-<ts>/

set -uo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX="${1:-/home/tridoxx/.darling}"
TS="$(date +%Y%m%d-%H%M%S)"
OUT="$REPO/build/telemetry-capture/vanguard-install-probe-$TS"
mkdir -p "$OUT"/{snapshot,trace,mitm,pkg,lcu,reports}

echo "[*] PREFIX=$PREFIX"
echo "[*] OUT=$OUT"

# --- 0. deps ---
command -v strace >/dev/null || { echo "install strace"; exit 1; }
command -v 7z >/dev/null     || { echo "install p7zip-full"; exit 1; }
if ! command -v mitmdump >/dev/null; then
  echo "[*] installing mitmproxy (pip --user)..."
  pip install --user mitmproxy >/dev/null 2>&1 || pipx install mitmproxy >/dev/null 2>&1
  export PATH="$HOME/.local/bin:$PATH"
fi
command -v mitmdump >/dev/null || echo "[!] mitmdump still missing — clientconfig capture will be skipped"

# --- 1. prefix snapshot (before) ---
echo "[*] snapshotting prefix..."
find "$PREFIX" -printf '%T@ %s %p\n' 2>/dev/null | sort > "$OUT/snapshot/before.txt"

# --- 2. mitmproxy capture (clientconfig + vanguard CDN) ---
export SSLKEYLOGFILE="$OUT/mitm/sslkeys.log"
: > "$SSLKEYLOGFILE"
MITM_PID=""
if command -v mitmdump >/dev/null; then
  echo "[*] starting mitmdump on :9000 (capture: clientconfig.rpg.riotgames.com, riotgames CDNs, ekg, datadog, sentry)..."
  mitmdump --mode regular \
    --listen-port 9000 \
    --set ssl_insecure=true \
    -s "$REPO/tools/telemetry-capture.py" \
    --set flow_detail=1 \
    -w "$OUT/mitm/flows.log" \
    > "$OUT/mitm/mitmdump.log" 2>&1 &
  MITM_PID=$!
  sleep 3
fi

# --- 3. RC under strace ---
echo "[*] launching Riot Client under strace..."
export RCLOL_FILTER_HOST_ENV=1
export HTTPS_PROXY="http://127.0.0.1:9000"
export HTTP_PROXY="http://127.0.0.1:9000"

# run-riot-client.sh spawns mldr -> RC. Trace the whole tree.
# A non-root ptracer makes the kernel drop the setuid-root elevation on
# execve("/usr/local/bin/darling"), so trace through sudo when unprivileged.
STRACE_LOG="$OUT/trace/strace-rc.log"
LAUNCHER="$REPO/build/runtime/tools/run-riot-client.sh"
[ -f "$LAUNCHER" ] || LAUNCHER="$REPO/tools/run-riot-client.sh"
STRACE_CMD=(strace)
if [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1; then
  STRACE_CMD=(sudo -A strace)
fi
(
  cd "$REPO"
  "${STRACE_CMD[@]}" -f -yy -s 512 -e trace=file,network,process,memory \
    -o "$STRACE_LOG" \
    bash "$LAUNCHER" "${@:2}"
) > "$OUT/trace/rc-stdout.log" 2>&1 &
RC_PID=$!
echo "[*] RC launcher pid=$RC_PID. Log in, reach the client, wait for Vanguard install prompt."
echo "[*] Vanguard install on Mac RC is either automatic (backgroundInstall) or on-demand."
echo "[*] Watch for: 'vanguard' lines in $OUT/trace/rc-stdout.log and the RC's own log."
echo "[*] When the install finishes (or fails), press Enter here."
read -r _

# --- 4. prefix snapshot (after) + diff ---
echo "[*] snapshotting prefix (after)..."
find "$PREFIX" -printf '%T@ %s %p\n' 2>/dev/null | sort > "$OUT/snapshot/after.txt"
join -j 3 -o 0,1.1,1.2,2.1,2.2 <(sort -k3 "$OUT/snapshot/before.txt") <(sort -k3 "$OUT/snapshot/after.txt") 2>/dev/null \
  | awk '$2!=$4 || $3!=$5 {print $1}' > "$OUT/snapshot/changed-or-new-paths.txt"
comm -13 <(cut -d' ' -f3- "$OUT/snapshot/before.txt" | sort) <(cut -d' ' -f3- "$OUT/snapshot/after.txt" | sort) \
  > "$OUT/snapshot/new-paths.txt"
echo "[*] new files/dirs written during the run: $(wc -l < "$OUT/snapshot/new-paths.txt")"

# Copy the Vanguard-related new files into the capture.
grep -i -E 'vanguard|vgab|vgc|vgk|riot' "$OUT/snapshot/new-paths.txt" > "$OUT/snapshot/vanguard-new-paths.txt" || true
while read -r f; do
  rel="${f#$PREFIX/}"
  mkdir -p "$OUT/files/$(dirname "$rel")"
  cp -a "$f" "$OUT/files/$rel" 2>/dev/null || true
done < "$OUT/snapshot/vanguard-new-paths.txt"

# --- 5. extract any downloaded .pkg / vanguard archive ---
find "$PREFIX" "$HOME/.cache" /tmp -newer "$OUT/snapshot/before.txt" \
     \( -iname '*vanguard*.pkg' -o -iname '*vanguard*.zip' -o -iname '*vanguard*.tar*' \
        -o -iname 'vgab*' -o -iname '*riot*vanguard*' \) -type f 2>/dev/null | while read -r p; do
  base="$(basename "$p")"
  cp -a "$p" "$OUT/pkg/$base" 2>/dev/null || true
  case "$base" in
    *.pkg) 7z x -y -o"$OUT/pkg/extracted/$base.d" "$OUT/pkg/$base" > "$OUT/pkg/7z-$base.log" 2>&1 ;;
    *.zip) 7z x -y -o"$OUT/pkg/extracted/$base.d" "$OUT/pkg/$base" > "$OUT/pkg/7z-$base.log" 2>&1 ;;
  esac
done

# --- 6. LCU snapshot (client running) ---
LOCKFILE=$(find "$PREFIX" /private/var/folders /tmp -name 'lockfile' -path '*LeagueClient*' 2>/dev/null | head -1)
if [ -n "$LOCKFILE" ]; then
  PORT=$(awk -F: '/port:/{print $2}' "$LOCKFILE" | tr -d ' ')
  PASS=$(awk -F: '/password:/{print $2}' "$LOCKFILE" | tr -d ' ')
  AUTH=$(echo -n "riot:$PASS" | base64)
  for ep in "/lol-vanguard/v1/session" "/lol-vanguard/v1/config/enabled" \
            "/lol-vanguard/v1/mvg-rc" "/lol-vanguard/v1/mvg-rt" "/lol-vanguard/v1/rpc-task"; do
    fname=$(echo "$ep" | tr '/' '-')
    curl -sk "https://127.0.0.1:$PORT$ep" -H "Authorization: Basic $AUTH" \
      -o "$OUT/lcu/$fname.json" 2>/dev/null || echo '{"error":"no response"}' > "$OUT/lcu/$fname.json"
  done
fi

# --- 7. clientconfig anticheat namespace from mitm flows ---
if [ -n "$MITM_PID" ]; then
  grep -i -E 'clientconfig|anticheat|vanguard' "$OUT/mitm/mitmdump.log" > "$OUT/mitm/clientconfig-vanguard-lines.txt" 2>/dev/null || true
  kill "$MITM_PID" 2>/dev/null || true
fi

# --- 8. reports ---
{
  echo "# Vanguard install probe — $TS"
  echo
  echo "## New paths under prefix during the run"
  cat "$OUT/snapshot/new-paths.txt" 2>/dev/null | head -100
  echo
  echo "## Vanguard-related new paths"
  cat "$OUT/snapshot/vanguard-new-paths.txt" 2>/dev/null
  echo
  echo "## Extracted pkg contents (top)"
  find "$OUT/pkg/extracted" -maxdepth 3 2>/dev/null | head -60
  echo
  echo "## LCU /lol-vanguard/v1/session"
  cat "$OUT/lcu/-lol-vanguard-v1-session.json" 2>/dev/null
  echo
  echo "## strace: vanguard/vgab/vgc touches"
  grep -i -E 'vanguard|vgab|vgc|vgk|mvg|xpc|kext|Unimplemented' "$STRACE_LOG" 2>/dev/null | head -60
  echo
  echo "## mitm: clientconfig/vanguard URLs"
  cat "$OUT/mitm/clientconfig-vanguard-lines.txt" 2>/dev/null | head -30
} > "$OUT/reports/PROBE-REPORT.md"

tar czf "$OUT.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")"
echo "[*] Done: $OUT.tar.gz"
echo "[*] Read $OUT/reports/PROBE-REPORT.md first."