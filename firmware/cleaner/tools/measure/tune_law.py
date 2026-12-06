# SPDX-License-Identifier: GPL-3.0-only
"""tune_law.py WHAT [ENGINE ...]: the pitch laws, rendered on each ENGINE as a black box (default: the reference,
MLAB_REFENG, and the cleaner's host engine, mlab.CLN). The init patch, osc 1 a sine (shape 0, wave 0), balance 0, sub
off. A pitch is read as the slope of the band's analytic phase (a 4th-order band pass around the nominal frequency,
the phase regressed on time over the window): sub-0.01-cent on a clean sine of 1 s. WHAT:
  seq     16 notes on A4 (1 s on, 0.2 s off) from the load: each note's cents (the tuning step a note takes)
  keys    17 notes a key on keys 18-114: the cents regressed on the step u of the 16-step cycle (TUNE_STEP of synth.c,
          the counter starting at TUNE_N0 = 15): offset and stretch (cents at u = 1) per key
  det     osc 2 alone (balance 127), a sine, 17 notes a value: osc 2's cents minus osc 1's at the same note index,
          detunes 93-127 (still: regressed on 0.8 + 0.2 u) and 0-92 (they wander: the means of 40 s notes); keys 24-108
  uni     unison 2-8 voices (byte 97 = 1..7), detune 24/48/80/127, spread 0, key 84 held 16 s: the voices' lines (cents)
  o3      osc 3 modes 2-5 (mode 4, a sine, semitone +12, volume 127; osc 2 at detune 100: no wander), detune 0-127,
          17 notes a value at key 60: the cents (osc 3 at a value minus at 0, plus 0.41) regressed on 0.8 + 0.2 u (DET3);
          IPH=64: with an osc init phase, the means
  semi    osc 1 / osc 2 semitone, transpose and the bend (range +-2), 2 s notes: cents against the nominal (just steps)
Writes nothing; prints the tables of cleaner/docs/v1.19.25.md."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from scipy.signal import hilbert, butter, sosfiltfilt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
JOBS = int(os.environ.get('JOBS', '4'))
U = np.array([1.0, -0.250, 0.383, -0.886, -0.127, 0.620, -0.630, 0.130, 0.886, -0.373, 0.506, -0.753, 0.006, 0.763,
              -0.506, 0.244])
N0 = 15                                 # (the counter at the load: the first note takes U[15])


def freq(x, f0, a, b, bw=0.15):
    sos = butter(4, [f0 * (1 - bw), min(f0 * (1 + bw), FS * 0.495)], 'bandpass', fs=FS, output='sos')
    y = sosfiltfilt(sos, x[a:b])
    m = len(y) // 10
    ph = np.unwrap(np.angle(hilbert(y)[m:-m]))
    return np.polyfit(np.arange(len(ph)) / FS, ph, 1)[0] / (2 * np.pi)


def cents(f, f0):
    return 1200 * np.log2(f / f0)


def nhz(k):
    return 440 * 2 ** ((k - 69) / 12)


def sine():
    p = mlab.init_preset(); p[17] = 0; p[19] = 0; p[33] = 0; p[34] = 0
    return p


def notes(e, p, k, n, on=1.0, gap=0.2):
    ev = []
    for i in range(n): ev += [('on', k, 100), ('run', mlab.units(on)), ('off', k), ('run', mlab.units(gap))]
    x = mlab.render(e, p, ev)[:, 0]
    return np.array([cents(freq(x, nhz(k), int((i * (on + gap) + 0.15) * FS), int((i * (on + gap) + on - 0.02) * FS)),
                           nhz(k)) for i in range(n)])


def pmap(f, jobs):
    with ThreadPoolExecutor(JOBS) as ex:
        return list(ex.map(lambda j: f(*j), jobs))


def nm(e):
    return os.path.basename(e)[:10]


def seq(engs):
    r = pmap(lambda e: notes(e, sine(), 69, 16), [(e,) for e in engs])
    for e, c in zip(engs, r): print('%-10s %s' % (nm(e), ' '.join('%+.2f' % x for x in c)))


def keys(engs):
    K = list(range(18, 115, 6))
    jobs = [(e, k) for e in engs for k in K]
    r = dict(zip(jobs, pmap(lambda e, k: notes(e, sine(), k, 17), jobs)))
    u = U[(np.arange(17) + N0) % 16]
    print('key ' + ''.join(' | %-10s offset stretch first' % nm(e) for e in engs))
    for k in K:
        s = '%3d ' % k
        for e in engs:
            c = r[(e, k)]; pf = np.polyfit(u, c, 1)
            s += ' | %-10s %+6.3f %6.3f %+6.2f' % ('', pf[1], pf[0], c[0])
        print(s)


def det(engs):
    K = [24, 36, 48, 60, 72, 84, 96, 108]
    hi = [93, 100, 110, 127]
    jobs = [(e, k, d) for e in engs for k in K for d in [0] + hi]

    def one(e, k, d):
        p = sine(); p[22] = 0; p[24] = 0; p[26] = d; p[33] = 127 if d else 0
        return notes(e, p, k, 17)
    r = dict(zip(jobs, pmap(one, jobs)))
    print('osc 2 detune 93-127: cents over osc 1, the mean of 16 notes (one cycle of steps)')
    for d in hi:
        for k in K:
            print('%3d key %3d ' % (d, k) + ' '.join('%-10s %7.3f' % (nm(e), (r[(e, k, d)] - r[(e, k, 0)])[1:].mean())
                                                    for e in engs))
    lo = [8, 16, 24, 32, 48, 63, 80, 92]

    def long(e, d):
        p = sine(); p[22] = 0; p[24] = 0; p[26] = d; p[33] = 127 if d else 0
        x = mlab.render(e, p, [('on', 60, 100), ('run', mlab.units(40.0))])[:, 0]
        return cents(freq(x, nhz(60), int(0.2 * FS), int(39.9 * FS)), nhz(60))
    jobs = [(e, d) for e in engs for d in [0] + lo]
    r = dict(zip(jobs, pmap(long, jobs)))
    print('osc 2 detune 0-92 (wandering): cents over osc 1, key 60, the mean over a 40 s note (the first note)')
    for d in lo:
        print('%3d ' % d + ' '.join('%-10s %7.3f' % (nm(e), r[(e, d)] - r[(e, 0)]) for e in engs))


def uni(engs):
    k = 84

    def one(e, un, d):
        p = sine(); p[97] = un; p[98] = d; p[99] = 0
        x = mlab.render(e, p, [('on', k, 100), ('run', mlab.units(16.0))])
        s = x[int(0.3 * FS):]; w = np.blackman(len(s)); n = 4 * len(s)
        S = np.abs(np.fft.rfft(s[:, 0] * w, n)) ** 2 + np.abs(np.fft.rfft(s[:, 1] * w, n)) ** 2
        f = np.fft.rfftfreq(n, 1 / FS)
        m = np.abs(cents(np.maximum(f, 1), nhz(k))) < 100; ff, ss = f[m], S[m]
        out = []
        for i in range(1, len(ss) - 1):
            if ss[i] >= ss[i - 1] and ss[i] >= ss[i + 1] and ss[i] > ss.max() * 1e-3:
                y0, y1, y2 = np.log(ss[i - 1:i + 2]); dd = 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2)
                out.append(cents(ff[i] + dd * (ff[1] - ff[0]), nhz(k)))
        return out
    jobs = [(e, un, d) for e in engs for un in (1, 2, 3, 5, 7) for d in (24, 48, 80, 127)]
    r = dict(zip(jobs, pmap(one, jobs)))
    for un in (1, 2, 3, 5, 7):
        for d in (24, 48, 80, 127):
            print('unison %d detune %3d' % (un, d))
            for e in engs: print('   %-10s %s' % (nm(e), ' '.join('%+.2f' % c for c in r[(e, un, d)])))


def o3(engs):
    D = [0, 8, 16, 24, 32, 48, 64, 80, 96, 112, 120, 127]
    iph = int(os.environ.get('IPH', '0'))

    def one(e, d):
        p = sine(); p[26] = 100; p[128 + 41] = 4; p[128 + 42] = 127; p[128 + 43] = 76; p[128 + 44] = d; p[128 + 35] = iph
        ev = []
        for i in range(17): ev += [('on', 60, 100), ('run', mlab.units(1.0)), ('off', 60), ('run', mlab.units(0.2))]
        x = mlab.render(e, p, ev)[:, 0]
        f0 = nhz(72)
        return np.array([cents(freq(x, f0, int((i * 1.2 + 0.15) * FS), int((i * 1.2 + 0.98) * FS), 0.1), f0) for i in range(17)])
    jobs = [(e, d) for e in engs for d in D]
    r = dict(zip(jobs, pmap(one, jobs)))
    x = np.ones(17) if iph else 0.8 + 0.2 * U[(np.arange(17) + N0) % 16]
    print('osc 3 detune: T (cents down, x the step factor), residual sd; the mean cents against osc 3 at detune 0')
    for d in D:
        s = '%3d ' % d
        for e in engs:
            A = -(r[(e, d)] - r[(e, 0)]) + 0.41
            T = np.sum(A * x) / np.sum(x * x)
            s += ' | %-10s T %7.3f sd %.3f mean %8.3f' % (nm(e), T, (A - T * x).std(), (r[(e, d)] - r[(e, 0)]).mean())
        print(s)


def semi(engs):
    k = 60

    def one(e, kind, val):
        p = sine(); p[22] = 0; p[24] = 0; p[26] = 0; ev = []; nom = k
        if kind == 'osc1 semi': p[20] = val; nom = k + val - 64
        if kind == 'osc2 semi': p[25] = val; p[33] = 127; nom = k + val - 64
        if kind == 'transpose': p[93] = val; nom = k + val - 64
        if kind == 'bend': ev = [('midi', 0xE0, val & 127, val >> 7), ('run', 4)]; nom = k + 2 * (val - 8192) / 8192
        x = mlab.render(e, p, ev + [('on', k, 100), ('run', mlab.units(2.0))])[:, 0]
        f0 = nhz(nom)
        return cents(freq(x, f0, int(0.2 * FS), int(1.95 * FS), 0.2), f0)
    C = [('osc1 semi', v) for v in (16, 40, 52, 58, 61, 63, 65, 67, 70, 76, 88, 112)] + \
        [('osc2 semi', v) for v in (40, 52, 63, 65, 71, 76, 88, 100)] + \
        [('transpose', v) for v in (16, 40, 52, 63, 65, 76, 88, 112)] + \
        [('bend', v) for v in (0, 2048, 4096, 6144, 8192, 10240, 12288, 14336, 16383)]
    jobs = [(e,) + c for c in C for e in engs]
    r = dict(zip(jobs, pmap(one, jobs)))
    for c in C:
        print('%-9s %5d ' % c + ' '.join('%-10s %+8.2f' % (nm(e), r[(e,) + c]) for e in engs))


if __name__ == '__main__':
    what = sys.argv[1]
    engs = sys.argv[2:] or [os.environ['MLAB_REFENG'], mlab.CLN]
    {'seq': seq, 'keys': keys, 'det': det, 'uni': uni, 'o3': o3, 'semi': semi}[what](engs)
