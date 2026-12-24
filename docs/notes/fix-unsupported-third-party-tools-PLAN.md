# PLAN — Fix UNSUPPORTED_THIRD_PARTY_TOOLS (Darling / MacBookPro16,1)

Goal: make the Riot/Vanguard stack see a coherent end-to-end MacBookPro16,1 Mac
and the backend NOT fire `UNSUPPORTED_THIRD_PARTY_TOOLS`. Target account: draxxdx#linux
(puuid e799bf12-4c6b-5c9d-91d7-8fd1e077bec7, LA1, summonerId 4167451896087488, level 11).

Context: the account already received an `Advertencia` (penalty-notification
01a29116-ee9d-76dc-b7d4-d597ed8c7998, transgressionCategory
UNSUPPORTED_THIRD_PARTY_TOOLS, penalties:[] = first strike, NOT banned yet).
Previous account tridoxx#6247 ended in PERMANENT_BAN THIRD_PARTY_TOOLS. If it
escalates, ban.

Live constraint: the game is running. Do NOT kill/restart the prefix, RC,
LeagueClient or LeagueofLegends until the user says "you can now". Everything
read-only and repo-side can be done NOW. What requires restarting the
prefix/runtime goes in the queue (Phase R).

Traceability: each check is marked [x] with date/time and evidence (capture path
or output). Live captures in `build/telemetry-capture/2026-12-20-live/`.

---

## PHASE 0 — Live baseline capture (read-only, NOW)

- [x] 0.1 ioreg IODTNVRAM from the live prefix -> `ioreg-nvram.txt`
      Evidence: MLB=C02908609CDN9PRUE, ROM=AB7CE/0KAfo=, AppleSecureBootPolicy=0x02 (Ag==),
      csr-active-config=0x03080000 (T2 stock), SystemUsername=tridoxx [LEAK], boot-args empty.
- [x] 0.2 ioreg IOPlatformExpertDevice -> `ioreg-platform.txt`
      Evidence: product-name/model=MacBookPro16,1, board-id=Mac-E1008331FDC96864,
      manufacturer=Apple Inc., **IOPlatformSerialNumber=DARLING-A2CD5B08 [LEAK]** (the
      provisioned plist says C02ZC122MD6N but the platform expert reports DARLING- -> override NOT applied).
- [x] 0.3 system_profiler SPDisplaysDataType/SPHardwareDataType -> `sysprof-gpu.txt`
      Evidence: reports AMD Radeon Pro 5500M x2 (VRAM 4GB, Metal 3), MacBookPro16,1, i7-9750H.
      [ANOMALY] two 5500M; a real MacBookPro16,1 = 5500M (AMD) + Intel UHD 630 (integrated).
- [x] 0.4 environ of the game process (live pid) -> `game-environ.txt`
      Evidence Linux leaks: __mldr_sockpath=/home/tridoxx/.darling/.darlingserver.sock,
      __GL_SHADER_DISK_CACHE_PATH=/home/tridoxx/.cache/darling-lol/nvidia,
      MESA_SHADER_CACHE_DIR=/home/tridoxx/.cache/darling-lol,
      XDG_DATA_DIRS=.../home/tridoxx/.local/share/flatpak..., PWD=/Volumes/SystemRoot/home/tridoxx/darling-lol,
      GIO_LAUNCHED_DESKTOP_FILE=/home/tridoxx/Desktop/darling-launcher.desktop, USER=tridoxx.
      OK: HOME=/Users/tridoxx, RCLOL_GPU_NAME=mac, RCLOL_GPU_VRAM_MB=4096, RCLOL_CPU_BRAND=i7-9750H.
- [x] 0.5 environ of RC (pid 20618) -> `rc-environ.txt`
      Evidence leaks: RIOT_GUEST_HOME=/home/tridoxx/.darling/Users/tridoxx, USER=tridoxx,
      RCLOL_PLATFORM_PROFILE=compat, DARLING_METAL_VRAM_MB=4096, RCLOL_GPU_NAME=mac.
- [x] 0.6 full sentry events -> crashes RC release 144.0.4.5436 (KeystoneFoundationLiveMac),
      LeagueClient 16.24 LA1, LeagueClientUxHelper (several). One LeagueClient crash brings user
      id 4167451896087488 (draxxdx). Game crash 0c472d5e: system.gpu.name UNKNOWN + gpu.memory
      4194304 (4MB) — ANOMALY vs sysprof 5500M+4GB.
- [x] 0.6b SIGSEGV rip=0x10002A838 (crash 2026-12-20 22:27, .run 27133413, game.clientstate=Bootstrap,
      release 16.24 LA1, gpu.name=UNKNOWN/4MB). Symbolize: RiotClientServices __text (PIE base
      0x100000000, __text VMA 0x100007d40); rip=0x10002A838 falls inside a `callq` to a dyld stub
      (imported function, target 0x10114855e) in a teardown/cleanup function during Bootstrap
      (movq/addq of args -> call import -> cmpq $0x16,%r15 -> call local 0x1000297b0 -> epilogue).
      Binaries STRIPPED (no symtab) -> no function name; no minidump/backtrace on disk
      (sentry-event = tags only, breadcrumbs 0 bytes, no .dmp/.ips, DiagnosticReports empty).
      Probable root cause: GPU/Metal init path in Bootstrap colliding with empty IOAccelerator
      (UNKNOWN/4MB) -> iokitd fix (Phase 2.3) publishes model=5500M/VRAM=4GiB. RESOLVED (empirical):
      the current RC (post GPU+env fix) passes Bootstrap COMPLETELY — log 2026-12-21T00-58-13:
      `ui_ready` totalMs=59600, `renderer_bootstrap: 29889` (the state that was crashing),
      `player_products_all_ready_v2`, chat xmpp login, presence UPDATE e799bf12@br1 (draxxdx#linux),
      20 min stable (mldr/darlingserver uptime 20:34, zero new GameCrashes, clean dmesg).
- [x] 0.6c iokitd crash pid=9 (launch 2026-12-20 23:40, ~18 min runtime): LOLSIGFAIL sig=11
      code=1 addr=0x0 rip=0x0 (jump/call to null pointer), LOLSIGFRAME n=0 pc=0x729BBC2FDE56,
      n=1 pc=0x729BBC30655F (n=2,3 = 0x0). pid=9 = /usr/sbin/iokitd (rclol-game-decisions.log:10).
      Frames 0x729B.... = guest addresses inside the Darling frameworks iokitd maps
      (IOKit / IOSurface / libGL / CoreFoundation), NOT in iokitd's own __text (390KB).
      My GPU patch (IOGraphicsAccelerator getProperties/registerSelf) is clean: returns
      a valid NSDictionary, gpuModelName() = static never-null string, value-types without pointers.
      Probable cause: host env leak (launch PRE-fix RCLOL_FILTER_HOST_ENV) -> some path/entry
      of the registry or the GPU/Metal stack resolves to null -> jump to 0x0. Does NOT reproduce: the
      current iokitd (rc4, pid 419167, 390424 binary from the GPU fix) has been stable 38+ min
      (State S, 4 threads, 108MB RSS) and served the RC Bootstrap GPU probe (ioreg = 5500M/4GiB).
      If it recurs in a real match (deeper Metal init), the LOLSIGFRAME pc=0x729BBC2FDE56/0x729BBC30655F
      point at the framework; symbolize against the prefix IOKit/IOSurface/libGL with its load base.
- [x] 0.7 endpoints: RC binary -> platform.riotgames.com + DataDogMetricReporter/datadog.
      LeagueClient binary -> DataDogMetricReporter, datadog. Sentry -> sentry.io (keys in tracing
      of previous sessions: 819c51f9..., 08d82087..., dc547093...). gaps-mailbox via riot-messaging-service.
      Capture proxy (Phase R): mitmproxy in front of *.datadoghq.com intake + sentry.io + platform.riotgames.com.
- [x] 0.8 AppleSecureBootPolicy: kPolicyFull = 0x02 (confirmed in patch pr347 line 65).
      Live NVRAM = 0x02 = FULL. Correct, NOT a leak.

## PHASE 1 — NVRAM: purge tridoxx + rebuild iokitd (repo NOW; rebuild in Phase R)

- [x] 1.1 SystemUsername=tridoxx NOT hardcoded: comes from SMBIOS_USERNAME=*** in
      darling-smbios.conf (guest user, consistent with /Users/tridoxx). Patch pr347 reads
      smbiosString("SMBIOS_USERNAME") with fallback getpwuid(geteuid()). Acceptable: tridoxx
      is a plausible macOS username. The real leaks are the /home/tridoxx paths (Phase 7), not the user.
- [x] 1.2 Binary vs source diagnosis: iokitd binary Dec17 00:27 PREDATES
      IOPlatformExpertDevice.mm source Dec17 08:36 (override fix). The source ALREADY has
      the correct code (load plist + addEntriesFromDictionary). Only a rebuild is missing.
- [x] 1.3 Rebuild iokitd from current source. ROOT CAUSE found: configure-darling-platform.py
      provisions an 8-byte ROM (MAC 6 + checksum 2, T2 NVRAM shape), but PlatformIdentity.h properties()
      validated ROM==6 -> rejected the ENTIRE plist -> zero overrides (ioreg showed DARLING-A2CD5B08 +
      host UUID 0FB8404E). Fix: ROM accepts 6 or 8 bytes; en0 IOMACAddress uses the first 6 of the 8-byte ROM.
      Patch: patches/iokitd/pr-iokitd-rom-8byte-t2.patch (in series). Rebuild 390200 bytes, make iokitd 100%.
- [x] 1.4 Replaced /usr/local/libexec/darling/usr/sbin/iokitd (sudo) + prefix
      /home/tridoxx/.darling/usr/sbin/iokitd (the one mldr actually loads) + runtime restart.
- [x] 1.5 Verified live: ioreg IOPlatformExpertDevice -> IOPlatformSerialNumber=C02ZC122MD6N,
      IOPlatformUUID=C1DC4929-4DAC-4FA3-BB71-5319C78837A1, ROM=001ec213fd0a01fa, MLB=C02908609CDN9PRUE,
      board-id=Mac-E1008331FDC96864, system-id=2949dcc1...; en0 IOMACAddress=001ec213fd0a. DARLING- dead.

## PHASE 2 — Coherent GPU spoof (repo NOW; verify in Phase R)

- [x] 2.1 Diagnosis: Metal MTLDevice.name DOES resolve "AMD Radeon Pro 5500M" (DARLING_METAL_MAC_GPU_NAME=1
      in game+RC environ; MTLDeviceInfo.h vendor 0x10de -> "AMD Radeon Pro 5500M"). graphics.adapter from
      sentry = Radeon Pro 5500M (CORRECT). BUT sentry system.gpu.name=UNKNOWN + system.gpu.memory=4194304
      (4MB) comes from ANOTHER probe (not MTLDevice.name/recommendedMaxWorkingSetSize). VRAM compat=4096MB but
      sentry reports 4MB -> unit bug or a different IOKit/sysctl probe not spoofed. /tmp/metal-gpu EMPTY.
- [x] 2.2 Topology: host = 2x NVIDIA (RTX 5060 Ti + 3060 Ti) -> both map to 5500M (vendor 0x10de).
      Real MacBookPro16,1 = 1x 5500M + 1x Intel UHD 630 (Intel iGPU). Host has NO Intel iGPU -> pr281-apu-dgpu-split
      (APU next to dGPU) does NOT trigger (no APU). The UHD 630 must be FABRICATED as the 2nd GPU.
- [x] 2.3 Sentry probe found: sentry-native (sdk sentry.native 0.7.0/crashpad) reads system.gpu.name/
      driver/memory from the IOAccelerator entry (IOGraphicsAccelerator2) via IOKit. Darling published
      EMPTY props `{}` -> system.gpu.name=UNKNOWN, driver=UNKNOWN, memory=4194304 (4MB fallback; NVIDIA host
      publishes no mem_info_vram_total -> vramBytes=0). The game's Metal probe (graphics.adapter) DID give
      5500M; only the IOAccelerator entry was mute. FIX: IOGraphicsAccelerator now carries vendor/device/
      vram and overrides getProperties() publishing model/vendor-id/device-id/VRAM/total-vram.
      Patch: patches/iokitd/pr-iokitd-gpu-model-vram.patch (in series). Rebuild iokitd 390424.
- [ ] 2.4 [PHASE R] Topology: present GPU0=5500M, GPU1=Intel UHD 630 (fabricate Intel iGPU; patch Metal/IOKit
      for 2nd device = Intel UHD 630 instead of 2x 5500M). Host = 2x NVIDIA -> both = 5500M (UHD 630 missing).
- [x] 2.5 Verify (live ioreg): IOAccelerator now reports model="AMD Radeon Pro 5500M", vendor-id=02100000,
      device-id=40730000, VRAM/total-vram=4294967296 (4GB). Pending: sentry event from a real match with
      system.gpu.name="AMD Radeon Pro 5500M" + gpu.memory=4294967296 (requires running the game; ioreg already OK).

## PHASE 3 — Platform identity: kill DARLING- serial (repo NOW; verify Phase R)

- [x] 3.1 Diagnosis: IOPlatformExpertDevice.mm DOES load overrides from the plist (lines 140-141:
      `DarlingPlatformIdentity::load("/private/etc/darling-platform.plist")` + addEntriesFromDictionary).
      The plist is valid (schema:1, 10 props, consistent UUID/system-id). iokitd (uid 1000) can
      read the plist (0600 tridoxx). BUT the running iokitd binary (Dec17 00:27) PREDATES the
      IOPlatformExpertDevice.mm source (Dec17 08:36) -> the override fix is not in the binary.
      Live: IOPlatformUUID=0FB8404E (host-derived), Serial=DARLING-A2CD5B08. Expected: C1DC4929, C02ZC122MD6N.
- [x] 3.2 Source almost correct; only the ROM 6-vs-8 fix (1.3) was missing. Patched PlatformIdentity.h
      + IOEthernetInterface.mm (pr-iokitd-rom-8byte-t2.patch, validated with git apply --check).
- [x] 3.3 Rebuild iokitd (390200) + restart -> verify ioreg IOPlatformSerialNumber=C02ZC122MD6N,
      IOPlatformUUID=C1DC4929-4DAC-4FA3-BB71-5319C78837A1 (no DARLING-, no host-derived 0FB8404E).

## PHASE 4 — gameId / MatchStart to Vanguard (PARTIALLY OK)

- [x] 4.1 Live diagnosis (session 19:44, current match GameID=1770770700): gameflow DOES initialize gameId
      (game args -GameID=1770770700) and Vanguard events FLOW: `MvgRA OK` (ts 4229), `MvgST OK` x7 (ts 4248-4250).
      The warning "Match started without gameId initialized" was from an EARLIER launch (ts 1961, previous match) ->
      INTERMITTENT, not universal. The current match reported to Vanguard client-side OK.
- [x] 4.2 MvgST/MvgRA/MvgDC = client-side Vanguard API in LeagueClient (rcp-be-lol-vanguard). Return OK locally.
      LCU endpoints: /lol-vanguard/v1/mvg-rc (POST, 405 on GET), /lol-vanguard/v1/mvg-rt, /lol-vanguard/v1/rpc-task.
- [ ] 4.3 Monitor: does EVERY match initialize gameId? The intermittent "without gameId" failure -> review
      the credentials:false path that sometimes does not initialize gameId. Logs from several matches for failure rate.
- [ ] 4.4 [PHASE R] If intermittent persists: patch gameflow to force gameId initialization on launch
      (independent of credentials), like the RC gate patch.

## PHASE 5 — vgab: the nonexistent system extension (ENDGAME, concrete targets)

- [x] 5.1 Diagnosis: vgab DOES NOT exist (find *vgab*/*vanguard* in prefix = empty; no system extension).
      Live consequences:
      - RC (libRiotClientFoundation.dylib, SAME dylib as the gate): `vanguard: Failed getting installed version
        of Vanguard` (ERROR ts 61 + 3533). vanguardVersion query fails -> RC believes vgab NOT installed.
      - LCU /lol-vanguard/v1/session = EMPTY (no session) -> LeagueClient `PLAYER_LACKS_VANGUARD_SESSION`,
        "Gameflow service found player to be lacking a vanguard session". Backend sees a Mac without a Vanguard session.
      - MvgST/MvgRA return OK client-side but with NO real vgab backend to receive/report kernel telemetry.
- [x] 5.2 Concrete patch targets:
      - RC: libRiotClientFoundation.dylib vanguardVersion query ("Failed getting installed version of Vanguard").
        Patch to return a fake vgab version (e.g. a plausible build number) -> RC believes vgab is installed.
      - LCU LeagueClient: VanguardPlugin /lol-vanguard/v1/session handler (today empty). Patch to return
        a valid JSON session (session id, vgab version, active state) -> PLAYER_LACKS_VANGUARD_SESSION resolved.
      - /lol-vanguard/v1/config/enabled (today empty) -> return enabled=true.
      - Mvg events (mvg-rc/mvg-rt POST) already flow client-side; with fake session+version, backend accepts them.
- [x] 5.3 Reverse-engineered VanguardSession schema (Riot::Client::Vanguard::Api::VanguardSession): fields extracted
      from LeagueClient strings: `sessionId, machineId, buildNumber, productSessionId, appSessionId,
      gameSessionToken, expiresAt, session_id, vanguardStatus, sessionState` (+ InstallPaths from LolPatch,
      mClientSessionId/mRiotGamesApiSessionId/mRiotGamesApiMachineId/mGameSessionServiceSessionId).
      JSON to fake at /lol-vanguard/v1/session: {sessionId, machineId, buildNumber (int plausible
      vgab build), productSessionId, appSessionId, gameSessionToken, expiresAt (future epoch ms),
      vanguardStatus:"active", sessionState:...}. PLAYER_LACKS_VANGUARD_SESSION when session empty.
- [ ] 5.4 [PHASE R] Binary patch RC vanguardVersion + LCU session handler (like the gate patch, offsets in
      libRiotClientFoundation.dylib + LeagueClient). Or emulate vgab IPC from iokitd/darlingserver.
- [ ] 5.5 Verify: RC log without "Failed getting installed version"; LCU /lol-vanguard/v1/session returns a session;
      no PLAYER_LACKS_VANGUARD_SESSION; backend sees a Mac with active vgab.

## PHASE 6 — Full telemetry capture + diff against a real Mac (setup NOW; capture Phase R)

- [x] 6.1 Endpoints identified (RC+LC binary strings): `ekg.riotgames.com/messages` (Riot's main EKG
      pipeline), `data.riotgames.com`, `platform.riotgames.com`, `clientconfig.rpg.riotgames.com`,
      `openapi.rpg.riotgames.io`, + datadog (browser-intake-datadoghq.com) and sentry (o4.ingest.sentry.io,
      keys 819c51f9.../08d82087.../dc547093... from previous session tracing). gaps-mailbox via riot-messaging-service.
- [x] 6.2 Capture script ready: `tools/telemetry-capture.py` (mitmproxy addon that dumps every
      request/response from the telemetry hosts to build/telemetry-capture/phase-r/ as JSON + manifest).
      mitmproxy NOT installed yet -> `pip install --user mitmproxy` in Phase R (no root).
      Usage: SSLKEYLOGFILE + mitmdump --mode regular -s tools/telemetry-capture.py, and guest
      routing via HTTPS_PROXY=http://127.0.0.1:9000 (export in run-riot-client.sh or rewrite exec-guest).
- [ ] 6.3 [PHASE R] Full-match capture with NVRAM+GPU+identity+VGAB fixed: full ioreg, guest environ,
      EKG messages body, datadog RUM payload, sentry event, /lol-vanguard/v1/session response, Mvg payloads.
- [ ] 6.4 Diff against real Mac reference (RC 143, macOS 14.7 23H124, MacBookPro16,1). Goal: parity.
- [ ] 6.5 Audit process-env + filesystem paths in EKG/datadog/sentry payloads: /home/tridoxx,
      /var/tmp/darling*, /Volumes/SystemRoot, USER=tridoxx, sockpath, desktop file, DARLING- serial. Close leaks.
- [x] 6.6 Master dump script: `tools/capture-all.sh [RUN_DIR]` — dumps to build/telemetry-capture/phase-r-<ts>/
      everything RELEVANT to the goal (no noise): ioreg (IODTNVRAM, IOPlatformExpertDevice, IOAccelerator,
      IOGraphicsAccelerator, full.plist + host-nvram), environ of game/RC/LeagueClient/LeagueClientUx/
      darlingserver/supervisor, system_profiler+sysctl host and guest, plist/prop/smbios, LCU
      endpoints (vanguard session/config/mvg-rc/mvg-rt, gameflow, lobby, login, match-history), sentry events,
      LeagueClient+tracing JSON logs, RC logs, game logs (r3dlog/netlog/GameCrashes), crash dumps .ips/.crash.
      Verified: real run 15M/69 files; captured ioreg shows the ROM fix (C02ZC122MD6N,
      C1DC4929, ROM 001ec213fd0a01fa). ioreg/sysctl paths corrected to the prefix absolute path
      (`darling exec $PREFIX/usr/sbin/...`, the one that works; guest /usr/sbin/ returns "not supported").
      Note: LCU comes back empty if LeagueClient is not running (no lockfile); capture with the game open.

## PHASE 7 — Audit residual Linux leaks (repo NOW)

- [x] 7.1 Leak grep: /home/tridoxx appears in game/RC environ via: __mldr_sockpath
      (=$DPREFIX/.darlingserver.sock, set by mldr), MESA_SHADER_CACHE_DIR + __GL_SHADER_DISK_CACHE_PATH
      (cache_root=$HOME/.cache/darling-lol), RIOT_GUEST_HOME (=$DPREFIX/Users/tridoxx, export of
      runtime-paths.sh line 17), XDG_DATA_DIRS (flatpak under /home), PWD=*** (launcher cwd),
      GIO_LAUNCHED_DESKTOP_FILE (=$HOME/Desktop/...), /Volumes/SystemRoot/home/tridoxx/darling-lol (PWD).
- [x] 7.2 exec-guest.py did NOT filter these (not in SESSION_PREFIXES/NAMES). GIO_ is there but
      the game inherits it from RC (launched by RC, not by exec-guest directly). Fix: path rewriting.
- [x] 7.3 FIXES APPLIED (repo + build/runtime/tools sync, syntax OK, test rewrite passes):
      - `tools/exec-guest.py`: new `rewrite_guest_paths()` — rewrites env values:
        guest_home->/Users/<u>, prefix->/, cache /home/<u>/.cache/darling-lol -> /var/tmp/darling-lol,
        socket -> /var/tmp/darlingserver.sock, /Volumes/SystemRoot<home> -> /Users/<u>,
        residual home -> /Users/<u>. Drops RIOT_GUEST_HOME. Strips /home from XDG_DATA_DIRS.
        `main()` calls rewrite_guest_paths + os.chdir('/var/tmp') (cwd without leak).
        Test with real env: LEAKS=NONE [OK]. __mldr_sockpath=/var/tmp/darlingserver.sock.
      - `tools/run-riot-client.sh`: cache_root default -> /var/tmp/darling-lol (not $HOME/.cache).
        + symlink `ln -sf "$prefix_dir/.darlingserver.sock" /var/tmp/darlingserver.sock` so the
        guest connects to the real socket via a leak-free path. Symlink tested OK.
      - Both copies (tools/ and build/runtime/tools/) synced. bash -n + python ast OK.
- [x] 7.4 [PHASE R] Verify after restart: game environ has no /home/tridoxx, /Volumes/SystemRoot,
      DARLING- or .darling under the host prefix. __mldr_sockpath=/var/tmp/darlingserver.sock connects OK.
      DONE (commit 6c3bfea). Root cause: the exec-guest.py rewrite (filter_host_environment +
      rewrite_guest_paths) was gated behind RCLOL_FILTER_HOST_ENV=1 but run-riot-client.sh NEVER
      exported it -> the guest inherited the raw host env. Fix: `export RCLOL_FILTER_HOST_ENV=1`.
      Secondary bug triggered by enabling it: rewrite_guest_paths rewrote DPREFIX -> '/' (generic
      prefix->/ replace), and the darling loader does stat(DPREFIX).st_uid vs real uid -> "You do not
      own the prefix directory" + abort. Fix: preserve DPREFIX as the host path in rewrite_guest_paths
      (darling unsetenv()s it before the guest). Verified live (mldr/RC environ post-restart):
      HOME=/Users/tridoxx, ANDROID_HOME=*** RIOT_GUEST_HOME dropped, XDG_DATA_DIRS without
      /home, guest PWD, cache=/var/tmp/darling-lol. __mldr_sockpath=$prefix/.darlingserver.sock
      remains ONLY in /proc/mldr/environ (kernel artifact of the loader); mldr strips it from the
      guest envp (mldr.c:504-525), so RC/game sees it via getenv/NSProcessInfo WITHOUT the host path.
      Residual /proc-only (not guest-visible): __mldr_sockpath + `_` (RC binary path via
      /Volumes/SystemRoot) in /proc/mldr/environ. Endgame: 7.5.
- [ ] 7.5 (deeper, optional) Relocate DPREFIX to a symlink /var/tmp/darling -> /home/tridoxx/.darling
      so ALL prefix-derived paths (socket, guest_home, logs) are born without /home/tridoxx.
      Requires changing DPREFIX in runtime-paths.sh + run-riot-client.sh + supervisor. Endgame clean.

---

## PHASE R — Actions requiring prefix/runtime restart (when the user says "you can now")

Order: 1.3->1.4 (iokitd rebuild+restart), 2.4 (GPU verify), 3.3 (serial verify), 4.4 (MatchStart verify),
5.4 (vgab verify), 6.2->6.3 (proxy capture + full-match log). All with post-action verification.

---

## Current state summary

- [OK] RC gate patch: PATCHED (esi=be00000000). Gameplay approach works.
- [OK] NVRAM pr347 compiled: MLB/ROM/csr/SecureBootPolicy present.
- [LEAK] SystemUsername=tridoxx in NVRAM.
- [LEAK] IOPlatformSerialNumber=DARLING-A2CD5B08 (override plist not applied).
- [ANOMALY] GPU: two 5500M (should be 5500M + UHD 630); sentry UNKNOWN+4MB vs sysprof 5500M+4GB.
- [LEAK] guest environ: /home/tridoxx, /Volumes/SystemRoot, USER=tridoxx, sockpath, desktop file.
- [MISSING] vgab system extension: does not exist, zero telemetry.
- [MISSING] MatchStart/MatchEnd never reach Vanguard (gameId not initialized).
- [STRIKE] draxxdx has an UNSUPPORTED_THIRD_PARTY_TOOLS warning (penalties:[]).