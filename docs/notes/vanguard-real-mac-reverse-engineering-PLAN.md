# PLAN — Reverse-engineer Embedded Vanguard on macOS, then replicate under Darling

Goal: understand the **actual** on-disk and runtime structure of Riot's Embedded Vanguard
on macOS, then reproduce that exact structure under the Darling prefix so the
Vanguard stack sees a coherent native macOS environment — no fake sessions, no binary-patched
version strings, no simulated IPC. Just the real files, the real services, the real
system extension/daemon, in the real places, talking to the real LCU endpoints.

## Lab: Darling itself (no real Mac required)

We have no Intel Mac to test on. That's fine — the lab IS Darling:

- The Mac Riot Client distributes Embedded Vanguard via clientconfig
  (`anticheat.vanguard.url`, namespace `anticheat`) and installs it under
  `/Library/Application Support/Riot Vanguard` + `/Library/LaunchDaemons`
  (helper processes: `vgc`/`vgab`). Under Darling those map to
  `<prefix>/Library/...` — the same paths, same files.
- Darling translates macOS binaries to host syscalls, so `strace -f` on the RC
  process tree captures every file write, exec and network call the Vanguard
  installer makes — the Linux equivalent of macOS `fs_usage`/`execsnoop`.
- mitmproxy with SSLKEYLOGFILE captures the clientconfig response containing
  `anticheat.vanguard.url` and the actual macOS Vanguard package download,
  even though the client runs under translation.
- The downloaded `.pkg` (xar archive) extracts with `7z` on Linux, giving the
  real payload: `vgab` binary, launchd plists, preinstall/postinstall scripts
  (the scripts reveal the exact install sequence: launchctl bootstrap,
  systemextensionsctl registration, chmods, daemons).

### What we already know about the macOS Vanguard layout

From public guides (realitypathing, Mac Vanguard update troubleshooting) and the
client binaries themselves:

- `/Library/Application Support/Riot Vanguard` — the install root.
- `/Library/Application Support/Riot Games` — shared Riot data.
- `/Library/LaunchDaemons/` — Riot/Vanguard plist(s); the updater service runs
  as a launchd daemon (Activity Monitor shows `Riot`, `Vanguard`, or `vgc`).
- Riot Client triggers (re)install automatically when the Vanguard version
  query fails or the package is outdated (`onDemandVanguard` feature flag,
  `backgroundInstall`, `enforceExactVersionMatching`).
- macOS blocks unsigned/blocked kernel components via System Settings > Privacy
  & Security ("software from Riot Games being blocked" -> Allow). On a real Mac
  this is the system-extension approval gate; under Darling there is no such
  gate, so whatever the installer writes just lands on disk.
- The Windows structure (source-dropped by Riot in 2021: `vgk.sys` kernel
  driver + `vgc.exe` user service) maps to macOS as `vgab` + launchd daemon +
  system extension (Apple Silicon) or kext (Intel T2, SIP-off).

## Phase 0 — Capture the real install under Darling

Tooling: `tools/vanguard-darling-install-probe.sh [PREFIX]`. It:

1. Snapshots the prefix (file list + mtimes) before.
2. Starts mitmproxy (`tools/telemetry-capture.py`) on :9000 capturing
   `clientconfig.rpg.riotgames.com`, the Vanguard CDN, EKG, datadog, sentry,
   with SSLKEYLOGFILE for TLS decryption.
3. Launches the Riot Client under `strace -f -yy -e trace=file,network,process`
   (RCLOL_FILTER_HOST_ENV=1, HTTPS_PROXY=:9000).
4. Waits for the Vanguard install to run (automatic via backgroundInstall, or
   triggered from the client).
5. Snapshots the prefix after and diffs: every new/changed path is what the
   Vanguard installer wrote. Vanguard-related files are copied into the capture.
6. Finds any downloaded `.pkg`/archive and extracts it with `7z` — payload
   tree + install scripts.
7. Hits the LCU `/lol-vanguard/v1/*` endpoints while the client runs.
8. Writes `reports/PROBE-REPORT.md` and packs everything to a tarball.

### 0.1 What to watch during the probe

- Does the RC actually attempt the Vanguard download? (strace `connect` to the
  CDN host; mitm flow for `anticheat.vanguard.url`.)
- What does clientconfig return for the `anticheat` namespace? (the URL + version)
- What files land under `<prefix>/Library/Application Support/Riot Vanguard/`?
- What launchd plists appear? (Darling has no launchd — note what the
  postinstall script *tries* to do; that's the service topology to emulate.)
- Does `vgab` appear as a Mach-O? (`file`, `otool -L`, strings.)
- Does the RC's "Failed getting installed version of Vanguard" go away after
  the install writes its version marker? Where is that marker stored?
- Does LeagueClient's `MvgState` change from 5/-101 to something alive?

### 0.2 If the RC never downloads Vanguard under Darling

Fallbacks, in order:

1. Force it via the RC config: the `anticheat.vanguard.enabled` +
   `onDemandVanguard` feature flags come from clientconfig; if the RC skips the
   install because it thinks Vanguard is optional for this platform profile,
   patch the clientconfig response in the mitm addon to force
   `enabled=true` + a URL.
2. Grab the package URL from a Windows Riot Client install (same clientconfig
   namespace, different platform key) — the macOS package URL differs only in
   platform suffix; sniff it from any Mac running the RC (a friend's Mac, or a
   cloud macOS instance — Hetzner/Ovirt sell macOS VMs, ~€0.1/h, enough for one
   capture run).
3. Extract from the VALORANT Mac channel once VALORANT ships natively on macOS
   (it shares the same Embedded Vanguard).

## Appendix A — Real Mac capture (optional, if a Mac ever becomes available)

### A.1 Filesystem capture

```bash
# Run on the real Mac, after League + Vanguard installed and active.
OUT=/tmp/vanguard-mac-capture-$(date +%Y%m%d-%H%M%S)
mkdir -p "$OUT"

# All Vanguard-related files under /Library, /Applications, /System/Library/Extensions,
# /private/var/db, ~/Library.
find /Library /Applications /System/Library/Extensions /private/var/db /private/var/run \
     -iname '*vanguard*' -o -iname '*vgab*' -o -iname '*vgk*' -o -iname '*riot*' \
     2>/dev/null | while read f; do
  rel="${f#/}"
  mkdir -p "$OUT/files/$(dirname "$rel")"
  cp -a "$f" "$OUT/files/$rel" 2>/dev/null
done

# Specific known paths (adjust if the real Mac differs).
for p in \
  /Library/Application\ Support/Riot\ Vanguard \
  /Library/PrivilegedHelperTools/com.riotgames.vanguard \
  /Library/LaunchDaemons/com.riotgames.vanguard*.plist \
  /Library/LaunchAgents/com.riotgames.vanguard*.plist \
  /System/Library/Extensions/RiotVanguard.kext \
  /Library/SystemExtensions/*/com.riotgames.vanguard*.systemextension \
  /private/var/db/receipts/com.riotgames.vanguard*.bom \
  /private/var/db/receipts/com.riotgames.vanguard*.plist \
  /Applications/League\ of\ Legends.app/Contents/Plugins/RiotVanguard* \
  ; do
  [ -e "$p" ] && cp -a "$p" "$OUT/files/" 2>/dev/null
done

# package receipts (what the installer actually wrote).
pkgutil --pkgs | grep -i -E 'riot|vanguard|vgab' | while read pkg; do
  pkgutil --files "$pkg" > "$OUT/files/receipt-$pkg.txt" 2>/dev/null
  pkgutil --pkg-info "$pkg" > "$OUT/files/pkginfo-$pkg.txt" 2>/dev/null
done
```

### A.2 Runtime state capture

```bash
# launchd services.
launchctl list | grep -i -E 'riot|vanguard|vgab|vgk' > "$OUT/launchctl-list.txt"
for label in $(launchctl list | grep -i -E 'riot|vanguard|vgab|vgk' | awk '{print $3}'); do
  launchctl print "system/$label" > "$OUT/launchctl-print-$label.txt" 2>/dev/null
  launchctl print "gui/$(id -u)/$label" > "$OUT/launchctl-print-gui-$label.txt" 2>/dev/null
done

# System extensions (macOS 11+) or kexts (macOS 12-15 with SIP off).
systemextensionsctl list > "$OUT/systemextensionsctl.txt" 2>&1
kextstat | grep -i -E 'riot|vanguard|vgab|vgk' > "$OUT/kextstat.txt" 2>&1

# ioreg — full dump, then filter for Vanguard-related IOService objects.
ioreg -rc IOPlatformExpertDevice > "$OUT/ioreg-platform.txt"
ioreg -rc IODTNVRAM > "$OUT/ioreg-nvram.txt"
ioreg -l | grep -i -B2 -A10 -E 'vanguard|vgab|vgk|riot' > "$OUT/ioreg-vanguard-objects.txt"

# NVRAM variables specific to Vanguard.
nvram -p | grep -i -E 'vanguard|vgab|vgk|riot|secureboot|csr' > "$OUT/nvram-vanguard.txt"

# T2/Apple Secure Boot policy (if T2 Mac).
nvram -p | grep -i AppleSecureBootPolicy >> "$OUT/nvram-vanguard.txt"

# Process list.
ps aux | grep -i -E 'vanguard|vgab|vgk|riot' | grep -v grep > "$OUT/ps-vanguard.txt"

# Loaded dylibs in the Riot Client and LeagueClient.
for app in "/Applications/League of Legends.app/Contents/MacOS/LeagueofLegends" \
           "/Applications/Riot Client.app/Contents/MacOS/RiotClientServices"; do
  [ -f "$app" ] && otool -L "$app" > "$OUT/otool-L-$(basename "$app").txt" 2>&1
done

# LCU endpoints — hit them with the client running and a match in progress.
# Extract the auth token from the LeagueClient lockfile.
LOCKFILE=$(find /private/var/folders -name 'lockfile' -path '*LeagueClient*' 2>/dev/null | head -1)
if [ -n "$LOCKFILE" ]; then
  PORT=$(grep -oP 'port:\K\d+' "$LOCKFILE" 2>/dev/null || awk -F: '/port:/{print $2}' "$LOCKFILE")
  PASS=$(awk -F: '/password:/{print $2}' "$LOCKFILE")
  for ep in \
    "/lol-vanguard/v1/session" \
    "/lol-vanguard/v1/config/enabled" \
    "/lol-vanguard/v1/mvg-rc" \
    "/lol-vanguard/v1/mvg-rt" \
    "/lol-vanguard/v1/rpc-task" \
    ; do
    curl -sk "https://127.0.0.1:$PORT$ep" \
      -H "Authorization: Basic $(echo -n 'riot:'$PASS | base64)" \
      -o "$OUT/lcu-$(echo $ep | tr '/' '-').json" 2>/dev/null
  done
fi
```

### A.3 Installation trace (from scratch)

If possible, do a **clean install** capture: uninstall League + Vanguard, reboot, then
install from scratch while running `fs_usage` + `execsnoop` + `opensnoop` to capture
every file write and exec:

```bash
# Run as root on the real Mac BEFORE installing.
sudo fs_usage -w -f filesys | grep -i -E 'vanguard|vgab|vgk|riot|/Library/' \
  > /tmp/vanguard-install-fs_usage.log &
sudo execsnoop | grep -i -E 'vanguard|vgab|vgk|riot' > /tmp/vanguard-install-execsnoop.log &
sudo opensnoop | grep -i -E 'vanguard|vgab|vgk|riot' > /tmp/vanguard-install-opensnoop.log &

# Now run the Riot installer. Let it install Vanguard + reboot.
# After reboot, kill the tracers.
```

### A.4 EKG/datadog/sentry telemetry during a match

Run `tools/telemetry-capture.py` (mitmproxy addon, already in the repo) with
SSLKEYLOGFILE set, capture a full ARAM match. Dump:
- EKG messages body (`ekg.riotgames.com/messages`)
- Datadog RUM payloads
- Sentry events
- `/lol-vanguard/v1/session` response (the real VanguardSession JSON)
- Mvg payloads (mvg-rc, mvg-rt POST bodies)

Save everything to `$OUT/telemetry/`.

### A.5 Pack and transfer

```bash
tar czf "$OUT.tar.gz" -C /tmp "$(basename "$OUT")"
# scp to the Darling box, extract to build/telemetry-capture/mac-real-baseline/
```

## Phase 1 — Analyze the real Mac structure

Once `$OUT.tar.gz` is on the Darling box:

### 1.1 Identify the Embedded Vanguard components

From the file capture, determine:
- Is it a **system extension** (`*.systemextension` bundle under `/Library/SystemExtensions/`)?
- Or a **kext** (`RiotVanguard.kext` under `/System/Library/Extensions/`)?
- Or a **launchd daemon** (`com.riotgames.vanguard.plist` under `/Library/LaunchDaemons/`)?
- Or all three?

Document the exact bundle IDs, Mach-O architectures, code signatures, and
entitlements of each component.

### 1.2 Map the on-disk layout

Create a tree of everything Vanguard installed:

```
/Library/Application Support/Riot Vanguard/
  ├── vgab                    (the main binary? daemon?)
  ├── config/
  ├── sessions/
  └── ...
/Library/PrivilegedHelperTools/
  └── com.riotgames.vanguard  (XPC service?)
/Library/LaunchDaemons/
  └── com.riotgames.vanguard.plist
/Library/SystemExtensions/
  └── <UUID>/com.riotgames.vanguard.systemextension/
      └── Contents/
          ├── Info.plist
          ├── MacOS/vgab
          └── ...
/private/var/db/receipts/
  └── com.riotgames.vanguard.*
```

### 1.3 Map the runtime topology

- Which processes run? (`ps aux` capture)
- Which launchd labels? (`launchctl list` capture)
- Which ioreg objects? (IOService hierarchy under IOPlatformExpertDevice)
- Which NVRAM variables? (AppleSecureBootPolicy, csr-active-config, any Vanguard-specific keys)
- Which LCU endpoints respond, and with what JSON?

### 1.4 Map the IPC surface

- How does LeagueClient talk to vgab? (XPC? Mach ports? Unix socket? HTTP to LCU?)
- How does vgab talk to the kernel? (IOKit user client? kext? system extension API?)
- What does the kernel telemetry look like? (MvgST/MvgRA payloads, EKG events)

## Phase 2 — Replicate under Darling

### 2.1 Reproduce the file layout

Copy the real Mac's Vanguard files into the Darling prefix at the exact same paths:

```bash
PREFIX=/home/tridoxx/.darling
# Map /Library -> $PREFIX/Library, /System/Library/Extensions -> $PREFIX/System/Library/Extensions, etc.
rsync -a build/telemetry-capture/mac-real-baseline/files/Library/ "$PREFIX/Library/"
rsync -a build/telemetry-capture/mac-real-baseline/files/System/ "$PREFIX/System/"
rsync -a build/telemetry-capture/mac-real-baseline/files/private/ "$PREFIX/private/"
```

### 2.2 Reproduce the launchd services

Darling doesn't have launchd. Either:
- Emulate the launchd plists by starting the vgab daemon directly from
  `run-riot-client.sh` or `darlingserver` init.
- Or patch `darlingserver` to parse the plists and exec the daemons at the right
  time (bootstrap -> PreBootstrap -> PostBootstrap, like launchd would).

### 2.3 Reproduce the system extension / kext

If it's a system extension: Darling's `iokitd` would need to load it and expose the
same IOService objects. If it's a kext: same, but via the kext loading path.

If neither works under Darling, the fallback is to run the vgab **daemon** in
userspace and have `iokitd` answer the IOKit calls the daemon makes, pretending to
be the kernel side. This is what Darling already does for other kexts.

### 2.4 Reproduce the NVRAM / ioreg state

The NVRAM capture from the real Mac gives the exact keys Vanguard expects. Provision
them into `darling-platform.plist` + `darling-smbios.conf` so `ioreg` reports the
same values. The `AppleSecureBootPolicy`, `csr-active-config`, MLB, ROM, board-id —
all must match what the real Mac reports.

### 2.5 Verify the LCU endpoints respond identically

Hit the same LCU endpoints under Darling (`/lol-vanguard/v1/session`, etc.) and diff
the JSON against the real Mac capture. Goal: byte-identical or near-identical structure
(same fields, same types, plausible values).

### 2.6 Capture a match under Darling and diff telemetry

Run `tools/telemetry-capture.py` under Darling during a real match. Diff the EKG/
datadog/sentry payloads + `/lol-vanguard/v1/session` response against the real Mac
baseline. Goal: parity. Any divergence is a leak or a missing component.

## Phase 3 — Close the gaps

Any difference between the real Mac baseline and the Darling capture is a gap:
- Missing file -> copy it.
- Missing launchd service -> start it.
- Missing ioreg object -> patch iokitd to publish it.
- Missing NVRAM key -> provision it.
- Different LCU response -> fix the backend (LeagueClient or vgab daemon).
- Different telemetry payload -> trace the source and fix.

Iterate until the Darling capture is indistinguishable from the real Mac capture.

## Current state (what we have, what we're missing)

- [HAVE] Client-side Vanguard API surface (MvgST/MvgRA/MvgDC, /lol-vanguard/v1/*).
- [HAVE] LCU VanguardSession schema (reverse-engineered from LeagueClient strings).
- [HAVE] NVRAM identity provisioned (MLB, ROM, board-id, serial, UUID, SecureBootPolicy).
- [HAVE] GPU spoof (5500M, 4GB).
- [HAVE] Env leak rewrite (/Users/tridoxx, /var/tmp/darling-lol, no /home/tridoxx).
- [MISSING] Real Mac filesystem capture (what files does Vanguard actually install?).
- [MISSING] Real Mac runtime capture (what processes/launchd/ioreg objects?).
- [MISSING] Real Mac LCU response (/lol-vanguard/v1/session JSON from a real Mac).
- [MISSING] Real Mac telemetry (EKG/datadog/sentry payloads from a real match).
- [MISSING] vgab binary itself (we don't have it, we don't know its Mach-O structure).

## Next concrete step

Get access to a real Intel Mac (any T2 Mac, or any Intel Mac with macOS 12+), install
League + Vanguard, run the Phase 0 capture scripts, pack `$OUT.tar.gz`, and bring it
to the Darling box. Then Phase 1 analysis begins.

If no real Mac is available, the fallback is to extract the Vanguard installer package
from the Riot CDN (the `anticheat.vanguard.url` endpoint, or sniff it from a Windows
Riot Client install where Vanguard is a Windows service + kernel driver, and map the
Windows structure to the macOS equivalent). The Windows vgk.sys + vgc.exe structure is
documented in the RiotVanguard/Vanguard repo (2021 source drop); the macOS equivalent
would be vgab (system extension) + a launchd daemon + the same config/session layout.