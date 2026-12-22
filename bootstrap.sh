#!/usr/bin/env bash
# bootstrap.sh — one-shot setup for running League of Legends under Darling.
# On any Linux machine with Darling installed: clone the repo, run this, done.
#
# What it does:
#   1. Builds iokitd with the GPU identity fix (AMD Radeon Pro 5500M / 4GB).
#   2. Configures the T2 MacBookPro16,1 platform identity.
#   3. Patches LeagueClient to fix the null-write crash at init.
#   4. Sets up Vulkan ICD from the host GPU (nvidia/amd/intel/swiftshader fallback).
#   5. The session-supervisor handles env filtering + gate patching automatically.
#
# Usage:
#   git clone https://github.com/tridoxx/good-darling-lol
#   cd good-darling-lol
#   ./bootstrap.sh
#   ./tools/run-riot-client.sh
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
PREFIX="${DPREFIX:-$HOME/.darling}"
DARLING_SRC="$REPO_DIR/build/darling-src"
DARLING_BUILD="$DARLING_SRC/build"

log() { printf '\033[1;32m[bootstrap]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[bootstrap]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[bootstrap]\033[0m %s\n' "$*" >&2; exit 1; }

# --- 0. Preflight ---
command -v darling >/dev/null 2>&1 || die "darling not found in PATH. Install Darling first."
[ -d "$DARLING_SRC" ] || die "darling source not found at $DARLING_SRC. Run build setup first."
[ -d "$PREFIX" ] || die "Darling prefix not found at $PREFIX."

log "repo: $REPO_DIR"
log "prefix: $PREFIX"
log "darling: $(command -v darling)"

# --- 1. Build iokitd with GPU identity fix ---
log "building iokitd (GPU identity fix: AMD Radeon Pro 5500M / 4GB)..."
if [ -f "$DARLING_BUILD/build.ninja" ]; then
    cmake --build "$DARLING_BUILD" --target iokitd --parallel "$(nproc)" 2>&1 | tail -5
elif [ -f "$DARLING_BUILD/Makefile" ]; then
    make -C "$DARLING_BUILD" iokitd -j"$(nproc)" 2>&1 | tail -5
else
    warn "no build system found in $DARLING_BUILD, skipping iokitd build"
fi

# Install iokitd to prefix + runtime
IOKITD_SRC=$(find "$DARLING_BUILD" -name iokitd -type f 2>/dev/null | head -1)
if [ -n "$IOKITD_SRC" ]; then
    install -m 0755 "$IOKITD_SRC" "$PREFIX/usr/sbin/iokitd"
    RT_IODIR=$(darling config prefix 2>/dev/null)/usr/sbin
    [ -d "$RT_IODIR" ] && install -m 0755 "$IOKITD_SRC" "$RT_IODIR/iokitd"
    log "iokitd installed: $(ls -la "$PREFIX/usr/sbin/iokitd" | awk '{print $5, $6, $7, $8}')"
else
    warn "iokitd binary not found in build, using existing"
fi

# --- 2. Platform identity (T2 MacBookPro16,1) ---
PLATFORM_SCRIPT="$REPO_DIR/tools/configure-darling-platform.py"
if [ -f "$PLATFORM_SCRIPT" ]; then
    log "configuring T2 MacBookPro16,1 platform identity..."
    python3 "$PLATFORM_SCRIPT" --prefix "$PREFIX" 2>&1 | tail -3
    log "platform identity configured"
else
    warn "configure-darling-platform.py not found, skipping"
fi

# --- 3. Patch LeagueClient null-write + game engine GPU name ---
LC_PATCH="$REPO_DIR/tools/patch-leagueclient-nullwrite.py"
if [ -f "$LC_PATCH" ]; then
    log "patching LeagueClient null-write crash..."
    python3 "$LC_PATCH" --prefix "$PREFIX"
else
    warn "patch-leagueclient-nullwrite.py not found, skipping"
fi

GAME_PATCH="$REPO_DIR/tools/patch-game-gpu-name.py"
if [ -f "$GAME_PATCH" ]; then
    log "patching game engine GPU name (Sentry system.gpu.name UNKNOWN -> AMD Radeon Pro 5500M)..."
    python3 "$GAME_PATCH" --prefix "$PREFIX"
else
    warn "patch-game-gpu-name.py not found, skipping"
fi

# --- 4. Vulkan ICD setup ---
log "setting up Vulkan ICD..."
VULKAN_ICD_DIR="$PREFIX/usr/share/vulkan/icd.d"
mkdir -p "$VULKAN_ICD_DIR"

# Detect host GPU and copy appropriate ICD
HOST_ICD_DIR="/usr/share/vulkan/icd.d"
if [ -d "$HOST_ICD_DIR" ]; then
    # Prefer nvidia, then radeon/amdgpu, then intel, fallback to swiftshader
    for icd in nvidia_icd.json radeon_icd.json intel_icd.json lvp_icd.json; do
        if [ -f "$HOST_ICD_DIR/$icd" ]; then
            cp "$HOST_ICD_DIR/$icd" "$VULKAN_ICD_DIR/"
            log "installed Vulkan ICD: $icd"
            # Also copy the ICD library if it's a .so
            ICD_LIB=$(python3 -c "import json; print(json.load(open('$HOST_ICD_DIR/$icd'))['ICD']['library_path'])" 2>/dev/null)
            if [ -n "$ICD_LIB" ]; then
                ICD_SO=$(find /usr/lib -name "$ICD_LIB" 2>/dev/null | head -1)
                [ -n "$ICD_SO" ] && cp -n "$ICD_SO" "$PREFIX/usr/lib/" 2>/dev/null
            fi
            break
        fi
    done
fi

# Copy Vulkan layers (validation, nvidia, mesa)
VULKAN_LAYER_DIR="$PREFIX/usr/share/vulkan/implicit_layer.d"
mkdir -p "$VULKAN_LAYER_DIR"
for layer_dir in /usr/share/vulkan/implicit_layer.d /usr/share/vulkan/explicit_layer.d; do
    [ -d "$layer_dir" ] && cp -n "$layer_dir"/*.json "$VULKAN_LAYER_DIR/" 2>/dev/null
done

# Set VK env vars in the Darling profile so all guest processes see them
PROFILE="$PREFIX/etc/darling/env"
mkdir -p "$(dirname "$PROFILE")"
cat >> "$PROFILE" << 'ENVEOF'
# Vulkan: point guest at host ICDs + layers (bootstrap.sh)
VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json:/usr/share/vulkan/icd.d/radeon_icd.json
VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json
VK_LAYER_PATH=/usr/share/vulkan/implicit_layer.d:/usr/share/vulkan/explicit_layer.d
VK_ADD_LAYER_PATH=/usr/share/vulkan/implicit_layer.d
ENVEOF
log "Vulkan ICD + layers configured in $PROFILE"

# --- 5. Summary ---
log ""
log "=== Bootstrap complete ==="
log "Next steps:"
log "  1. Start the Riot Client:  ./tools/run-riot-client.sh"
log "  2. Sign in with your Riot account"
log "  3. Launch League of Legends from the RC UI (Play button)"
log ""
log "The session-supervisor automatically:"
log "  - Filters host env vars (RCLOL_FILTER_HOST_ENV=1)"
log "  - Re-applies the Vanguard gate patch on every RC restart"
log "  - Keeps the Darling runtime in sync"