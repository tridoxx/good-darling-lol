#!/usr/bin/env bash
# capture-vanguard-darling.sh — run on the Darling box with League + RC running under Darling.
# Dumps the Vanguard state inside the Darling prefix, same structure as the Mac capture,
# so you can diff the two.
# Usage: ./capture-vanguard-darling.sh [PREFIX] [OUTPUT_DIR]
# PREFIX defaults to /home/tridoxx/.darling
# Output: /tmp/vanguard-darling-capture-YYYYMMDD-HHMMSS.tar.gz

set -euo pipefail

PREFIX="${1:-/home/tridoxx/.darling}"
OUT="${2:-/tmp/vanguard-darling-capture-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$OUT"/{files,runtime,lcu,telemetry}

echo "[*] Prefix: $PREFIX"
echo "[*] Output: $OUT"

# --- Filesystem inside the prefix ---
echo "[*] Capturing prefix filesystem..."
find "$PREFIX" \
     -iname '*vanguard*' -o -iname '*vgab*' -o -iname '*vgk*' -o -iname '*riot*' \
     2>/dev/null | while read -r f; do
  rel="${f#$PREFIX/}"
  mkdir -p "$OUT/files/$(dirname "$rel")"
  cp -a "$f" "$OUT/files/$rel" 2>/dev/null || true
done

# Known Darling paths.
for p in \
  "$PREFIX/Library/Application Support/Riot Vanguard" \
  "$PREFIX/Library/PrivilegedHelperTools/com.riotgames.vanguard" \
  "$PREFIX/Library/LaunchDaemons" \
  "$PREFIX/Library/LaunchAgents" \
  "$PREFIX/System/Library/Extensions" \
  "$PREFIX/Library/SystemExtensions" \
  "$PREFIX/Applications/League of Legends.app/Contents/Plugins" \
  ; do
  [ -e "$p" ] && cp -a "$p" "$OUT/files/" 2>/dev/null || true
done

# --- Runtime state via Darling ---
echo "[*] Capturing Darling runtime state..."

# ioreg through Darling.
darwin_ioreg() {
  local prefix="$PREFIX"
  /usr/local/libexec/darling/darling exec "$prefix/usr/sbin/ioreg" "$@" 2>/dev/null
}

darwin_ioreg -rc IOPlatformExpertDevice > "$OUT/runtime/ioreg-platform.txt" 2>&1 || true
darwin_ioreg -rc IODTNVRAM > "$OUT/runtime/ioreg-nvram.txt" 2>&1 || true
darwin_ioreg -l 2>/dev/null | grep -i -B2 -A10 -E 'vanguard|vgab|vgk|riot' > "$OUT/runtime/ioreg-vanguard-objects.txt" || true

# NVRAM through Darling (if available) or from the provisioned plist.
if [ -f "$PREFIX/private/etc/darling-platform.plist" ]; then
  plutil -p "$PREFIX/private/etc/darling-platform.plist" > "$OUT/runtime/darling-platform-plist.txt" 2>&1 || true
fi
if [ -f "$PREFIX/private/etc/darling-smbios.conf" ]; then
  cat "$PREFIX/private/etc/darling-smbios.conf" > "$OUT/runtime/darling-smbios-conf.txt" 2>&1 || true
fi

# Process list inside the prefix.
ps aux 2>/dev/null | grep -i -E 'vanguard|vgab|vgk|riot|darling|mldr' | grep -v grep > "$OUT/runtime/ps-vanguard.txt" || true

# environ of the running game/RC.
for proc in LeagueofLegends RiotClientServices LeagueClientUx mldr darlingserver; do
  pid=$(pgrep -f "$proc" 2>/dev/null | head -1)
  [ -n "$pid" ] && cat "/proc/$pid/environ" 2>/dev/null | tr '\0' '\n' > "$OUT/runtime/environ-$proc.txt" || true
done

# otool -L on the Darling binaries.
for bin in "$PREFIX/Applications/League of Legends.app/Contents/MacOS/LeagueofLegends" \
           "$PREFIX/Applications/Riot Client.app/Contents/MacOS/RiotClientServices"; do
  [ -f "$bin" ] && otool -L "$bin" > "$OUT/runtime/otool-L-$(basename "$bin").txt" 2>&1 || true
done

# vgab if it exists in the prefix.
VGAB=$(find "$PREFIX" -name 'vgab' -type f 2>/dev/null | head -1)
if [ -n "$VGAB" ]; then
  file "$VGAB" > "$OUT/runtime/vgab-file.txt" 2>&1
  otool -L "$VGAB" > "$OUT/runtime/vgab-otool-L.txt" 2>&1 || true
else
  echo "vgab NOT FOUND in prefix. Embedded Vanguard was never installed." > "$OUT/runtime/vgab-FILE-MISSING.txt"
fi

# --- LCU endpoints ---
echo "[*] Capturing LCU responses from the running client..."
LOCKFILE=$(find "$PREFIX" /private/var/folders /tmp -name 'lockfile' -path '*LeagueClient*' 2>/dev/null | head -1)
if [ -n "$LOCKFILE" ]; then
  PORT=$(awk -F: '/port:/{print $2}' "$LOCKFILE" | tr -d ' ')
  PASS=$(awk -F: '/password:/{print $2}' "$LOCKFILE" | tr -d ' ')
  AUTH=$(echo -n "riot:$PASS" | base64)
  for ep in \
    "/lol-vanguard/v1/session" \
    "/lol-vanguard/v1/config/enabled" \
    "/lol-vanguard/v1/mvg-rc" \
    "/lol-vanguard/v1/mvg-rt" \
    "/lol-vanguard/v1/rpc-task" \
    "/lol-vanguard/v1/mvg-dc" \
    "/lol-gameflow/v1/gameflow-session" \
    "/lol-login/v1/session" \
    ; do
    fname=$(echo "$ep" | tr '/' '-')
    curl -sk "https://127.0.0.1:$PORT$ep" \
      -H "Authorization: Basic $AUTH" \
      -o "$OUT/lcu/$fname.json" 2>/dev/null || echo '{"error":"no response"}' > "$OUT/lcu/$fname.json"
  done
  echo "PORT=$PORT" > "$OUT/lcu/meta.txt"
else
  echo "No LeagueClient lockfile found under $PREFIX. Start the client under Darling first." > "$OUT/lcu/ERROR.txt"
fi

# --- Telemetry (same mitmproxy setup as the Mac) ---
if command -v mitmdump >/dev/null 2>&1; then
  echo "[*] mitmproxy found. To capture a full match telemetry under Darling:"
  echo "    export SSLKEYLOGFILE=$OUT/telemetry/sslkeys.log"
  echo "    export HTTPS_PROXY=http://127.0.0.1:9000"
  echo "    mitmdump --mode regular -s tools/telemetry-capture.py --set ssl_insecure=true"
  echo "    Then start a match."
else
  echo "[*] mitmproxy not installed. Install with: pip install --user mitmproxy" > "$OUT/telemetry/README.txt"
fi

# --- Pack ---
echo "[*] Packing..."
tar czf "$OUT.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")"
echo "[*] Done: $OUT.tar.gz"
echo ""
echo "[*] To diff against the real Mac baseline:"
echo "    tar xzf vanguard-mac-capture-*.tar.gz -C build/telemetry-capture/"
echo "    tar xzf $OUT.tar.gz -C build/telemetry-capture/"
echo "    diff -r build/telemetry-capture/vanguard-mac-capture-*/runtime/ build/telemetry-capture/$(basename "$OUT")/runtime/"
echo "    diff -r build/telemetry-capture/vanguard-mac-capture-*/lcu/ build/telemetry-capture/$(basename "$OUT")/lcu/"