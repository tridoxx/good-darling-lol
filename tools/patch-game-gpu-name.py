#!/usr/bin/env python3
"""Patch the League of Legends game engine (LeagueofLegends) so Sentry's
system.gpu.name / system.gpu.driver tags report the emulated GPU identity
instead of the hardcoded "UNKNOWN".

The r3d engine's Sentry telemetry (sentry.native 0.7.0) populates:
  - system.cpu.name   -> sysctl machdep.cpu.brand_string (real host CPU)
  - system.cpu.cores  -> host core count
  - system.cpu.memory -> host RAM
  - system.gpu.name   -> HARDCODED "UNKNOWN" (stub at 0x101446a70)
  - system.gpu.driver -> HARDCODED "UNKNOWN" (stub at 0x101446a80)

Both GPU stubs are 12-byte functions that just `lea rax, [rip+disp]` to the
"UNKNOWN" string at VMA 0x10221f15c and ret. On a real MacBookPro16,1 these
tags are also UNKNOWN (hardcoded for all Macs), but reporting the actual
emulated GPU identity ("AMD Radeon Pro 5500M", matching iokitd) removes the
UNKNOWN anomaly and keeps the whole telemetry fingerprint coherent.

Fix: write "AMD Radeon Pro 5500M\0" into the fat-binary padding gap between
the x86_64 slice and the arm64 slice (unused space, never loaded as code),
then repoint both stubs' lea disp32 at it.

The x64 slice is the one Darling runs; the arm64 slice is left untouched.

Usage:
    python3 tools/patch-game-gpu-name.py [--prefix ~/.darling]
"""
import argparse
import struct
from pathlib import Path

GAME_REL = (
    "Applications/League of Legends.app/Contents/LoL/"
    "Game/LeagueofLegends.app/Contents/MacOS/LeagueofLegends"
)

# Fat binary layout (verified against the shipped 16.24 binary):
#   arch0: x86_64  foff=0x4000   fsize=39241152 (0x2566000)
#   arch1: arm64   foff=0x2574000 fsize=36461136
X64_FOFF = 0x4000
X64_SIZE = 39241152
ARM64_FOFF = 0x2574000

# GPU getter stubs inside the x64 slice (VMA 0x100000000 + slice offset):
#   0x101446a70: system.gpu.name getter   (lea at slice off 0x1446a74)
#   0x101446a80: system.gpu.driver getter (lea at slice off 0x1446a84)
# Each: 55 | 48 89 e5 | 48 8d 05 <disp32> | 5d | c3
STUB_LEA_SLICE_OFFS = (0x1446A74, 0x1446A84)
ORIGINAL_TARGET_VMA = 0x10221F15C  # the "UNKNOWN" string

GPU_NAME = b"AMD Radeon Pro 5500M\x00"


def patch_file(path: Path) -> bool:
    fat = bytearray(path.read_bytes())

    # Sanity-check the fat layout.
    if struct.unpack(">I", fat[:4])[0] != 0xCAFEBABE:
        print(f"{path}: not a fat binary")
        return False
    nfat = struct.unpack(">I", fat[4:8])[0]
    off = 8
    x64_foff = x64_size = None
    for _ in range(nfat):
        cputype, _cpusub, foff, fsize, _align = struct.unpack(">IIIII", fat[off:off + 20])
        off += 20
        if cputype == 0x01000007:  # x86_64
            x64_foff, x64_size = foff, fsize
    if x64_foff is None:
        print(f"{path}: no x86_64 slice")
        return False
    x64_end = x64_foff + x64_size

    # Place the GPU string in the padding gap after the x64 slice.
    str_fat_off = x64_end
    str_vma = 0x100000000 + (str_fat_off - x64_foff)
    if str_fat_off + len(GPU_NAME) > ARM64_FOFF:
        print(f"{path}: no padding gap for the GPU string")
        return False
    fat[str_fat_off:str_fat_off + len(GPU_NAME)] = GPU_NAME

    patched = 0
    for slice_off in STUB_LEA_SLICE_OFFS:
        fat_off = x64_foff + slice_off
        cur = bytes(fat[fat_off:fat_off + 7])
        if cur[:3] != b"\x48\x8d\x05":
            print(f"{path}: unexpected stub bytes at {hex(fat_off)}: {cur.hex()}")
            return False
        disp_old = struct.unpack("<i", cur[3:7])[0]
        insn_vma = 0x100000000 + slice_off
        if insn_vma + 7 + disp_old != ORIGINAL_TARGET_VMA:
            # Already patched or unexpected target; repoint anyway if it's
            # a lea to the old UNKNOWN string, else report.
            print(f"{path}: stub @{hex(insn_vma)} targets {hex(insn_vma + 7 + disp_old)}")
        disp_new = str_vma - (insn_vma + 7)
        fat[fat_off:fat_off + 7] = b"\x48\x8d\x05" + struct.pack("<i", disp_new)
        patched += 1

    # Atomic-ish write: temp + rename so a running game keeps its old inode.
    tmp = path.with_suffix(".new")
    tmp.write_bytes(bytes(fat))
    tmp.chmod(0o755)
    tmp.replace(path)
    print(f"{path}: patched {patched} GPU stubs -> '{GPU_NAME.decode().strip()}' "
          f"(string at VMA {hex(str_vma)})")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", type=Path, default=Path("~/.darling"))
    args = parser.parse_args()
    game = args.prefix.expanduser() / GAME_REL
    if not game.exists():
        print(f"not found: {game}")
        return 1
    bak = game.with_name(game.name + ".orig.bak")
    if not bak.exists():
        bak.write_bytes(game.read_bytes())
        print(f"backup: {bak}")
    return 0 if patch_file(game) else 1


if __name__ == "__main__":
    raise SystemExit(main())