#!/usr/bin/env python3
"""Re-apply the Riot Client Vanguard gate patch to a running client.

The Riot Client restores its own libRiotClientFoundation.dylib on every
launch, so a disk patch is gone after a restart or self-update. This tool
finds the running RiotClientServices process, locates the x86_64 slice of
the fat dylib in its address space, and rewrites the two gate instructions
in memory:

  gate function at slice+0x127c670 (file offset 0x1280670 in the fat):
    +0x44: be 03 00 00 00  ->  be 00 00 00 00   (mov $0,%esi)
    +0x29: 48 8d 05 ab 25 70 00 48 89 45 90     (lea string; mov ptr)
        -> 48 c7 45 90 00 00 00 00 90 90 90     (movq $0,-0x70(%rbp); nops)

The patch survives only for the lifetime of the process. Run it after the
client is up; the supervisor calls it on every poll so a self-restart is
re-patched automatically.

Usage:
    python3 riot-gate-patcher.py [--prefix ~/.darling] [--once]
"""
import argparse
import os
import re
import struct
import sys
import time
from pathlib import Path

DYLIB_NAME = 'libRiotClientFoundation.dylib'
CLIENT_NAME = 'RiotClientServices'
# x86_64 slice starts at file offset 0x4000 inside the fat binary.
SLICE_OFF = 0x4000
GATE_SLICE_OFF = 0x127C670
GATE_FILE_OFF = SLICE_OFF + GATE_SLICE_OFF  # 0x1280670

# Original bytes we expect at the gate, to avoid patching a wrong function.
EXPECT_ESI = bytes.fromhex('be03000000')
EXPECT_STR = bytes.fromhex('488d05ab25700048894590')
PATCH_ESI = bytes.fromhex('be00000000')
PATCH_STR = bytes.fromhex('48c7459000000000') + b'\x90\x90\x90'


def log(msg, out=sys.stdout):
    try:
        print('riot-gate-patcher: %s' % msg, file=out, flush=True)
    except (OSError, ValueError):
        pass


def find_client_pids(proc_root=Path('/proc')):
    """PIDs of running RiotClientServices processes."""
    pids = []
    for proc in proc_root.iterdir():
        if not proc.name.isdigit():
            continue
        try:
            raw = (proc / 'cmdline').read_bytes()
        except OSError:
            continue
        parts = [os.path.basename(p.decode(errors='replace'))
                 for p in raw.split(b'\0') if p]
        if parts and parts[0] == CLIENT_NAME:
            pids.append(int(proc.name))
    return pids


def dylib_exec_mapping(pid, proc_root=Path('/proc')):
    """(base, file_offset) of the r-xp mapping of the fat dylib, or None."""
    try:
        maps = (proc_root / str(pid) / 'maps').read_text()
    except OSError:
        return None
    for line in maps.splitlines():
        if DYLIB_NAME not in line:
            continue
        fields = line.split()
        if len(fields) < 5 or 'x' not in fields[1]:
            continue
        base = int(fields[0].split('-')[0], 16)
        foff = int(fields[2], 16)
        return base, foff
    return None


def patch_pid(pid, proc_root=Path('/proc'), out=sys.stdout):
    """Patch one client process in memory. Returns True when patched now."""
    mapping = dylib_exec_mapping(pid, proc_root)
    if mapping is None:
        return False
    base, foff = mapping
    # vaddr of the gate: mapping base corresponds to file offset foff.
    gate_v = base + (GATE_FILE_OFF - foff)
    esi_v = gate_v + 0x44
    str_v = gate_v + 0x29
    try:
        mem = open(proc_root / str(pid) / 'mem', 'r+b')
    except OSError:
        return False
    try:
        mem.seek(esi_v)
        cur_esi = mem.read(5)
        mem.seek(str_v)
        cur_str = mem.read(11)
        if cur_esi == PATCH_ESI and cur_str == PATCH_STR:
            return True  # already patched
        if cur_esi != EXPECT_ESI or cur_str != EXPECT_STR:
            log('pid %d: unexpected gate bytes (esi=%s str=%s); not patching'
                % (pid, cur_esi.hex(), cur_str.hex()), out)
            return False
        mem.seek(esi_v)
        mem.write(PATCH_ESI)
        mem.seek(str_v)
        mem.write(PATCH_STR)
        mem.seek(esi_v)
        v_esi = mem.read(5)
        mem.seek(str_v)
        v_str = mem.read(11)
        ok = v_esi == PATCH_ESI and v_str == PATCH_STR
        log('pid %d: gate patched (esi=%s str=%s)' % (pid, v_esi.hex(), v_str.hex()), out)
        return ok
    except OSError as error:
        log('pid %d: /proc/mem write failed: %s' % (pid, error), out)
        return False
    finally:
        mem.close()


def patch_all(prefix=None, proc_root=Path('/proc'), out=sys.stdout):
    """Patch every running client; return the number patched."""
    patched = 0
    for pid in find_client_pids(proc_root):
        if patch_pid(pid, proc_root, out):
            patched += 1
    return patched


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=('Re-apply the Riot Client Vanguard gate patch to a '
                     'running client.'))
    parser.add_argument('--prefix', type=Path, default=Path('~/.darling'))
    parser.add_argument('--once', action='store_true',
                        help='patch once and exit instead of polling')
    parser.add_argument('--interval', type=float, default=5.0,
                        help='seconds between polls in watch mode')
    args = parser.parse_args(argv)
    if args.once:
        n = patch_all(out=sys.stderr)
        return 0 if n else 1
    # Watch mode: keep re-patching as clients come and go (self-restarts).
    while True:
        patch_all()
        time.sleep(args.interval)


if __name__ == '__main__':
    sys.exit(main())