# SPDX-License-Identifier: GPL-3.0-only
"""o3_top.py [ENGINE ...]: osc 3's top octaves (its band-limiting) against osc 2's, rendered on each ENGINE as a black
box (default: the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN).
The init patch (MLAB_INIT, default work/bank/init.raw) with filter 1 an open low pass alone (cutoff 127, resonance 0,
envelope 0, balance 0), the effects off; keys NOTES (36,48,60,72,84) velocity 127, held 3 s; both channels, 0.5-2.5 s,
Hann window zero-padded x8. The cases:
    m1 sq / m1 saw  osc 2 alone (balance 127) a square (shape 127, pw 0) or a saw (64), detune 105, osc 3 mode 1 (a second
                    osc 2 with the detune mirrored): two line series, osc 3 the lower one, each tracked at its own
                    frequency (refined on harmonics 3, 9, 27, 81)
    m2 saw / m3 sq  osc 3 mode 2 / 3 (volume 127, semitone +12, detune 64) beside osc 1 a sine at the key (balance 0):
                    osc 3's series tracked an octave up
    o2 sq / o2 saw  osc 2 alone, osc 3 off (detune 105)
Printed per engine, case and key: the harmonics' deviation from the ideal wave (dB re harmonic 1, plus 20 log10 k; a
square's odd harmonics), the median per band; and the model: a naive wave with the 2-point polyBLEP alone (no further
step correction) at the same frequency. SUM=1: only the summary (mean over the keys per band, host minus reference)."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
INIT = os.environ.get('MLAB_INIT', os.path.join(ROOT, 'work', 'bank', 'init.raw'))
NOTES = [int(x) for x in os.environ.get('NOTES', '36,48,60,72,84').split(',')]
ED = [1000, 2000, 3000, 4000, 5000, 6000, 8000, 10000, 12000, 14000, 16000, 18000, 20000, 21000, 22000, 23000]
ZP = 8


def base():
    p = bytearray(open(INIT, 'rb').read())
    for k, v in {40: 127, 41: 127, 42: 0, 44: 64, 45: 64, 48: 0, 51: 0, 97: 0, 105: 0, 113: 0, 128 + 85: 0,
                 59: 0, 60: 127, 61: 127, 26: 105, 23: 0}.items():
        p[k] = v
    for i in (192, 195, 200, 231, 234, 237): p[i] = 0     # (the matrix' sources off)
    return p


CASES = {  # name: (bytes, square, tracks: index of osc 3's series)
    'm1 sq': ({33: 127, 22: 127, 169: 1}, True, 0), 'm1 saw': ({33: 127, 22: 64, 169: 1}, False, 0),
    'm2 saw': ({17: 0, 19: 0, 33: 0, 169: 2, 170: 127, 171: 76, 172: 64}, False, 0),
    'm3 sq': ({17: 0, 19: 0, 33: 0, 169: 3, 170: 127, 171: 76, 172: 64}, True, 0),
    'o2 sq': ({33: 127, 22: 127}, True, 1), 'o2 saw': ({33: 127, 22: 64}, False, 1)}


def OCT(c):
    return 2.0 if c[:2] in ('m2', 'm3') else 1.0


def patch(c):
    p = base()
    for k, v in CASES[c][0].items(): p[k] = v
    return bytes(p)


def spec(x):
    s = x[int(.5 * FS):int(2.5 * FS)]; w = np.hanning(len(s)); N = len(s) * ZP
    return np.fft.rfftfreq(N, 1 / FS), sum(np.abs(np.fft.rfft(s[:, c] * w, N)) ** 2 for c in range(2))


def tracks(f, S, f0):
    """the one or two line series' fundamentals near f0 (two peaks more than 2 Hz apart), refined on their harmonics"""
    m = (f > f0 * 0.93) & (f < f0 * 1.07)
    a = f[np.argmax(np.where(m, S, 0))]
    m2 = m & (np.abs(f - a) > 3)
    b = f[np.argmax(np.where(m2, S, 0))]
    out = []
    for c in sorted([a, b] if S[m2].max() > S[m].max() * 1e-3 else [a]):
        for k in (3, 9, 27, 81):
            if c * k > 20000: break
            mm = np.abs(f - c * k) < c * k * 0.002 + 0.3
            c = f[np.argmax(np.where(mm, S, 0))] / k
        out.append(c)
    return out


def dev(f, S, f1, sq):
    K = np.arange(1, int(23400 / f1), 2 if sq else 1)
    L = np.array([10 * np.log10(S[np.abs(f - f1 * k) < 1.0].sum() + 1e-30) for k in K])
    L = L - L[0] + 20 * np.log10(K); fr = f1 * K
    return np.array([np.median(L[(fr >= a) & (fr < b)]) if ((fr >= a) & (fr < b)).any() else np.nan
                     for a, b in zip(ED, ED[1:])])


def model(f1, sq):
    """a naive saw / square with the 2-point polyBLEP alone"""
    N = int(2 * FS); dt = f1 / FS
    t = (0.123 + dt * np.arange(N)) % 1.0

    def pb(t):
        r = np.zeros_like(t); a = t < dt; u = t[a] / dt; r[a] = u + u - u * u - 1
        b = t > 1 - dt; u = (t[b] - 1) / dt; r[b] = u * u + u + u + 1
        return r
    y = 1 - 2 * t + pb(t)
    if sq:
        t2 = (t + 0.5) % 1.0; y = y - (1 - 2 * t2 + pb(t2))
    w = np.hanning(N); S = np.abs(np.fft.rfft(y * w, N * ZP)) ** 2
    return dev(np.fft.rfftfreq(N * ZP, 1 / FS), S, f1, sq)


def main():
    engs = sys.argv[1:] or [os.environ.get('MLAB_REFENG', ''), mlab.CLN]
    cases = os.environ.get('CASES', ','.join(CASES)).split(',')
    jobs = [(e, c, n) for c in cases for e in engs for n in NOTES]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        xs = list(ex.map(lambda j: mlab.render(j[0], patch(j[1]), [('on', j[2], 127), ('run', mlab.units(3.0)),
                                                                      ('off', j[2]), ('run', 10)]), jobs))
    X = dict(zip(jobs, xs))
    summ = os.environ.get('SUM') == '1'
    print('deviation from the ideal wave (dB), bands from (kHz):', ' '.join('%6g' % (a / 1000) for a in ED[:-1]))
    for c in cases:
        sq, ti = CASES[c][1], CASES[c][2]
        D = {}
        for e in engs:
            for n in NOTES:
                f, S = spec(X[(e, c, n)])
                tr = tracks(f, S, OCT(c) * 440 * 2 ** ((n - 69) / 12))
                f1 = tr[min(ti, len(tr) - 1)]
                D[(e, n)] = dev(f, S, f1, sq)
                if not summ:
                    print('%-7s %2d %-8s %8.3f Hz' % (c, n, os.path.basename(e)[:8], f1),
                          ' '.join('%+6.2f' % v for v in D[(e, n)]))
        if not summ:
            for n in NOTES:
                f, S = spec(X[(engs[0], c, n)]); tr = tracks(f, S, OCT(c) * 440 * 2 ** ((n - 69) / 12))
                print('%-7s %2d %-8s %8.3f Hz' % (c, n, 'polyBLEP', tr[min(ti, len(tr) - 1)]),
                      ' '.join('%+6.2f' % v for v in model(tr[min(ti, len(tr) - 1)], sq)))
        for e in engs[1:]:
            d = np.nanmean([D[(e, n)] - D[(engs[0], n)] for n in NOTES], 0)
            s = np.nanstd([D[(e, n)] - D[(engs[0], n)] for n in NOTES], 0)
            print('%-7s mean %-8s - ref ' % (c, os.path.basename(e)[:8]) + ' '.join('%+6.2f' % v for v in d))
            print('%-7s   sd over keys      ' % c + ' '.join('%6.2f' % v for v in s))


if __name__ == '__main__':
    main()
