# Embedded Vanguard on macOS — installation structure findings

Status: **AWAITING REAL MAC CAPTURE**. This document is the template that gets
filled in once `tools/capture-vanguard-mac.sh` has been run on a real Intel Mac
with League + Vanguard installed. Until then, every field is marked `[PENDING]`.

Companion to:
- `vanguard-real-mac-reverse-engineering-PLAN.md` (the plan)
- `vanguard-macos-darling-2026-12-24.md` (what we know today from the client binaries)
- `vanguard-findings-2026-12-17.md` (live validation on the Darling box)
- `vanguard-handoff-2026-12-17.md` (identity/NVRAM/GPU state)

## 1. What is Embedded Vanguard on macOS?

[PENDING — determine from the real Mac capture]

Hypotheses to confirm:
- **System extension** (`*.systemextension` bundle under `/Library/SystemExtensions/`)?
- **Kext** (`RiotVanguard.kext` under `/System/Library/Extensions/`)?
- **Launchd daemon** (`com.riotgames.vanguard.plist` under `/Library/LaunchDaemons/`)?
- **All three**?

On Windows, Vanguard is `vgk.sys` (kernel driver) + `vgc.exe` (user-mode service).
The macOS equivalent is likely `vgab` (the binary name the client queries) + a
system extension or kext for the kernel side + a launchd daemon for the user side.

## 2. On-disk layout

[PENDING — fill from `capture-vanguard-mac.sh` output, `files/` tree]

Expected structure (to confirm):

```
/Library/Application Support/Riot Vanguard/
  ├── vgab                          [PENDING — main binary? daemon?]
  ├── config/                       [PENDING]
  ├── sessions/                     [PENDING]
  └── ...
/Library/PrivilegedHelperTools/
  └── com.riotgames.vanguard        [PENDING — XPC service?]
/Library/LaunchDaemons/
  └── com.riotgames.vanguard.plist  [PENDING]
/Library/LaunchAgents/
  └── com.riotgames.vanguard.plist  [PENDING]
/Library/SystemExtensions/
  └── <UUID>/com.riotgames.vanguard.systemextension/
      └── Contents/
          ├── Info.plist            [PENDING]
          ├── MacOS/vgab            [PENDING]
          └── ...
/System/Library/Extensions/
  └── RiotVanguard.kext             [PENDING — if kext-based]
/private/var/db/receipts/
  └── com.riotgames.vanguard.*      [PENDING]
/Applications/League of Legends.app/Contents/Plugins/
  └── RiotVanguard                  [PENDING]
```

## 3. Runtime topology

[PENDING — fill from `capture-vanguard-mac.sh` output, `runtime/`]

### 3.1 Processes

[PENDING — from `ps-vanguard.txt`]

### 3.2 launchd services

[PENDING — from `launchctl-list.txt` + `launchctl-print-*.txt`]

### 3.3 System extensions / kexts

[PENDING — from `systemextensionsctl.txt` + `kextstat.txt`]

### 3.4 ioreg objects

[PENDING — from `ioreg-vanguard-objects.txt`]

### 3.5 NVRAM variables

[PENDING — from `nvram-vanguard.txt`]

Expected keys (to confirm):
- `AppleSecureBootPolicy` (T2 Macs) — what value does a real Mac report?
- `csr-active-config` — what value?
- Any Vanguard-specific NVRAM keys?

## 4. IPC surface

[PENDING — determine from the real Mac capture]

### 4.1 How does LeagueClient talk to vgab?

[PENDING — XPC? Mach ports? Unix socket? HTTP to LCU?]

### 4.2 How does vgab talk to the kernel?

[PENDING — IOKit user client? kext? system extension API?]

### 4.3 What does the kernel telemetry look like?

[PENDING — MvgST/MvgRA payloads, EKG events from a real match]

## 5. LCU endpoints — real Mac responses

[PENDING — fill from `capture-vanguard-mac.sh` output, `lcu/`]

### 5.1 `/lol-vanguard/v1/session`

[PENDING — the real VanguardSession JSON from a real Mac]

Expected fields (from LeagueClient strings RE, to confirm):
```json
{
  "sessionId": "...",
  "machineId": "...",
  "buildNumber": <int>,
  "productSessionId": "...",
  "appSessionId": "...",
  "gameSessionToken": "...",
  "expiresAt": <epoch_ms>,
  "vanguardStatus": "active",
  "sessionState": ...
}
```

### 5.2 `/lol-vanguard/v1/config/enabled`

[PENDING]

### 5.3 `/lol-vanguard/v1/mvg-rc` (GET)

[PENDING]

### 5.4 `/lol-vanguard/v1/mvg-rt` (GET)

[PENDING]

## 6. Telemetry — real Mac match capture

[PENDING — fill from mitmproxy capture during a real ARAM match on the real Mac]

### 6.1 EKG messages (`ekg.riotgames.com/messages`)

[PENDING]

### 6.2 Datadog RUM payloads

[PENDING]

### 6.3 Sentry events

[PENDING]

### 6.4 Mvg payloads (mvg-rc, mvg-rt POST bodies)

[PENDING]

## 7. vgab binary analysis

[PENDING — from `vgab-file.txt`, `vgab-otool-L.txt`, `vgab-entitlements.txt`, `vgab-codesign.txt`]

- Mach-O architecture: [PENDING]
- Linked dylibs: [PENDING]
- Entitlements: [PENDING]
- Code signature: [PENDING]
- Strings of interest: [PENDING — `strings vgab | grep -i -E 'session|machine|build|kernel|ioct'`]

## 8. Installation trace (clean install)

[PENDING — from `fs_usage` + `execsnoop` + `opensnoop` during a clean Vanguard install]

What files does the installer write? In what order? What does it exec? What does it
open? This gives the exact sequence to replicate under Darling.

## 9. Darling vs real Mac — diff

Once both captures are in hand (`vanguard-mac-capture-*` and `vanguard-darling-capture-*`):

```bash
diff -r build/telemetry-capture/vanguard-mac-capture-*/runtime/ \
       build/telemetry-capture/vanguard-darling-capture-*/runtime/
diff -r build/telemetry-capture/vanguard-mac-capture-*/lcu/ \
       build/telemetry-capture/vanguard-darling-capture-*/lcu/
```

### 9.1 Missing files under Darling

[PENDING]

### 9.2 Missing runtime services under Darling

[PENDING]

### 9.3 Missing ioreg objects under Darling

[PENDING]

### 9.4 Different LCU responses

[PENDING]

### 9.5 Different telemetry payloads

[PENDING]

## 10. Replication plan under Darling

Once the real Mac structure is known:

1. Copy the real files into the prefix at the same paths.
2. Start the vgab daemon from `run-riot-client.sh` or `darlingserver` init (emulating launchd).
3. Patch `iokitd` to load the system extension / kext and publish the same IOService objects.
4. Provision the NVRAM keys the real Mac reports.
5. Verify the LCU endpoints respond identically.
6. Capture a match under Darling and diff telemetry against the real Mac baseline.
7. Close every gap until the Darling capture is indistinguishable from the real Mac capture.

## Current state (what we have today)

- [HAVE] Client-side Vanguard API surface (MvgST/MvgRA/MvgDC, /lol-vanguard/v1/*).
- [HAVE] LCU VanguardSession schema (reverse-engineered from LeagueClient strings).
- [HAVE] NVRAM identity provisioned (MLB, ROM, board-id, serial, UUID, SecureBootPolicy).
- [HAVE] GPU spoof (5500M, 4GB).
- [HAVE] Env leak rewrite (/Users/tridoxx, /var/tmp/darling-lol, no /home/tridoxx).
- [HAVE] Capture scripts: `tools/capture-vanguard-mac.sh` + `tools/capture-vanguard-darling.sh`.
- [MISSING] Real Mac filesystem capture.
- [MISSING] Real Mac runtime capture (processes/launchd/ioreg).
- [MISSING] Real Mac LCU response (/lol-vanguard/v1/session JSON).
- [MISSING] Real Mac telemetry (EKG/datadog/sentry from a real match).
- [MISSING] vgab binary itself.

## Next concrete step

Run `tools/capture-vanguard-mac.sh` on a real Intel Mac (any T2 Mac or Intel Mac
with macOS 12+) with League + Vanguard installed and a match in progress. Pack the
tarball, bring it to the Darling box, extract to `build/telemetry-capture/mac-real-baseline/`.
Then fill in every `[PENDING]` field above.