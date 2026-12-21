# PLAN — Fix UNSUPPORTED_THIRD_PARTY_TOOLS (Darling / MacBookPro16,1)

Objetivo: que el stack Riot/Vanguard vea una Mac MacBookPro16,1 coherente end-to-end
y que el backend NO dispare `UNSUPPORTED_THIRD_PARTY_TOOLS`. Cuenta diana: draxxdx#linux
(puuid e799bf12-4c6b-5c9d-91d7-8fd1e077bec7, LA1, summonerId 4167451896087488, nivel 11).

Contexto: cuenta ya recibió `Advertencia` (penalty-notification 01a29116-ee9d-76dc-b7d4-d597ed8c7998,
transgressionCategory UNSUPPORTED_THIRD_PARTY_TOOLS, penalties:[] = primer strike, NO ban aún).
Cuenta anterior tridoxx#6247 terminó en PERMANENT_BAN THIRD_PARTY_TOOLS. Si escala, ban.

Restricción viva: el juego está corriendo. NO matar/reiniciar prefix, RC, LeagueClient ni
LeagueofLegends hasta que el usuario diga "ya se puede". Todo lo read-only y de repo se puede
hacer YA. Lo que requiere reiniciar prefix/runtime va en cola (Fase R).

Trazabilidad: cada check se marca [x] con fecha/hora y evidencia (ruta de capture o output).
Capturas vivas en `build/telemetry-capture/2026-12-20-live/`.

---

## FASE 0 — Capture viva baseline (read-only, YA)

- [x] 0.1 ioreg IODTNVRAM del prefix vivo -> `ioreg-nvram.txt`
      Evidencia: MLB=C02908609CDN9PRUE, ROM=AB7CE/0KAfo=, AppleSecureBootPolicy=0x02 (Ag==),
      csr-active-config=0x03080000 (T2 stock), SystemUsername=tridoxx [LEAK], boot-args vacío.
- [x] 0.2 ioreg IOPlatformExpertDevice -> `ioreg-platform.txt`
      Evidencia: product-name/model=MacBookPro16,1, board-id=Mac-E1008331FDC96864,
      manufacturer=Apple Inc., **IOPlatformSerialNumber=DARLING-A2CD5B08 [LEAK]** (el plist
      provisionado dice C02ZC122MD6N pero el platform expert reporta DARLING- -> override NO aplicado).
- [x] 0.3 system_profiler SPDisplaysDataType/SPHardwareDataType -> `sysprof-gpu.txt`
      Evidencia: reporta AMD Radeon Pro 5500M x2 (VRAM 4GB, Metal 3), MacBookPro16,1, i7-9750H.
      [ANOMALÍA] dos 5500M; una MacBookPro16,1 real = 5500M (AMD) + Intel UHD 630 (integrado).
- [x] 0.4 environ del proceso de juego (pid vivo) -> `game-environ.txt`
      Evidencia leaks Linux: __mldr_sockpath=/home/tridoxx/.darling/.darlingserver.sock,
      __GL_SHADER_DISK_CACHE_PATH=/home/tridoxx/.cache/darling-lol/nvidia,
      MESA_SHADER_CACHE_DIR=/home/tridoxx/.cache/darling-lol,
      XDG_DATA_DIRS=.../home/tridoxx/.local/share/flatpak..., PWD=/Volumes/SystemRoot/home/tridoxx/darling-lol,
      GIO_LAUNCHED_DESKTOP_FILE=/home/tridoxx/Desktop/darling-launcher.desktop, USER=tridoxx.
      OK: HOME=/Users/tridoxx, RCLOL_GPU_NAME=mac, RCLOL_GPU_VRAM_MB=4096, RCLOL_CPU_BRAND=i7-9750H.
- [x] 0.5 environ del RC (pid 20618) -> `rc-environ.txt`
      Evidencia leaks: RIOT_GUEST_HOME=/home/tridoxx/.darling/Users/tridoxx, USER=tridoxx,
      RCLOL_PLATFORM_PROFILE=compat, DARLING_METAL_VRAM_MB=4096, RCLOL_GPU_NAME=mac.
- [x] 0.6 sentry events completos -> crashes RC release 144.0.4.5436 (KeystoneFoundationLiveMac),
      LeagueClient 16.24 LA1, LeagueClientUxHelper (varios). Un crash LeagueClient trae user
      id 4167451896087488 (draxxdx). Game crash 0c472d5e: system.gpu.name UNKNOWN + gpu.memory
      4194304 (4MB) — ANOMALÍA vs sysprof 5500M+4GB.
- [x] 0.6b SIGSEGV rip=0x10002A838 (crash 2026-12-20 22:27, .run 27133413, game.clientstate=Bootstrap,
      release 16.24 LA1, gpu.name=UNKNOWN/4MB). Symbolize: RiotClientServices __text (PIE base
      0x100000000, __text VMA 0x100007d40); rip=0x10002A838 cae dentro de un `callq` a un dyld stub
      (función importada, target 0x10114855e) en una función teardown/cleanup durante Bootstrap
      (movq/addq de args -> call import -> cmpq $0x16,%r15 -> call local 0x1000297b0 -> epilogue).
      Binarios STRIPPED (sin symtab) -> no hay nombre de función; sin minidump/backtrace en disco
      (sentry-event = solo tags, breadcrumbs 0 bytes, sin .dmp/.ips, DiagnosticReports vacío).
      Root cause probable: path de init GPU/Metal en Bootstrap que choca con IOAccelerator vacío
      (UNKNOWN/4MB) -> fix iokitd (Fase 2.3) publica model=5500M/VRAM=4GiB. RESUELTO (empírico):
      el RC actual (post-fix GPU+env) pasa Bootstrap COMPLETO — log 2026-12-21T00-58-13:
      `ui_ready` totalMs=59600, `renderer_bootstrap: 29889` (el estado que crasheaba),
      `player_products_all_ready_v2`, chat xmpp login, presence UPDATE e799bf12@br1 (draxxdx#linux),
      20 min estable (mldr/darlingserver uptime 20:34, cero GameCrashes nuevos, dmesg limpio).
- [x] 0.6c Crash iokitd pid=9 (launch 2026-12-20 23:40, ~18 min runtime): LOLSIGFAIL sig=11
      code=1 addr=0x0 rip=0x0 (salto/llamada a puntero nulo), LOLSIGFRAME n=0 pc=0x729BBC2FDE56,
      n=1 pc=0x729BBC30655F (n=2,3 = 0x0). pid=9 = /usr/sbin/iokitd (rclol-game-decisions.log:10).
      Frames 0x729B.... = direcciones guest dentro de las frameworks Darling que iokitd mapea
      (IOKit / IOSurface / libGL / CoreFoundation), NO en el __text propio de iokitd (390KB).
      Mi patch GPU (IOGraphicsAccelerator getProperties/registerSelf) está limpio: retorna
      NSDictionary válido, gpuModelName() = string estática nunca-null, value-types sin punteros.
      Cause probable: fuga de env host (launch PRE-fix RCLOL_FILTER_HOST_ENV) -> algún path/entry
      del registry o del stack GPU/Metal resuelve a null -> salto a 0x0. NO reproduce: el iokitd
      actual (rc4, pid 419167, binario 390424 del fix GPU) lleva 38+ min estable (State S, 4 threads,
      108MB RSS) y sirvió el probe GPU del Bootstrap de RC (ioreg = 5500M/4GiB). Si recursa en una
      partida real (init Metal más profundo), los LOLSIGFRAME pc=0x729BBC2FDE56/0x729BBC30655F
      señalan la framework; symbolizar contra IOKit/IOSurface/libGL del prefijo con su load base.
- [x] 0.7 endpoints: RC binary -> platform.riotgames.com + DataDogMetricReporter/datadog.
      LeagueClient binary -> DataDogMetricReporter, datadog. Sentry -> sentry.io (keys en tracing
      de sesiones previas: 819c51f9..., 08d82087..., dc547093...). gaps-mailbox via riot-messaging-service.
      Proxy de captura (Fase R): mitmproxy delante de *.datadoghq.com intake + sentry.io + platform.riotgames.com.
- [x] 0.8 AppleSecureBootPolicy: kPolicyFull = 0x02 (confirmado en patch pr347 línea 65).
      NVRAM vivo = 0x02 = FULL. Correcto, NO es fuga.

## FASE 1 — NVRAM: limpiar tridoxx + rebuild iokitd (repo YA; rebuild en Fase R)

- [x] 1.1 SystemUsername=tridoxx NO hardcodeado: viene de SMBIOS_USERNAME=*** en
      darling-smbios.conf (guest user, consistente con /Users/tridoxx). Patch pr347 lee
      smbiosString("SMBIOS_USERNAME") con fallback getpwuid(geteuid()). Aceptable: tridoxx
      es plausible username macOS. La fuga real son los paths /home/tridoxx (Fase 7), no el user.
- [x] 1.2 Diagnóstico binario vs source: iokitd binario Dec17 00:27 ANTERIOR a
      IOPlatformExpertDevice.mm source Dec17 08:36 (fix de overrides). El source YA tiene
      el código correcto (load plist + addEntriesFromDictionary). Solo falta rebuild.
- [x] 1.3 Rebuild iokitd desde source actual. CAUSA RAÍZ encontrada: configure-darling-platform.py
      provisiona ROM de 8 bytes (MAC 6 + checksum 2, forma NVRAM T2), pero PlatformIdentity.h properties()
      validaba ROM==6 -> rechazaba el plist ENTERO -> cero overrides (ioreg mostraba DARLING-A2CD5B08 +
      UUID host 0FB8404E). Fix: ROM acepta 6 u 8 bytes; en0 IOMACAddress usa los primeros 6 del ROM de 8.
      Patch: patches/iokitd/pr-iokitd-rom-8byte-t2.patch (en series). Rebuild 390200 bytes, make iokitd 100%.
- [x] 1.4 Reemplazado /usr/local/libexec/darling/usr/sbin/iokitd (sudo) + prefijo
      /home/tridoxx/.darling/usr/sbin/iokitd (el que mldr carga de verdad) + restart runtime.
- [x] 1.5 Verificado vivo: ioreg IOPlatformExpertDevice -> IOPlatformSerialNumber=C02ZC122MD6N,
      IOPlatformUUID=C1DC4929-4DAC-4FA3-BB71-5319C78837A1, ROM=001ec213fd0a01fa, MLB=C02908609CDN9PRUE,
      board-id=Mac-E1008331FDC96864, system-id=2949dcc1...; en0 IOMACAddress=001ec213fd0a. DARLING- muerto.

## FASE 2 — GPU spoof coherente (repo YA; verify en Fase R)

- [x] 2.1 Diagnóstico: Metal MTLDevice.name SÍ resuelve "AMD Radeon Pro 5500M" (DARLING_METAL_MAC_GPU_NAME=1
      en environ juego+RC; MTLDeviceInfo.h vendor 0x10de -> "AMD Radeon Pro 5500M"). graphics.adapter del
      sentry = Radeon Pro 5500M (CORRECTO). PERO sentry system.gpu.name=UNKNOWN + system.gpu.memory=4194304
      (4MB) viene de OTRO probe (no MTLDevice.name/recommendedMaxWorkingSetSize). VRAM compat=4096MB pero
      sentry reporta 4MB -> unit bug o probe IOKit/sysctl distinto no spoofed. /tmp/metal-gpu VACÍO.
- [x] 2.2 Topología: host = 2x NVIDIA (RTX 5060 Ti + 3060 Ti) -> ambas mapean a 5500M (vendor 0x10de).
      MacBookPro16,1 real = 1x 5500M + 1x Intel UHD 630 (iGPU Intel). Host NO tiene iGPU Intel -> pr281-apu-dgpu-split
      (APU next to dGPU) NO dispara (no hay APU). Falta FABRICAR la UHD 630 como 2da GPU.
- [x] 2.3 Probe de sentry hallado: sentry-native (sdk sentry.native 0.7.0/crashpad) lee system.gpu.name/
      driver/memory del entry IOAccelerator (IOGraphicsAccelerator2) via IOKit. Darling publicaba props
      VACÍAS `{}` -> system.gpu.name=UNKNOWN, driver=UNKNOWN, memory=4194304 (4MB fallback; NVIDIA host no
      publica mem_info_vram_total -> vramBytes=0). El probe Metal del juego (graphics.adapter) SÍ daba
      5500M; solo la entry IOAccelerator estaba muda. FIX: IOGraphicsAccelerator ahora lleva vendor/device/
      vram presentados y override-a getProperties() publicando model/vendor-id/device-id/VRAM/total-vram.
      Patch: patches/iokitd/pr-iokitd-gpu-model-vram.patch (en series). Rebuild iokitd 390424.
- [ ] 2.4 [FASE R] Topología: presentar GPU0=5500M, GPU1=Intel UHD 630 (fabricar iGPU Intel; patch Metal/IOKit
      para 2da device = Intel UHD 630 en vez de 2x 5500M). Host = 2x NVIDIA -> ambas = 5500M (falta UHD 630).
- [x] 2.5 Verify (ioreg vivo): IOAccelerator ahora reporta model="AMD Radeon Pro 5500M", vendor-id=02100000,
      device-id=40730000, VRAM/total-vram=4294967296 (4GB). Pendiente: sentry event de partida real con
      system.gpu.name="AMD Radeon Pro 5500M" + gpu.memory=4294967296 (requiere correr juego; ioreg ya OK).

## FASE 3 — Platform identity: matar serial DARLING- (repo YA; verify Fase R)

- [x] 3.1 Diagnóstico: IOPlatformExpertDevice.mm SÍ carga overrides del plist (líneas 140-141:
      `DarlingPlatformIdentity::load("/private/etc/darling-platform.plist")` + addEntriesFromDictionary).
      El plist es válido (schema:1, 10 props, UUID/system-id consistentes). iokitd (uid 1000) puede
      leer el plist (0600 tridoxx). PERO el binario iokitd corriendo (Dec17 00:27) es ANTERIOR al
      source IOPlatformExpertDevice.mm (Dec17 08:36) -> el fix de overrides no está en el binario.
      Vivo: IOPlatformUUID=0FB8404E (host-derived), Serial=DARLING-A2CD5B08. Esperados: C1DC4929, C02ZC122MD6N.
- [x] 3.2 Source casi correcto; solo faltaba el fix ROM 6-vs-8 (1.3). Parcheados PlatformIdentity.h
      + IOEthernetInterface.mm (pr-iokitd-rom-8byte-t2.patch, validado con git apply --check).
- [x] 3.3 Rebuild iokitd (390200) + restart -> verify ioreg IOPlatformSerialNumber=C02ZC122MD6N,
      IOPlatformUUID=C1DC4929-4DAC-4FA3-BB71-5319C78837A1 (sin DARLING-, sin host-derived 0FB8404E).

## FASE 4 — gameId / MatchStart a Vanguard (PARCIALMENTE OK)

- [x] 4.1 Diagnóstico vivo (sesión 19:44, partida actual GameID=1770770700): gameflow SÍ inicializa gameId
      (game args -GameID=1770770700) y Vanguard events FLUYEN: `MvgRA OK` (ts 4229), `MvgST OK` x7 (ts 4248-4250).
      El warning "Match started without gameId initialized" era de un launch ANTERIOR (ts 1961, match previo) ->
      INTERMITENTE, no universal. La partida actual reportó a Vanguard client-side OK.
- [x] 4.2 MvgST/MvgRA/MvgDC = API Vanguard client-side en LeagueClient (rcp-be-lol-vanguard). Retornan OK local.
      Endpoints LCU: /lol-vanguard/v1/mvg-rc (POST, 405 en GET), /lol-vanguard/v1/mvg-rt, /lol-vanguard/v1/rpc-task.
- [ ] 4.3 Monitor: ¿TODAS las partidas inicializan gameId? El fallo "without gameId" intermitente -> revisar
      path credentials:false que a veces no inicializa gameId. Logs de varias partidas para tasa de fallo.
- [ ] 4.4 [FASE R] Si intermitente persiste: patch gameflow para forzar inicialización de gameId en launch
      (independiente de credentials), como hizo el RC gate patch.

## FASE 5 — vgab: el system extension inexistente (ENDGAME, targets concretos)

- [x] 5.1 Diagnóstico: NO existe vgab (find *vgab*/*vanguard* en prefix = vacío; sin system extension).
      Consecuencias vivas:
      - RC (libRiotClientFoundation.dylib, MISMO dylib del gate): `vanguard: Failed getting installed version
        of Vanguard` (ERROR ts 61 + 3533). Query vanguardVersion falla -> RC cree que vgab NO instalado.
      - LCU /lol-vanguard/v1/session = VACÍO (sin sesión) -> LeagueClient `PLAYER_LACKS_VANGUARD_SESSION`,
        "Gameflow service found player to be lacking a vanguard session". Backend ve Mac sin sesión Vanguard.
      - MvgST/MvgRA retornan OK client-side pero SIN vgab backend real que reciba/reporte kernel telemetry.
- [x] 5.2 Targets de patch concretos:
      - RC: libRiotClientFoundation.dylib query vanguardVersion ("Failed getting installed version of Vanguard").
        Patch para retornar versión vgab fake (ej build number plausable) -> RC cree vgab instalado.
      - LCU LeagueClient: VanguardPlugin /lol-vanguard/v1/session handler (hoy vacío). Patch para retornar
        sesión JSON válida (session id, vgab version, estado active) -> PLAYER_LACKS_VANGUARD_SESSION resuelto.
      - /lol-vanguard/v1/config/enabled (hoy vacío) -> retornar enabled=true.
      - Mvg events (mvg-rc/mvg-rt POST) ya fluyen client-side; con sesión+version fake, backend los acepta.
- [x] 5.3 RE del schema VanguardSession (Riot::Client::Vanguard::Api::VanguardSession): campos extraídos
      de strings LeagueClient: `sessionId, machineId, buildNumber, productSessionId, appSessionId,
      gameSessionToken, expiresAt, session_id, vanguardStatus, sessionState` (+ InstallPaths de LolPatch,
      mClientSessionId/mRiotGamesApiSessionId/mRiotGamesApiMachineId/mGameSessionServiceSessionId).
      JSON a falsificar en /lol-vanguard/v1/session: {sessionId, machineId, buildNumber (int plausible
      vgab build), productSessionId, appSessionId, gameSessionToken, expiresAt (epoch ms futuro),
      vanguardStatus:"active", sessionState:...}. PLAYER_LACKS_VANGUARD_SESSION cuando session vacío.
- [ ] 5.4 [FASE R] Binary patch RC vanguardVersion + LCU session handler (como gate patch, offsets en
      libRiotClientFoundation.dylib + LeagueClient). O bien emular IPC vgab desde iokitd/darlingserver.
- [ ] 5.5 Verify: RC log sin "Failed getting installed version"; LCU /lol-vanguard/v1/session retorna sesión;
      sin PLAYER_LACKS_VANGUARD_SESSION; backend ve Mac con vgab activo.

## FASE 6 — Captura telemetry completa + diff contra Mac real (setup YA; capture Fase R)

- [x] 6.1 Endpoints identificados (strings binarios RC+LC): `ekg.riotgames.com/messages` (pipeline EKG
      principal de Riot), `data.riotgames.com`, `platform.riotgames.com`, `clientconfig.rpg.riotgames.com`,
      `openapi.rpg.riotgames.io`, + datadog (browser-intake-datadoghq.com) y sentry (o4.ingest.sentry.io,
      keys 819c51f9.../08d82087.../dc547093... de tracing sesiones previas). gaps-mailbox via riot-messaging-service.
- [x] 6.2 Script de captura listo: `tools/telemetry-capture.py` (addon mitmproxy que volcada cada
      request/response de los hosts telemetry a build/telemetry-capture/phase-r/ como JSON + manifest).
      mitmproxy NO instalado aún -> `pip install --user mitmproxy` en Fase R (sin root).
      Uso: SSLKEYLOGFILE + mitmdump --mode regular -s tools/telemetry-capture.py, y route del guest
      via HTTPS_PROXY=http://127.0.0.1:9000 (export en run-riot-client.sh o rewrite exec-guest).
- [ ] 6.3 [FASE R] Capture full-match con NVRAM+GPU+identity+VGAB arreglados: ioreg completo, environ guest,
      EKG messages body, datadog RUM payload, sentry event, /lol-vanguard/v1/session response, Mvg payloads.
- [ ] 6.4 Diff contra referencia Mac real (RC 143, macOS 14.7 23H124, MacBookPro16,1). Meta: paridad.
- [ ] 6.5 Auditar process-env + filesystem paths en payloads EKG/datadog/sentry: /home/tridoxx,
      /var/tmp/darling*, /Volumes/SystemRoot, USER=tridoxx, sockpath, desktop file, DARLING- serial. Cerrar fugas.
- [x] 6.6 Script master de volcado: `tools/capture-all.sh [RUN_DIR]` — vuelca a build/telemetry-capture/phase-r-<ts>/
      todo lo RELEVANTE al objetivo (no ruido): ioreg (IODTNVRAM, IOPlatformExpertDevice, IOAccelerator,
      IOGraphicsAccelerator, full.plist + host-nvram), environ de game/RC/LeagueClient/LeagueClientUx/
      darlingserver/supervisor, system_profiler+sysctl host y guest, plist/prop/smbios, endpoints LCU
      (vanguard session/config/mvg-rc/mvg-rt, gameflow, lobby, login, match-history), sentry events,
      logs LeagueClient+tracing JSON, logs RC, game logs (r3dlog/netlog/GameCrashes), crash dumps .ips/.crash.
      Verificado: corrida real 15M/69 archivos; ioreg capturado muestra el fix ROM (C02ZC122MD6N,
      C1DC4929, ROM 001ec213fd0a01fa). Paths ioreg/sysctl corregidos a ruta absoluta del prefijo
      (`darling exec $PREFIX/usr/sbin/...`, la que funciona; el guest /usr/sbin/ devuelve "not supported").
      Nota: LCU sale vacío si LeagueClient no está corriendo (sin lockfile); capturar con el juego abierto.

## FASE 7 — Auditoría fugas Linux residuales (repo YA)

- [x] 7.1 Grep fugas: /home/tridoxx aparece en environ del juego/RC vía: __mldr_sockpath
      (=$DPREFIX/.darlingserver.sock, lo setea mldr), MESA_SHADER_CACHE_DIR + __GL_SHADER_DISK_CACHE_PATH
      (cache_root=$HOME/.cache/darling-lol), RIOT_GUEST_HOME (=$DPREFIX/Users/tridoxx, export de
      runtime-paths.sh línea 17), XDG_DATA_DIRS (flatpak bajo /home), PWD=*** (cwd launcher),
      GIO_LAUNCHED_DESKTOP_FILE (=$HOME/Desktop/...), /Volumes/SystemRoot/home/tridoxx/darling-lol (PWD).
- [x] 7.2 exec-guest.py NO filtraba estos (no están en SESSION_PREFIXES/NAMES). GIO_ sí está pero
      el juego lo hereda del RC (lanzado por RC, no por exec-guest directo). Fix: reescritura de paths.
- [x] 7.3 FIXES APLICADOS (repo + build/runtime/tools sync, syntax OK, test rewrite pasa):
      - `tools/exec-guest.py`: nueva `rewrite_guest_paths()` — reescribe valores de env:
        guest_home->/Users/<u>, prefix->/, cache /home/<u>/.cache/darling-lol -> /var/tmp/darling-lol,
        socket -> /var/tmp/darlingserver.sock, /Volumes/SystemRoot<home> -> /Users/<u>,
        home residual -> /Users/<u>. Dropea RIOT_GUEST_HOME. Strip /home de XDG_DATA_DIRS.
        `main()` llama rewrite_guest_paths + os.chdir('/var/tmp') (cwd sin fuga).
        Test con env real: LEAKS=NINGUNO [OK]. __mldr_sockpath=/var/tmp/darlingserver.sock.
      - `tools/run-riot-client.sh`: cache_root default -> /var/tmp/darling-lol (no $HOME/.cache).
        + symlink `ln -sf "$prefix_dir/.darlingserver.sock" /var/tmp/darlingserver.sock` para que el
        guest conecte al socket real via path sin fuga. Symlink testeado OK.
      - Ambas copias (tools/ y build/runtime/tools/) sincronizadas. bash -n + python ast OK.
- [x] 7.4 [FASE R] Verify tras restart: environ del juego no tiene /home/tridoxx, /Volumes/SystemRoot,
      DARLING- ni .darling bajo prefijo host. __mldr_sockpath=/var/tmp/darlingserver.sock conecta OK.
      HECHO (commit 6c3bfea). Root cause: el rewrite de exec-guest.py (filter_host_environment +
      rewrite_guest_paths) estaba gateado tras RCLOL_FILTER_HOST_ENV=1 pero run-riot-client.sh NUNCA
      lo exportaba -> el guest heredaba el env host crudo. Fix: `export RCLOL_FILTER_HOST_ENV=1`.
      Bug secundario queallo al activarlo: rewrite_guest_paths reescribia DPREFIX -> '/' (replace
      generico prefix->/), y el loader darling hace stat(DPREFIX).st_uid vs uid real -> "You do not
      own the prefix directory" + abort. Fix: preservar DPREFIX como path host en rewrite_guest_paths
      (darling lo unsetenv() antes del guest). Verificado en vivo (mldr/RC environ post-restart):
      HOME=/Users/tridoxx, ANDROID_HOME=*** RIOT_GUEST_HOME dropeado, XDG_DATA_DIRS sin
      /home, PWD de guest, cache=/var/tmp/darling-lol. __mldr_sockpath=$prefix/.darlingserver.sock
      queda SOLO en /proc/mldr/environ (artefacto kernel del loader); mldr lo strip del envp del
      guest (mldr.c:504-525), asi que RC/game lo ve via getenv/NSProcessInfo SIN el path host.
      Residual /proc-only (no guest-visible): __mldr_sockpath + `_` (path del binario RC via
      /Volumes/SystemRoot) en /proc/mldr/environ. Endgame: 7.5.
- [ ] 7.5 (deeper, opcional) Relocalizar DPREFIX a symlink /var/tmp/darling -> /home/tridoxx/.darling
      para que TODOS los paths prefix-derived (socket, guest_home, logs) nazcan sin /home/tridoxx.
      Require cambiar DPREFIX en runtime-paths.sh + run-riot-client.sh + supervisor. Endgame clean.

---

## FASE R — Acciones que requieren reiniciar prefix/runtime (cuando usuario diga "ya se puede")

Orden: 1.3->1.4 (iokitd rebuild+restart), 2.4 (GPU verify), 3.3 (serial verify), 4.4 (MatchStart verify),
5.4 (vgab verify), 6.2->6.3 (proxy capture + full-match log). Todo con verificación post-acción.

---

## Estado actual resumen

- [OK] Gate patch RC: PATCHED (esi=be00000000). Approach gameplay funciona.
- [OK] NVRAM pr347 compilado: MLB/ROM/csr/SecureBootPolicy presentes.
- [LEAK] SystemUsername=tridoxx en NVRAM.
- [LEAK] IOPlatformSerialNumber=DARLING-A2CD5B08 (override plist no aplicado).
- [ANOMALÍA] GPU: dos 5500M (debería 5500M + UHD 630); sentry UNKNOWN+4MB vs sysprof 5500M+4GB.
- [LEAK] environ guest: /home/tridoxx, /Volumes/SystemRoot, USER=tridoxx, sockpath, desktop file.
- [MISSING] vgab system extension: no existe, cero telemetry.
- [MISSING] MatchStart/MatchEnd nunca a Vanguard (gameId no inicializa).
- [STRIKE] draxxdx tiene Advertencia UNSUPPORTED_THIRD_PARTY_TOOLS (penalties:[]).