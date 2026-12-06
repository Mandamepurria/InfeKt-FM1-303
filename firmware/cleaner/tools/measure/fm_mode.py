# SPDX-License-Identifier: GPL-3.0-only
"""fm_mode.py [ENGINE ...]: which FM mode each value of the FM mode byte (B 34, 0-127) acts as, rendered on each ENGINE as
a black box (default: the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN).
The init patch, osc 2 alone (balance 127, sub off) at osc 1's pitch, FM amount 127 and 40; E4 (64) velocity 100 held 1 s.
The lines of osc 2's harmonics 1-24 (power in a harmonic's bin band, both channels, 0.43-1 s) per value, matched
against values 0-5's (the largest difference over the harmonics and both amounts): the value's class and the
distance. The modes are 5-17 dB apart; a value counts as a mode within 0.5 dB."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

EV = [('on', 64, 100), ('run', mlab.units(1.0))]
F2 = 440.0 * 2 ** ((64 - 69) / 12)


def pat(v, amt):
    p = mlab.init_preset()
    p[mlab.OSC_BAL] = 127; p[mlab.SUB_VOL] = 0; p[27] = amt; p[mlab.PB + 34] = v
    return p


def lines(x):
    s = x[20000:]; w = np.hanning(len(s)); f = np.fft.rfftfreq(len(s), 1 / mlab.FS)
    S = sum(np.abs(np.fft.rfft(s[:, c] * w)) ** 2 for c in range(2)) + 1e-20
    return np.array([10 * np.log10(S[(f >= F2 * (k - .5)) & (f < F2 * (k + .5))].sum()) for k in range(1, 25)])


def classify(eng):
    jobs = [(v, a) for a in (127, 40) for v in range(128)]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        xs = list(ex.map(lambda j: mlab.render(eng, pat(*j), EV), jobs))
    B = np.array([lines(x) for x in xs]).reshape(2, 128, 24).transpose(1, 0, 2).reshape(128, 48)
    out = []
    for v in range(128):
        d = [np.max(np.abs(B[v] - B[m])) for m in range(6)]
        m = int(np.argmin(d)); out.append((m, d[m]))
    return out


def main():
    engs = sys.argv[1:] or [os.environ['MLAB_REFENG'], mlab.CLN]
    for e in engs:
        c = classify(e)
        runs, st = [], 0
        for v in range(1, 129):
            if v == 128 or c[v][0] != c[st][0] or c[v][1] >= 0.5 or c[st][1] >= 0.5:
                runs.append('%d-%d: %s' % (st, v - 1, c[st][0] if c[st][1] < 0.5 else '?')); st = v
        print('%s: %s (worst match %.2f dB)' % (os.path.basename(e), ', '.join(runs), max(d for _, d in c)))


if __name__ == '__main__':
    main()
