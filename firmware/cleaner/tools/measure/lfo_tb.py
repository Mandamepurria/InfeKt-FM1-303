# SPDX-License-Identifier: GPL-3.0-only
"""lfo_tb.py [RATES] [ENGINE ...]: the free LFOs' rate on each ENGINE as a black box (default: the reference,
MLAB_REFENG, and the cleaner's host engine, mlab.CLN), against the table (lfo_rate.json) (synth.c LFO_TB).
  LFO 1: triangle, key trigger, on osc 1's pitch (lfo_rate.py's patch and triangle fit, 10 cycles, at most 300 s)
  LFO 2: triangle on the pan (lfo_meas.py's patch 2): the pan curve's upward zero crossings regressed on their index
  LFO 3: shape 1 on osc 1's pitch (destination 0, amount 100): the log frequency's zero crossings
RATES: comma list (default 24,40,64,96,120,126,127). Prints Hz per engine and the ratio to the first engine."""
import os, sys, json
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from scipy.signal import butter, sosfiltfilt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab, lfo_meas, lfo_rate

FS, PB = mlab.FS, mlab.PB
SD = np.array(json.load(open(os.path.join(HERE, 'lfo_rate.json'))))


def zc(d, fs):
    d = d - np.mean(d); s = np.sign(d); i = np.where((s[:-1] < 0) & (s[1:] >= 0))[0]
    tc = (i + d[i] / (d[i] - d[i + 1])) / fs
    return 1 / np.polyfit(np.arange(len(tc)), tc, 1)[0] if len(tc) > 2 else float('nan')


def rate(e, lfo, v):
    r0 = SD[v]; T = float(np.clip(10.0 / r0, 1.5, 300.0)); nb = int(T * FS / mlab.BLOCK)
    if lfo == 1: p = lfo_rate.patch(v)
    elif lfo == 2: p = lfo_meas.patch(2); p[79] = v; p[80] = 1
    else:
        p = lfo_meas.patch(1); p[74] = 64
        p[PB + 7] = v; p[PB + 8] = 1; p[PB + 9] = 0; p[PB + 11] = 0; p[PB + 12] = 100
    y = mlab.render(e, p, [('on', lfo_meas.KEY_T, 100), ('run', nb)])
    if lfo == 2:
        sos = butter(4, [lfo_meas.FT * 0.9, lfo_meas.FT * 1.1], 'bandpass', fs=FS, output='sos')
        z = sosfiltfilt(sos, y, axis=0); n = len(z) // 64
        q = (z[:n * 64] ** 2).reshape(n, 64, 2).mean(1)
        return zc(((q[:, 1] - q[:, 0]) / (q[:, 1] + q[:, 0] + 1e-20))[20:-20], FS / 64)
    W = 801 if r0 < 5 else 201
    d = lfo_rate.logf(y, W)[W:-W]
    if lfo == 3: return zc(d[::4], FS / 4)
    t = (np.arange(len(y))[W:-W]) / FS
    return lfo_rate.fit(t[::8], d[::8], r0, r0 * T)[0]


if __name__ == '__main__':
    a = sys.argv[1:]
    rates = [int(x) for x in a.pop(0).split(',')] if a and a[0][0].isdigit() else [24, 40, 64, 96, 120, 126, 127]
    engs = a or [os.environ['MLAB_REFENG'], mlab.CLN]
    jobs = [(e, l, v) for l in (1, 2, 3) for v in rates for e in engs]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        r = dict(zip(jobs, ex.map(lambda j: rate(*j), jobs)))
    for l in (1, 2, 3):
        for v in rates:
            h = [r[(e, l, v)] for e in engs]
            print('LFO %d rate %3d table %8.5g ' % (l, v, SD[v]) + ' '.join(
                '%s %8.5g (%+.2f %%)' % (os.path.basename(e)[:10], x, 100 * (x / h[0] - 1)) for e, x in zip(engs, h)))
