# Vanguard gate-patch — findings 2026-12-17 (live validation + external research)

Companion to `vanguard-handoff-2026-12-17.md` (same dir). Everything below was
either executed/observed on this machine on 2026-12-17 or pulled from public
sources with links. For the next chat: this is the current ground truth.

## 1. Live validation on this machine (executed 2026-12-17)

### Runtime state

- Darling runtime is UP: `darlingserver` (PID 49245), `iokitd` (PID 62181,
  started 08:36), Riot Client running under
  `RiotClientServices --region=LAN --locale=es_MX`.
- Prefix `/home/tridoxx/.darling`, guest user `tridoxx`.

### Gestalt probe — PASS ✅

Rebuilt `tools/riot-gestalt-version-check.cpp` against
`build/riot-CarbonCore` and ran it through Darling:

```
GESTALT_VERSION product=14.7 version=14.7.0 packed=0x1470 architecture=10 pass=1
```

Matches the expected value in `docs/TESTING.md`. (Rebuild recipe:
`build/runtime/tools/build-riot-carboncore-runtime.py`, probe links with
`-isysroot /usr/local/libexec/darling`; the `darling <path>` CLI needs an
absolute path inside the prefix — copy the binary into `~/.darling/` first.)

### NVRAM/secure-boot patch — built and ACTIVE ✅ (uncommitted)

- The installed `/usr/local/libexec/darling/usr/sbin/iokitd` (mtime Dec 17
  00:27, backup at `iokitd.bak-orig`) contains all the new strings:
  `4D1EDE05-…:MLB/ROM`, `csr-active-config`,
  `94b73556-…:AppleSecureBootPolicy`, `SystemUsername`, and reads
  `/private/etc/darling-smbios.conf`.
- The running iokitd started 08:36, i.e. AFTER the binary was installed → the
  new code is live. The `pr347-iokitd-dt-nvram-secure-boot.patch` working-tree
  change (+111 lines) is therefore already deployed here but NOT committed.
- Provisioned identity is coherent MacBookPro16,1:
  - `darling-platform.plist`: model/product-name `MacBookPro16,1`, board-id
    `Mac-E1008331FDC96864`, serial `C02ZC122MD6N`, UUID/UDID
    `C1DC4929-4DAC-4FA3-BB71-5319C78837A1`, MLB `C02908609CDN9PRUE`.
  - `darling-smbios.conf`: matching `SMBIOS_*` keys.

**Defects found, fix before committing:**

1. The hardcoded `@"tridoxx"` fallback username is compiled into the installed
   iokitd (`strings` confirms). Harmless here (it IS the username) but must go
   in the patch.
2. `SMBIOS_ROM=001EC213FD0A` is **6 bytes**. Real T2 Macs store an 8-byte ROM
   (last 2 bytes checksum). Either provision 8 bytes or the `4D1EDE05:ROM`
   node will look truncated to anything that compares lengths.

### Riot Client logs — today (session 2026-12-17T08-29-50)

New/confirmed lines, in order of importance:

1. **`vanguard: Failed to get vanguard service status: Unimplemented`**
   (telemetry schema `riotclient__Error__v12`, `errorName:
   vanguard_service_status_failed`). NEW relative to the 12-13 logs, which
   only had "Unsupported operating system". "Unimplemented" is the signature
   of a Darling stub — some API the RGApi vanguard plugin calls (likely the
   system-extension/service query path) hits an unimplemented entry. This is
   the cheapest hook point: find which call returns `Unimplemented` (XPC or
   Mach service lookup for the vgab service) and implement it in
   darlingserver/iokitd instead of patching the client.
2. Repeated `vanguard: Failed getting installed version of Vanguard:
   Unsupported operating system` (handoff problem #2, unchanged).
3. **Riot is shipping Mac on-demand Vanguard**: the client subscribes to
   feature flags `vanguardLaunch.disabled = false`,
   `vanguard_attestation.enabled = false`, and pulls remote config namespaces
   `keystone.client.feature_flags.vanguard_multigame` and
   `keystone.client.feature_flags.onDemandVanguard`. These keys will change
   behavior per-population; re-diff them after every client update.
4. Keypair attestation still reports
   `InitialCheckAttestationSupportFailed` / `keypairSupported: false` in
   `riotgamesapi__KeyPairAccountSLI__v3` telemetry on every boot — Riot
   receives this signal every single login. Session config shows
   `requireVNG: false` (Vanguard not required to authorize), consistent with
   the findings doc: cosmetic for play, but a persistent statistical
   fingerprint of "Mac client with no attestation".
5. Keypair config still carries ONLY
   `keystone.keypair_player.deferred_report_public_jwk_in_telemetry`; the
   `attestation: "gate-patch"` remote key still has not arrived (model from
   `docs/security/ATTESTATION_143_FINDINGS.md` §4 holds).

### The penalty is REAL and landed on this account

`UNSUPPORTED_THIRD_PARTY_TOOLS` / `ga-penalty-notification` via
`gaps-mailbox/v1/mails` appears in this prefix's Riot Client logs on
**12-14 and 12-16** (e.g. `2026-12-16T16-13-06_28`, mailId
`01a28230-79c7-796e-9d65-8a00e4b027db`, tags `["ga-penalty-notification"]`,
product LOL, region LA1, puuid `c89cbe67-…`). So the account is already
receiving Game Analyst penalty notifications — the Vanguard environment
detection is firing server-side, repeatedly. This is not theoretical.
(Correction from the 2026-12-17 re-validation: the 12-15 session log
contains no `ga-penalty-notification` hit; the earlier "14, 15 and 16"
claim was wrong for the 15th.)

## 1b. Fixes executed 2026-12-17 (post-validation)

All three items below are done, built, deployed to the live prefix and
verified with `ioreg` / logs unless noted.

1. **Hardcoded username gone.** `IODTNVRAM::getProperties()` no longer falls
   back to a compiled-in `@"tridoxx"`; it now relies on `SMBIOS_USERNAME`
   from `darling-smbios.conf`, then `getpwuid(geteuid())`. iokitd rebuilt
   (`make iokitd`) and installed over `~/.darling/usr/sbin/iokitd` (the
   prefix copy shadows the root-owned runtime one; `strings` confirms the
   literal is gone from the new binary).
2. **ROM is now 8 bytes.** `tools/configure-darling-platform.py` generates
   `MAC(6) + big-endian sum checksum(2)` (T2 form), migrates legacy 6-byte
   identities on load, and now also always emits `SMBIOS_USERNAME=` from the
   prefix owner so regenerating identity never drops the NVRAM node (that
   drop was hit live during re-provisioning and fixed the same day).
   Live prefix re-provisioned: `SMBIOS_ROM=001EC213FD0A01FA` (checksum
   0x01FA), and `ioreg -a -r -c IODTNVRAM` inside the prefix shows the
   `4D1EDE05-…` options node with the 8-byte `ROM`, `MLB`,
   `csr-active-config = 03 08 00 00`, `AppleSecureBootPolicy` and
   `SystemUsername = tridoxx`. Tests updated and green
   (`test_platform_identity.py`, `test_platform_provisioning.py`,
   `test_clean_prefix.py`).
3. **SMAppService implemented in Darling** (`patches/darwin/smappservice-stub.patch`):
   new `SMAppService` ObjC class in the ServiceManagement framework
   (`mainApp`, `serviceWithName:`, `daemonWithPlistName:`,
   `agentWithPlistName:`, `status` → `SMAppServiceStatusEnabled`,
   register/unregister → YES). Built and installed at
   `~/.darling/System/Library/Frameworks/ServiceManagement.framework/`.
   **Honest result:** this alone did NOT change the client logs — the
   "Unsupported operating system" version gate fires before any
   SMAppService query, so the stub is in place for when the client gets
   that far, but it is not yet the fix for the vanguard errors.

### What the vanguard errors actually are (RE progress)

- `libRiotClientFoundation.dylib` embeds **grpc-cpp-riot** (`application/grpc`,
  `grpc.reflection.v1.*`, `GrpcClientRequest::WaitForHeaders/Trailers`):
  "Unimplemented" in `vanguard_service_status_failed` is gRPC status 12
  (UNIMPLEMENTED), i.e. the client's plugin-remoting call to the vanguard
  backend (`rcp-be-vanguard` manifest is compiled into the same dylib;
  there is no separate agent binary in the bundle) is not served.
- "Unsupported operating system" (the installed-version gate) is built by
  the function at **slice offset `0x127c670`** of the x86_64 slice of
  `libRiotClientFoundation.dylib` (RC build in this prefix): it loads a
  config-typed getter (callee `0xd20730`, default int 3) and, when the
  lookup misses, stores the "Unsupported operating system" message into the
  result. So the gate is a **keystone config/remote-value miss**, not an
  OS detection branch — the next step is to find which config key the
  getter at `0xd20730` resolves and either serve it via the client-config
  cache the prefix already populates or binary-patch the miss branch.
- The VanguardSessionManager surface (`HealthCheck`, `ServiceChecker`,
  `VanguardInjector`) all lives in that dylib; strings of interest:
  `Failed to get per-product ondemand vanguard status for {productId}…, falling
  back to vgk service` and `OnDemand vanguard check disabled for product
  {productId}; using vgk service check.` — the on-demand path is the one
  producing `Unimplemented` today.

## 2. External research (2026-12-17)

### Who else is doing this

- **`lucannez64/darling-lol`** (= this repo, origin) is the de-facto main
  project; advertised in darlinghq/darling issue #1467. ~95 forks, almost all
  inert clones.
- **`PiotrWarzachowski/league-on-linux`** (fork, 11★, active through 12-14)
  is the only fork with real advances: macOS **15.5 (24F74) parity validated
  against real Macs over SSH** — sysctl tree, CPUID leaves (incl. bare-metal
  hypervisor leaf, TSX absence), launchd/LaunchAgents, system_profiler JSON,
  /dev, lsof/mount/defaults, KERN_PROCARGS2, clamshell state, Intel timer
  sysctls. 7 Swiftplay/bot matches played stable. No Vanguard-specific patch
  in its recent commits, but its "diff every value against a real Mac"
  methodology is exactly what the Vanguard fingerprint work needs, and it has
  reference Macs. Worth mining: its sysctl/CPUID/launchd parity series.
- **Phantom.kext** (hackintosh): kext that hides clues from Vanguard so LoL
  runs on non-Mac hardware. Released Jun 2025 (r/hackintosh); repo closed,
  author self-reported it to Riot and expects detection. Concept transferable:
  the things it hid are the same fields our NVRAM/SMBIOS work now fakes.
- **macOS VM perma-ban reports** (r/linux_gaming, Oct 2026): Vanguard on Mac
  checks the GPU Metal capability; VMs without passthrough get "GPU does not
  support Metal" and bans. Implication: our Metal/GPU presentation must stay
  convincingly real (we already report a MacBookPro16,1 5500M pair via the
  cocotron patches — keep it coherent with the spoofed model).
- **leagueoflinux.org** still lists the macOS route as the only viable Linux
  path; their claim "Vanguard will not receive a macOS port" is now stale —
  the client's own feature flags (`onDemandVanguard`, `vanguard_multigame`)
  show Riot shipping Vanguard components for Mac.
- darlinghq/darling issue #1467 thread: multiple people got the game to launch
  under stock Darling; lucannez64 repo is the cumulative result. No one public
  has solved the vgab/vanguard-service emulation yet — nobody reports the
  `vanguard_service_status_failed` error being fixed.

### State of the art summary

Nobody has publicly achieved "Vanguard-clean" Mac identity on Linux. The
closest assets: this repo's identity/NVRAM stack + Piotr's real-Mac-validated
parity. The vgab service emulation (finding #1 above) is open territory; the
"Unimplemented" error tells us exactly where to start.

## 3. Recommended next steps (order)

1. **Trace the `Unimplemented` vanguard service call**: run the Riot Client
   under strace/darlingserver logging, or disassemble the RGApi vanguard
   plugin's service-status path (same technique as the attestation findings
   doc). Likely an XPC connection to a vgab service name or a
   `SMAppService`/systemextension query. Implementing it in Darling kills
   error lines 1+2 at once.
2. **Fix the two NVRAM defects** (hardcoded username; 6-byte ROM → provision
   8 bytes with checksum in `configure-darling-platform.py`), then commit
   `pr347-iokitd-dt-nvram-secure-boot.patch` and rebuild.
3. **Capture a full match with the NVRAM stack live** and diff the datadog
   RUM / sentry / KeyPairAccountSLI payloads against a real-Mac reference
   (Piotr's fork has the methodology and the reference machines).
4. **MatchStart/gameId** (handoff problem #3): still unobserved in a real
   champion-select session; the 12-13 session died in a KIWI bot game with
   `credentials: false`. Get one clean log from an actual match.
5. Watch the two feature-flag namespaces (`onDemandVanguard`,
   `vanguard_multigame`) and the `attestation` remote key on every Riot
   Client update — any of them flipping changes the fingerprint calculus.

## 4. Where everything lives

| Item | Path/URL |
|---|---|
| Handoff (problems 1–3, gate-patch design) | `docs/notes/vanguard-handoff-2026-12-17.md` |
| Attestation disassembly | `docs/security/ATTESTATION_143_FINDINGS.md` |
| Platform identity schema | `docs/PLATFORM_IDENTITY.md` |
| Uncommitted NVRAM patch | `patches/iokitd/pr347-iokitd-dt-nvram-secure-boot.patch` |
| Installed iokitd (new NVRAM live) | `/usr/local/libexec/darling/usr/sbin/iokitd` |
| Identity files | `~/.darling/private/etc/darling-platform.plist`, `darling-smbios.conf` |
| Today's RC log (vanguard errors) | `~/.darling/Users/tridoxx/Library/Logs/Riot Games/Riot Client/Riot Client Logs/2026-12-17T08-29-50_28_Riot Client.log` |
| Penalty notifications (12-14..16) | same dir, `2026-12-1{4,5,6}*` logs, grep `ga-penalty-notification` |
| Gestalt probe | `tools/riot-gestalt-version-check.cpp`, built at `build/riot-gestalt-version-check` |
| Fork with real-Mac parity | https://github.com/PiotrWarzachowski/league-on-linux |
| Upstream discussion | https://github.com/darlinghq/darling/issues/1467 |
| Phantom.kext (hackintosh precedent) | r/hackintosh "Release Phantom - Vanguard Gate-Patch for macOS" (Jun 2025) |
| League of Linux hub | https://leagueoflinux.org/post_vanguard/ |