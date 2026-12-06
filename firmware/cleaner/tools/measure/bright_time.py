# SPDX-License-Identifier: GPL-3.0-only
"""bright_time.py PATCH.raw [ENGINE ...]: a held note's brightness over time, rendered on each ENGINE as a black box
(default: the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN). Notes NOTES (36,48,60,72), velocities
VELS (40,100,127), key held HOLD s (8) then released for REL s (4), R renders with other start blocks (R=2).
Per frame (0.2 s Hann, hop 0.1 s; both channels): the total level, the spectral centroid, and the levels of the
note's harmonics H (1,2,4,8,16,32; 0.5: the sub) (+-3 % bands, at least +-2 bins). Printed per note / velocity at the times TIMES:
second engine minus first (dB) per harmonic, the total level's difference, the centroid's difference (semitones);
the scatter: the R renders' standard error of the difference (dB, mean over the harmonics). ABS=1: also the first engine's
harmonic levels (dB). SUM=1: instead power means per phase (the filter envelope's decay 0.1-0.6 s, held 1 s - HOLD,
released), summary() below.
MOD=b:v,b:v: bytes of the patch changed (e.g. 113:0 the effects' send off, 97:0 unison off).
Importable: frames(x, f0) -> (t, total dB, centroid Hz, harmonic dB [len(H)])."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

H = [float(x) for x in os.environ.get('H', '1,2,4,8,16,32').split(',')]
NOTES = [int(x) for x in os.environ.get('NOTES', '36,48,60,72').split(',')]
VELS = [int(x) for x in os.environ.get('VELS', '40,100,127').split(',')]
HOLD = float(os.environ.get('HOLD', '8'))
REL = float(os.environ.get('REL', '4'))
R = int(os.environ.get('R', '2'))
PRE = [30, 41, 53, 67, 79, 97][:R]
TIMES = [float(x) for x in os.environ.get('TIMES', '0.1,0.3,0.6,1,1.5,2,3,4,6,7.9,8.3,8.6,9,10,11').split(',')]
WIN, HOP = 0.2, 0.1


def f0_of(n):
    return 440.0 * 2 ** ((n - 81) / 12)        # (the engines' note 69 plays 220 Hz)


def frames(x, f0):
    n = int(WIN * mlab.FS); hop = int(HOP * mlab.FS); w = np.hanning(n)
    f = np.fft.rfftfreq(n, 1 / mlab.FS); df = f[1]
    T, L, C, HL = [], [], [], []
    for i in range(0, len(x) - n, hop):
        S = sum(np.abs(np.fft.rfft(x[i:i + n, c] * w)) ** 2 for c in range(x.shape[1]))
        tot = S.sum() + 1e-30
        T.append((i + n / 2) / mlab.FS); L.append(10 * np.log10(tot)); C.append(float((S * f).sum() / tot))
        row = []
        for k in H:
            fk = k * f0; b = max(0.03 * fk, 2 * df)
            m = (f > fk - b) & (f < fk + b)
            row.append(10 * np.log10(S[m].sum() + 1e-30) if fk < mlab.FS / 2 and m.any() else np.nan)
        HL.append(row)
    return np.array(T), np.array(L), np.array(C), np.array(HL)


def mods(p):
    for kv in filter(None, os.environ.get('MOD', '').split(',')):
        k, v = kv.split(':'); p[int(k)] = int(v)
    return p


def summary(out, e0, e1):
    """SUM=1: per note / velocity and phase (0.1-0.6 s the filter envelope's decay, 1 s - HOLD held, HOLD+0.1 - +2 s
    released) the power means over the frames and renders; second minus first engine (dB) per harmonic, '.' where the
    first engine's harmonic is more than FLOOR dB (60) under its loudest in that phase (its noise floor)"""
    fl = float(os.environ.get('FLOOR', '60'))
    ph = [('dec', 0.1, 0.6), ('held', 1.0, HOLD - 0.1), ('rel', HOLD + 0.1, HOLD + 2.0)]
    print('second minus first engine (dB), power means; columns: total, centroid (st), h%s' % ' h'.join('%g' % k for k in H))
    pm = lambda z: 10 * np.log10(np.mean(10 ** (np.asarray(z) / 10), axis=0))
    for n in NOTES:
        for v in VELS:
            row = 'n%-3d v%-3d' % (n, v)
            for name, t0, t1 in ph:
                A, B = [], []
                for r in PRE:
                    t, La, Ca, Ha = out[(e0, n, v, r)]; _, Lb, Cb, Hb = out[(e1, n, v, r)]
                    s = (t >= t0) & (t <= t1)
                    A.append((pm(La[s]), np.mean(Ca[s]), pm(Ha[s]))); B.append((pm(Lb[s]), np.mean(Cb[s]), pm(Hb[s])))
                la, lb = np.mean([a[0] for a in A]), np.mean([b[0] for b in B])
                ha, hb = pm([a[2] for a in A]), pm([b[2] for b in B])
                ca, cb = np.mean([a[1] for a in A]), np.mean([b[1] for b in B])
                row += ' | %s %+5.1f %+5.1f ' % (name, lb - la, 12 * np.log2(cb / ca)) + ' '.join(
                    '%+5.1f' % (y - x) if x > np.nanmax(ha) - fl else '    .' for x, y in zip(ha, hb))
            print(row)


def main():
    p = mods(bytearray(open(sys.argv[1], 'rb').read()))
    engs = sys.argv[2:] or [os.environ['MLAB_REFENG'], mlab.CLN]
    ev = lambda n, v: [('on', n, v), ('run', mlab.units(HOLD)), ('off', n), ('run', mlab.units(REL))]
    jobs = [(e, n, v, r) for n in NOTES for v in VELS for r in PRE for e in engs]

    def job(j):
        e, n, v, r = j
        return frames(mlab.render(e, p, ev(n, v), pre=r), f0_of(n))
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        out = dict(zip(jobs, ex.map(job, jobs)))
    e0, e1 = engs[0], engs[-1]
    if os.environ.get('SUM'):
        summary(out, e0, e1)
        return
    for n in NOTES:
        for v in VELS:
            t = out[(e0, n, v, PRE[0])][0]
            idx = [int(np.argmin(np.abs(t - x))) for x in TIMES]
            print('note %d vel %d: %s minus %s; columns: t s, level ref dB, d level, d centroid st, d h%s, se'
                  % (n, v, os.path.basename(e1), os.path.basename(e0), ' h'.join('%g' % k for k in H)))
            for i in idx:
                a = np.array([out[(e0, n, v, r)][3][i] for r in PRE]); b = np.array([out[(e1, n, v, r)][3][i] for r in PRE])
                la = np.mean([out[(e0, n, v, r)][1][i] for r in PRE]); lb = np.mean([out[(e1, n, v, r)][1][i] for r in PRE])
                ca = np.mean([out[(e0, n, v, r)][2][i] for r in PRE]); cb = np.mean([out[(e1, n, v, r)][2][i] for r in PRE])
                d = b - a
                se = np.nanmean(np.std(d, axis=0, ddof=1) / np.sqrt(len(PRE))) if len(PRE) > 1 else np.nan
                print('  %5.1f %7.1f %+6.2f %+6.2f ' % (t[i], la, lb - la, 12 * np.log2(cb / ca))
                      + ' '.join('%+6.1f' % x for x in np.nanmean(d, axis=0)) + '  %4.2f' % se
                      + ('   ref h: ' + ' '.join('%6.1f' % x for x in np.nanmean(a, axis=0)) if os.environ.get('ABS') else ''))


if __name__ == '__main__':
    main()
