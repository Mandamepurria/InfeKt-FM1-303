# SPDX-License-Identifier: GPL-3.0-only
"""fresh_ph.py MODE [ENGINE ...]: the fresh voices' start phases (voices that take no handed-over phases: the first
notes after the start), the reference (MLAB_REFENG) against each ENGINE as black boxes (default: mlab.CLN).
  scan [A-B]   an 8-note chord of sines (keys 48-76) as the first event, A..B blocks after the start (default 0-47):
               per start the first voice's phase P, the mean step S between consecutive voices (in the order of the
               note-ons) and the steps' scatter (cycles; a phase is sin(2 pi (f t + ph)) at the note's first frame)
  order        the same chord at start 0 in three orders of the note-ons (the step follows the order, not the key)
  oscs         one note of osc 1 (sine), osc 2 (sine, +12) and osc 3 (sine, +24), keys 48 at starts 0, 5, 17, 100, 333:
               osc 2 and osc 3 against osc 1
  uni          a unison note of saws as the first event at 24 starts (0-46): its level over 0-20, 20-100, 100-300,
               300-800 ms; mean power over the starts, the scatter (dB), min, max (unison 1/3/7, detune 0/48/127)
  chord2       a 4-note chord, then an 8-note chord (4 voices handed over, 4 fresh): the phases of both
The reference's output is 36 frames later than the engine's (LAT)."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
LAT = int(os.environ.get('LAT', '36'))
REFE = os.environ.get('MLAB_REFENG', '')
INIT = os.environ.get('MLAB_INIT', os.path.join(mlab.REF, 'data', 'init_patch.raw'))
KEYS = (48, 52, 55, 60, 64, 67, 72, 76)


def init():
    return bytearray(open(INIT, 'rb').read())


def hz(k):
    return 440.0 * 2 ** ((k - 69) / 12)


def lat(e):
    return LAT if e == REFE else 0


def renders(jobs):
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '8'))) as ex:
        return list(ex.map(lambda j: mlab.render(*j), jobs))


def refine(x, t0, f, n):
    """the strongest line within +-1 % of f (Hz), from a long FFT of the mid signal over frames t0..t0+n"""
    m = x[t0:t0 + n, 0] + x[t0:t0 + n, 1]; N = 1 << 20
    S = np.abs(np.fft.rfft(m * np.hanning(n), N)); fr = np.fft.rfftfreq(N, 1 / FS)
    a, b = np.searchsorted(fr, f * 0.99), np.searchsorted(fr, f * 1.01)
    return fr[a + np.argmax(S[a:b])]


def mphase(x, t0, fs, n, back=0):
    """phases (cycles) and amplitudes of sines of the given frequencies, fitted jointly on the mid signal over frames
    t0..t0+n, referred to frame t0 - back"""
    m = x[t0:t0 + n, 0] + x[t0:t0 + n, 1]; t = np.arange(n) / FS
    A = np.concatenate([np.stack([np.sin(2 * np.pi * f * t), np.cos(2 * np.pi * f * t)], 1) for f in fs], 1)
    c, *_ = np.linalg.lstsq(A, m, rcond=None)
    return [((np.arctan2(c[2 * i + 1], c[2 * i]) / (2 * np.pi) - f * back / FS) % 1.0, np.hypot(c[2 * i], c[2 * i + 1]))
            for i, f in enumerate(fs)]


def chord_phases(x, t0, keys, skip=2000, n=20000):
    fr = [refine(x, t0 + skip, hz(k), n) for k in keys]
    return np.array([p for p, a in mphase(x, t0 + skip, fr, n, skip)])


def scan(engs, ds, keys=KEYS):
    p = init(); p[mlab.OSC1_SHAPE] = 0
    nb = mlab.units(0.5)
    jobs = [(e, bytes(p), ([('run', d)] if d else []) + [('on', k, 100) for k in keys] + [('run', nb)], None, 30)
            for e in engs for d in ds]
    xs = renders(jobs)
    for i, x in enumerate(xs):
        e, j = divmod(i, len(ds)); d = ds[j]
        ph = chord_phases(x, d * mlab.BLOCK + 256 + lat(engs[e]), keys)
        st = np.diff(np.unwrap(ph * 2 * np.pi)) / (2 * np.pi)
        print('%-10s start %4d  P %.3f  S %.3f  sd %.3f   phases %s' % (os.path.basename(engs[e])[:10], d, ph[0],
              np.mean(st) % 1, np.std(st), ' '.join('%.3f' % v for v in ph)))


def order(engs):
    for keys in (KEYS, KEYS[::-1], (60, 48, 72, 52, 67, 55, 76, 64)):
        scan(engs, [0], keys)


def oscs(engs, ds=(0, 5, 17, 100, 333)):
    p = init(); p[mlab.OSC1_SHAPE] = 0; p[mlab.OSC2_SHAPE] = 0; p[25] = 64 + 12; p[mlab.OSC_BAL] = 64; p[26] = 0
    p[mlab.PB + 41] = 4; p[mlab.PB + 42] = 127; p[mlab.PB + 43] = 64 + 24; p[mlab.PB + 44] = 0   # osc 3: a sine, +24
    nb = mlab.units(0.4)
    jobs = [(e, bytes(p), ([('run', d)] if d else []) + [('on', 48, 100), ('run', nb)], None, 30) for e in engs for d in ds]
    xs = renders(jobs)
    for i, x in enumerate(xs):
        e, j = divmod(i, len(ds)); t0 = ds[j] * mlab.BLOCK + 256 + lat(engs[e])
        fr = [refine(x, t0 + 1000, f * hz(48), 15000) for f in (1, 2, 4)]
        ph = [q for q, a in mphase(x, t0 + 1000, fr, 15000, 1000)]
        w = lambda d: (d + 0.5) % 1 - 0.5
        print('%-10s start %4d  osc 1 %.3f  osc 2 %.3f  osc 3 %.3f   osc 2 - 1 %+.3f  osc 3 - 1 %+.3f' % (
            os.path.basename(engs[e])[:10], ds[j], *ph, w(ph[1] - ph[0]), w(ph[2] - ph[0])))


def uni(engs, ds=tuple(range(0, 48, 2)), W=((0, .02), (.02, .1), (.1, .3), (.3, .8))):
    for un, det, spr in ((1, 0, 0), (1, 0, 127), (3, 0, 127), (7, 0, 127), (7, 127, 127), (3, 48, 127)):
        p = init(); p[97] = un; p[98] = det; p[99] = spr
        nb = mlab.units(0.8)
        jobs = [(e, bytes(p), ([('run', d)] if d else []) + [('on', 60, 100), ('run', nb)], None, 30) for e in engs for d in ds]
        xs = renders(jobs)
        L = np.zeros((len(engs), len(ds), len(W)))
        for i, x in enumerate(xs):
            e, j = divmod(i, len(ds)); t0 = ds[j] * mlab.BLOCK + 256 + lat(engs[e])
            L[e, j] = [10 * np.log10(np.mean(x[t0 + int(a * FS):t0 + int(b * FS)] ** 2) + 1e-30) for a, b in W]
        P = 10 ** (L / 10)
        print('unison %d detune %d spread %d, first note at %d starts: mean power (dB), sd, min, max over 0-20 | 20-100 | '
              '100-300 | 300-800 ms' % (un, det, spr, len(ds)))
        for e in range(len(engs)):
            print('  %-10s' % os.path.basename(engs[e])[:10] + ' | '.join('%6.1f %4.1f %6.1f %6.1f' % (
                10 * np.log10(P[e, :, w].mean()), L[e, :, w].std(), L[e, :, w].min(), L[e, :, w].max()) for w in range(len(W))))


def chord2(engs):
    p = init(); p[mlab.OSC1_SHAPE] = 0; nb = mlab.units(0.6)
    A, B = (48, 52, 55, 60), (62, 65, 69, 72, 74, 77, 81, 84)
    ev = ([('on', k, 100) for k in A] + [('run', nb)] + [('off', k) for k in A] + [('run', 40)] +
          [('on', k, 100) for k in B] + [('run', nb)] + [('off', k) for k in B] + [('run', 40)])
    xs = renders([(e, bytes(p), ev, None, 30) for e in engs])
    for e, x in zip(engs, xs):
        for keys, t0 in ((A, 256), (B, (nb + 40) * mlab.BLOCK + 256)):
            ph = chord_phases(x, t0 + lat(e), keys)
            print('%-10s %s' % (os.path.basename(e)[:10], ' '.join('%.3f' % v for v in ph)))


def main():
    mode = sys.argv[1]
    rest = sys.argv[2:]
    rng = None
    if mode == 'scan' and rest and '-' in rest[0] and not os.path.exists(rest[0]):
        a, b = map(int, rest[0].split('-')); rng = list(range(a, b + 1)); rest = rest[1:]
    engs = [REFE] + (rest or [mlab.CLN])
    if mode == 'scan': scan(engs, rng or list(range(48)))
    else: globals()[mode](engs)


if __name__ == '__main__':
    main()
