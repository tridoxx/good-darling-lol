# Vanguard on macOS under Darling: full traceability and viability of `vgab`/`Mvg` on Linux

Date: 2026-12-26. Host: Ubuntu 26.10, local Darling build (`/home/tridoxx/darling-lol`, HEAD `64ea661`).
Prefix: `/home/tridoxx/.darling`. Live evidence: `build/telemetry-capture/vanguard-install-probe-20261225-012636/strace-vanguard-140523/` and the RC log `2026-12-26T14-05-28_21_Riot Client.log`.

## 0. Baseline correction

The installer `setup-1.19.4.11.exe` (222,920,480 B) downloaded from
`anticheat.vanguard.url` is pure Windows PE: `vgk.sys` (143MB), `vgc.exe` (189MB),
`vgm.exe` (75MB), `vgrl.dll`, `vgtray.exe`, `log-uploader.exe`, `installer.exe`.
Verified: no embedded Mach-O payload (magic scan for `cf fa ed fe`/`ce fa ed fe`/
`ca fe ba be`: only one fake FAT_BE at 0x98c9df4, junk narch). Darling does not execute PE.

On macOS the Embedded Vanguard is NOT that .exe. Its real components, verified in
the prefix:

- `mvg.framework/mvg` — Mac Vanguard client library, universal x86_64+arm64,
  39,145,248 B (x86_64 slice 20,138,048 B). Two copies:
  - `League of Legends.app/Contents/LoL/LeagueClient.app/Contents/Frameworks/mvg.framework/mvg`
  - `League of Legends.app/Contents/LoL/Game/LeagueofLegends.app/Contents/Frameworks/mvg.framework/mvg`
  - Info.plist: `CFBundleIdentifier=com.riotgames.mvg`, stub version 1.0/1, min 10.13.
- Service `com.riotgames.mvg` (XPC on Mac; D-Bus on Linux — see §2).
- Kernel component (kext/System Extension on Mac; the Linux equivalent would be an LKM
  or userspace emulation — see §4).

`vgab` does not appear as a string in any binary in the prefix (RC, LeagueClient,
libRiotClientFoundation, mvg). It is the daemon/agent name on the installable Mac
side; the verifiable surface is `com.riotgames.mvg` + `mvg.framework`.

## 1. mvg.framework surface (evidence)

Imports/symbols (x86_64 slice, `llvm-objdump`/`nm`):

- `_IOServiceMatching` (call site slice vaddr 0x2ad323), `_IOServiceGetMatchingService`
  (0x2ad32d) — mvg looks up an IOKit service by name (obfuscated string: CFF dispatch
  stride 0xc88 + MBA arithmetic; the exact name requires deobfuscation or a live
  darlingserver trace — pending, see §5).
- `_KextManagerCopyLoadedKextInfo` (call site 0x86822) — mvg queries loaded
  kexts via IOKit. Under Darling this lands in `kext_request()` in darlingserver
  (patch `patches/darlingserver/pr334-kext-loaded-info-31.patch`), which serializes
  a fixed table of Apple kexts (BSDKernel, IOKit, corecrypto, AppleImage4, AMFI,
  EndpointSecurity, AppleEFINVRAM, AppleSMC...). No Riot/Vanguard kext → mvg
  concludes "kernel component not installed".
- XPC: `com.riotgames.mvg`.
- D-Bus (Linux-aware code): interface with `<method name="GetMachineId">` →
  `<arg type="s" name="machine_uuid" direction="out"/>`; `org.freedesktop.Application`
  (Activate/Open/ActivateAction with `platform-data`); Introspectable/Peer/Properties.
- State symbols: `_MvgGetMvgState`, `_MvgST`, `_MvgDC`, `etMvgState`,
  `MvgeeGvm`/`MVGBBGVM` (obfuscated classes).
- Linux paths: `/etc/machine-id`, `/boot`, `/compat/linux/proc`, `/compat/linux/sys`,
  `/dev/acd`; portals `org.freedesktop.portal.{Documents,OpenURI,ProxyResolver,Trash}`.
  In other words: mvg already has Darling Linux emulation paths (`/compat/linux`) —
  it was written to run outside pure Mac.
- CMS: `_CMS_Receipt`, `cms_encode_Receipt` (Apple code-signing receipt
  verification — on Linux/Darling there is no real AMFI; see §4).

LeagueClient (main binary) exposes the Vanguard LCU surface:

- Endpoints: `/lol-vanguard/v1/session`, `/lol-vanguard/v1/mvg-rc`,
  `/lol-vanguard/v1/mvg-rt`, `/lol-vanguard/v1/rpc-task`,
  `/lol-vanguard/v1/machine-specs`, `/lol-vanguard/v1/is-playing-in-pcb`,
  `/lol-vanguard/v1/service-session-check-failure`,
  `/lol-vanguard/v1/ack-notification/{mailId}`.
- C++: namespace `Riot::Client::Vanguard::Api`; strings `MmvgST returned %i`,
  `MvgDC on game termination`, `Gameflow service found player to be lacking a
  vanguard session`.
- Config keys: `lol.client_settings.vanguard.enabled_embedded`,
  `lol.client_settings.vanguard.url`, `lol.client.vanguard.enabled_embedded`.
- mvg is loaded via `dlopen("@rpath/mvg.framework/mvg")` — it exists in the prefix,
  so the dlopen itself should resolve (Mach-O x86_64).

## 2. The RC gate (libRiotClientFoundation.dylib, release 144.0.4.5436)

Universal: x86_64 slice @ file offset 0x4000 (size 29,040,976), arm64 @ 0x1BB8000.
`__TEXT vmaddr=0` → slice vaddr = file_off - 0x4000.

Vanguard autolaunch gate (function located by rip-relative xrefs to the strings):

- Function prologue: slice vaddr 0x10f0770 (file 0x10f4770).
- Object flags controlling the gate: `cmpb $0x0,0x128(%rdi)` @ 0x10f0791
  (je 0x10f07ce); `cmpb $0x0,0x280(%rbx)` @ 0x10f07ce (je 0x10f098e=exit);
  `cmpb $0x0,0x215(%rbx)` @ 0x10f07db (je 0x10f0842); `cmpb $0x0,0x216(%rbx)`
  @ 0x10f0842 (je 0x10f079a).
- "vanguard running" check: vtable `call *0x20(%rax)` @ 0x10f07f0/0x10f0925, or
  LCU endpoint `"/vanguard/v1/check-vanguard-service/products/%1"` (string @ slice
  0x10f... lea @ 0x10f085d). On error: log `Failed checking if vanguard service is
  running!` + lifecycle event `lifecycle_check_vanguard_running` (0x10f08e0/0x10f08e7).
- If not running: `Disabled autolaunch product (%1) patchline (%2) due to vanguard not
  running` — xrefs file 0x10f4808 and 0x10f4936 (slice 0x10f0808/0x10f0936).
- Forced launch path: flag +0x128 set → tail `jmp *0x30(%rax)` @ 0x10f079a
  (vtable 0x30 = autolaunch).

Old gate from the previous session (GATE_SLICE_OFF=0x127C670, GATE_FILE_OFF=0x1280670,
EXPECT_ESI=`be03000000`→`be00000000`): OBSOLETE in this build. File 0x1280670 now
contains a different prologue (`55 48 89 e5 41 57 41 56 53 48 83 ec 68`). That is why
`gate-patch.log` recorded NOT APPLIED.

Proposed narrow patch to force autolaunch: NOP 9 bytes at file 0x10f4791
(`80 bf 28 01 00 00 00 74 34` = cmpb 0x128(%rdi),0 + je +0x34) so it always falls
through to 0x10f079a (tail-call vtable 0x30). Risk: vtable 0x30 assumes object state
initialized by the normal path; the more surgical alternative is to force the
+0x128/+0x215/+0x280 flags from the rcp-be-lol-vanguard plugin state machine.

## 3. Live traceability (strace + RC log, 2026-12-26)

Run: `sudo -A strace -f -yy -s 512 -e trace=file,network,process,memory` over
`build/runtime/tools/run-riot-client.sh` (DPREFIX=/home/tridoxx/.darling, RC without
RSO login — the vanguard check still runs at startup). Trace 1.2GB/8.5M lines in
`strace-vanguard-140523/strace.log`, distilled into `vanguard-destilado.txt`.

Findings:

- RC `readlink`s BOTH `mvg.framework` paths (LeagueClient.app and
  Game/LeagueofLegends.app) → detects the framework.
- Loads the prefix's `libxpc.dylib` (284,948 B).
- Darling launchd scans `/System/Library/LaunchDaemons` (53 accesses: tftp, ssh,
  org.darlinghq.shellspawn, org.darlinghq.iokitd, org.cups.cupsd, com.apple.*) and
  the prefix's `/Library/LaunchDaemons` (9 accesses, EMPTY directory). There is no
  `com.riotgames.mvg.plist` in either → no Vanguard daemon registered.
- RC reads `/sys/bus/pci/devices/0000:10:00.0/boot_vga` (host GPU identity, mapped
  to `/sys/devices/pci0000:00/0000:00:01.1/...`).
- RC log (`2026-12-26T14-05-28_21_Riot Client.log`):
  - `ERROR| vanguard: Failed getting installed version of Vanguard` ×6.
  - `ERROR| vanguard: Failed to get vanguard service status: Unimplemented`
    (telemetry `riotclient__Error__v12`, errorName `vanguard_service_status_failed`).
  - Feature flags: `vanguardLaunch.disabled=false`, `vanguard_attestation.enabled=false`,
    `onDemandVanguard` (player+public config), `vanguard_multigame`.
- `Failed to get per-product ondemand vanguard status for {productId}, falling back
  to vgk service` (string in libRiotClientFoundation): RC's fallback is the Windows
  kernel service `vgk` — on Mac/Darling it does not exist → status fails.

ENOENT vs Darling core classification:

- ENOENT (missing from prefix, fixable by installing): daemon `com.riotgames.mvg`
  (plist + binary), `/Library/Application Support/Riot Vanguard`, the "installed
  version" source (on a real Mac: the installed pkg/kext; mvg.framework's stub 1.0
  Info.plist does not serve as a version).
- Darling core (emulation gap): darlingserver's `kext_request()` returns an
  Apple-only table with no Vanguard kext → `_KextManagerCopyLoadedKextInfo` sees no
  Vanguard; bootstrap/libxpc has no `com.riotgames.mvg` service registered →
  XPC_ERROR_CONNECTION_INVALID (libxpc fail-fast patch) → RC maps it to
  `Unimplemented`; no real AMFI/csops → mvg's CMS receipt not verifiable.

## 4. clientconfig, CDN and on-demand installer

`ClientConfiguration.json` (prefix, root):

- `anticheat.vanguard.url = https://riot-client.secure.dyn.riotcdn.net/channels/public/rccontent/vanguard/{version}/setup.exe`, `version=1.19.4.11`,
  `backgroundInstall=true`, `enforceExactVersionMatching=true`, `steppingStones=["1.16.15.9"]`,
  `overrideVersion=""`, `extraArgs=[]`.
- `lol.<region>.operational.vanguard = {"enabled": false}` for ALL regions
  (including la1). `lol.client_settings.vanguard.enabled_embedded=true`,
  `lol.client.vanguard.enabled_embedded=true`.
- Keystone feature flags `KeystoneFoundationLiveMac`: onDemandVanguard active.

CDN probe (curl -sI, 2026-12-26): only `setup.exe` → 200. `setup.dmg`, `setup.pkg`,
`vanguard.dmg/.pkg`, `vanguard-mac.dmg`, `vgab.dmg`, `mvg.dmg`, `setup-mac.dmg` →
all 404. No Mac channel visible on that path.

What RC would do with `lol.la1.operational.vanguard={"enabled": true}` (inference
from strings + flags, not simulated): the autolaunch gate (§2) still requires
"vanguard running"; with enabled:true and service Unimplemented, RC enters the
on-demand path: downloads `setup.exe` (PE) via ThirdPartyJob::DownloadAndSaveInstaller
(`Riot::rAgent`, two lambdas in RiotClientServices) and executes it. On Mac/Darling
the PE is not natively executable → the on-demand install would fail at execve unless
(a) the Mac RC uses a Mac package via another channel (requires capture with RSO
login — pending) or (b) an equivalent Mach-O/.pkg installer is provided.

## 5. Game.manifest (RMAN): Vanguard does NOT ship in the League patch

`Contents/LoL/Game.manifest`: 28B header + 4 zstd frames (magic `28 b5 2f fd` at
offsets 28, 1817875, 6883157, 12611097). Decompression by exact slicing
(`/usr/bin/python3` + zstandard `stream_reader`, slice [off_i, off_{i+1})):

- frame0 2,088,736 B, frame1 8,388,608 B, frame2 8,388,608 B → OK.
- frame3 @12611097: `Read error (39): premature end` — manifest truncated/corrupt
  or frame3 with fake magic. all-decompressed.bin = 18,865,952 B (frames 0-2).
- Payload = obfuscated chunk data (strings like `MbmVgR\`, `YVmvG`); grep
  vanguard/vgab/mvg → 5 junk hits, no plaintext payload. frame0 header:
  `2000 0000 ...` (32 chunks) + offset table.
- Conclusion: consistent with `onDemand:true` — Mac Vanguard is not distributed in
  the game manifest; it arrives via mvg.framework (bundled) + on-demand installer.
- Game.db (SQLite) is the real file store; opened read-only (root-owned).

## 6. Map of Darling changes to run vgab/Mvg on Linux

Existing patches that already touch the chain:

- `patches/darlingserver/pr334-kext-loaded-info-31.patch`: read-only
  `kext_request()` with a serialized kext table (dtape_serialize_kext_dict,
  table macos_14_7_mbp16_1).
- `patches/darlingserver/pr339-kext-appleimage4-wired-size.patch`: AppleImage4 wired size.
- `patches/xnu/pr309-compat-mvg-cpuid-31.patch`: scans `mvg.framework/mvg` and
  `mvg.framework/Versions/A/mvg` in cpuid_trace, cpuid breakpoint for mvg's two
  cpuinfo helpers (leaf 7, 4-DR hardware budget).
- `patches/xnu/pr358-xnu-cpuid-fault-trap.patch`: fault mode for the mvg process.
- `patches/libxpc.patch`: fail-fast bootstrap_lookup for nonexistent services →
  XPC_ERROR_CONNECTION_INVALID (origin of RC's `Unimplemented`).

Concrete changes needed:

1. Userspace daemon `vgab` (the `com.riotgames.mvg`):
   - Register in Darling's bootstrap: plist in `<prefix>/Library/LaunchDaemons/`
     (Darling's launchd shim scans that directory — see §3) + binary.
   - Implement mvg's D-Bus/XPC surface: `GetMachineId` → `machine_uuid`
     (read host `/etc/machine-id` or the synthetic MLB NVRAM), `_MvgGetMvgState` →
     "running/installed" state, and the `/lol-vanguard/v1/{session,mvg-rc,mvg-rt}`
     RPCs.
   - mvg is Linux-aware (portals, /compat/linux, /etc/machine-id) → a Linux ELF
     daemon is viable; Darling can exec host binaries (shellspawn).
2. darlingserver kext table (pr334): add the kext identity mvg expects.
   Exact name: pending — the string mvg passes to `IOServiceMatching` is
   obfuscated (CFF+MBA); recover it by deobfuscating the lea at 0x2ad323 or tracing
   `kext_request()` in a live darlingserver. Candidates by Riot convention:
   `com.riotgames.vanguard`, `vgab`, `RiotVanguard`.
3. Kernel side: on Mac the kext/SE provides the attestation primitives (page tables,
   syscall hooks). On Linux: either an LKM implementing the IOKit/IOService surface
   mvg expects (IOServiceGetMatchingService + user client RPC), or full userspace
   emulation. `vanguard_attestation.enabled=false` globally in clientconfig
   → hardware attestation is not required today → userspace emulation passes the
   client checks. The real gate would be server-side attestation (vgc↔Riot),
   currently disabled by config.
4. RC gate (§2): force autolaunch with the 9-byte NOP at file 0x10f4791 or by
   forcing flags +0x128/+0x215/+0x280 in the plugin state machine.
   Also the `rcp-be-lol-vanguard` plugin is in League's plugin-manifest but ITS
   DIRECTORY DOES NOT EXIST in `LoL/Plugins/` (only rcp-be-lol-game-data,
   license-agreement, sanitizer) → the plugin does not load; its binary must be
   provided (it ships in the real League patch or in the Vanguard installer).
5. On-demand installer with enabled:true: provide a Mac package (Mach-O/.pkg) or
   make ThirdPartyJob consume a Mac channel. The real Mac channel requires a mitm
   capture with RSO login (pending, §7).

## 7. What requires a real Intel Mac or RSO login (not simulated)

- Real binary + plist of the `com.riotgames.mvg` daemon (they only exist in a real
  Mac installation or in the Mac Vanguard package; the prefix only has the bundled
  mvg.framework shipped with League).
- Exact name of the kext/IOKit service mvg looks up (deobfuscation or a trace on Mac).
- URL/channel of the Mac on-demand Vanguard installer (requires RSO login + mitm on
  the logged-in RC; RC ignored HTTP(S)_PROXY on 26.5GB downloads in previous probes —
  a config-forced proxy or iptables redirect would be needed).
- The real "installed version of Vanguard" source RC uses (on Mac: pkgreceipt/kext
  version; mvg.framework's stub 1.0 Info.plist fails → the 6 ERRORs in the log).
- Exact behavior of ThirdPartyJob::DownloadAndSaveInstaller with
  `operational.vanguard.enabled=true` (string inference today, not observed).

## 8. Architectural limit

Kernel-mode anti-cheat on Linux = a real LKM (like vgk.sys on Windows). Darling
emulates the IOKit/kext surface in userspace (darlingserver kext_request + iokitd),
so:

- What IS reachable today: mvg.framework loaded, `com.riotgames.mvg` userspace daemon
  with GetMachineId/state, kext table with Vanguard identity, RC gate forced, LCU
  `/lol-vanguard/v1/*` responding. All client-side.
- What demands a real kernel: hard attestation primitives (process page table
  reads, syscall hooks, integrity measurement) if the server required them.
  Today `vanguard_attestation.enabled=false` → they are not required.
- The hard floor is Riot's server-side attestation (vgc/vgk↔Riot servers): if it is
  ever enabled, userspace emulation stops passing and an LKM speaking the same
  binary protocol as the Mac/Windows kext is needed.

## 9. Live probe of mvg.framework under Darling (run12/run13, 2026-12-26)

Goal: load `mvg.framework/mvg` inside Darling, resolve its symbols, call
`_MvgGetMvgState`, enumerate the IORegistry and the kext table, with tracers
(DSERVER/duct-tape/RCLOL/xtrace) active. Result: **mvg LOADS and
`_MvgGetMvgState` returns 1**; the final crash is in the kext layer.

### 9.1 Probe setup (fully reproducible, §9.5)

Host `clang` (LLVM 22) + Darling SDK (`-isysroot`), linked with
`-fuse-ld=lld` and the SDK's `-lSystem` (not the raw `libSystem.tbd` stubs: the
framework stubs `IOKit.framework/IOKit` + `CoreFoundation.framework/
CoreFoundation` are needed via `-F$SDK/System/Library/Frameworks`). Signed with
`rcodesign` (`~/.local/bin/rcodesign sign --binary-identifier mvg-probe`).

**corecrypto compatibility shims** (Darling's stack leaves 19 `_cc*` symbols
undefined that macOS exports via `libcorecrypto`; Darling's `libcorecrypto.dylib`
exports **0** `ccdh_*`). Fixed in the prefix with three reexporter dylibs
(`-Wl,-reexport_library`), each = generic stubs for the 19 symbols +
`LC_REEXPORT_DYLIB` to a `_real` copy of the original image whose `install_name`
was patched in place (shorter name, null-padded):

| Shim (prefix)                       | install_name                                | reexports to            |
|-------------------------------------|---------------------------------------------|------------------------|
| `usr/lib/system/libsystem_coretls.dylib` | `/usr/lib/system/libsystem_coretls.dylib` | `usr/lib/system/coretls_real.dylib` |
| `usr/lib/system/libcommonCrypto.dylib`   | `/usr/lib/system/libcommonCrypto.dylib`   | `usr/lib/system/commoncrypto_r.dylib` |
| `System/.../Security.framework/Versions/A/Security` | `/System/Library/Frameworks/Security.framework/Versions/A/Security` | `.../Versions/A/sec_real` |

The 19 covered symbols (union of undefined `_cc*` in `sec_real` +
`coretls_real` + `commoncrypto_r` + `libcorecrypto` minus what is exported):
`ccchacha20`, `ccchacha20poly1305_{decrypt,encrypt}_oneshot`,
`ccchacha20poly1305_info`, `cccmac_cbc`, `ccdh_ccn_size`, `ccdh_gp_{g,n,prime}`,
`ccDRBGGetRngState`, `ccec_blind`, `ccec_generate_blinding_keys`, `ccec_unblind`,
`cch2c`, `cchkdf_{expand,extract}`, `ccrsa_ctx_private_zp`, `cczp_{n,prime}`.
Stubs = `return 0` (bind OK; DH/TLS values = garbage, enough to
load mvg and call `_MvgGetMvgState`, which does not touch crypto).

### 9.2 Probe results (run12, full tracers)

```
[probe] cf=0x722806205400 io=0x722806208f60            # CoreFoundation+IOKit OK
[probe] mvg=0x7228062096e0 err=(none)                   # mvg.framework LOADS
[probe] dlsym MvgGetMvgState -> 0x7228044989a0          # (no underscore, pure C)
[probe] dlsym MvgST          -> 0x722804487360
[probe] dlsym MvgDC          -> 0x7228042f3bf0
[probe] dlsym MvgInit        -> 0x722804385d90
[probe] MvgRA/etMvgState/MvgeeGvm/MVGBBGVM/GetMachineId/MvgStart/MvgState/
        MvgVersion/MvgGetVersion -> 0x0                 # not exported (C++/internal)
[probe] MvgGetMvgState(void) = 1
[probe] MvgGetMvgState(0)    = 1
[probe] MvgGetMvgState(1)    = 1
```

IORegistry via `IOServiceMatching`+`IOServiceGetMatchingService` (Mach trap to
`org.darlinghq.iokitd`, see §9.3):

```
IOPMrootDomain        -> svc=3843  FOUND
IONetworkInterface    -> svc=2819  FOUND
IOService / IOSurfaceRoot / com.riotgames.vanguard / com.riotgames.mvg /
vgab / VGAB / RiotVanguard / vanguard / AppleImage4 -> 0 (null)
```

iokitd's registry has the generic Apple services but **no Riot/Vanguard
service** — consistent with §3/§6: no `com.riotgames.mvg` daemon
registered and no Vanguard kext in darlingserver's table.

### 9.3 Kext-layer crash (step8)

`KextManagerCopyLoadedKextInfo(NULL, NULL)` (the "all kexts" query, as
mvg does at call site 0x86822) crashes the process:

```
LOLSIGFAIL pid=28 sig=11 code=2 addr=0x120A8 rip=0x7228055C6A5C
LOLSIGFRAME n=0 pc=0x722806184B6D
LOLSIGFRAME n=1 pc=0x72280617B90C    # = kextinfo(0x72280617b900)+0xc
```

`addr=0x120A8` = NULL+0x120A8 → write through a null pointer inside IOKit's kext
helper. Frame 1 = `KextManagerCopyLoadedKextInfo+0xc`. This is a Darling bug (the
`kext_request()`/`io_catalog` path does not handle the null dict / the
`dtape_serialize_kext_dict` serialization blows up). With a non-null dict
the path is pr334's (Apple-only table). **This is the hard crash of the
mvg→kexts chain in Darling.**

### 9.4 Darling core gap map (verified source by source)

Surface mvg/IOKit touches and Darling emulates weakly or not at all:

- **`uext_server`** (`src/darlingserver/duct-tape/stubs.c:743`): every
  `IOService::newUserClient`/user-client RPC falls through to `return KERN_FAILURE`.
  The vgac↔kext binary RPC (IOConnectCallMethod) has no implementation.
- **Trap 100 `iokit_user_client_trap`**: ABSENT from
  `src/darlingserver/duct-tape/xnu/bsd/kern/mach_syscall_table.c` (the table
  ends at trap 99 `kevents`; `#define SYS_iokit_user_client_trap 100` exists
  in `sys/syscall.h:752` but there is no entry). On a real Mac it is the fast-path
  for IOKit user clients.
- **`IOService::newUserClient`** (`src/iokitd/IOService.mm:304`): only
  `IOPMrootDomain` and `IOSurfaceRoot` return `kIOReturnSuccess`; everything else
  gets `kIOReturnUnsupported`.
- **EndpointSecurity/AMFI** (`src/darlingserver/duct-tape/xnu/bsd/kern/
  mac_syscall.c`): only `_ES_SUBMIT` (call 95 → `CDHASH_IN_TRUSTCACHE`,
  always "not in trust cache") and `_ES_NEW_CLIENT`/`_ES_FREE_CLIENT` are
  stubbed. The rest of the ES surface (`es_new_client`, `es_exec`,
  `es_fragment`, etc.) returns `-ENOTSUP`. `amfi_get_out_of_my_way=1` is
  wired (`kc_apple_amfi`) but there is no real policy.
- **`io_catalog`/`map_memory`/`notification_port`/`async_method`**:
  `STUB(io_catalog_*)`, `STUB(map_memory)`, `STUB(notification_port_open)`,
  `STUB(async_method_open)` in `stubs.c` (KERN_SUCCESS with no effect).
- **`kext_request()`** (pr334): fixed Apple-only table, no Riot identity; plus
  the NULL+0x120A8 crash of §9.3 on the null-dict path.
- **`libcorecrypto`**: 0 `ccdh_*`/`cc*` exports that mvg's tree demands
  (§9.1, 19 symbols). Workaround = prefix shims.
- **bootstrap/libxpc**: no `com.riotgames.mvg` registered → fail-fast
  `XPC_ERROR_CONNECTION_INVALID` (libxpc patch) → RC maps it to
  `Unimplemented` (§3).

Tracing this live: `xtrace` (Mach traps) shows
`iokit::io_service_get_matching_service_bin()` → `mach_msg_trap` to
`org.darlinghq.iokitd` (run13, 1883 traps). The most exercised XNU stubs in
run12: `zone_id_require` ×9766, `zone_require` ×1236, `thread_mark_wait_locked`
×548, `host_info` ×29, `task_is_driver` ×18.

### 9.5 Probe reproduction

```sh
# --- 1. corecrypto shims in the prefix (see §9.1 for the table) ---
P=/home/tridoxx/.darling; L=/usr/local/libexec/darling
cp "$L/usr/lib/system/libsystem_coretls.dylib" "$P/usr/lib/system/coretls_real.dylib"
cp "$L/usr/lib/system/libcommonCrypto.dylib"   "$P/usr/lib/system/commoncrypto_r.dylib"
cp "$L/System/Library/Frameworks/Security.framework/Versions/A/Security" \
   "$P/System/Library/Frameworks/Security.framework/Versions/A/sec_real"
# patch install_name in place (shorter name, null-padded) with python,
# then re-sign with rcodesign. Generate shim2.c with the 19 stubs (§9.1).

# --- 2. probe.c (minimal snippet) ---
#   dlopen CoreFoundation + IOKit; dlsym CFRelease/CFArrayGetCount/
#   IOServiceMatching/IOServiceGetMatchingService/KextManagerCopyLoadedKextInfo;
#   dlopen mvg.framework/mvg; dlsym MvgGetMvgState/MvgST/MvgDC/MvgInit;
#   call MvgGetMvgState(0/1); IOServiceMatching for the §9.2 list;
#   KextManagerCopyLoadedKextInfo(NULL,&n). Full source: /tmp/mvg_probe/probe.c
#   (a copy is kept in build/telemetry-capture/).

# --- 3. compile + sign (host clang + Darling SDK) ---
SDK=~/darling-lol/build/darling-src/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX.sdk
clang -target x86_64-apple-macosx11.0 -DPLATFORM_MacOSX -D_DARWIN_C_SOURCE \
  -fuse-ld=lld -isysroot "$SDK" \
  -F "$SDK/System/Library/Frameworks" \
  probe.c -o /tmp/mvg_probe_bin -lSystem
~/.local/bin/rcodesign sign --binary-identifier mvg-probe /tmp/mvg_probe_bin

# --- 4. run with tracers ---
export SUDO_ASKPASS=/tmp/sudo-askpass.sh
sudo -A env DPREFIX=$P DSERVER_LOG_LEVEL=debug DSERVER_LOG_STDERR=1 \
  DTAPE_LOG_SAFE_STUBS=1 DTAPE_NONFATAL_UNSAFE=1 \
  DSERVER_CALL_STATS=/tmp/mvg_probe/dserver-stats.log \
  RCLOL_SYSCALL_TRACE=1 RCLOL_SIGNING_TRACE=/tmp/mvg_probe/sign.log \
  DARLING_CODESIGN_VERBOSE=1 DARLING_CODESIGN_ENFORCE=warn \
  timeout 90 /usr/local/bin/darling shell /Volumes/SystemRoot/tmp/mvg_probe_bin

# --- 5. xtrace (Mach traps) ---
sudo -A env DPREFIX=$P XTRACE_LOG_FILE=/Volumes/SystemRoot/tmp/mvg_probe/xtrace2.log \
  XTRACE_SPLIT_ENTRY_AND_EXIT=1 XTRACE_NO_COLOR=1 \
  timeout 90 /usr/local/bin/darling shell /usr/bin/xtrace /Volumes/SystemRoot/tmp/mvg_probe_bin
```

Expected output: §9.2 (mvg loads, `_MvgGetMvgState=1`, Apple-only registry) +
§9.3 (kext crash NULL+0x120A8).

**Ephemeral shims**: the 3 reexporter dylibs of §9.1 are rebuilt in the
prefix before the run and deleted afterwards (the 6 files: 2 shims + 2
`_real` in `usr/lib/system`, `Security` + `sec_real` in the framework), leaving
the prefix at the clean libexec base layer (§11). The recipe stays in
`build/telemetry-capture/mvg-probe.c` + `mvg-probe-shim2.c`.

## 10. Reproduction

```sh
# live trace of RC with the vanguard check
export SUDO_ASKPASS=/tmp/sudo-askpass.sh DPREFIX=/home/tridoxx/.darling \
  RCLOL_PREFIX=/home/tridoxx/.darling RCLOL_FILTER_HOST_ENV=1 \
  RCLOL_LAUNCH_PRODUCT=league_of_legends RCLOL_LAUNCH_PATCHLINE=live
sudo -A strace -f -yy -s 512 -e trace=file,network,process,memory \
  -o strace.log bash build/runtime/tools/run-riot-client.sh
grep -aiE 'vanguard|mvg|kext|xpc|LaunchDaemon' strace.log | sort | uniq -c | sort -rn

# RMAN decompression (zstd frames from offset 28)
/usr/bin/python3 - <<'EOF'
import zstandard, io
raw=open('/home/tridoxx/.darling/Applications/League of Legends.app/Contents/LoL/Game.manifest','rb').read()
offs=[28,1817875,6883157,12611097,len(raw)]
d=zstandard.ZstdDecompressor()
for i in range(3):
    out=d.stream_reader(io.BytesIO(raw[offs[i]:offs[i+1]])).read()
    open(f'frame{i}.bin','wb').write(out)
EOF

# RC gate: xref + disassembly
llvm-objdump -d --arch=x86_64 \
  '/home/tridoxx/.darling/Users/Shared/Riot Games/Riot Client.app/Contents/Frameworks/libRiotClientFoundation.dylib' \
  | awk '$0 ~ / 10f0[0-9a-f]{3}:/'   # gate region, xrefs 0x10f0808/0x10f0936

# CDN mac variants
for f in setup.exe setup.dmg setup.pkg vanguard.dmg vgab.dmg mvg.dmg; do
  curl -sI -o /dev/null -w "$f %{http_code}\n" \
    "https://riot-client.secure.dyn.riotcdn.net/channels/public/rccontent/vanguard/1.19.4.11/$f"
done
```

## 11. Process state and cleanup

strace run 140523: mldr/darlingserver/strace/darling matrix killed with
`sudo -A pkill -KILL -x` + kill; verified 0 remaining processes. Port 9000 free.

mvg probe session (run4–run13, 2026-12-26): each `darling shell` preceded by
`sudo -A env DPREFIX=... timeout 90 darling shell ...` + `darling shutdown`
post-run. At close: `sudo -A pgrep -a 'mldr|darling|iokitd|securityd|launchd'`
= 0 processes (the leftover `mldr`/`/sbin/launchd` pid 270681, reaped by
`systemd --user`, killed with `kill -9`); port 9000 free.

**Compressed strace.log**: `strace-vanguard-140523/strace.log` (2.21 GiB,
root:root) → `strace.log.zst` (113 MiB) via `sudo -A zstd -T0 -3 --rm`;
original deleted. Kept `vanguard-destilado.txt` (395 KB) and
`rc-stdout.log` (15 KB) in the same directory.

**Prefix restored to the clean base layer**: deleted the 6 overlay files
installed by the probe —
`~/.darling/usr/lib/system/{libsystem_coretls.dylib,libcommonCrypto.dylib,
coretls_real.dylib,commoncrypto_r.dylib}` and
`~/.darling/System/Library/Frameworks/Security.framework/Versions/A/{Security,
sec_real}`. `usr/lib/system` is back to the 5 original runtime libs
(`libsystem_{c,kernel,malloc,platform,pthread}.dylib`, 2026-12-25) and
`Security.framework/Versions/A` only keeps `Resources`. The guest resolves
`/usr/lib/system/{libsystem_coretls,libcommonCrypto}.dylib` and
`/System/.../Security` by falling back to the base layer `/usr/local/libexec/darling/`
(real libs, no `return 0` stubs), so the Riot Client's HTTPS/RSO is not
contaminated.

Kept (reproducible recipe, §9.5): `build/telemetry-capture/mvg-probe.c`
+ `mvg-probe-shim2.c`. Deleted: `/tmp/mvg_probe*` (run4–run13 logs, xtrace,
shims, `mvg_probe_bin`), `~/.darling/tmp/mvg_probe`.

No live background jobs at close.

## 12. Live traceability LA1/es_MX: real RSO login + mvg in LeagueClient + ARAM in-game (2026-12-26 20:28–20:56)

Setup: zero-state prefix `/home/tridoxx/.darling-fresh-lab` (build/config.json:
region LA1, locale es_MX), `installer.sh la1` → 113 certs, Riot Client v144.0.4.
Full game download: 26,810,420,315 B, release `16.24.8469498`,
`targetReleaseId 541E8E17739C1111`, channel `releases-16-24`,
`riot:anticheat_option: vanguard`, `phase: succeed`, `buttonState: Playable`.

### 12.1 RSO login and RC's Vanguard gate

Manual user login (RSO, account `Azulado**`, LA1). Result in
`Riot Client.log` (run 000873):

- `loginState: "Authorized"`; when the state changes, `requireVNG: true`.
- `attestationState: "InitialCheckAttestationSupportFailed"`,
  `keypairSupported: false`.
- `vanguard: Failed getting installed version of Vanguard` (RC finds no
  installed pkgreceipt/kext — §3/§7; the embedded flow continues anyway).
- Feature flag `keystone.client.feature_flags.vanguard_attestation.enabled=false`:
  hardware attestation is not required, consistent with §8.

### 12.2 mvg.framework in LeagueClient (log `2026-12-26T20-28-07_2520_LeagueClient.log`)

Host process: PID 644642 (`comm=mldr`, Darling's loader; LeagueClientUx =
644994 `CrBrowserMain`). Darling guest processes appear on the host as
`mldr`, not under their real names — the "disappearance" observed at 20:30 was
a false alarm from grepping by comm.

Exact trace of the `rcp-be-lol-vanguard` plugin (timestamps = seconds since
client start):

```
000020.519  MvgInit returned 0
000020.532  MvgState: 7
000021.933  BeginVanguardConnect init-status: ready -> Begin connect
000021.959  MvgRegisterLogin
000021.972  MvgRegisterLogin returned 0
000022.794  MvgState: 0
             Vanguard mailbox notification x2
             Vanguard Modal systemInfo: platform "Mac", versionMajor "14.7",
               16 GiB RAM, 12 cores
             Vanguard Modal vanguardMachineSpecs: {"secureBootEnabled":false,"tpm2Enabled":false}
```

mvg.framework from the fresh-lab prefix: SHA-256 `22cf32de40b0a392…`, fat
x86_64+arm64; x86_64 slice = 19,683,328 B (copied to
`/var/tmp/darling-lol/mvg-x64.bin`). `llvm-nm` on the slice: 11 exports
`_Mvg{Init,RegisterLogin,RegisterLogout,RegisterAppEvent,GetMvgState,
IsConnected,DC,GCK,RC,RT,ST}`, 743 imports (`_csops`, `___proc_info`,
`_mach_vm_page_info`, `_KextManagerCopyLoadedKextInfo`,
`_SecStaticCodeCheckValidity*`, IOKit, Metal).

State semantics (UNVERIFIED, no deobfuscation): `MvgState: 7` appears
right before `BeginVanguardConnect` and `MvgState: 0` after `MvgRegisterLogin
returned 0`; the exact `etMvgState` enum requires deobfuscating the
`MvgeeGvm`/`MVGBBGVM` classes (§1). `MvgST` returns OK on polling (~0.4 s
between calls) for the whole session; `MvgRA` fires at match start.

### 12.3 Real Vanguard network traffic (tcpdump, `/var/tmp/darling-lol/vg-launch.pcap`)

Passive capture `sudo -A tcpdump -i any -nn -s 0` from ~20:29:5x (a few
seconds after the 20:28:07 launch; the initial SYNs from 20:28:2x are
not covered). DNS observed: `la.vg.ac.pvp.net → 2606:4700:4409::ac40:9258`
(AAAA) and `la2.vg.ac.pvp.net → 54.88.59.31` (A).

Real TLS connections to :8443 (502 packets on :8443 at 20:47; pcap 828 KiB
at 20:56):

- Flow 1: `192.168.89.15:47788/47790 → 172.64.146.88:8443` (Cloudflare
  edge for la.vg.ac.pvp.net), handshake + real bidirectional traffic, close
  FIN/ACK 20:30:00.86–.91.
- Flow 2: `192.168.89.15:54314 → 104.18.41.168:8443` (la2 via Cloudflare),
  close FIN 20:46:30.

In other words: **Embedded Vanguard really does connect** — `MvgRegisterLogin
returned 0` materializes as live TLS against Riot's vg.ac endpoints.
The later FIN close is end-of-session/keepalive, not a client drop.

The mitm proxy (mitmdump :9000) stayed at 0 flows: RC ignores HTTP(S)_PROXY
(§7); the capture is at interface level via tcpdump.

### 12.4 LeagueClient LCU API (port 37289, lockfile `LeagueClient:2520:<token>:https`)

- `GET /lol-vanguard/v1/session` → 200 empty.
- `POST /lol-vanguard/v1/mvg-rc` and `/mvg-rt` → 200 empty (GET → 405
  WRONG_METHOD): the endpoints exist and respond, with no state body.
- `GET /lol-vanguard/v1/machine-specs` → 200 empty; `/is-playing-in-pcb` →
  200 empty.

mvg's detailed state is not exposed via LCU GET; the real live sources are the
plugin log (§12.2) and the traffic (§12.3).

### 12.5 ARAM match in-game (queueId 2400, gameMode KIWI)

Matchmaking → champ select → game, all without intervention:

- RMS push `gsm/game-update/IN_PROGRESS`: `id 1772016041`,
  `serverIp 192.207.0.8:7174`, `gameVersion 16.24.8469498+...anticheat.vanguard`
  (encryption/JWT keys redacted).
- `000697.780 WARN rcp-be-lol-vanguard: Match started without gameId
  initialized. Not sending MatchStart event to Vanguard.` (the plugin starts
  the match before gameId exists; the only Vanguard warning of the session).
- `000706.626 MvgRA` → `000706.711 MvgRA OK`; `000744–000747 MvgST x7 OK`.
- Game process: host PID 662355 (`comm=mldr`), real cmdline
  `LeagueofLegends 192.207.0.8 7174 <encKey> 4023804882610048
  -Product=LoL -GameID=1772016041 -Region=LA1 -Locale=es_MX -UseMetal=1:1
  -RiotClientPort=37289 -RiotClientAuthToken=<RC_AUTH_TOKEN>`.
- **`/proc/662355/maps`: mvg.framework LOADED IN THE GAME PROCESS**
  (not only in LeagueClient):
  `Game/LeagueofLegends.app/Contents/Frameworks/mvg.framework/mvg` mapped
  `r-xp` (offset 0x4000), `rw-p`, `r--p`.
- `GameLogs/2026-12-26T20-39-48/r3dlog.txt`:
  `GAMESTATE_PREGAME → GAMESTATE_SPAWN` (+39.659 s, StartSpawn packet) →
  `GAMESTATE_GAMELOOP` (+40.967 s); 10 players connected in 0.229 s.
  `netlog.txt`: ping ~60 ms, 0 loss. Rendering via Metal (`-UseMetal=1:1`).
- `GameCrashes/{new,pending,completed}` empty; process alive 16:37 elapsed,
  223% CPU at 20:56. **No VAN kick, no MvgDC, no MvgGCK, no in-game
  Vanguard errors.**
- Minor non-Vanguard warnings: `TFT install root doesn't exist`, marketplace;
  `SSL_ERROR_SYSCALL errno 22` opening the local RMS WebSocket (000012),
  recovered.

### 12.6 Run conclusion

Full chain verified in a single run on a zero-state LA1 prefix:

`installer la1 → RSO login Authorized (requireVNG:true) → 26.8 GB download →
MvgInit=0 → MvgState 7→0 → MvgRegisterLogin=0 → real TLS to la.vg.ac.pvp.net:8443
→ ARAM queue → MvgRA OK + MvgST OK → LeagueofLegends with mvg.framework mapped →
GAMELOOP with no VAN kick`.

What remains unverified (§7/§8): exact MvgState enum semantics,
the kext/IOKit service name mvg looks up (obfuscated string), server-side
attestation (today disabled by clientconfig), and the Mac on-demand Vanguard
installer channel.

### 12.7 Verified post-match close (ARAM ended ~21:06–21:08)

The game exited cleanly; the client returned to lobby and Vanguard closed its
session without errors:

- `r3dlog.txt` (match 20:39:48): `001541.496 AudioManagerWwise::Finit` →
  `001541.578 Destroying the renderer` → `r3dRenderLayer::Close() enter/exit`
  at 1541.6 s. The game process (host PID 662355) disappeared afterwards.
  `GameCrashes/{new,pending,completed}` empty at close.
- `LeagueClient.log` (client, client timestamps):
  - `002255.592–002275.912` completed `PreEndOfGame` sequences
    (`challenge-level-up-celebration`, `missions-celebration`,
    `ranked-celebration`); PreEndOfGame phase 33.4 s.
  - `002275.912` gameflow `PostGame::PreEndOfGame → PostGame::EndOfGame`;
    EndOfGame phase 13.1 s.
  - **`002275.937 rcp-be-lol-vanguard: MvgDC on game termination`** —
    `MvgDC` (disconnect) fires on match termination; the first Mvg lifecycle
    call beyond Init/RegisterLogin/ST/RA observed live.
  - `002289.026–.029` LobbyFlow `OutOfLobby → InLobby/PartyLobby`;
    EndOfGameStateMachine `StatsReady → BeforeEndOfGame`.
  - Later Parties RMS push: `eligibilityRestrictions: []`,
    `eligibilityWarnings: []`, `botParticipants: []`, queueId 2400 — **no
    penalty, no leaverbuster, no `UNSUPPORTED_THIRD_PARTY_TOOLS`,
    no `VAN` kick**.
- Network `:8443` (final pcap, 1.2 MiB): **792 packets on :8443 total**.
  Last flow `192.168.89.15:36550 → 172.64.146.88:8443` with keepalives
  until `21:07:32`, clean close FIN → FIN/ACK → ACK. No RST and no post-match
  errors; the Vanguard traffic was healthy during and after the ARAM.
- LeagueClient (host PID 644642, `mldr`) stayed alive in the lobby
  (39:54 elapsed) after the match ended; darlingserver 598079 untouched.

Full observed Mvg lifecycle: `MvgInit(0) → MvgState 7→0 →
MvgRegisterLogin(0) → [match] MvgRA OK + MvgST polling OK → MvgDC on game
termination`. Not a single Vanguard error in the entire run.

## 13. Run 2026-12-26/27 (22:15–00:05 CST): strace under LeagueClient and full decryption of `:8443`

Prefix `.darling-fresh-lab`, LA1/es_MX, account `Azulado**` (puuid
`f392f23a-86a6-5d2a-a64b-7f796d4db1c3`). Client relaunched several times with
`run-riot-client.sh` + `SSLKEYLOGFILE`; the definitive capture used LeagueClient
PID 965977 with `strace -f -yy -s 512 -e trace=file,network,process,ipc,ioctl`
attached 2 s after process birth (`vg-strace6.log`), so the entire Vanguard
startup was traced.

### 13.1 Vanguard startup under strace (full capture)

Client log (`rcp-be-lol-vanguard`), correlated with strace:

- `000027.887 MvgState: 7` → `000027.907 MvgInit returned 0`
- `000027.955–000030.214 BeginVanguardConnect init-status: in-progress → ready`
  (`VanguardUrl Puuid EnabledMac`)
- `000030.679 MvgRegisterLogin` → `000031.125 MvgRegisterLogin returned 0`
- `000035.487 MvgState: 0` (connected)

Syscalls from `mvg.framework` visible in strace (10-minute window,
`vg-strace4.log`, 558 MB): 247 `lstat`, 32 `newfstatat`, 30 `open`/`openat`,
13 `sendto`, 8 `faccessat`, 7 `readlink`, 2 `getxattr` on
`.../LeagueofLegends.app/Contents/Frameworks/mvg.framework{,/mvg,/Info.plist,
/_CodeSignature}`. The on-disk `mvg` binary is 39,053,216 B (fat); the loaded
x86_64 slice is 19,683,328 B. The dylib load goes through
`sendmsg(... SCM_RIGHTS fd ...)` to `.darlingserver.sock`: Darling's server
opens and maps the binary (out-of-process dyld). The repeated `lstat`s are
mvg's own integrity polling of its framework.

**Key interpretation:** under Darling, mach traps
(`csops`, `proc_info`, `KextManagerCopyLoadedKextInfo`,
`SecStaticCodeCheckValidity`, `mach_vm_*`, sysctl) do NOT appear as named
syscalls in the guest process strace; they travel packaged in
`sendmsg`/`recvmsg` toward `.darlingserver.sock`. Zero `ENOSYS` and zero `EPERM`
across the entire capture: nothing in the Mvg surface is left unimplemented at
the syscall level.

### 13.2 Failed mvg/game syscalls under Darling

- `EINVAL` ×563: `readlink("/sys/devices/pci0000:00/...")`,
  `readlink("/sys/dev/char")`, `readlink("/sys/devices")` — GPU enumeration
  via sysfs fails (Darling does not emulate full `/sys`). 41+39+38 repeats
  over the PCI branches of the two GPUs.
- `EACCES` ×328 `openat`: `/dev/char/195:0` and `/dev/char/195:1` (NVIDIA
  device nodes, minor 195), `/tmp/rclol-game-decisions.log` ×39,
  `~/.local/share/{flatpak/exports/share/,}vulkan/implicit_layer.d`,
  `~/.nv/nvidia-application-profiles-rc{,.d,-globals-rc}`,
  `~/.config/vulkan/implicit_layer.d`, `loader_settings.d/vk_loader_settings.json`.
  The guest's Vulkan/NVIDIA stack has no access to the host's nodes or
  profiles.
- `unlink` ×55 `EACCES` (GPU lockfile cleanup).

None of these failures produces a Vanguard error: `MvgInit`/`MvgRegisterLogin`
return 0 and the state still reaches 0.

### 13.3 Vanguard `:8443` fully decrypted via proxy

`mvg` honors the guest's HTTP proxy and emits
`CONNECT la.vg.ac.pvp.net:8443 HTTP/1.1` with `User-Agent: mvg/1.2.5.117`
to `127.0.0.1:9000` (mitmdump + `telemetry-capture.py`). mvg trusts the
proxy CA (the guest keychain), so all of Vanguard's TLS is in the clear:

- Endpoint: `POST https://la.vg.ac.pvp.net:8443/vanguard/v1/gateway`,
  `Content-Type: application/x-protobuf`, heartbeat every ~90 s (464 request/
  response files captured in `build/telemetry-capture/phase-r/`).
- Response: HTTP 200, `Content-Type: application/x-protobuf`,
  `X-Cid-Trace: vanguard-ms-gateway`, Cloudflare (CF-RAY MIA),
  `cf-cache-status: DYNAMIC`.
- On the wire (hexdump of the protobuf envelope):
  - Request 2619 B: `08 07` (field 1 varint = 7, Vanguard state) +
    `12 b4 14` (field 2, 2612 B blob) starting with magic `52 47 01 00`
    ("RG" + version 1.0) followed by an encrypted container.
  - Response 293 B: `08 08` (field 1 varint = 8) + `12 a0 02` (field 2, blob
    of 288 B) with the same `RG\x01\x00` magic and encrypted payload.
- The inner blob is Riot's own encrypted container (magic "RG"); without the
  session key it is unreadable, but the envelope (state 7→8, sizes,
  periodicity, endpoint, UA) is fully mapped.

### 13.4 SSLKEYLOGFILE vs proxy CA

`SSLKEYLOGFILE=/var/tmp/darling-lol/vg-sslkey.log` is present in the
client's environment and Electron uses it (30 TLS secrets from Chromium
handshakes), but mvg's static BoringSSL adds NO new entries: the keylog keeps
the old secrets after several Vanguard startups. Practically irrelevant
because the proxy CA is enough for mvg; the keylog would only serve to capture
flows that bypass the proxy.

### 13.5 EKG rejects the proxy CA

`ekg.riotgames.com:443` (52.33.34.163, Electron telemetry):
`Client TLS handshake failed. The client does not trust the proxy's
certificate (tlsv1 alert unknown ca)`. Riot Client's EKG does not use the guest
keychain (pinning or its own CA), unlike mvg.

### 13.6 Bug fix in `tools/telemetry-capture.py`

With mitmproxy 12.3.2, the `tls_failed_client` hook receives a `tls.TlsData`
(`conn`, `context`, `ssl_conn`, `is_dtls`), not a `Flow`: the old addon
crashed with `'TlsData' object has no attribute 'error'` on every client TLS
failure. Fix:

- `_write` tolerates `TlsData` (no `request`/`response`/`error`) via `getattr`.
- `tls_failed_client` writes its own record with `conn.sni`,
  `conn.peername`, `conn.tls_version` and `conn.error`.
- Tested with a simulated `TlsData`: it correctly generates
  `20261226T235945_tls_failed_client_ekg.riotgames.com.json`.

### 13.7 Account state after the run

Session Parties RMS push: queueId 2400 (ARAM),
`eligibilityRestrictions: []`, `eligibilityWarnings: []`,
`botParticipants: []`, `gameClientVersion:
16.24.8469498+branch.releases-16-24.code.public.content.release.anticheat.vanguard`.
No `UNSUPPORTED_THIRD_PARTY_TOOLS`, no VAN kick, no penalty. The
clientversion includes the explicit `anticheat.vanguard` suffix: the client
announces itself with Vanguard and the session passes every check.