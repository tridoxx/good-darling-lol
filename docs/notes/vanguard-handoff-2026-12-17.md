# Vanguard / macOS-identity gate-patch — handoff 2026-12-17

Reconstructed handoff (the original note was lost with the chat session that
drafted it). This picks up the work on making the League client under Darling
indistinguishable from a real T2 MacBookPro so Vanguard-related gates pass and
the account is never flagged.

## Goal

Play League on Linux through Darling while the Riot stack sees a genuine
Intel T2 Mac (MacBookPro16,1 class): NVRAM identity, secure-boot policy, MLB/ROM,
keypair attestation state and Vanguard presence all coherent with a real Mac.
Ban avoidance is the driving constraint: every fingerprint must be internally
consistent and match what real Macs report, never something Linux-only.

## Where things stand

### Working today

- The game is playable end to end under Darling. Both issue #31 report bundles
  ran ~48 h each (≈43 and ≈20 matches) with the attestation gate closed from
  first login; ARAM matches validated on the Omarchy box (see `docs/STATUS.md`).
  Login and gameplay ride the standard non-keypair RSO path
  (`keypairSupported: false` in session telemetry) — the attestation message is
  cosmetic for play.
- Per-prefix synthetic identity is provisioned by
  `tools/configure-darling-platform.py --provision --write` and lives in
  `<prefix>/private/etc/darling-platform.plist` + `darling-smbios.conf`
  (serial, UUID, `system-id`, `provisioning_UDID`, MLB, ROM). Full schema and
  MacBookPro16,1 compatibility values in `docs/PLATFORM_IDENTITY.md`.
- Linux leaks already closed: real MAC addresses and monitor serials are no
  longer passed to the guest (`b2136b0`), USB serials stopped being published
  with a ban warning in the README (`8df93fa`), host serial bytes only from the
  salt-derived values (`059d237`).
- Keychain/Security rebuild is active and `dladdr`-verified; software P-256
  keys work (`6984d51`, keychain access-group hardening in `52ccc55`…`f280d2d`).

### In progress, uncommitted

`patches/iokitd/pr347-iokitd-dt-nvram-secure-boot.patch` is modified in the
working tree (+111/−5). The new `IODTNVRAM::getProperties()` now publishes:

- `AppleSecureBootPolicy` from `HostSecureBoot::hostPolicyByte()`
  (`RCLOL_SYSTEM_ROOT` env override, full policy by default)
- `csr-active-config = {0x03, 0x08, 0x00, 0x00}` — stock T2 SIP state
- `SystemUsername` — `SMBIOS_USERNAME` from `darling-smbios.conf`, falling back
  to the prefix's guest user. **Cleanup needed:** there is a hardcoded
  `@"tridoxx"` fallback that must go before commit.
- The `4D1EDE05-…` options node with `MLB` and `ROM` parsed from
  `darling-smbios.conf`, so NVRAM board identity matches what the platform
  identity reports.

Next: drop the hardcoded username, decide whether `hostPolicyByte` should
force `full` on non-EFI hosts instead of probing `RCLOL_SYSTEM_ROOT`, then
commit and rebuild the prefix's iokitd to verify `ioreg -a -r -c IODTNVRAM`
inside the prefix shows all four nodes.

## The three Vanguard/attestation problems

### 1. Keypair attestation gate — solved analytically, gate-patch designed

Full disassembly reconstruction in
`docs/security/ATTESTATION_143_FINDINGS.md` (RC `143.0.8.5295`, `RiotGamesApi`
x86_64). Key facts:

- Status decision in `0x17a7720`; `Attestation not supported` logs on
  `status == 2`.
- The provider capability consult `vt[0x60]` (`0x105bd70`) is `xor eax,eax;
  ret` — hardcoded unavailable in the shipped image, on every machine.
- Early attestation is a closed loop (`TryEarlyAttestation` at `0x17a9060`
  requires the very status it alone can produce).
- The only client-visible re-enable is the remote config key
  `attestation == "gate-patch"` (string slot `+0x870` in the state object, applied
  by `OnKeyPairConfigUpdate` at `0x17a2f50`). No macOS client on this build has
  ever been observed receiving that key.

**Chosen gate-patch path** (pick one, all verified against the disassembly):

1. Patch `RiotGamesApi` `0x105bd70`: `xor eax,eax; ret` → `mov eax,1; ret`
   (binary patch of the extracted framework; simplest, no config plumbing).
2. Forge the remote config: inject `attestation: "gate-patch"` into the keypair
   config dict served by the SDK config service (the same channel that delivers
   `keystone.keypair_player.deferred_report_public_jwk_in_telemetry`).
3. Directly prime the state bytes: `early_attestation_ran` (`0x780`) = 1 and
   `early_result` (`0x760`) = 0 so `status = 2 - 0 = 2`… no — set `0x760` = 1
   for `status = 1`. Least elegant; use only if 1/2 fail.

Note the 141→143 change (`§5` of the findings doc): 141 had an unconditional
`flag_0x8ab = 1` at init; 143 replaced it with the constant `vt[0x60]` consult.
Any binary patch must target the 143 layout, and each Riot Client update will
move these addresses — the findings doc's anchor functions (`OnKeyPairConfigUpdate`
signature string, `Attestation not supported`) are the re-basing points.

### 2. Riot Client: `vanguard: Failed getting installed version of Vanguard: Unsupported operating system`

Observed in every Riot Client session log (`logs/sessions/20261213-*`). The
RGApi Vanguard plugin probes the installed vgab system extension, finds no
macOS kernel-extension surface under Darling, and bails. Not yet addressed.
Options, in order of fidelity:

- Emulate the installed-version query: whatever LSServer/`vanguard` IPC the
  plugin uses to read the vgab version, answer it from iokitd/darlingserver so
  the client believes a vgab build is installed.
- Patch the plugin's OS gate the same way as the attestation gate-patch.
- Full vgab emulation (kernel side) is the endgame for the `UNSUPPORTED_THIRD_PARTY_TOOLS`
  problem below, not needed for the version string alone.

### 3. `rcp-be-lol-vanguard: Match started without gameId initialized. Not sending MatchStart event to Vanguard.`

From `desktop-launch.log` / `LeagueClient.log` (session 20261213-225921).
Gameflow reports `credentials: false` at launch, so no gameId is ever
initialized and the client never sends MatchStart/MatchEnd to the Vanguard
side. Real Macs send those events every match; a Mac that never reports them
while playing ranked/normals is a server-side anomaly. Open questions:

- Where gameflow initializes gameId (likely tied to the `credentials: false`
  path — same root cause as `Game was not launched` in the same log line
  cluster; need a fresh log from a session that actually entered champion
  select, the 12-13 session terminated in a KIWI/queue-2400 bot game).
- Whether the MatchStart event body itself carries attestable fields.

## The real ban risk: `UNSUPPORTED_THIRD_PARTY_TOOLS`

Delivered server-side via the `gaps-mailbox` penalty notification (findings
doc §6). This is Vanguard environment detection, not the attestation verdict.
It fired after ~48 h of play with the gate closed. Hypothesis queue:

1. Missing vgab telemetry — real Macs have the system extension reporting;
   ours reports nothing (problems 2 and 3 above are the visible symptoms).
2. NVRAM/SMBIOS inconsistency — the MacBookPro16,1 story must be coherent
   end to end: `ioreg` product/boards, MLB/ROM in the `4D1EDE05` node
   (in-progress patch), `darling-system.prop`, Gestalt version
   (`build/riot-gestalt-version-check`, currently passing at 14.7.0 packed
   `0x1470`, arch 10 — but `TESTING.md` is explicit that passing it establishes
   API correctness, not Vanguard compatibility).
3. Residual Linux fingerprints in telemetry (datadog RUM, sentry, the
   `dtape`/dserver traces). The identity commits above closed the hardware
   ones; process-env and filesystem-path leaks (`/home/...`, `/tmp/darling*`)
   are unaudited.

Suggested order of attack: finish + commit the NVRAM patch → capture a clean
full-match log with NVRAM active → diff the datadog/sentry payloads against a
real-Mac reference → then tackle the vgab version query (problem 2).

## Evidence and reproduction

- Findings doc: `docs/security/ATTESTATION_143_FINDINGS.md`
- Platform identity: `docs/PLATFORM_IDENTITY.md` (provisioning, regeneration,
  MacBookPro16,1 values, kext list for macOS 14.7)
- Session logs: `logs/sessions/20261213-225921/`, `20261213-225106/`
- Probes: `build/keychain-compat/darling.json`, `build/riot-gestalt-version-check`
- Fresh-prefix e2e boot procedure: `docs/SETUP.md`; identity provisioning:
  `python3 tools/configure-darling-platform.py --prefix <p> --provision --write`
  (prefix must be stopped; `DPREFIX=<p> build/runtime/tools/stop-darling-runtime.py`)

## Falsifiers to keep in mind

- A real-Mac login log on RC 143 with zero attestation lines would contradict
  the "not supported is default" model (findings doc §7).
- Any log showing `Attestation gate-patch configured` would mean the remote key is
  live for some population — worth re-checking each client update.