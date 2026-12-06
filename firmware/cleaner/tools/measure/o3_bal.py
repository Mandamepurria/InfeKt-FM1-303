# SPDX-License-Identifier: GPL-3.0-only
"""o3_bal.py PATCH.raw [ENGINE ...]: osc 3's mode 1 and the oscillator balance in a held note, rendered on each ENGINE as
a black box (default: the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN).
E4 (64) velocity 100 held 6 s, then 3 s of release; the power of the lines (both channels, a band of +-1.5 % around
each nominal frequency: detune and unison stay inside) over 0.5-5.5 s after the onset, the mean power of R renders
with other start blocks (other phases; R=3). The partials named: the sub and osc 1 of the patch measured first
(osc 1 one octave under the key: 82 / 165 / 247 / 330 / 494 Hz, osc 2 at +24 semitones from osc 1: 659 / 1318 /
1978 Hz). The cases, each a change of PATCH:
    1  the patch                   2  osc 3 off (mode 0)
    3  "reduced": unison off, osc 3 off, the matrix off, filter 1 an open low pass alone (balance 0 to filter 1,
       resonance 0, envelope 0), the effects' send, chorus and phaser mix 0; osc balance 64, then 0, 32, 96, 127
    3f as 3 with osc 2's FM off (amount 0, LFO 2 -> FM 64): the balance law alone
    4  as 3, osc balance 127 (osc 2 alone, the sub off), osc 2 at semitone 0: detune 0 / 63, osc 3 mode 0 / 1; and
       mode 1 with osc 2 at +24 (balance 64, 127); 4f the same with osc 2's FM off
    5  the patch with unison off
Case 4 also reads the lines' fine structure at osc 2's 16th harmonic (peaks within 60 cents, their offset in cents
and level): what osc 3 in mode 1 adds."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

PB = mlab.PB
O2_SEMI, O2_DET, OSC_BAL, SUB_VOL, CUT1, RESO1, FENV1, F_BAL, F1_MODE, UNISON = 25, 26, 33, 34, 40, 42, 44, 48, 51, 97
O2_FM, L2_FM = 27, 87
CHORUS_MIX, FX_SEND, O3_MODE, PH_MIX, MX = 105, 113, PB + 41, PB + 85, PB + 64
KEY, VEL = 64, 100
EV = [('on', KEY, VEL), ('run', mlab.units(6.0)), ('off', KEY), ('run', mlab.units(3.0))]
R = int(os.environ.get('R', '3'))
PRE = [30, 41, 53, 67, 79][:R]
F0 = 440.0 * 2 ** ((KEY - 69 - 24) / 12)          # 82.4 Hz: the sub
PART = [('sub 82', 1), ('247', 3), ('o1 165', 2), ('o1 330', 4), ('o1 494', 6), ('o2 659', 8), ('o2 1318', 16),
        ('o2 1978', 24)]


def reduced(p):
    p[UNISON] = 0; p[O3_MODE] = 0
    for i in range(5): p[MX + 3 * i] = 0                     # (the matrix' sources off)
    p[F_BAL] = 0; p[F1_MODE] = 0; p[CUT1] = 127; p[RESO1] = 0; p[FENV1] = 0
    p[FX_SEND] = 0; p[CHORUS_MIX] = 0; p[PH_MIX] = 0
    return p


def nofm(p):
    p[O2_FM] = 0; p[L2_FM] = 64                             # (osc 2's FM off: the amount and LFO 2's)
    return p


def cases(base):
    def mk(name, f):
        p = bytearray(base); f(p); return (name, p)
    C = [mk('1 patch', lambda p: None), mk('2 osc3 off', lambda p: p.__setitem__(O3_MODE, 0))]
    for b in (64, 0, 32, 96, 127):
        C.append(mk('3 red bal %d' % b, lambda p, b=b: (reduced(p), p.__setitem__(OSC_BAL, b))))
    for b in (64, 0, 32, 96, 127):
        C.append(mk('3f red-FM bal %d' % b, lambda p, b=b: (reduced(p), nofm(p), p.__setitem__(OSC_BAL, b))))
    for fm in (0, 1):
        for det in (0, 63):
            for m in (0, 1):
                C.append(mk('4%s o2 0/%d o3m%d' % ('f' if not fm else '', det, m), lambda p, det=det, m=m, fm=fm: (reduced(p),
                         None if fm else nofm(p), p.__setitem__(OSC_BAL, 127), p.__setitem__(SUB_VOL, 0),
                         p.__setitem__(O2_SEMI, 64), p.__setitem__(O2_DET, det), p.__setitem__(O3_MODE, m))))
    for fm in (0, 1):
        t = '' if fm else 'f'
        C.append(mk('4%s +24 o3m1 bal64' % t, lambda p, fm=fm: (reduced(p), None if fm else nofm(p), p.__setitem__(O3_MODE, 1))))
        for m in (0, 1):
            C.append(mk('4%s +24 o3m%d bal127' % (t, m), lambda p, fm=fm, m=m: (reduced(p), None if fm else nofm(p),
                     p.__setitem__(OSC_BAL, 127), p.__setitem__(SUB_VOL, 0), p.__setitem__(O3_MODE, m))))
    C.append(mk('5 unison off', lambda p: p.__setitem__(UNISON, 0)))
    return C


def spectrum(x):
    a, b = int(0.5 * mlab.FS), int(5.5 * mlab.FS)
    s = x[a:b]; w = np.hanning(len(s))
    S = sum(np.abs(np.fft.rfft(s[:, c] * w)) ** 2 for c in range(2)) / (np.sum(w) / 2) ** 2 / 2
    return np.fft.rfftfreq(len(s), 1 / mlab.FS), S


def analyse(xs, fine_h=None, fine_f0=None):
    sp = [spectrum(x) for x in xs]
    f = sp[0][0]; S = np.mean([s for _, s in sp], axis=0)
    lv = [10 * np.log10(S[np.abs(f / (F0 * k) - 1) < 0.015].sum() + 1e-30) for _, k in PART]
    fine = None
    if fine_h:
        fc = fine_f0 * fine_h
        m = np.abs(1200 * np.log2(np.maximum(f, 1) / fc)) < 60
        ff, ss = f[m], S[m]
        pk = [i for i in range(1, len(ss) - 1) if ss[i] >= ss[i - 1] and ss[i] >= ss[i + 1] and ss[i] > ss.max() * 10 ** (-1.2)]
        fine = 'band %.2f dB, peaks (cents: dB re max) ' % (10 * np.log10(ss.sum())) + ' '.join(
            '%+.1f:%.1f' % (1200 * np.log2(ff[i] / fc), 10 * np.log10(ss[i] / ss.max())) for i in pk)
    return lv, fine


def main():
    patch = bytearray(open(sys.argv[1], 'rb').read())
    engs = sys.argv[2:] or [os.environ['MLAB_REFENG'], mlab.CLN]
    C = cases(patch)
    jobs = [(e, p, EV, None, pre) for e in engs for _, p in C for pre in PRE]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        xs = list(ex.map(lambda j: mlab.render(*j), jobs))
    res = {}
    k = 0
    for e in engs:
        for nm, _ in C:
            fh = 16 if ' o2 0/' in nm else None
            res[e, nm] = analyse(xs[k:k + R], fh, F0 * 2); k += R
    print('partial levels (dB), mean power of %d renders, 0.5-5.5 s; engines: %s' % (R, ', '.join(os.path.basename(e) for e in engs)))
    print('%-20s %-8s' % ('case', 'engine') + ''.join('%9s' % n for n, _ in PART))
    for nm, _ in C:
        for e in engs:
            print('%-20s %-8s' % (nm, os.path.basename(e)[:8]) + ''.join('%9.2f' % v for v in res[e, nm][0]))
        if len(engs) == 2:
            d = np.array(res[engs[1], nm][0]) - np.array(res[engs[0], nm][0])
            print('%-20s %-8s' % ('', 'diff') + ''.join('%9.2f' % v for v in d))
    for nm, _ in C:
        if ' o2 0/' in nm:
            for e in engs:
                print('fine %-20s %-8s h16 of osc 2 (+-60 cents): %s' % (nm, os.path.basename(e)[:8], res[e, nm][1]))


if __name__ == '__main__':
    main()
