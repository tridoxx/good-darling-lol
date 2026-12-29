# Darling / Linux Compatibility Roadmap (2026-12-28)

## Context & Observed Baseline

On 2026-12-28, `LeagueClient` ran 7 consecutive matches (`MvgInit returned 0`, `MvgRegisterLogin returned 0`, `MvgState: 0`, `MvgRA OK`, `MvgST OK`, `MvgDC on game termination`) without local `VAN-*` errors. Roughly 33 minutes after match 7 ended, Riot Client received a deferred server-side `gaps-mailbox/v1/mails` notification (`ga-penalty-notification`, `UNSUPPORTED_TOOLS_WARNING` / `UNSUPPORTED_THIRD_PARTY_TOOLS`).

This confirms two things:
1. `gaps-mailbox` is Riot's cloud notification channel (already functional on Darling), not a missing local component.
2. Local `mvg.framework` initialization and per-match handshakes (`MvgRA`/`MvgST`) are insufficient by themselves to guarantee the server will not flag an emulated Linux environment asynchronously.

---

## 1. Compatibility Already Implemented in `darling-lol`

- **Commpage & CPU identity (`MacBookPro16,1` / `i7-9750H`):**
  - `patches/darling/pr260-compat-cpu-counts-31.patch`
  - `patches/darling/pr296-compat-hostuuid-signing-commpage-31.patch`
  - `patches/darling/pr350-commpage-cpufamily-linesize.patch`
- **XNU sysctls, `cpuid`, `kext_request`, `proc_pidinfo`, `maxprot`:**
  - `patches/xnu/pr349-xnu-hw-sysctl-leaves.patch`, `pr351-xnu-machdep-cpu-leaves.patch`, `pr357-xnu-machdep-cpu-groups.patch`
  - `patches/xnu/pr309-compat-mvg-cpuid-31.patch`, `pr358-xnu-cpuid-fault-trap.patch`
  - `patches/darlingserver/pr334-kext-loaded-info-31.patch`
  - `patches/xnu/pr343-xnu-proc-info-compat.patch`, `pr392-ps-process-credentials.patch`, `pr393-task-read-inspect-for-pid.patch`, `pr389-xnu-max-protection.patch`, `pr342-xnu-statfs-compat.patch`, `pr344-kern-bootargs-iodevicetree.patch`
- **SIP / AMFI / Codesign / Security / Keychain:**
  - `patches/darling/pr169-sip-amfi.patch`, `patches/darlingserver/pr169-sip-amfi.patch`, `patches/xnu/pr169-sip-amfi.patch`
  - `patches/security.patch`, `patches/darling/pr254-keychain-attestation-143.patch`
- **Runtime, `dyld`, `sandbox`, `libxpc`, UID `501:20`, `launchd`, `IOKit`:**
  - `patches/darling/pr381-dyld-loaded-image-surface.patch`, `patches/dyld.patch`
  - `patches/darling/pr190-runtime-compat-and-black-window.patch`
  - `patches/libxpc.patch`
  - `patches/darling/pr394-guest-account-record.patch`, `pr395-guest-macos-groups.patch`, `pr396-guest-uid-501.patch`, `pr403-keep-service-accounts.patch`, `fix-cgl-present-host-uid.patch`
  - `patches/darling/pr369-launchd-watchpaths.patch`
  - `patches/iokitd/*` (salted platform/USB/EDID identity, `IOAccelerator`, `AppleSecureBootPolicy`)

---

## 2. Prioritized Compatibility Improvements to Implement

These are legitimate macOS API fidelity improvements (non-bypass) identified from codebase audits (`docs/notes/vanguard-darling-traceability-REPORT.md` and `docs/notes/fix-unsupported-third-party-tools-PLAN.md`):

1. **Fix `KextManagerCopyLoadedKextInfo(NULL, NULL)` null-dictionary crash**
   - `mvg.framework` invokes `KextManagerCopyLoadedKextInfo(NULL, NULL)`, hitting a `SIGSEGV` (`NULL+0x120A8`) in IOKit / `darlingserver` `kext_request()`.
   - Return the full loaded kext dictionary safely when both arguments are `NULL`.

2. **Implement missing `libcorecrypto` symbols**
   - Add legitimate implementations (backed by OpenSSL / corecrypto) for missing `ccdh_*`, `cchkdf_*`, `ccchacha20poly1305_*`, `ccec_*`, `cccmac_cbc`, and `ccDRBGGetRngState` symbols used by `Security` and `mvg.framework`.

3. **Implement Mach trap 100 (`SYS_iokit_user_client_trap`) and `IOService::newUserClient`**
   - `src/darlingserver/duct-tape/xnu/bsd/kern/mach_syscall_table.c` currently stops at trap 99, and `uext_server` (`stubs.c`) returns `KERN_FAILURE`.
   - Implement trap 100 dispatch and standard `IOService::newUserClient` / `IOConnectCallMethod` handling in `iokitd` / `darlingserver`.

4. **Offline stapled notarization verification (`patches/security.patch`)**
   - Replace the `notarization.cpp` fallback (currently assuming notarized when `syspolicyd` XPC fails) with offline verification of stapled Mach-O notarization tickets.

5. **Guest process & environment hygiene**
   - Strip host/launcher variables (`__mldr_sockpath`, `MESA_SHADER_CACHE_DIR`, `XDG_DATA_DIRS`, `RIOT_GUEST_HOME`, `RCLOL_*`) from guest process environments once read by the runtime.
   - Align dual-GPU `system_profiler` reporting (`AMD Radeon Pro 5500M` + `Intel UHD Graphics 630`) with `MacBookPro16,1`.
   - Suppress or isolate Linux `/sys/devices`, `/sys/dev/char`, and host `/proc` `comm=mldr` exposure where possible.

6. **Selective upstream Darling backports (if needed)**
   - `darlinghq/darlingserver#344` (`thread-names`): kernel/server thread name storage and lookup.
   - `darlinghq/darlingserver#347` (`shared-cache-pages`): code-signing shared-cache page hashing policy.
   - `darlinghq/darling-xnu#525` (`map_fd`).
   - Note: upstream `darlinghq/darling` does not implement `uext_server`, trap 100, or real AMFI/EndpointSecurity.

---

## 3. Hard Architectural Limits on Linux

- **No XNU kernel or real Apple kexts/DriverKit:** Darling translates Mach/BSD/IOKit interfaces in Linux userspace. It cannot provide genuine XNU kernel memory attestation, syscall-hook verification, or Apple-signed kext/AMFI guarantees if Riot enforces `vanguard_attestation.enabled=true` or server-side behavioral/environment heuristics.
- **Un-trapped CPU instructions (`rdtsc`, `XGETBV`/`XSAVE`):** These execute directly on the host CPU (full `cpuid` virtualization requires `ARCH_SET_CPUID` faulting in `pr358` or KVM).
- **Operational note:** Because Riot's server evaluates sessions asynchronously and may emit `UNSUPPORTED_TOOLS_WARNING` even when local `Mvg*` calls succeed, only test accounts should be used on Linux/Darling.
