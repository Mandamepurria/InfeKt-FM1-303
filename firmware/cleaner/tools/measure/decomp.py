# SPDX-License-Identifier: GPL-3.0-only
"""decomp.py PATCH.raw [ENGINE ...]: a held note's line levels decomposed by the patch's elements, rendered on each
ENGINE as a black box (default: the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN).
E4 velocity 100 held 6 s (o3_bal.py's events and analysis: both channels, +-1.5 % bands, 0.5-5.5 s), R renders with
other start blocks (R=5). Two series:
  + the elements added one at a time to a bare patch (o3_bal.reduced, osc 2's FM off, the sub off, LFO 3's amount 0, osc 3 off, the
    EQ's gains 64): sub, LFO 3, FM amount 32/64/96/the patch's, LFO 2 -> FM, the matrix, osc 3, unison, the filters, chorus,
    phaser, EQ, the effects' send (the last step is the patch)
  - the patch with one element at a time back at its bare value
Printed: host minus reference per line (dB) and its scatter (the standard error of the R renders' mean, both engines
combined, dB); the step's change of the difference against the step before.
NOTES=A-B: instead the patch with and without its effects (and unison) at keys A-B (by_notes)."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab, o3_bal

PB = mlab.PB
R = int(os.environ.get('R', '5'))
PRE = [30, 41, 53, 67, 79, 97, 113, 131][:R]
EQG = (PB + 92, PB + 95, PB + 96)
F0 = o3_bal.F0
PART = [('sub 82', 1), ('247', 3), ('o1 165', 2), ('o1 330', 4), ('o1 494', 6), ('o2 659', 8), ('o2 1318', 16),
        ('o2 1978', 24), ('o2 2637', 32)]
FILT = list(range(40, 54))
L3_AMT = PB + 12                                     # (LFO 3's amount)
ELEM = [  # name, bytes taken from the patch
    ('sub', [o3_bal.SUB_VOL]), ('lfo3', [L3_AMT]), ('fm', [o3_bal.O2_FM]), ('lfo2fm', [o3_bal.L2_FM]),
    ('matrix', [o3_bal.MX + 3 * i for i in range(5)]), ('osc3', [o3_bal.O3_MODE]), ('unison', [o3_bal.UNISON]),
    ('filters', FILT), ('chorus', [o3_bal.CHORUS_MIX]), ('phaser', [o3_bal.PH_MIX]), ('eq', list(EQG)),
    ('fxsend', [o3_bal.FX_SEND])]


def bare(p):
    o3_bal.reduced(p); o3_bal.nofm(p)
    p[o3_bal.SUB_VOL] = 0; p[L3_AMT] = 0
    for i in EQG: p[i] = 64
    return p


def cases(pat):
    b = bare(bytearray(pat))
    C, cur = [('+ bare', bytes(b))], bytearray(b)
    for nm, idx in ELEM:
        if nm == 'fm':
            for a in (32, 64, 96):
                cur[o3_bal.O2_FM] = a; C.append(('+ fm %d' % a, bytes(cur)))
        for i in idx: cur[i] = pat[i]
        C.append(('+ ' + nm, bytes(cur)))
    assert bytes(cur) == bytes(pat), [i for i in range(256) if cur[i] != pat[i]]
    for nm, idx in ELEM:
        q = bytearray(pat)
        for i in idx: q[i] = b[i]
        C.append(('- ' + nm, bytes(q)))
    return C


def levels(x, f0=F0):
    f, S = o3_bal.spectrum(x)
    return np.array([10 * np.log10(S[np.abs(f / (f0 * k) - 1) < 0.015].sum() + 1e-30) for _, k in PART])


def by_notes(pat, engs, notes):
    """the patch and the patch without its effects at other keys: host minus reference per line, its mean and spread over
    the keys (the effects' and the voices' fine structure: a line's difference at one key against its neighbours')"""
    b = bare(bytearray(pat))
    def off(names):
        q = bytearray(pat)
        for nm, idx in ELEM:
            if nm in names:
                for i in idx: q[i] = b[i]
        return bytes(q)
    C = [('patch', bytes(pat)), ('- fxsend', off(['fxsend'])), ('- fx all', off(['fxsend', 'chorus', 'phaser'])),
         ('- fx, unison', off(['fxsend', 'chorus', 'phaser', 'unison']))]
    pres = PRE[:2]
    jobs = [(e, p, [('on', n, 100)] + o3_bal.EV[1:2] + [('off', n), o3_bal.EV[3]], None, pre)
            for e in engs for _, p in C for n in notes for pre in pres]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        xs = list(ex.map(lambda j: mlab.render(*j), jobs))
    L = np.array([levels(x, 440.0 * 2 ** ((j[2][0][1] - 69 - 24) / 12)) for x, j in zip(xs, jobs)])
    P = (10 ** (L / 10)).reshape(len(engs), len(C), len(notes), len(pres), len(PART)).mean(axis=3)
    D = 10 * np.log10(P[-1] / P[0])                                   # (case, note, line)
    print('host minus reference per line (dB) at keys %d-%d (lines named for E4), %d renders a key' % (notes[0], notes[-1], len(pres)))
    print('%-14s %-6s' % ('case', '') + ''.join('%9s' % n for n, _ in PART))
    for c, (nm, _) in enumerate(C):
        for i, n in enumerate(notes):
            print('%-14s %-6s' % (nm if i == 0 else '', 'key%d' % n) + ''.join('%9.2f' % v for v in D[c, i]))
        print('%-14s %-6s' % ('', 'mean') + ''.join('%9.2f' % v for v in D[c].mean(axis=0)))
        print('%-14s %-6s' % ('', 'sd') + ''.join('%9.2f' % v for v in D[c].std(axis=0, ddof=1)))


def main():
    pat = bytearray(open(sys.argv[1], 'rb').read())
    engs = sys.argv[2:] or [os.environ['MLAB_REFENG'], mlab.CLN]
    if os.environ.get('NOTES'):
        a, z = map(int, os.environ['NOTES'].split('-'))
        return by_notes(pat, engs, list(range(a, z + 1)))
    C = cases(pat)
    jobs = [(e, p, o3_bal.EV, None, pre) for e in engs for _, p in C for pre in PRE]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        L = np.array(list(ex.map(lambda j: levels(mlab.render(*j)), jobs))).reshape(len(engs), len(C), R, len(PART))
    P = 10 ** (L / 10)
    M = 10 * np.log10(P.mean(axis=2))                                 # (engine, case, line): the mean power
    SE = 10 / np.log(10) * P.std(axis=2, ddof=1) / np.sqrt(R) / P.mean(axis=2)
    print('lines (dB), mean power of %d renders; diff = %s minus %s; se = the diff\'s standard error' % (
        R, os.path.basename(engs[-1]), os.path.basename(engs[0])))
    print('%-14s %-6s' % ('case', '') + ''.join('%9s' % n for n, _ in PART))
    prev = None
    for c, (nm, _) in enumerate(C):
        print('%-14s %-6s' % (nm, 'ref') + ''.join('%9.2f' % v for v in M[0, c]))
        if len(engs) < 2: continue
        d = M[-1, c] - M[0, c]; se = np.hypot(SE[0, c], SE[-1, c])
        print('%-14s %-6s' % ('', 'diff') + ''.join('%9.2f' % v for v in d))
        print('%-14s %-6s' % ('', 'se') + ''.join('%9.2f' % v for v in se))
        if nm[0] == '+' and prev is not None:
            print('%-14s %-6s' % ('', 'step') + ''.join('%9.2f' % v for v in d - prev))
        if nm[0] == '-':
            print('%-14s %-6s' % ('', 'vs pat') + ''.join('%9.2f' % v for v in d - full))
        prev = d
        if nm == '+ fxsend': full = d


if __name__ == '__main__':
    main()
