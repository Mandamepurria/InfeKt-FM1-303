# SPDX-License-Identifier: GPL-3.0-only
"""fenv_decay.py INIT.raw [ENGINE ...]: the filter envelope's long decay, rendered on each ENGINE as a black box (default:
the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN). The init patch (osc 1 saw, filter 1 a low pass),
cutoff 30, filter envelope amount 127, attack 0, sustain 0, decay 60 / 96 / 112 / 120 / 127; E4 velocity 100 held 8 s.
Printed: the level of the 1.5-6 kHz band (dB, 0.5 s frames, Hann) every second: the cutoff's fall, engine against
engine."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

DECAYS = [60, 96, 112, 120, 127]


def curve(x):
    n = int(0.5 * mlab.FS); f = np.fft.rfftfreq(n, 1 / mlab.FS); L = []
    for i in range(len(x) // n):
        s = x[i * n:(i + 1) * n]
        S = sum(np.abs(np.fft.rfft(s[:, c] * np.hanning(n))) ** 2 for c in range(2))
        L.append(10 * np.log10(S[(f > 1500) & (f < 6000)].sum() + 1e-30))
    return np.array(L)


def main():
    b = bytearray(open(sys.argv[1], 'rb').read())
    engs = sys.argv[2:] or [os.environ['MLAB_REFENG'], mlab.CLN]
    b[40] = 30; b[44] = 127; b[54] = 0; b[56] = 0

    def job(j):
        e, d = j
        p = bytearray(b); p[55] = d
        return curve(mlab.render(e, p, [('on', 64, 100), ('run', mlab.units(8.0))]))
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        R = list(ex.map(job, [(e, d) for e in engs for d in DECAYS]))
    print('the 1.5-6 kHz band (dB) at 0, 1, .. 7 s')
    for i, d in enumerate(DECAYS):
        for k, e in enumerate(engs):
            print('dec %3d %-12s' % (d, os.path.basename(e)[:12]) + ''.join('%7.1f' % v for v in R[k * len(DECAYS) + i][::2]))


if __name__ == '__main__':
    main()
