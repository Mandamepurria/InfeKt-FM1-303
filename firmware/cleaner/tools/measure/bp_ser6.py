# SPDX-License-Identifier: GPL-3.0-only
"""bp_ser6.py ENGINE ...: filter 1 as a band pass (A 51 = 2) in the routings serial 4 and serial 6 (A 53 = 0 / 1), its
level per resonance (A 42), every engine rendered as a black box ('ref' = MLAB_REFENG; docs/user-patches-2026-12.md,
bank D "Boingy"). The init patch (INIT=FILE), a saw, filter 2 open (cutoff 2 127, unlinked), cutoff CUTS (default 15,
40, 80), keys KEYS (48, 60), resonance RES (default 0-127 in steps of 4, and 102-114 by 2): the level of 0.2-0.9 s of a
held note (dB). Printed per resonance the reference's level (serial 6) and each engine's difference, for serial 6 and
serial 4, the cutoffs and keys averaged (and their spread)."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab


def init():
    f = os.environ.get('INIT') or os.path.join(mlab.REF, 'data', 'init_patch.raw')
    return bytearray(open(f, 'rb').read())


CUTS = [int(a) for a in os.environ.get('CUTS', '15,40,80').split(',')]
KEYS = [int(a) for a in os.environ.get('KEYS', '48,60').split(',')]
RES = [int(a) for a in os.environ['RES'].split(',')] if os.environ.get('RES') else sorted(set(list(range(0, 128, 4)) + list(range(102, 115, 2)) + [127]))


def level(e, rt, r, c, k):
    p = init(); p[51] = 2; p[53] = rt; p[42] = r; p[40] = c; p[41] = 127; p[160] = 0
    x = mlab.render(e, p, [('on', k, 100), ('run', mlab.units(1)), ('off', k), ('run', 4)])
    return 10 * np.log10(np.mean(x[int(.2 * mlab.FS):int(.9 * mlab.FS)] ** 2) + 1e-20)


if __name__ == '__main__':
    engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in (sys.argv[1:] or ['ref', mlab.CLN])]
    cases = [(rt, r, c, k) for rt in (1, 0) for r in RES for c in CUTS for k in KEYS]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        L = np.array([list(ex.map(lambda q: level(e, *q), cases)) for e in engs])
    n = len(CUTS) * len(KEYS)
    print('res  ser6: ref dB, engines - ref (mean, spread)      | ser4: engines - ref')
    for i, r in enumerate(RES):
        row = []
        for rt in (0, 1):
            a = (rt * len(RES) + i) * n
            d = L[1:, a:a + n] - L[0, a:a + n]
            row.append(('%6.1f  ' % L[0, a:a + n].mean() if rt == 0 else '') + '  '.join('%+5.1f (%.1f)' % (x.mean(), x.max() - x.min()) for x in d))
        print('%3d  %s  |  %s' % (r, row[0], row[1]), flush=True)
