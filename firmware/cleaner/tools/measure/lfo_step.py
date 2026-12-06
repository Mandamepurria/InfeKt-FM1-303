# SPDX-License-Identifier: GPL-3.0-only
"""lfo_step.py [ENGINE ...]: each note's LFO rate against the note's tuning step, rendered on each ENGINE as a black box
(default: the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN). The init patch (INIT=file, else
mlab.init_preset()), osc 1 a sine at C4; the LFO (LFO=1|2|3) a sine on osc 1's pitch (LFO 1: A 74 = 72; LFO 2: matrix
slot 1 from LFO 2 to osc 1's semitone, amount 65; LFO 3: destination 0, amount 40) at RATE (default 72); N notes (16) of
ON s (2.4) with GAP s (0.3) between, from the load. Per note the LFO's rate fitted on the pitch track (10 ms steps, a
sine fit), regressed on the step u of the 16-step cycle (TUNE_STEP, the counter starting at 15): f(u = 0), the slope,
k = slope / f(0) and the residual. SET=a=v,...: bytes set (70=1: LFO 1 mono; B 18 = 146: a clock).
The law read (1.19.27, docs/v1.19.27.md): a voice's free LFO at the table / 1.0315 x (1 + 0.0311 u), every LFO and
rate; a part's (mono) LFO at the table / 1.0293 for every note; a clocked one without the factor."""
import os, sys
import numpy as np
from scipy.signal import hilbert, butter, sosfiltfilt
from scipy.optimize import least_squares
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
REFE = os.environ.get('MLAB_REFENG', '')
U = np.array([1.0, -0.250, 0.383, -0.886, -0.127, 0.620, -0.630, 0.130, 0.886, -0.373, 0.506, -0.753, 0.006, 0.763,
              -0.506, 0.244])


def patch():
    f = os.environ.get('INIT')
    p = bytearray(open(f, 'rb').read()) if f else mlab.init_preset()
    rate, which = int(os.environ.get('RATE', '72')), os.environ.get('LFO', '1')
    p[17] = 0
    if which == '1': p[67] = rate; p[68] = 0; p[74] = 72
    elif which == '2': p[79] = rate; p[80] = 0; p[mlab.PB + 64] = 22; p[mlab.PB + 65] = 9; p[mlab.PB + 66] = 65
    else: p[mlab.PB + 7] = rate; p[mlab.PB + 8] = 0; p[mlab.PB + 11] = 0; p[mlab.PB + 12] = 40
    for kv in filter(None, os.environ.get('SET', '').split(',')):
        a, v = kv.split('='); p[int(a)] = int(v)
    return p


def fit(c, t, f0):
    def r(q): return q[0] * np.sin(2 * np.pi * (q[1] * t + q[2])) + q[3] - c
    return abs(min((least_squares(r, [10, f0, ph, 0]) for ph in np.arange(0, 1, .125)), key=lambda s: s.cost).x[1])


def main():
    engs = [REFE] + (sys.argv[1:] or [mlab.CLN])
    N, on, gap = int(os.environ.get('N', '16')), float(os.environ.get('ON', '2.4')), float(os.environ.get('GAP', '0.3'))
    F = float(os.environ.get('F', '1.6'))       # (the fit's start: about the rate)
    key, f0 = 60, 261.6256
    ev = []
    for i in range(N): ev += [('on', key, 100), ('run', mlab.units(on)), ('off', key), ('run', mlab.units(gap))]
    sos = butter(2, [f0 * 0.85, f0 * 1.15], 'bandpass', fs=FS, output='sos')
    p = patch()
    for e in engs:
        x = mlab.render(e, p, ev, None, 30)[:, 0]
        fs = []
        for i in range(N):
            o = i * (mlab.units(on) + mlab.units(gap)) * mlab.BLOCK
            s = sosfiltfilt(sos, x[o:o + int(on * FS)])
            inst = np.diff(np.unwrap(np.angle(hilbert(s)))) * FS / (2 * np.pi)
            k = int(.01 * FS); n = len(inst) // k
            c = 1200 * np.log2(inst[:n * k].reshape(n, k).mean(1) / f0); t = (np.arange(n) + .5) * .01
            m = (t > .1) & (t < on - .1)
            fs.append(fit(c[m], t[m], F))
        fs = np.array(fs); u = U[(np.arange(N) + 15) % 16]
        A = np.polyfit(u, fs, 1)
        print('%-10s LFO %s rate %s: f(u=0) %.5f Hz  slope %.5f  k %.4f  residual %.5f' % (
            os.path.basename(e)[:10], os.environ.get('LFO', '1'), os.environ.get('RATE', '72'), A[1], A[0], A[0] / A[1],
            np.std(fs - np.polyval(A, u))))
        print('    ' + ' '.join('%.4f' % f for f in fs))


if __name__ == '__main__':
    main()
