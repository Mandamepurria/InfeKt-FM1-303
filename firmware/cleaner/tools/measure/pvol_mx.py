# SPDX-License-Identifier: GPL-3.0-only
"""pvol_mx.py: the patch volume (A 91) moved by the matrix (destination 1 VOLUME), the static value 0 included
(docs/user-patches-2026-12.md, "drpBomb"). Every engine is rendered as a black box (mlab.render; 'ref': MLAB_REFENG).

  pvol_mx.py ENGINE ...      (default: ref and mlab.CLN)
      the init patch (INIT=FILE, default MLAB_REF's data/init_patch.raw), matrix slot 1 (A 192-194) source VELOCITY
      (24) -> VOLUME (1) at amount AMT, the patch volume PV, key 60 held 1 s at velocity VEL; the level (dB, both
      channels' power) of 0.2-0.9 s. Printed the reference's level and each other engine's difference.
      PVS, AMTS, VELS: the values swept (defaults below)."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

PVS = [int(a) for a in os.environ.get('PVS', '0,1,8,32,64,100').split(',')]
AMTS = [int(a) for a in os.environ.get('AMTS', '64,72,96,127,32').split(',')]
VELS = [int(a) for a in os.environ.get('VELS', '127,64').split(',')]


def eng(a):
    return os.environ['MLAB_REFENG'] if a == 'ref' else a


def init():
    f = os.environ.get('INIT') or os.path.join(mlab.REF, 'data', 'init_patch.raw')
    return bytearray(open(f, 'rb').read())


def level(exe, pv, amt, vel):
    p = init()
    p[91] = pv
    p[192], p[193], p[194] = 24, 1, amt
    x = mlab.render(exe, p, [('on', 60, vel), ('run', mlab.units(1.0)), ('off', 60), ('run', 4)])
    a, b = int(0.2 * mlab.FS), int(0.9 * mlab.FS)
    return 10 * np.log10(np.mean(x[a:b] ** 2) + 1e-20)


if __name__ == '__main__':
    engs = [eng(a) for a in (sys.argv[1:] or ['ref', mlab.CLN])]
    cases = [(pv, a, v) for v in VELS for a in AMTS for pv in PVS]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        L = [list(ex.map(lambda c: level(e, *c), cases)) for e in engs]
    print('vel amt  pv   ref dB  ' + '  '.join('d%d' % i for i in range(1, len(engs))))
    for i, (pv, a, v) in enumerate(cases):
        print('%3d %3d %3d  %7.1f  ' % (v, a, pv, L[0][i]) + '  '.join('%+6.1f' % (L[j][i] - L[0][i]) for j in range(1, len(engs))))
