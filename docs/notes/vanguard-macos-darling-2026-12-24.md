# Vanguard on macOS — findings 2026-12-24 (Darling)

Companion to `vanguard-findings-2026-12-17.md` and `vanguard-handoff-2026-12-17.md`
(same dir). Everything below was observed on this machine under the Darling prefix
or extracted from the shipped Mac client binaries. Darling-only; no external
runtime involved.

## 1. Yes, macOS League of Legends HAS Vanguard

The question "I thought Vanguard wasn't on the macOS version?" — it is. Evidence
from the shipped Mac client (RC 144.0.4.5436 + LeagueClient 16.24.658, macOS
platform build):

- **Client manifest**: the macOS LoL build is tagged `riot:anticheat_option: vanguard`
  on platform `macos` (visible in the client manifest fetched at launch, and in the
  `Game.manifest` / product config the client pulls).
- **RiotClientServices strings** (the Mac RC binary) contain a full Vanguard
  installer/updater subsystem:
  - `anticheat.vanguard.url`, `anticheat.vanguard.version`, `anticheat.vanguard.enabled`,
    `anticheat.vanguard.backgroundInstall`, `anticheat.vanguard.overrideVersion`,
    `anticheat.vanguard.steppingStones`, `anticheat.vanguard.enforceExactVersionMatching`
  - `keystone.client.feature_flags.onDemandVanguard`, `keystone.client.feature_flags.vanguard_multigame`,
    `keystone.client.feature_flags.resetVgkBootStatus`
  - `vanguardInstallDetails`, `isInitialVanguardInstall`, `Failed to submit vanguard update request to agent`,
    `Failed getting version of Vanguard on disk`, `Discovered vanguard version {} at startup`
  - the `vgk` service name (same as Windows) and `Check if Vanguard is running`.
- **LeagueClient** carries the Mac Vanguard client module `Mvg` (Mac Vanguard):
  `Riot::Client::Vanguard::Api::VanguardSession` schema, LCU endpoints
  `/lol-vanguard/v1/session`, `/lol-vanguard/v1/mvg-rc`, `/lol-vanguard/v1/mvg-rt`,
  `/lol-vanguard/v1/rpc-task`, `/lol-vanguard/v1/config/enabled`.
- **GSM** sends `TERMINATED_VANGUARD` and the client logs `MvgState` transitions.

So the Mac stack genuinely installs and talks to a Vanguard component (`vgab`, the
system-extension/kernel part). It is not Windows-only.

## 2. "Attestation not supported" is a separate, cosmetic message

The `RiotGamesApi` keypair attestation (the `Attestation not supported` /
`keypairSupported: false` path documented in `docs/security/ATTESTATION_143_FINDINGS.md`)
is NOT Vanguard and NOT the ban vector. Login and gameplay ride the standard
non-keypair RSO path. The attestation message appears on every client that did not
receive the remote `attestation: "bypass"` key — including real Macs. It does not
gate play.

## 3. The ban vector is Vanguard's environment detection, not attestation

- Penalty delivered via **gaps-mailbox** (riot-messaging-service) as
  `UNSUPPORTED_THIRD_PARTY_TOOLS`. This is Vanguard's environment probe, independent
  of the keypair attestation.
- Under Darling the probe fires because the environment is internally inconsistent:
  a MacBookPro16,1 identity (NVRAM MLB/ROM/board-id) sitting on a Linux x86-64 host
  with Darling kernel artifacts, host env paths (`/home/tridoxx`, `/Volumes/SystemRoot`),
  `DARLING-` serial leaks, and no real `vgab` system extension.
- The account draxxdx#linux already took a first strike (warning, penalties:[]);
  tridoxx#6247 was permanently banned. Escalation path is real.

## 4. MvgState is dead under Darling — the component was never installed

Live under the prefix:

- `MvgState 5, status -101` in LeagueClient logs = the Mac Vanguard module cannot
  reach an installed Vanguard. `find *vgab* *vanguard*` in the prefix = empty; no
  system extension, no `vgab` binary.
- RC logs `vanguard: Failed getting installed version of Vanguard` (libRiotClientFoundation.dylib)
  because the `vanguardVersion` query fails — RC believes no Vanguard is installed.
- LCU `/lol-vanguard/v1/session` returns EMPTY -> `PLAYER_LACKS_VANGUARD_SESSION`,
  "Gameflow service found player to be lacking a vanguard session". Backend sees a
  Mac with no active Vanguard session.
- `MvgST`/`MvgRA` return OK client-side but there is no real `vgab` backend to
  receive/report kernel telemetry, so the backend has nothing coherent to validate.

The fix path (Phase 5 of the PLAN): fake the `vanguardVersion` return in
libRiotClientFoundation.dylib, fake a valid `VanguardSession` JSON at
`/lol-vanguard/v1/session` (schema already RE'd: sessionId, machineId, buildNumber,
productSessionId, appSessionId, gameSessionToken, expiresAt, vanguardStatus:"active",
sessionState), and `/lol-vanguard/v1/config/enabled` -> true. With those, RC and the
backend see a Mac with an active vgab.

## 5. Game.manifest is an RMAN container (zstd-packed file index)

`Game.manifest` (17.5 MB) is not plain JSON. Format:

- Magic `RMAN` (0x524D414E) + version bytes `02 01 00 02`.
- A 28-byte header: bytes 0x18-0x1B = little-endian u32 = `0x1c` = 28 (header length),
  then a zstd frame magic `28 B5 2F FD` at offset 28.
- The zstd stream decompresses to a packed binary file index (~2 MB): a table of
  per-file offsets/lengths/hashes, then per-file compressed blobs. Not a flat JSON
  manifest — the Vanguard/product file list is inside this index.

Decompress recipe (no zstd CLI magic needed, python zstandard):

```python
import zstandard
raw = open('Game.manifest','rb').read()
out = zstandard.ZstdDecompressor().decompress(raw[28:], max_output_size=300_000_000)
```

The Vanguard Mac component, if bundled, would be inside this RMAN index or fetched
separately from `anticheat.vanguard.url` (server-side client-config, not in the
local manifest).

## 6. Current Darling state (what works, what's missing)

- [OK] Game playable end to end under Darling; ARAM matches ran (~43 and ~20 matches
  over two ~48h sessions, issue #31). Login + gameplay on the non-keypair RSO path.
- [OK] RC gate patch (esi=be00000000) — attestation gate closed, play proceeds.
- [OK] NVRAM identity provisioned: MLB=C02908609CDN9PRUE, ROM=001ec213fd0a01fa,
  board-id=Mac-E1008331FDC96864, serial=C02ZC122MD6N, UUID=C1DC4929-4DAC-4FA3-BB71-5319C78837A1,
  AppleSecureBootPolicy=0x02 (FULL), csr-active-config=0x03080000 (T2 stock).
- [OK] GPU spoof: IOAccelerator reports AMD Radeon Pro 5500M / 4GB; MTLDevice.name
  resolves 5500M; sentry graphics.adapter = 5500M.
- [OK] Env leak rewrite: guest environ has /Users/tridoxx, /var/tmp/darling-lol cache,
  no /home/tridoxx, no DARLING- serial, RIOT_GUEST_HOME dropped.
- [MISSING] `vgab` system extension does not exist -> MvgState dead, no kernel
  telemetry, backend sees no active Vanguard session. This is the remaining gap for
  "Vanguard present and coherent".
- [MISSING] MatchStart/MatchEnd intermittently never reach Vanguard (gameId not
  initialized on the credentials:false path).
- [STRIKE] draxxdx#linux has an UNSUPPORTED_THIRD_PARTY_TOOLS warning (first strike).

## 7. Endgame to make Vanguard coherent under Darling

1. Binary-patch `libRiotClientFoundation.dylib` `vanguardVersion` query to return a
   plausible vgab build number -> RC stops logging "Failed getting installed version".
2. Binary-patch LeagueClient VanguardPlugin `/lol-vanguard/v1/session` to return a
   valid `VanguardSession` JSON (schema in section 4) -> `PLAYER_LACKS_VANGUARD_SESSION`
   resolved, backend sees an active session.
3. `/lol-vanguard/v1/config/enabled` -> true.
4. Optionally emulate `vgab` IPC from iokitd/darlingserver so `MvgST`/`MvgRA` have a
   real backend answering, not just client-side OK.
5. Capture a full match with mitmproxy (`tools/telemetry-capture.py`), diff EKG/datadog/
   sentry payloads + `/lol-vanguard/v1/session` response against a real MacBookPro16,1
   Mac reference (RC 143, macOS 14.7 23H124). Goal: parity.
6. Close residual env leaks (Phase 7.5: relocate DPREFIX to /var/tmp/darling symlink).

With those, the Mac stack under Darling reports a coherent MacBookPro16,1 with an
active Vanguard session, and the environment probe that fires `UNSUPPORTED_THIRD_PARTY_TOOLS`
has nothing left to flag.