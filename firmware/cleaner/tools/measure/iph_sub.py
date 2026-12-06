# SPDX-License-Identifier: GPL-3.0-only
"""iph_sub.py: the sub oscillator's start phase at an osc init phase reset (B 35 = 1-127), and its effect on a patch's
low lines (docs/v1.19.29-punch.md). Every engine is rendered as a black box (mlab.render; the reference: MLAB_REFENG).

  iph_sub.py phase ENGINE ...
      the init patch (MLAB_REF's data/init_patch.raw, or INIT=FILE), osc 1 a sine (shape 0), the sub a square (SUB=0) or
      a triangle (SUB=127) at volume 73, osc volume 127, one voice, filters open (cutoff 127, envelope 0), no effects;
      B 35 = 3, 64 and 127; keys KEYS (default 48,60,72), start blocks PRE (default 30; the reset makes every start alike).
      The first 5-280 ms of the mono sum are fitted by lines k x f_sub (k 1-6, each with a quadratic envelope; f_sub
      found by a coarse-to-fine search): printed the sub's phase and osc 1's (line 2) at the note-on, and
      rel = sub - osc 1 / 2 (mod 0.5: osc 1's half phase is ambiguous)
  iph_sub.py lines PATCH.raw ENGINE ...
      a held note (1.5 s, velocity VELS, default 100) at keys KEYS (default 36,48,60), start blocks PRE (default
      30,47,53,71), mono sum or CH=L/R/S: the power in +-6 % bands around k x f0 / 4 (k 1-8; f0 the key's pitch:
      k 1 = f0/4, k 2 = f0/2, k 4 = f0), three windows (0.02-0.15, 0.15-0.5, 0.5-1.4 s); the first engine's
      (the reference's) levels and every other engine's difference, dB, means of the starts' powers
      SET=a=v,...: bytes set in the patch (a variant)."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
PB = mlab.PB
KEYS = [int(a) for a in os.environ.get('KEYS', '').split(',') if a]
WIN = [(0.02, 0.15), (0.15, 0.5), (0.5, 1.4)]


def eng(a):
    return os.environ['MLAB_REFENG'] if a == 'ref' else a


def setb(p, spec):
    for it in [x for x in spec.split(',') if x]:
        a, v = it.split('=')
        p[int(a[:-2]) + PB if a.endswith('@b') else int(a)] = int(v)


def fit(x, f, t0=0.005, t1=0.28, K=6):
    a, b = int(t0 * FS), int(t1 * FS)
    t = np.arange(a, b) / FS
    y = x[a:b]
    cols = []
    for k in range(1, K + 1):
        for g in (np.cos, np.sin):
            c = g(2 * np.pi * k * f * t)
            cols += [c, c * t, c * t * t]
    A = np.array(cols).T
    co = np.linalg.lstsq(A, y, rcond=None)[0]
    return co, ((y - A @ co) ** 2).sum() / (y ** 2).sum()


def bestf(x, f0):
    for span, n in ((0.012, 49), (0.0006, 25), (0.00003, 13)):
        fs = f0 * np.linspace(1 - span, 1 + span, n)
        f0 = fs[int(np.argmin([fit(x, q)[1] for q in fs]))]
    return f0


def phase(exes):
    p0 = mlab.init_preset() if 'INIT' not in os.environ else bytearray(open(os.environ['INIT'], 'rb').read())
    sub = int(os.environ.get('SUB', '0'))
    keys = KEYS or [48, 60, 72]
    jobs, tags = [], []
    for iph in (3, 64, 127):
        p = bytearray(p0)
        p[mlab.OSC1_SHAPE] = 0; p[mlab.OSC_BAL] = 0; p[mlab.SUB_VOL] = 73; p[35] = sub; p[mlab.OSC_VOL] = 127
        p[mlab.CUTOFF] = p[mlab.CUTOFF2] = 127; p[mlab.F1_ENV] = p[mlab.F2_ENV] = 0; p[mlab.F1_RESO] = p[mlab.F2_RESO] = 0
        p[97] = 0; p[mlab.FX_SEND] = 0; p[mlab.CHORUS_MIX] = 0; p[PB + 35] = iph
        for k in keys:
            for e in exes:
                for pre in [int(a) for a in os.environ.get('PRE', '30').split(',')]:
                    jobs.append((eng(e), p, [('on', k, 100), ('run', mlab.units(0.32)), ('off', k)], None, pre))
                    tags.append((iph, k, e, pre))
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        xs = list(ex.map(lambda j: mlab.render(*j), jobs))
    for (iph, k, e, pre), x in zip(tags, xs):
        fsub = 440 * 2 ** ((k - 69) / 12) / 2
        y = x.mean(1)
        f = bestf(y, fsub)
        co, r = fit(y, f)
        ph = [np.angle(co[6 * (q - 1)] - 1j * co[6 * (q - 1) + 3]) / (2 * np.pi) for q in (1, 2)]
        print('B35 %3d key %3d %-12s start %3d  f/f_sub %.5f resid %.4f  sub %.3f osc1 %.3f  rel %.3f'
              % (iph, k, os.path.basename(e), pre, f / fsub, r, ph[0] % 1, ph[1] % 1, (ph[0] - ph[1] / 2) % 0.5))


def bands(x, f0, ch):
    s = {'L': x[:, 0], 'R': x[:, 1], 'S': (x[:, 0] - x[:, 1]) / 2}.get(ch, x.mean(1))
    out = []
    for t0, t1 in WIN:
        y = s[int(t0 * FS):int(t1 * FS)]
        w = np.hanning(len(y))
        n = 1 << 18
        Y = np.abs(np.fft.rfft(y * w, n=n)) ** 2 / (w ** 2).sum()
        fr = np.fft.rfftfreq(n, 1 / FS)
        out.append([10 * np.log10(Y[(fr > k * f0 / 4 * 0.94) & (fr < k * f0 / 4 * 1.06)].sum() + 1e-20)
                    for k in range(1, 9)])
    return np.array(out)


def lines(patch, exes):
    p = bytearray(open(patch, 'rb').read())
    setb(p, os.environ.get('SET', ''))
    pres = [int(a) for a in os.environ.get('PRE', '30,47,53,71').split(',')]
    vels = [int(a) for a in os.environ.get('VELS', '100').split(',')]
    ch = os.environ.get('CH', 'M')
    for k in KEYS or [36, 48, 60]:
        for vel in vels:
            ev = [('on', k, vel), ('run', mlab.units(1.5)), ('off', k), ('run', mlab.units(0.2))]
            f0 = 440 * 2 ** ((k - 69) / 12)
            res = {}
            with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
                for e in exes:
                    xs = list(ex.map(lambda pr: mlab.render(eng(e), p, ev, pre=pr), pres))
                    L = np.array([bands(x, f0, ch) for x in xs])
                    res[e] = 10 * np.log10((10 ** (L / 10)).mean(0))
            r = res[exes[0]]
            for w in range(3):
                print('key %d vel %d %s %.2f-%.2f s  %-8s %s' % (k, vel, ch, WIN[w][0], WIN[w][1], 'ref',
                                                                 ' '.join('%6.1f' % v for v in r[w])))
                for e in exes[1:]:
                    print('%34s  %-8s %s' % ('', os.path.basename(e)[:8],
                                             ' '.join('%6.1f' % v for v in res[e][w] - r[w])))


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    if sys.argv[1] == 'phase':
        phase(sys.argv[2:])
    else:
        lines(sys.argv[2], sys.argv[3:])
