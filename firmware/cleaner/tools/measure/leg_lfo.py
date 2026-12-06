# SPDX-License-Identifier: GPL-3.0-only
"""leg_lfo.py ENGINE ...: a legato note and LFO 1 in envelope mode or key-triggered (docs/user-patches-2026-12.md,
"dropIT"), every engine rendered as a black box ('ref' = MLAB_REFENG). The init patch (INIT=FILE), osc 1 a saw, LFO 1 a
saw (A 68 = 2) at rate 40 on osc 1's pitch (A 74 = 112), key mode A 94 = 1-4; variants: envelope mode (A 69 = 1, no
trigger), trigger (A 73 = 1, no envelope mode), neither. Key 55 held 1 s, key 60 on, key 55 off 0.1 s later, key 60
held 2 s: osc 1's frequency (the strongest line above 20 Hz, 4,096-frame windows) at 0.3, 0.9, 1.05, 1.1, 1.3, 1.6 s.
In the reference the pitch sweep starts again at the legato note in key modes 1 and 2 (envelope mode or trigger), and
goes on in 3 and 4."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

TS = (0.3, 0.9, 1.05, 1.1, 1.3, 1.6)


def init():
    f = os.environ.get('INIT') or os.path.join(mlab.REF, 'data', 'init_patch.raw')
    return bytearray(open(f, 'rb').read())


def track(e, km, env, trig):
    p = init(); p[17] = 64; p[67] = 40; p[68] = 2; p[74] = 112; p[94] = km; p[69] = env; p[73] = trig
    ev = [('on', 55, 100), ('run', mlab.units(1.0)), ('on', 60, 100), ('run', mlab.units(.1)), ('off', 55),
          ('run', mlab.units(2)), ('off', 60), ('run', 10)]
    x = mlab.render(e, p, ev).sum(1)
    out = []
    for t in TS:
        s = x[int(t * mlab.FS):int(t * mlab.FS) + 4096]
        S = np.abs(np.fft.rfft(s * np.hanning(len(s)), 8 * 4096)); f = np.fft.rfftfreq(8 * 4096, 1 / mlab.FS)
        out.append(f[np.argmax(S * (f > 20))])
    return out


if __name__ == '__main__':
    engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in (sys.argv[1:] or ['ref', mlab.CLN])]
    cases = [(km, env, trig) for km in (1, 2, 3, 4) for env, trig in ((1, 0), (0, 1), (0, 0))]
    jobs = [(e, c) for c in cases for e in engs]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        R = list(ex.map(lambda j: track(j[0], *j[1]), jobs))
    print('key mode, env, trig: Hz at ' + ' '.join('%.2f' % t for t in TS) + ' s, per engine')
    for i, c in enumerate(cases):
        print('km %d env %d trig %d  ' % c + ' | '.join(' '.join('%5.0f' % v for v in R[i * len(engs) + j])
                                                       for j in range(len(engs))), flush=True)
