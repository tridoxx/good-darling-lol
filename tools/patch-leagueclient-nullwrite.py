#!/usr/bin/env python3
"""Patch LeagueClient to fix the null-write crash at init.

The game's init function at slice+0x1256910 (VMA 0x100656910) calls
0x1000e5100('LCE-CA900FE5','') + 0x1000d6d50, then writes the result
to absolute address 0x0 (movl %eax, 0x0 = 89 04 25 00 00 00 00).

Under Darling the PIE base is 0x100000000 and address 0x0 is unmapped,
causing SIGSEGV (addr=0x0, rip=0x100656B40).

Fix: redirect the write to a stack local (-0x250(%rbp)) which is always
mapped. New instruction: movl %eax, -0x250(%rbp) = 89 85 b0 fd ff ff 90
(6 bytes + 1 nop = 7 bytes, same size as original).

Usage:
    python3 tools/patch-leagueclient-nullwrite.py [--prefix ~/.darling]
"""
import argparse
import struct
from pathlib import Path

LEAGUECLIENT_REL = (
    "Applications/League of Legends.app/Contents/LoL/"
    "LeagueClient.app/Contents/MacOS/LeagueClient"
)
CRASH_VMA = 0x100656B40
X64_SLICE_FOFF = 0x4000  # x86_64 slice starts at file offset 0x4000 in the fat
# VMA 0x100656B40 -> offset within x64 slice = 0x656B40 (PIE base 0x100000000)
CRASH_SLICE_OFF = CRASH_VMA - 0x100000000
# Fat file offset of the crash instruction
CRASH_FAT_OFF = X64_SLICE_FOFF + CRASH_SLICE_OFF

# Original bytes: movl %eax, 0x0
ORIGINAL = bytes.fromhex("89042500000000")
# Patched: movl %eax, -0x250(%rbp); nop
PATCHED = bytes.fromhex("8985b0fdffff90")


def patch_file(path: Path) -> bool:
    data = bytearray(path.read_bytes())
    if data[CRASH_FAT_OFF:CRASH_FAT_OFF + 7] == PATCHED:
        print(f"{path}: already patched")
        return True
    if data[CRASH_FAT_OFF:CRASH_FAT_OFF + 7] != ORIGINAL:
        print(f"{path}: unexpected bytes at crash offset "
              f"{hex(CRASH_FAT_OFF)}: {data[CRASH_FAT_OFF:CRASH_FAT_OFF+7].hex()}")
        return False
    data[CRASH_FAT_OFF:CRASH_FAT_OFF + 7] = PATCHED
    path.write_bytes(bytes(data))
    print(f"{path}: patched ({ORIGINAL.hex()} -> {PATCHED.hex()})")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", type=Path, default=Path("~/.darling"))
    args = parser.parse_args()
    lc = args.prefix.expanduser() / LEAGUECLIENT_REL
    if not lc.exists():
        print(f"not found: {lc}")
        return 1
    # Backup
    bak = lc.with_suffix(".orig.bak")
    if not bak.exists():
        bak.write_bytes(lc.read_bytes())
        print(f"backup: {bak}")
    return 0 if patch_file(lc) else 1


if __name__ == "__main__":
    raise SystemExit(main())