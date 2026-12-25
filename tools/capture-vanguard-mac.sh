#!/usr/bin/env bash
# capture-vanguard-mac.sh — run on a real Intel Mac with League + Vanguard installed.
# Dumps the complete Embedded Vanguard installation + runtime state to a tarball.
# Usage: sudo ./capture-vanguard-mac.sh [OUTPUT_DIR]
# Output: /tmp/vanguard-mac-capture-YYYYMMDD-HHMMSS.tar.gz (or $1 if given)

set -euo pipefail

OUT="${1:-/tmp/vanguard-mac-capture-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$OUT"/{files,runtime,telemetry,lcu,install-trace}

echo "[*] Output: $OUT"
echo "[*] Capturing filesystem..."

# --- 0.1 Filesystem ---
find /Library /Applications /System/Library/Extensions /private/var/db /private/var/run \
     /private/var/folders \
     -iname '*vanguard*' -o -iname '*vgab*' -o -iname '*vgk*' -o -iname '*riot*' \
     2>/dev/null | while read -r f; do
  rel="${f#/}"
  mkdir -p "$OUT/files/$(dirname "$rel")"
  cp -a "$f" "$OUT/files/$rel" 2>/dev/null || true
done

# Known paths (adjust if the real Mac differs).
for p in \
  "/Library/Application Support/Riot Vanguard" \
  "/Library/PrivilegedHelperTools/com.riotgames.vanguard" \
  "/Library/LaunchDaemons/com.riotgames.vanguard.plist" \
  "/Library/LaunchAgents/com.riotgames.vanguard.plist" \
  "/System/Library/Extensions/RiotVanguard.kext" \
  "/Applications/League of Legends.app/Contents/Plugins/RiotVanguard" \
  ; do
  [ -e "$p" ] && cp -a "$p" "$OUT/files/" 2>/dev/null || true
done

# System extensions (macOS 11+).
if [ -d /Library/SystemExtensions ]; then
  find /Library/SystemExtensions -iname '*riot*' -o -iname '*vanguard*' 2>/dev/null | while read -r se; do
    rel="${se#/}"
    mkdir -p "$OUT/files/$(dirname "$rel")"
    cp -a "$se" "$OUT/files/$rel" 2>/dev/null || true
  done
fi

# Package receipts.
pkgutil --pkgs 2>/dev/null | grep -i -E 'riot|vanguard|vgab' | while read -r pkg; do
  pkgutil --files "$pkg" > "$OUT/files/receipt-$pkg.txt" 2>/dev/null || true
  pkgutil --pkg-info "$pkg" > "$OUT/files/pkginfo-$pkg.txt" 2>/dev/null || true
done

# --- 0.2 Runtime ---
echo "[*] Capturing runtime state..."

launchctl list 2>/dev/null | grep -i -E 'riot|vanguard|vgab|vgk' > "$OUT/runtime/launchctl-list.txt" || true
for label in $(launchctl list 2>/dev/null | grep -i -E 'riot|vanguard|vgab|vgk' | awk '{print $3}'); do
  launchctl print "system/$label" > "$OUT/runtime/launchctl-print-system-$label.txt" 2>/dev/null || true
  launchctl print "gui/$(id -u)/$label" > "$OUT/runtime/launchctl-print-gui-$label.txt" 2>/dev/null || true
done

systemextensionsctl list > "$OUT/runtime/systemextensionsctl.txt" 2>&1 || true
kextstat 2>/dev/null | grep -i -E 'riot|vanguard|vgab|vgk' > "$OUT/runtime/kextstat.txt" || true

ioreg -rc IOPlatformExpertDevice > "$OUT/runtime/ioreg-platform.txt" 2>&1 || true
ioreg -rc IODTNVRAM > "$OUT/runtime/ioreg-nvram.txt" 2>&1 || true
ioreg -l 2>/dev/null | grep -i -B2 -A10 -E 'vanguard|vgab|vgk|riot' > "$OUT/runtime/ioreg-vanguard-objects.txt" || true

nvram -p 2>/dev/null | grep -i -E 'vanguard|vgab|vgk|riot|secureboot|csr|boot-args' > "$OUT/runtime/nvram-vanguard.txt" || true

ps aux 2>/dev/null | grep -i -E 'vanguard|vgab|vgk|riot' | grep -v grep > "$OUT/runtime/ps-vanguard.txt" || true

# otool -L on the main binaries.
for app in "/Applications/League of Legends.app/Contents/MacOS/LeagueofLegends" \
           "/Applications/Riot Client.app/Contents/MacOS/RiotClientServices"; do
  [ -f "$app" ] && otool -L "$app" > "$OUT/runtime/otool-L-$(basename "$app").txt" 2>&1 || true
done

# Mach-O info on vgab if it exists.
VGAB=$(find /Library /System/Library /Applications -name 'vgab' -type f 2>/dev/null | head -1)
if [ -n "$VGAB" ]; then
  file "$VGAB" > "$OUT/runtime/vgab-file.txt" 2>&1
  otool -L "$VGAB" > "$OUT/runtime/vgab-otool-L.txt" 2>&1 || true
  codesign -d --entitlements - "$VGAB" > "$OUT/runtime/vgab-entitlements.txt" 2>&1 || true
  codesign -dvvv "$VGAB" > "$OUT/runtime/vgab-codesign.txt" 2>&1 || true
fi

# --- 0.3 LCU endpoints ---
echo "[*] Capturing LCU responses..."
LOCKFILE=$(find /private/var/folders -name 'lockfile' -path '*LeagueClient*' 2>/dev/null | head -1)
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
  echo "No LeagueClient lockfile found. Start the client and log in first." > "$OUT/lcu/ERROR.txt"
fi

# --- 0.4 Telemetry (optional, requires mitmproxy) ---
if command -v mitmdump >/dev/null 2>&1; then
  echo "[*] mitmproxy found. To capture a full match telemetry:"
  echo "    export SSLKEYLOGFILE=$OUT/telemetry/sslkeys.log"
  echo "    mitmdump --mode regular -s tools/telemetry-capture.py --set ssl_insecure=true"
  echo "    Then start a match. Captures land in build/telemetry-capture/phase-r/"
else
  echo "[*] mitmproxy not installed. Install with: pip install --user mitmproxy" > "$OUT/telemetry/README.txt"
fi

# --- 0.5 Install trace (optional, run as root BEFORE installing) ---
echo "[*] Install trace scripts (run these as root BEFORE a clean Vanguard install):"
cat > "$OUT/install-trace/README.txt" <<'TRACE'
Before a clean Vanguard install, run these three tracers as root:

  sudo fs_usage -w -f filesys | grep -i -E 'vanguard|vgab|vgk|riot|/Library/' > /tmp/vanguard-install-fs_usage.log &
  sudo execsnoop | grep -i -E 'vanguard|vgab|vgk|riot' > /tmp/vanguard-install-execsnoop.log &
  sudo opensnoop | grep -i -E 'vanguard|vgab|vgk|riot' > /tmp/vanguard-install-opensnoop.log &

Then run the Riot installer. Let it install Vanguard + reboot.
After reboot, kill the tracers and copy the logs here.
TRACE

# --- 0.6 Pack ---
echo "[*] Packing..."
tar czf "$OUT.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")"
echo "[*] Done: $OUT.tar.gz"
echo "[*] Transfer to the Darling box and extract to build/telemetry-capture/mac-real-baseline/"