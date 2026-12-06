# SPDX-License-Identifier: GPL-3.0-only
"""glide_law.py MODE [ENGINE ...]: portamento, the reference (MLAB_REFENG) against each ENGINE as black boxes (default:
mlab.CLN). The init patch, osc 1 a sine; the pitch read from the zero crossings (a crossing pair's period, at its middle).
  law [V,V,..]  the second note of a pair (the first held 0.5 s, 0.2 s gap) to key 96 from 84, 60 and 108, at the
                portamento values given (default 16,32,48,64,80,90,100,110,120,127): per glide the fitted curve
                r(t) = R0 ((1 + c) e^(-t / tau) - c), the target reached at T (c = 1 / (e^(T / tau) - 1)), the time the
                pitch is within 0.05 semitone of the target, and each engine's difference from the reference's pitch
                (rms and largest, semitones, from 10 ms to 1.2 x the reference's time; 4 ms below 60 ms)
  curve V       the remaining interval every 10 ms (value V; from 84 and 60 to 96)
  first         the first note after the start (porta 64, key 72) at starts 0, 37 and 100 blocks: the key every 20 ms,
                against the reference's own glide from key 0 (a note at key 0 first)
  short         values 0-24, 12 semitones up to 96: the remaining interval at 8-40 ms; and the first note's band below
                150 Hz over 0-50 ms (a saw at key 60), osc init phase 0 / 32, values 0-40
  modes         key modes 0-4 (porta 64): the first note (72), a legato note (72 held, 60), a note 0.3 s after the
                release (48), and 48 -> 72 with 10, 40 and 110 blocks between the release and the note-on
The reference's glide takes the same time whatever its interval (synth.c porta_step)."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from scipy.optimize import least_squares
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
REFE = os.environ.get('MLAB_REFENG', '')


def renders(jobs):
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '8'))) as ex:
        return list(ex.map(lambda j: mlab.render(*j), jobs))


def zc_track(x):
    """(t, key) from the upward zero crossings of the mid signal"""
    m = x[:, 0] + x[:, 1]
    s = np.sign(m); i = np.where((s[:-1] <= 0) & (s[1:] > 0))[0]
    tc = (i + (-m[i]) / (m[i + 1] - m[i] + 1e-30)) / FS
    return (tc[1:] + tc[:-1]) / 2, 12 * np.log2(1 / np.diff(tc) / 440) + 69


def patch(porta):
    p = mlab.init_preset(); p[mlab.OSC1_SHAPE] = 0; p[5] = porta
    return bytes(p)


def curves(porta, froms, target, engs, dur):
    def ev(prev):
        e = [] if prev is None else [('on', prev, 100), ('run', mlab.units(0.5)), ('off', prev), ('run', mlab.units(0.2))]
        return e + [('on', target, 100), ('run', mlab.units(dur)), ('off', target), ('run', 2)]
    xs = renders([(e, patch(porta), ev(c), None, 30) for e in engs for c in froms])
    out = {}
    for i, x in enumerate(xs):
        e, c = engs[i // len(froms)], froms[i % len(froms)]
        out[(e, c)] = zc_track(x if c is None else x[mlab.units(0.7) * mlab.BLOCK:])
    return out


def done_t(t, k, tgt):
    far = np.where(np.abs(k - tgt) > 0.05)[0]
    return t[far[-1] + 1] if len(far) else 0.


def fit(t, k, tgt, R0, done):
    r = (tgt - k) / R0
    m = (t > (0.003 if done < 0.06 else 0.015)) & (np.abs(tgt - k) > 0.02 * abs(R0)) & (np.abs(tgt - k) < 0.95 * abs(R0))
    def model(q, tt):
        tau, T = q
        return np.where(tt < T, (np.exp(-tt / tau) - np.exp(-T / tau)) / (1 - np.exp(-T / tau)), 0.)
    s = least_squares(lambda q: model(q, t[m]) - r[m], [max(done / 3, 2e-3), max(done, 5e-3)],
                      bounds=([1e-4, 1e-3], [20, 60]), loss='soft_l1', f_scale=0.01)
    return s.x


def law(engs, vals):
    tgt, froms = 96, (84, 60, 108)
    print('value  glide  engine      tau      T   T/tau   done   pitch vs ref: rms / max (semitones)')
    for v in vals:
        dur = 0.6 if v < 70 else 3.0 if v < 100 else 12.0
        o = curves(v, froms, tgt, engs, dur)
        for c in froms:
            tr, kr = o[(engs[0], c)]
            dr = done_t(tr, kr, tgt)
            g = np.linspace(0.004 if dr < 0.06 else 0.01, dr * 1.2, 200)
            for e in engs:
                t, k = o[(e, c)]
                d = done_t(t, k, tgt)
                tau, T = fit(t, k, tgt, tgt - c, d)
                dd = np.interp(g, t, k) - np.interp(g, tr, kr)
                print('%5d  %+5d  %-10s %7.4f %6.4f %5.2f %6.3f   %5.2f / %5.2f' % (
                    v, tgt - c, os.path.basename(e)[:10], tau, T, T / tau, d, np.sqrt(np.mean(dd ** 2)), np.abs(dd).max()))


def curve(engs, v):
    o = curves(v, (84, 60), 96, engs, 0.6 if v < 70 else 3.0 if v < 100 else 12.0)
    tr, kr = o[(engs[0], 60)]
    g = np.arange(0.005, done_t(tr, kr, 96) * 1.3, max(0.002, done_t(tr, kr, 96) / 25))
    print('t          ' + ' '.join('%6.3f' % x for x in g))
    for c in (84, 60):
        for e in engs:
            t, k = o[(e, c)]
            print('%-8s %2d' % (os.path.basename(e)[:8], c) + ' '.join('%6.2f' % (96 - np.interp(x, t, k)) for x in g))


def first(engs, ds=(0, 37, 100)):
    p = patch(64)
    jobs = [(e, p, ([('run', d)] if d else []) + [('on', 72, 100), ('run', mlab.units(0.5))], None, 30) for e in engs for d in ds]
    jobs.append((engs[0], p, [('on', 0, 100), ('run', mlab.units(1.0)), ('off', 0), ('run', mlab.units(0.2)),
                              ('on', 72, 100), ('run', mlab.units(0.5))], None, 30))
    xs = renders(jobs)
    g = np.arange(0.03, 0.25, 0.02)
    print('t (s)           ' + ' '.join('%6.2f' % x for x in g))
    for i, x in enumerate(xs[:-1]):
        e, j = divmod(i, len(ds))
        t, k = zc_track(x[ds[j] * mlab.BLOCK:])
        print('%-10s %4d ' % (os.path.basename(engs[e])[:10], ds[j]) + ' '.join('%6.2f' % np.interp(q, t, k) for q in g))
    t, k = zc_track(xs[-1][mlab.units(1.2) * mlab.BLOCK:])
    print('%-15s ' % 'ref, from 0' + ' '.join('%6.2f' % np.interp(q, t, k) for q in g))


def short(engs):
    from scipy.signal import butter, sosfilt
    g = (0.008, 0.010, 0.013, 0.016, 0.020, 0.025, 0.030, 0.040)
    print('t (ms)               ' + ' '.join('%5.0f' % (q * 1000) for q in g))
    for v in (0, 4, 8, 10, 12, 14, 16, 20, 24):
        o = curves(v, [84], 96, engs, 0.2)
        for e in engs:
            t, k = o[(e, 84)]
            print('%3d %-10s +12:  ' % (v, os.path.basename(e)[:10]) + ' '.join('%5.1f' % (96 - np.interp(q, t, k)) for q in g))
    sos = butter(4, 150 / (FS / 2), output='sos')
    for v in (0, 4, 8, 10, 12, 16, 25, 40):
        for iph in (0, 32):
            p = mlab.init_preset(); p[5] = v; p[mlab.PB + 35] = iph
            xs = renders([(e, bytes(p), [('on', 60, 100), ('run', 40)], None, 30) for e in engs])
            out = []
            for e, x in zip(engs, xs):
                m = x[256 + (36 if e == REFE else 0):]; lo = sosfilt(sos, m[:, 0] + m[:, 1])
                out.append('%s %6.1f' % (os.path.basename(e)[:10], mlab.db(mlab.rms(lo[:int(.05 * FS)]))))
            print('value %3d init phase %2d, first note, below 150 Hz over 0-50 ms (dB): %s' % (v, iph, '  '.join(out)))


def modes(engs):
    g = np.arange(0.03, 0.25, 0.03)
    f = lambda x, off: ' '.join('%6.2f' % np.interp(q, *zc_track(x[off * mlab.BLOCK:])) for q in g[:6])
    for km in range(5):
        p = bytearray(patch(64)); p[94] = km
        ev = [('on', 72, 100), ('run', mlab.units(0.4)), ('on', 60, 100), ('run', mlab.units(0.4)), ('off', 72), ('off', 60),
              ('run', mlab.units(0.3)), ('on', 48, 100), ('run', mlab.units(0.4)), ('off', 48)]
        xs = renders([(e, bytes(p), ev + [('run', 2)], None, 30) for e in engs])
        for e, x in zip(engs, xs):
            print('mode %d %-10s first 72: %s | legato 72 -> 60: %s | 60 -> 48: %s' % (km, os.path.basename(e)[:10], f(x, 0),
                  f(x, mlab.units(0.4)), f(x, mlab.units(1.1))))
        for gap in (10, 40, 110):
            ev = [('run', 100), ('on', 48, 100), ('run', mlab.units(0.5)), ('off', 48), ('run', gap), ('on', 72, 100),
                  ('run', mlab.units(0.3))]
            xs = renders([(e, bytes(p), ev, None, 30) for e in engs])
            for e, x in zip(engs, xs):
                print('mode %d %-10s 48 -> 72, %3d blocks after the release: %s' % (km, os.path.basename(e)[:10], gap,
                      f(x, 100 + mlab.units(0.5) + gap)))


def main():
    mode, rest = sys.argv[1], sys.argv[2:]
    arg = None
    if rest and not os.path.exists(rest[0]):
        arg, rest = rest[0], rest[1:]
    engs = [REFE] + (rest or [mlab.CLN])
    if mode == 'law':
        law(engs, [int(a) for a in (arg or '16,32,48,64,80,90,100,110,120,127').split(',')])
    elif mode == 'curve': curve(engs, int(arg or 64))
    elif mode == 'modes': modes(engs)
    elif mode == 'short': short(engs)
    else: first(engs)


if __name__ == '__main__':
    main()
