# LeagueClientUx shop rendering: known CEF/IOSurface limitations

Date: 2026-12-27. Scope: the Riot Client / League client shop (CEF browser
view), not the Metal game window.

## Symptom (user-reported)

The LeagueClientUx shop renders with delay and jumping, and sometimes goes
transparent so the launcher background shows through. The Metal game window
does not show these defects.

## Mechanism

The shop is a Chromium (CEF) tree presented through Darling's CoreAnimation
path, not Metal:

- `QuartzCore/CALayerContext.m` composites non-Metal layer trees from cached
  IOSurface textures. The comment there is explicit: "CPU readback already
  presents non-Metal trees remotely. Locally compositing their cached textures
  can leave a frozen child over the client." A stale or partially updated
  cached texture is what produces the lag/jumping; the flattened full-window
  surface is uploaded and presented again instead of being composited in place.
- `hasFullWindowSurface()` only recognises a layer whose IOSurface contents
  match the layer size exactly; anything else falls back to the frozen-child
  path.
- The transparency flash is the first-frame gap: `AppKit/X11.backend/X11Window.m`
  makes translucent windows clear (not black) until the first frame, so before
  CEF paints its first surface the window shows what is behind it.

The Metal game window takes the `hasMetalLayer()` branch and always prepares
its drawables, which is why it is unaffected.

## Available knobs (source today)

- `DARLING_CA_SKIP_LOCAL_IOSURFACE_RENDER=1` — skip local compositing of
  non-Metal trees entirely (`skipLocalRender()`), forcing the remote/CPU
  readback presentation. Combined with `RCLOL_GPU_DIRECT_PRESENT`, it only
  applies when a full-window surface exists.
- `DARLING_CA_LOCAL_RENDER_TRACE=1` — stderr trace of CA local surface
  frames/sizes, up to 24 lines, for diagnosing which layers take which path.

## Status

The installed runtime (`/usr/local/bin/darlingserver`, checked 2026-12-27)
does not contain these strings yet: the source has them, the build does not.
Picking them up needs a runtime rebuild (the small AppKit/X11 update path in
`docs/TROUBLESHOOTING.md`, `build-riot-appkit-runtime.py` /
`build-riot-x11-runtime.py`), not just an env change. There is no trivial
no-rebuild fix: the frozen-child compositing and the first-frame transparency
are both in compiled Darling code.

Until then the shop defects are a known limitation of the CEF/IOSurface
compositing path under Darling, not a League client bug and not something the
launcher flags can fix.