# SPDX-License-Identifier: GPL-3.0-only
"""line_laws.py PATCH.raw WHAT [ENGINE ...]: laws behind a held note's line levels, rendered on each ENGINE as a black box
(default: the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN). The base is decomp.py's bare patch
(o3_bal.reduced, osc 2's FM off, sub off, osc 3 off, EQ gains 64). WHAT:
  uni     unison 2, osc 1 alone: the voices' pitch (cents) and level at osc 1's 8th harmonic, unison detune 0-127
  fx:B    the element switched by patch bytes B (comma list, the patch's values against the bare ones, e.g. 113 the
          effects' send): its gain on each line (the line's power with it over without), osc 1 alone (saw), notes
          52-76, harmonics 1-16; per engine the mean and spread of the gain by frequency band, and host minus reference
  o2lvl   osc 2 alone (balance 127, sub off), FM off: its level (lines 1-12) against osc 1 alone (balance 0) at the same
          note, semitone byte 64/76/88/100 (0/+12/+24/+36), detune 0, notes 40/52/64/76
  o2pitch osc 2 alone: its pitch error in cents (8th harmonic's peak against the nominal), semitone 64..100, detune
          0/32/63/100
  fm      osc 2 alone at +24 (semitone 88), mode 0, amount 0-127: the lines' power in bands around osc 2's harmonics
          1-4 and the sidebands at +-osc 1's frequency, total power; notes 52/64/76
E4 (64) velocity 100 held 3 s (6 s for uni, fx), 0.5 s onwards, both channels."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab, o3_bal, decomp

FS = mlab.FS
O2_SEMI, O2_DET, OSC_BAL, SUB_VOL, UNISON, UNI_DET = 25, 26, 33, 34, 97, 98
JOBS = int(os.environ.get('JOBS', '4'))


def ev(key, sec):
    return [('on', key, 100), ('run', mlab.units(sec)), ('off', key), ('run', mlab.units(0.5))]


def spec(x, sec, pad=1):
    a, b = int(0.5 * FS), int((sec - 0.05) * FS)
    s = x[a:b]; w = np.hanning(len(s)); n = len(s) * pad
    S = sum(np.abs(np.fft.rfft(s[:, c] * w, n)) ** 2 for c in range(2)) / (np.sum(w) / 2) ** 2 / 2
    return np.fft.rfftfreq(n, 1 / FS), S


def band(f, S, fc, rel=0.015):
    return S[np.abs(f / fc - 1) < rel].sum() + 1e-30


def run(engs, jobs):
    with ThreadPoolExecutor(JOBS) as ex:
        return list(ex.map(lambda j: mlab.render(*j), [(e,) + j for e in engs for j in jobs]))


def peaks(f, S, fc, cents=80, floor=-25):
    m = np.abs(1200 * np.log2(np.maximum(f, 1) / fc)) < cents
    ff, ss = f[m], S[m]
    pk = [i for i in range(1, len(ss) - 1) if ss[i] >= ss[i - 1] and ss[i] >= ss[i + 1] and ss[i] > ss.max() * 10 ** (floor / 10)]
    out = []
    for i in pk:                                         # (parabolic interpolation on the dB)
        y0, y1, y2 = 10 * np.log10(ss[i - 1:i + 2])
        d = 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2)
        out.append((1200 * np.log2((ff[i] + d * (ff[1] - ff[0])) / fc), y1 - 0.25 * (y0 - y2) * d))
    return out


def uni(base, engs):
    vals = [0, 8, 16, 32, 50, 64, 80, 100, 127]
    jobs = []
    for v in vals:
        p = bytearray(base); p[OSC_BAL] = 0; p[UNISON] = 1; p[UNI_DET] = v
        jobs.append((p, ev(64, 6.0)))
    xs = run(engs, jobs)
    fc = decomp.F0 * 2 * 8
    print('unison 2, osc 1 alone, E4: peaks at osc 1\'s 8th harmonic (%.1f Hz): cents:dB' % fc)
    for k, e in enumerate(engs):
        for i, v in enumerate(vals):
            f, S = spec(xs[k * len(vals) + i], 6.0, 4)
            pk = sorted(peaks(f, S, fc), key=lambda t: -t[1])[:4]
            print('%-8s det %3d: %s' % (os.path.basename(e)[:8], v, '  '.join('%+.2f:%.1f' % t for t in sorted(pk))))


def fx(base, pat, bts, engs):
    notes = list(range(52, 77))
    jobs = []
    for n in notes:
        for on in (0, 1):
            p = bytearray(base); p[OSC_BAL] = 0
            if on:
                for b in bts: p[b] = pat[b]
            jobs.append((p, ev(n, 6.0)))
    xs = run(engs, jobs)
    G = []
    for k, e in enumerate(engs):
        g = []
        for i, n in enumerate(notes):
            f0 = 440 * 2 ** ((n - 69 - 12) / 12)
            a, b = spec(xs[k * len(jobs) + 2 * i], 6.0), spec(xs[k * len(jobs) + 2 * i + 1], 6.0)
            g.append([(f0 * h, 10 * np.log10(band(*b, f0 * h, 0.004) / band(*a, f0 * h, 0.004))) for h in range(1, 17)])
        G.append(np.array(g).reshape(-1, 2))
    edges = [0, 150, 300, 600, 1200, 2400, 5000]
    print('bytes %s: the gain on the lines (dB), osc 1 alone, notes 52-76, harmonics 1-16: mean / sd per band' % bts)
    print('%-12s' % 'band Hz' + ''.join('%14s' % ('%d-%d' % (edges[i], edges[i + 1])) for i in range(len(edges) - 1)))
    for k, e in enumerate(engs):
        fr, g = G[k][:, 0], G[k][:, 1]
        print('%-12s' % os.path.basename(e)[:12] + ''.join('%8.2f/%5.2f' % (g[(fr >= edges[i]) & (fr < edges[i + 1])].mean(),
              g[(fr >= edges[i]) & (fr < edges[i + 1])].std()) for i in range(len(edges) - 1)))
    if len(engs) == 2:
        fr, d = G[0][:, 0], G[1][:, 1] - G[0][:, 1]
        print('%-12s' % 'diff' + ''.join('%8.2f/%5.2f' % (d[(fr >= edges[i]) & (fr < edges[i + 1])].mean(),
              d[(fr >= edges[i]) & (fr < edges[i + 1])].std()) for i in range(len(edges) - 1)))
        for fq in (247, 330, 494, 659, 1318, 1978):
            j = np.argsort(np.abs(fr - fq))[:3]
            print('  near %4d Hz: ' % fq + '  '.join('%.0f Hz ref %+.2f host %+.2f' % (fr[i], G[0][i, 1], G[1][i, 1]) for i in j))


def o2lvl(base, engs):
    notes, semis = [40, 52, 64, 76], [64, 76, 88, 100]
    jobs = []
    for n in notes:
        p = bytearray(base); p[OSC_BAL] = 0; p[SUB_VOL] = 0; jobs.append((p, ev(n, 3.0)))
        for s in semis:
            p = bytearray(base); p[OSC_BAL] = 127; p[SUB_VOL] = 0; p[O2_SEMI] = s; p[O2_DET] = 0; jobs.append((p, ev(n, 3.0)))
    xs = run(engs, jobs)
    L = np.zeros((len(engs), len(notes), len(semis)))
    for k in range(len(engs)):
        for i, n in enumerate(notes):
            f1 = 440 * 2 ** ((n - 69 - 12) / 12)
            r = spec(xs[k * len(jobs) + i * 5], 3.0)
            p1 = sum(band(*r, f1 * h) for h in range(1, 13))
            for j, s in enumerate(semis):
                f2 = f1 * 2 ** ((s - 64) / 12)
                q = spec(xs[k * len(jobs) + i * 5 + 1 + j], 3.0)
                p2 = sum(band(*q, f2 * h) for h in range(1, 13) if f2 * h < 20000)
                p1h = sum(band(*r, f1 * h) for h in range(1, 13) if f2 * h < 20000)
                L[k, i, j] = 10 * np.log10(p2 / p1h)
    print('osc 2 alone against osc 1 alone (dB, lines 1-12 below 20 kHz), FM off, detune 0')
    print('%-10s' % 'note' + ''.join('%8s' % ('+%d' % (s - 64)) for s in semis))
    for k, e in enumerate(engs):
        for i, n in enumerate(notes):
            print('%-4s %-5d' % (os.path.basename(e)[:4], n) + ''.join('%8.2f' % v for v in L[k, i]))
    if len(engs) == 2:
        for i, n in enumerate(notes):
            print('diff %-5d' % n + ''.join('%8.2f' % v for v in L[1, i] - L[0, i]))


def o2pitch(base, engs):
    semis, dets = [64, 65, 67, 70, 71, 76, 79, 83, 88, 94, 100], [0, 32, 63, 100]
    jobs = []
    for d in dets:
        for s in semis:
            p = bytearray(base); p[OSC_BAL] = 127; p[SUB_VOL] = 0; p[O2_SEMI] = s; p[O2_DET] = d; jobs.append((p, ev(52, 3.0)))
    xs = run(engs, jobs)
    print('osc 2 alone, E3 (osc 1 at %.2f Hz): the 4th harmonic\'s peak, cents against the semitone\'s nominal' % (440 * 2 ** ((52 - 81) / 12)))
    print('%-14s' % 'semi' + ''.join('%8s' % ('%+d' % (s - 64)) for s in semis))
    C = np.zeros((len(engs), len(dets), len(semis)))
    for k, e in enumerate(engs):
        for a, d in enumerate(dets):
            for b, s in enumerate(semis):
                fc = 440 * 2 ** ((52 - 81 + s - 64) / 12) * 4
                f, S = spec(xs[k * len(jobs) + a * len(semis) + b], 3.0, 4)
                pk = max(peaks(f, S, fc, 60), key=lambda t: t[1])
                C[k, a, b] = pk[0]
            print('%-4s det %3d  ' % (os.path.basename(e)[:4], d) + ''.join('%8.2f' % v for v in C[k, a]))
    if len(engs) == 2:
        for a, d in enumerate(dets):
            print('diff det %3d  ' % d + ''.join('%8.2f' % v for v in C[1, a] - C[0, a]))


def fm(base, engs):
    amts, notes = [0, 16, 32, 48, 64, 80, 96, 112, 127], [52, 64, 76]
    jobs = []
    for n in notes:
        for a in amts:
            p = bytearray(base); p[OSC_BAL] = 127; p[SUB_VOL] = 0; p[o3_bal.O2_FM] = a; jobs.append((p, ev(n, 3.0)))
    xs = run(engs, jobs)
    names = ['h1', 'h1-1', 'h1+1', 'h2', 'h3', 'h4', 'tot']
    print('osc 2 alone at +24, mode 0: line bands (+-1.5 %%) at osc 2\'s harmonics and h1 +-osc 1 (dB re total at amount 0)')
    R = {}
    for k, e in enumerate(engs):
        for i, n in enumerate(notes):
            f1 = 440 * 2 ** ((n - 81) / 12); f2 = 4 * f1
            for j, a in enumerate(amts):
                f, S = spec(xs[k * len(jobs) + i * len(amts) + j], 3.0)
                v = [band(f, S, f2), band(f, S, f2 - f1), band(f, S, f2 + f1), band(f, S, 2 * f2), band(f, S, 3 * f2),
                     band(f, S, 4 * f2), S[f > 20].sum()]
                if j == 0: t0 = v[-1]
                R[k, i, j] = 10 * np.log10(np.array(v) / t0)
    for i, n in enumerate(notes):
        print('note %d' % n + '  (ref / host-ref)')
        print('%-6s' % 'amt' + ''.join('%14s' % c for c in names))
        for j, a in enumerate(amts):
            r = R[0, i, j]; d = R[len(engs) - 1, i, j] - r
            print('%-6d' % a + ''.join('%7.1f/%+6.2f' % (r[c], d[c]) for c in range(len(names))))


def main():
    pat = bytearray(open(sys.argv[1], 'rb').read())
    what = sys.argv[2]
    engs = sys.argv[3:] or [os.environ['MLAB_REFENG'], mlab.CLN]
    base = decomp.bare(bytearray(pat))                    # (LFO 3 off: its vibrato)
    if what == 'uni': uni(base, engs)
    elif what.startswith('fx:'): fx(base, pat, [int(b) for b in what[3:].split(',')], engs)
    elif what == 'o2lvl': o2lvl(base, engs)
    elif what == 'o2pitch': o2pitch(base, engs)
    elif what == 'fm': fm(base, engs)


if __name__ == '__main__':
    main()
