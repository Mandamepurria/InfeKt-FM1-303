# SPDX-License-Identifier: GPL-3.0-only
"""chorus_law.py WHAT [ENGINE ...]: the chorus's laws on each ENGINE as a black box (default: the reference,
MLAB_REFENG, and the cleaner's host engine, mlab.CLN). The init patch, osc 1 a sine (sy_fx.c chorus, CH_DEPTH, CH_MIX).
The delay is read from the phase: the same note rendered with the chorus wet only (mix 127) and dry (mix 0), the
analytic phase of each (a band pass around the note), delay(t) = (phase dry - phase wet) / (2 pi f) frames, folded
into one period by its median (key 24: a period of 1,433 frames, longer than the longest delay, 1,017). WHAT:
  depth   depth 0-127 x delay 0/4/16/40/64/127 (RATE, default 69; SHAPE 0 sine, 1 triangle): peak to peak and mean
          of the left delay, both channels' curves against the first engine's (rms frames)
  mix     mix 0-127 (rate 69, depth 64, delay 64, triangle; key 60): the dry and wet gain, read as the centre and
          radius of the circle the wet / dry ratio draws while the delay sweeps (a least-squares circle fit)
  rate    rate 8-120 (depth 64, delay 8, triangle, key 60, 8 cycles): the modulation's rate from its zero crossings
Prints the tables of cleaner/docs/v1.19.25.md."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from scipy.signal import hilbert, butter, sosfiltfilt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab, tune_law

FS = mlab.FS
JOBS = int(os.environ.get('JOBS', '4'))


def chp(mix, rate, depth, dly, shape=0, fb=64):
    p = tune_law.sine(); p[105] = mix; p[106] = rate; p[107] = depth; p[108] = dly; p[109] = fb; p[110] = shape
    return p


def ana(x, f0, lo=0.5, hi=1.6):
    sos = butter(2, [f0 * lo, f0 * hi], 'bandpass', fs=FS, output='sos')
    return hilbert(sosfiltfilt(sos, x, axis=0), axis=0)


def delay(e, key, rate, depth, dly, shape, T, dry=None):
    ev = [('on', key, 100), ('run', mlab.units(T))]
    f0 = tune_law.nhz(key)
    w = mlab.render(e, chp(127, rate, depth, dly, shape), ev)
    d = dry if dry is not None else mlab.render(e, chp(0, rate, 0, 0, shape), ev)
    a, b = int(0.3 * FS), len(w) - 2000
    fr = tune_law.freq(d[:, 0], f0, a, b, 0.3)
    c = (np.unwrap(np.angle(ana(d, f0)), axis=0) - np.unwrap(np.angle(ana(w, f0)), axis=0))[a:b] / (2 * np.pi * fr) * FS
    per = FS / fr
    return c - per * np.floor(np.median(c, axis=0) / per)


def zc(d, fs):
    d = d - d.mean(); s = np.sign(d); i = np.where((s[:-1] < 0) & (s[1:] >= 0))[0]
    tc = (i + d[i] / (d[i] - d[i + 1])) / fs
    return 1 / np.polyfit(np.arange(len(tc)), tc, 1)[0] if len(tc) > 2 else float('nan')


def nm(e):
    return os.path.basename(e)[:10]


def depth(engs):
    rate, shape = int(os.environ.get('RATE', '69')), int(os.environ.get('SHAPE', '0'))
    D = [0, 4, 8, 12, 16, 20, 24, 28, 32, 36, 41, 48, 56, 64, 80, 96, 112, 127]
    L = [0, 4, 16, 40, 64, 127]
    jobs = [(e, dp, dl) for e in engs for dl in L for dp in D]
    with ThreadPoolExecutor(JOBS) as ex:
        r = dict(zip(jobs, ex.map(lambda j: delay(j[0], 24, rate, j[1], j[2], shape, 4.0)[::16], jobs)))
    for dl in L:
        print('delay %d (rate %d, shape %d): depth, per engine the left delay peak to peak / mean (frames), rms of both'
              ' curves against the first engine\'s' % (dl, rate, shape))
        for dp in D:
            c0 = r[(engs[0], dp, dl)]
            print('  %3d ' % dp + ' | '.join('%-10s %8.2f %8.2f  %6.2f' % (nm(e), np.ptp(r[(e, dp, dl)][:, 0]),
                  r[(e, dp, dl)][:, 0].mean(), np.sqrt(np.mean((r[(e, dp, dl)] - c0)[50:-50] ** 2))) for e in engs))


def circ(z):
    x, y = z.real, z.imag
    c, *_ = np.linalg.lstsq(np.stack([x, y, np.ones_like(x)], 1), x * x + y * y, rcond=None)
    cx, cy = c[0] / 2, c[1] / 2
    return abs(complex(cx, cy)), np.sqrt(c[2] + cx * cx + cy * cy)


def mix(engs):
    M = [8, 16, 32, 48, 56, 64, 72, 80, 96, 112, 120, 126, 127]
    ev = [('on', 60, 100), ('run', mlab.units(3.0))]
    f0 = tune_law.nhz(60)
    jobs = [(e, m) for e in engs for m in [0] + M]
    with ThreadPoolExecutor(JOBS) as ex:
        r = dict(zip(jobs, ex.map(lambda j: ana(mlab.render(j[0], chp(j[1], 69, 64, 64, 1), ev), f0, 0.7, 1.4), jobs)))
    a, b = int(0.3 * FS), int(2.9 * FS)
    print('mix: dry / wet gain (left) per engine')
    for m in M:
        print('  %3d ' % m + ' | '.join('%-10s %.4f / %.4f' % ((nm(e),) + circ((r[(e, m)][a:b] / r[(e, 0)][a:b])[:, 0]))
                                       for e in engs))


def rate(engs):
    R = [8, 20, 32, 41, 55, 69, 80, 96, 110, 120]
    HZ = {8: 0.0197, 20: 0.0493, 32: 0.113, 41: 0.185, 55: 0.361, 69: 0.687, 80: 1.13, 96: 2.49, 110: 5.62, 120: 13.9}

    def one(e, v):
        c = delay(e, 60, v, 64, 8, 1, float(np.clip(8.0 / HZ[v], 3.0, 400.0)))
        k = 1 if HZ[v] > 5 else 16
        return zc(c[::k, 0], FS / k)
    jobs = [(e, v) for v in R for e in engs]
    with ThreadPoolExecutor(JOBS) as ex:
        r = dict(zip(jobs, ex.map(lambda j: one(*j), jobs)))
    for v in R:
        h = [r[(e, v)] for e in engs]
        print('rate %3d ' % v + ' | '.join('%-10s %.5g (%+.2f %%)' % (nm(e), x, 100 * (x / h[0] - 1)) for e, x in zip(engs, h)))


if __name__ == '__main__':
    engs = sys.argv[2:] or [os.environ['MLAB_REFENG'], mlab.CLN]
    {'depth': depth, 'mix': mix, 'rate': rate}[sys.argv[1]](engs)
