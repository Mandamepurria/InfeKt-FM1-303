#!/usr/bin/env python3
"""fpe_syms.py ELF FPE_LOG: the emulator's FM1_FPE lines (fm1-emu-fpe.patch) with each PC's function and offset, in
the order first seen. The ELF's symbols are read with the toolchain's nm ($JIELI_TOOLCHAIN/pi32v2/bin/nm)."""
import bisect
import os
import re
import subprocess
import sys


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    nm = os.path.join(os.environ.get('JIELI_TOOLCHAIN', os.path.expanduser('~/.jieli/toolchain')), 'pi32v2/bin/nm')
    syms = []
    for line in subprocess.run([nm, '-n', sys.argv[1]], capture_output=True, text=True).stdout.splitlines():
        f = line.split()
        if len(f) == 3 and f[1] in 'tT' and not f[2].startswith('.'):
            syms.append((int(f[0], 16), f[2]))
    syms.sort()
    addrs = [a for a, _ in syms]
    for line in open(sys.argv[2], errors='replace'):
        m = re.search(r'FPE (c\d) next_pc=([0-9a-f]+) op=(\S+) subnormal:\s*(.*?) a=', line)
        if not m:
            continue
        pc = int(m.group(2), 16)
        i = bisect.bisect_right(addrs, pc - 2) - 1
        name, off = (syms[i][1], pc - syms[i][0]) if i >= 0 else ('?', 0)
        print('%s %08x %s+%#x op %s subnormal: %s' % (m.group(1), pc, name, off, m.group(3), m.group(4)))


if __name__ == '__main__':
    main()
