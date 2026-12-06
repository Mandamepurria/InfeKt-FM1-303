#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# (1.19.37) gen_pl_sort.py HOST_BINARY [APP_C]: app.c's PL_ORD (the parameters' lists in alphabetical order) written
# again from the names the host simulator shows (hostcmd.c "plcodes": the USER knobs' list, PLAY mode's parameters and
# the shimmer's values, codes as stored). The order: hs_key below, the same rule as hostcmd.c hs_cmp (host check
# "plsort"). The shimmer's codes (0xF0 + n) are kept under HYB_SHIMMER (a build without it has none). Build the
# simulator from a shimmer build (mk.sh mble or mble-lent), run this, build again, run plsort: "ok".
# --check: only say whether the table in APP_C is already the one this would write (exit 1 if not)
import os
import re
import subprocess
import sys
import tempfile

UB_XC = 0xF0


def hs_cls(c):
    return 0 if c == ' ' else 2 if c.isdigit() else 3 if c.isascii() and c.isalpha() else 1


def hs_key(name):
    """A sign at the start skipped; case ignored; a run of digits its number; space < other signs < digits < letters;
    equal so far: the shorter first, then the bytes as they are."""
    s = name
    while s and hs_cls(s[0]) < 2:
        s = s[1:]
    key = []
    for m in re.finditer(r'\d+|.', s):
        t = m.group(0)
        c = hs_cls(t[0])
        key.append((c, int(t)) if c == 2 else (c, ord(t.lower()) if c == 3 else ord(t)))
    return (key, [ord(ch) for ch in name])


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    check = '--check' in sys.argv
    host = args[0]
    app = args[1] if len(args) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../../fm1/app.c')
    with tempfile.TemporaryDirectory() as d:
        scr = os.path.join(d, 'plcodes.txt')
        with open(scr, 'w') as f:
            f.write('wait 1500\nplcodes\n')
        out = subprocess.run([host, scr, d], capture_output=True, text=True).stdout
    rows = []
    for ln in out.splitlines():
        m = re.match(r'\s+plcodes (\d+) (.*)$', ln)
        if m:
            rows.append((int(m.group(1)), m.group(2)))
    if not rows:
        sys.exit('no plcodes lines from ' + host)
    codes = [c for c, _ in rows]
    if len(set(codes)) != len(codes):
        sys.exit('a code twice')
    rows.sort(key=lambda r: hs_key(r[1]))
    lines = ['static const uint8_t PL_ORD[] = {   /* %d: %d parameters, %d of the shimmer */'
             % (len(rows), sum(c < UB_XC for c in codes), sum(c >= UB_XC for c in codes))]
    shim = False
    for c, n in rows:
        x = c >= UB_XC
        if x != shim:
            lines.append('#ifdef HYB_SHIMMER' if x else '#endif')
            shim = x
        v = 'UB_XC + %du' % (c - UB_XC) if x else '%du' % c
        lines.append('    %-14s /* %s */' % (v + ',', n))
    if shim:
        lines.append('#endif')
    lines.append('};')
    src = open(app).read()
    a = src.index('/* PL_ORD BEGIN */\n') + len('/* PL_ORD BEGIN */\n')
    b = src.index('/* PL_ORD END */')
    new = src[:a] + '\n'.join(lines) + '\n' + src[b:]
    if check:
        print('PL_ORD up to date' if new == src else 'PL_ORD differs')
        sys.exit(0 if new == src else 1)
    with open(app, 'w') as f:
        f.write(new)
    print('PL_ORD: %d entries written to %s' % (len(rows), app))


if __name__ == '__main__':
    main()
