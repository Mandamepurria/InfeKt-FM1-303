# SPDX-License-Identifier: GPL-3.0-only
"""env_decay.py PATCH.raw [ENGINE ...]: the amp envelope's long decay, rendered on each ENGINE as a black box (default: the
reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN). decomp.py's bare patch, osc 1 alone (balance 0, sub
off), amp attack 0, sustain 0; E4 velocity 100 held 8 s. The level (RMS per 0.25 s, both channels) fitted with a
straight line in dB over 1-7.5 s (or until 60 dB under the start): the slope in dB/s and the T60 it implies, per decay
value (sustain time 64), and at decay 127 per sustain time and at keys 36 / 84 and velocity 40; the release the same way (sustain 127, the key released
after 1 s, the fit over 2-8.5 s)."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab, decomp

AE_A, AE_D, AE_S, AE_ST, AE_R = 59, 60, 61, 62, 63
EV = [('on', 64, 100), ('run', mlab.units(8.0))]
EVR = [('on', 64, 100), ('run', mlab.units(1.0)), ('off', 64), ('run', mlab.units(8.0))]


def slope(x, t0=1.0, t1=7.5):
    n = int(0.25 * mlab.FS)
    L = np.array([10 * np.log10(np.mean(x[i * n:(i + 1) * n] ** 2) + 1e-30) for i in range(len(x) // n)])
    t = np.arange(len(L)) * 0.25 + 0.125
    m = (t > t0) & (t < t1) & (L > L[int(t0 * 4)] - 60)
    a, b = np.polyfit(t[m], L[m], 1)
    return a, np.max(np.abs(L[m] - (a * t[m] + b)))


def main():
    pat = bytearray(open(sys.argv[1], 'rb').read())
    engs = sys.argv[2:] or [os.environ['MLAB_REFENG'], mlab.CLN]
    base = decomp.bare(bytearray(pat)); base[33] = 0; base[34] = 0
    base[AE_A] = 0; base[AE_S] = 0
    cases = [('dec %d st 64' % d, d, 64) for d in (80, 96, 104, 108, 112, 114, 116, 118, 120, 122, 124, 126, 127)]
    cases += [('dec 127 st %d' % s, 127, s) for s in (0, 44, 100)]
    cases += [('rel %d' % r, -r, 64) for r in (96, 112, 116, 120, 124, 127)]
    cases += [('dec 127 key %d vel %d' % kv, 127, 64, kv) for kv in ((36, 100), (84, 100), (64, 40))]
    def job(j):
        e, c = j
        d, s = c[1], c[2]
        p = bytearray(base); p[AE_ST] = s
        if d >= 0:
            p[AE_D] = d
            ev = EV if len(c) < 4 else [('on', c[3][0], c[3][1]), EV[1]]
            return slope(mlab.render(e, p, ev))
        p[AE_S] = 127; p[AE_D] = 127; p[AE_R] = -d
        return slope(mlab.render(e, p, EVR), 2.0, 8.5)
    with ThreadPoolExecutor(4) as ex:
        R = list(ex.map(job, [(e, c) for e in engs for c in cases]))
    print('the amp level\'s slope over 1-7.5 s: dB/s (T60 s, the straight line\'s worst deviation dB)')
    print('%-22s' % 'case' + ''.join('%26s' % os.path.basename(e)[:12] for e in engs))
    for i, nm in enumerate(c[0] for c in cases):
        print('%-22s' % nm + ''.join('%10.3f (%6.1f, %4.2f)' % (R[k * len(cases) + i][0], -60 / R[k * len(cases) + i][0]
              if R[k * len(cases) + i][0] < -1e-3 else float('inf'), R[k * len(cases) + i][1]) for k in range(len(engs))))


if __name__ == '__main__':
    main()
