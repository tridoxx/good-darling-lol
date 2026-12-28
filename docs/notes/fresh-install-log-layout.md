# Fresh-install + Vanguard probe log layout

Everything from the zero-install run lands under `build/telemetry-capture/fresh-install-<ts>/`,
one file per theme/call/config, so a human or an AI can validate each independently:

```
fresh-install-<ts>/
├── 00-preflight/
│   └── preflight.json            # scripts/preflight.py --json (host gate)
├── 01-prepare/
│   └── prepare.log               # submodule fetch + patch application
├── 02-configure/
│   └── configure.log             # scripts/configure.py render
├── 03-build/
│   └── build.log                 # scripts/build.sh (cmake+make, the long one)
├── 04-base-install/
│   └── cmake-install.log         # sudo cmake --install -> /usr/local
├── 05-runtime-install/
│   └── install-runtime.log       # scripts/install-runtime.sh (prefix + overlays + RC download)
├── 06-identity/
│   ├── darling-platform.plist    # provisioned NVRAM identity
│   ├── provision.log             # configure-darling-platform.py --provision output
│   └── nvram-effective.txt       # what the guest actually sees (ioreg through Darling)
├── 07-gate-patch/
│   ├── gate-patch.log            # riot_gate_patcher.py output (esi=be00000000)
│   └── dylib-hexdump-before.txt  # bytes around the patched call, before
├── 08-rc-launch/
│   ├── rc-stdout.log             # RC stdout/stderr under the launcher
│   ├── rc-strace.log             # strace -f of the whole RC tree (files/net/exec)
│   └── rc-glfw.log               # the GLFW window crash trace if it happens
├── 09-vanguard/
│   ├── prefix-before.txt         # find snapshot before
│   ├── prefix-after.txt          # find snapshot after
│   ├── new-paths.txt             # diff: what the Vanguard installer wrote
│   ├── files/                    # the actual Vanguard files copied out of the prefix
│   ├── pkg/                      # downloaded .pkg + 7z extraction
│   ├── mitm/
│   │   ├── mitmdump.log
│   │   ├── sslkeys.log
│   │   └── clientconfig-vanguard-lines.txt   # anticheat.vanguard.url + version
│   └── lcu/                      # /lol-vanguard/v1/* responses while running
├── 10-game/
│   ├── game-stdout.log           # LeagueofLegends stdout (MvgState lines)
│   └── lcu-gameflow.json         # /lol-gameflow/v1/gameflow-session
└── REPORT.md                     # index: what each file is, key findings
```

Validation rules for an AI reading this dump:
- `09-vanguard/new-paths.txt` empty => the RC never installed Vanguard; check
  `09-vanguard/mitm/clientconfig-vanguard-lines.txt` for the URL and
  `08-rc-launch/rc-strace.log` for connect() attempts to the CDN.
- `06-identity/nvram-effective.txt` must show the provisioned MLB/ROM/board-id;
  if it shows Darling defaults, provisioning didn't take.
- `07-gate-patch/gate-patch.log` must say the call was patched; if "not found",
  the RC release changed — re-locate the attestation check with
  `tools/analyze-macho.sh` on libRiotClientFoundation.dylib.
- `10-game/game-stdout.log` MvgState=5/-101 => Vanguard still not alive under
  Darling even after install; compare `09-vanguard/lcu/-lol-vanguard-v1-session.json`
  against the real-Mac baseline when available.