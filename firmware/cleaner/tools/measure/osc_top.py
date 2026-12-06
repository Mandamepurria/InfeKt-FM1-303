# SPDX-License-Identifier: GPL-3.0-only
"""osc_top.py WHAT REF ENGINE [ENGINE2 ...]: the oscillators' top end (docs/treble-survey.md, part 2), every engine a
black box (mlab.render; the first ENGINE the reference, MLAB_REFENG). Base: the init patch with both filters open
(cutoffs 127, resonance 0, envelope amounts 0), amp envelope held at full, no effects, no saturation, unison off; one
note (velocity 100) held 1.6 s, the window 0.3-1.6 s, both channels' power; STARTS start blocks (default 30,53,79)
power-averaged.

  bands   signed third-octave band differences (engine minus reference, dB) 2-20 kHz, absolute (the raw level) and
          aligned on 0.2-1.6 kHz, for the sweeps: osc 1 alone (saw, pulse), osc 2 alone (semitone 0 / +12 / +24, saw,
          pulse), osc 2 FM (amount 0/64/96/112/127, sine and saw carrier, modes 0-2), sync; keys 36-96.
  lines   per harmonic: the line levels of the plain waves (osc 1 / osc 2, saw and pulse, keys 36-96) as engine minus
          reference against the line's frequency: the top law.
  delay   the delay's own response: the init saw (osc 1, key 60) held 0.3 s with amp release 0, delay mode 1, send 127,
          feedback 64, depth 0, colour 0 / 32 / 64 / 96 / 127, time 40; per engine the tail's bands (0.4-3 s, echoes
          only) minus the dry note's (0.05-0.28 s), and engine minus reference of that, 2-23 kHz; also the tail's level
          above 14 kHz re its 1-2 kHz bands.
  fit     osc 2's own step response (engine switch SY_O2_TOP, sy_cln_osc.inc): host engines built with CO_O2_C1 / C2
          on a grid (GRID="c1,c1,..;c2,c2,.."), each against the reference on osc 2 alone (saw, pulse; semitones 0 /
          +24; keys 36, 60, 84): the rms of the aligned band differences 4-20 kHz and the mean per band. The grid's
          centre comes from the model T(f / R) (R the tick rate, 74-94 kHz) fitted to the band differences (FIT_R).
CACHE (default build/treble/osc_cache), JOBS (default 4), SEL (a substring of the case names)."""
import hashlib, os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
CB = 25 * 2 ** (np.arange(31) / 3)
STARTS = [int(a) for a in os.environ.get('STARTS', '30,53,79').split(',')]
JOBS = int(os.environ.get('JOBS', '4'))
CACHE = os.environ.get('CACHE', os.path.join(mlab.ROOT, 'build', 'treble', 'osc_cache'))
INIT = os.environ.get('INIT_RAW', os.path.join(os.path.dirname(os.environ.get('MLAB_REFENG', '')), 'bank', 'init.raw'))   # (the
# measuring instrument's folder holds the init patch)
T0, T1 = 0.3, 1.6
SAW, PULSE, SINE = 64, 127, 0


def base():
    p = bytearray(open(INIT, 'rb').read())
    for b, v in ((40, 127), (41, 127), (42, 0), (43, 0), (44, 0), (45, 0), (49, 0), (51, 0), (52, 0), (53, 0),
                 (59, 0), (60, 0), (61, 127), (63, 0), (97, 0), (105, 0), (113, 0), (128 + 85, 0), (128 + 100, 0),
                 (128 + 41, 0), (37, 0), (38, 0), (34, 0), (27, 0), (28, 0), (26, 0), (20, 64), (25, 64), (94, 0),
                 (128 + 34, 0)):
        p[b] = v
    return p


def osc(which, shape, semi2=0, fm=0, mode=0, sync=0, s1=0):
    p = base()
    p[33] = 0 if which == 1 else 127
    p[17] = shape; p[22] = shape
    p[25] = 64 + semi2; p[20] = 64 + s1
    p[27] = fm; p[128 + 34] = mode; p[28] = sync
    return p


def spec(e, p, key, pre):
    os.makedirs(CACHE, exist_ok=True)
    st = os.stat(e)
    k = hashlib.sha1(repr((os.path.abspath(e), st.st_size, st.st_mtime, bytes(p), key, pre, T0, T1, 'ot1')).encode()).hexdigest()
    fn = os.path.join(CACHE, k + '.npy')
    if os.path.exists(fn):
        return np.load(fn)
    x = mlab.render(e, p, [('on', key, 100), ('run', mlab.units(T1 + 0.05))], None, pre)
    s = x[int(T0 * FS):int(T1 * FS)]
    S = sum(np.abs(np.fft.rfft(s[:, c] * np.hanning(len(s)))) ** 2 for c in range(2)).astype(np.float32)
    np.save(fn, S)
    return S


NS = int(T1 * FS) - int(T0 * FS)
F = np.fft.rfftfreq(NS, 1 / FS)


def mspec(engs, cases):
    """cases: (name, patch, key) -> {name: [engine] mean power spectrum}"""
    jobs = [(e, p, k, s) for _, p, k in cases for e in engs for s in STARTS]
    with ThreadPoolExecutor(JOBS) as ex:
        rs = list(ex.map(lambda j: spec(*j), jobs))
    out, i = {}, 0
    for nm, _, _ in cases:
        out[nm] = []
        for _ in engs:
            out[nm].append(np.mean(rs[i:i + len(STARTS)], axis=0)); i += len(STARTS)
    return out


def bandv(S):
    return np.array([10 * np.log10(S[(F >= a / 2 ** (1 / 6)) & (F < a * 2 ** (1 / 6))].sum() + 1e-20) for a in CB])


BL = [i for i in range(len(CB)) if 1999 < CB[i] < 21000]
AL = (CB >= 199) & (CB <= 1600)


def band_rows(engs, cases, title):
    S = mspec(engs, cases)
    print('\n%s: engine minus reference, dB, aligned on the total level (abs: that level difference); bands within 50 dB '
          'of the reference\'s loudest' % title)
    print('%-28s|%6s ' % ('case', 'abs') + ''.join('%6s' % ('%.1fk' % (CB[i] / 1000)) for i in BL))
    res = {}
    for nm, _, _ in cases:
        r = bandv(S[nm][0])
        for j in range(1, len(engs)):
            x = bandv(S[nm][j]); d = x - r; m = r > r.max() - 50
            off = 10 * np.log10(np.sum(10 ** (x / 10)) / np.sum(10 ** (r / 10)))   # (the total level)
            da = np.where(m, d - off, np.nan)
            res[(nm, j)] = da
            print('%-28s|%+6.2f ' % (nm + ('' if len(engs) == 2 else ' e%d' % j), off) +
                  ''.join(('%+6.1f' % da[i]) if np.isfinite(da[i]) else '     .' for i in BL))
    return res


KEYS = [36, 48, 60, 72, 84, 96]


def bands(engs):
    sel = os.environ.get('SEL', '')
    groups = []
    groups.append(('osc 1 alone', [('o1 %s k%d' % (sn, k), osc(1, sh), k) for sn, sh in (('saw', SAW), ('pulse', PULSE))
                                   for k in KEYS]))
    for s2 in (0, 12, 24):
        groups.append(('osc 2 alone, %+d' % s2, [('o2%+d %s k%d' % (s2, sn, k), osc(2, sh, s2), k)
                                                for sn, sh in (('saw', SAW), ('pulse', PULSE)) for k in KEYS if k + s2 <= 108]))
    for sn, sh in (('sine', SINE), ('saw', SAW)):
        for s2 in (0, 12, 24):
            groups.append(('osc 2 %s %+d FM (mode 0)' % (sn, s2),
                           [('fm%3d %s%+d k%d' % (a, sn, s2, k), osc(2, sh, s2, fm=a), k)
                            for a in (0, 64, 96, 112, 127) for k in (48, 64, 72)]))
    groups.append(('FM modes 1-2 (osc 2 saw +24)', [('fm%3d m%d saw+24 k%d' % (a, m, k), osc(2, SAW, 24, fm=a, mode=m), k)
                                                    for m in (1, 2) for a in (64, 127) for k in (48, 64)]))
    groups.append(('sync', [('sync %s%+d k%d' % (sn, s2, k), osc(2, sh, s2, sync=1), k)
                            for sn, sh in (('saw', SAW), ('pulse', PULSE)) for s2 in (0, 12, 24, 31) for k in (48, 72)]))
    # the plain path (osc 1 and 2 off the tick clock: sync or FM on), osc 1 alone and osc 2 alone, every key
    groups.append(('plain osc 1 (sync on, balance 0)', [('p1 sync %s k%d' % (sn, k), osc(1, sh, 0, sync=1), k)
                                                       for sn, sh in (('saw', SAW), ('pulse', PULSE)) for k in KEYS]))
    groups.append(('plain osc 1 (FM 64, balance 0)', [('p1 fm64 saw k%d' % k, osc(1, SAW, 0, fm=64), k) for k in KEYS]))
    groups.append(('plain osc 2 sync saw +0 by key', [('p2 sync saw k%d' % k, osc(2, SAW, 0, sync=1), k) for k in KEYS]))
    groups.append(('plain osc 2 FM 32 saw +0 by key', [('p2 fm32 saw k%d' % k, osc(2, SAW, 0, fm=32), k) for k in KEYS]))
    groups.append(('plain osc 2 FM 127 saw +24 by key', [('p2 fm127 saw+24 k%d' % k, osc(2, SAW, 24, fm=127), k)
                                                         for k in KEYS if k <= 84]))
    out = {}
    for t, cs in groups:
        if sel and sel not in t: continue
        out.update(band_rows(engs, cs, t))
    return out


def line_levels(S, f0, kmax=None):
    """the power at the harmonics k f0 (3 bins around each), dB re the fundamental, below 0.49 fs"""
    df = F[1]
    out = []
    k = 1
    while k * f0 < 0.49 * FS and (kmax is None or k <= kmax):
        i = int(round(k * f0 / df))
        out.append((k * f0, 10 * np.log10(S[i - 3:i + 4].sum() + 1e-20)))
        k += 1
    return out


def lines(engs):
    """per harmonic, engine minus reference (dB, re the fundamental), mean over the harmonics within each 1 kHz bin,
    harmonics within 45 dB of the fundamental"""
    cases = []
    for which, s2 in ((1, 0), (2, 0), (2, 12), (2, 24)):
        for sn, sh in (('saw', SAW), ('pulse', PULSE)):
            for k in KEYS:
                if k + s2 <= 108:
                    cases.append(('o%d%+d %s k%d' % (which, s2, sn, k), osc(which, sh, s2), k, k + s2))
    S = mspec(engs, [c[:3] for c in cases])
    edges = [0, 2000, 4000, 6000, 8000, 10000, 12000, 14000, 16000, 18000, 20000, 23000]
    print('\nlines: engine minus reference per harmonic (dB, each re its own fundamental), mean over the harmonics in each '
          'band (Hz), harmonics within 45 dB of the reference\'s fundamental')
    print('%-20s %8s %6s ' % ('case', 'f0', 'fund') + ''.join('%7s' % ('%dk' % (a // 1000)) for a in edges[:-1]))
    res = {}
    for nm, _, k, kk in cases:
        f0 = 440 * 2 ** ((kk - 69) / 12)
        r = line_levels(S[nm][0], f0)
        for j in range(1, len(engs)):
            x = line_levels(S[nm][j], f0)
            fund = x[0][1] - r[0][1]
            row = []
            for a, b in zip(edges[:-1], edges[1:]):
                d = [xv - xr[1] - fund for (f, xv), xr in zip(x, r) if a <= f < b and xr[1] > r[0][1] - 45]
                row.append(np.mean(d) if d else np.nan)
            res[(nm, j)] = (f0, [(f, xv - xr[1] - fund) for (f, xv), xr in zip(x, r) if xr[1] > r[0][1] - 45])
            print('%-20s %8.1f %+6.2f ' % (nm, f0, fund) + ''.join(('%+7.2f' % v) if np.isfinite(v) else '      .' for v in row))
    return res


def delay(engs):
    ev = [('on', 60, 100), ('run', mlab.units(0.3)), ('off', 60), ('run', mlab.units(2.9))]
    print('the delay: (tail - dry) per band, engine minus reference (dB); hi: the tail above 14 kHz re its 1-2 kHz '
          '(reference / engines)')
    print('%-12s ' % 'colour' + ''.join('%6s' % ('%.1fk' % (CB[i] / 1000)) for i in BL) + '   hi')
    for col in [int(c) for c in os.environ.get('COLS', '0,32,64,96,127').split(',')]:
        p = base(); p[63] = 0; p[112] = int(os.environ.get('MODE', '1')); p[113] = int(os.environ.get('SEND', '127'))
        p[114] = 40; p[115] = 64; p[117] = 0; p[119] = col           # MODE 2-4: the reverb (same bytes)
        for it in filter(None, os.environ.get('XSET', '').split(',')):   # XSET=114=0,115=0: more bytes
            a_, v_ = it.split('='); p[int(a_)] = int(v_)
        R = []
        for e in engs:
            xs = [mlab.render(e, p, ev, None, pre) for pre in STARTS]
            def bp(a, b):
                P = 0
                for x in xs:
                    s_ = x[int(a * FS):int(b * FS)]; ff = np.fft.rfftfreq(len(s_), 1 / FS)
                    P = P + sum(np.abs(np.fft.rfft(s_[:, c] * np.hanning(len(s_)))) ** 2 for c in range(2))
                return np.array([10 * np.log10(P[(ff >= a_ / 2 ** (1 / 6)) & (ff < a_ * 2 ** (1 / 6))].sum() + 1e-20)
                                 for a_ in CB]), P, ff
            dry, _, _ = bp(0.05, 0.28); tail, P, ff = bp(0.4, 3.0)
            hi = 10 * np.log10(P[ff > 14000].sum() / P[(ff > 1000) & (ff < 2000)].sum())
            R.append((tail - dry, hi))
        for j in range(1, len(engs)):
            d = R[j][0] - R[0][0]
            print('%-12s ' % ('%d e%d' % (col, j)) + ''.join('%+6.1f' % d[i] for i in BL) +
                  '  %+.1f / %+.1f' % (R[0][1], R[j][1]))


ENG_SRC = 'engine/synth.c engine/sy_voice.c engine/sy_tables.c engine/sy_fx.c engine/sy_waves.c engine/sy_dist_tab.c ' \
    'engine/sy_arp_tab.c engine/sy_hyb_lfow.c engine/sy_cln_rv.c'
ENG_M = '-DSY_MAX_VOICES=16 -DHYB_MULTI -DSY_UNI_CAP -DHYB_RV_LEND -DSY_OSC_CLEAN=0'


def build(out, flags):
    """the firmware's two-part host engine (mkeng.sh's _m) with more flags"""
    import subprocess
    if not os.path.exists(out):
        cl = os.path.join(mlab.ROOT, 'cleaner')
        subprocess.run('cc -O2 -std=c99 -w -ffp-contract=off -Iengine %s %s -o %s host/lab_engine.c %s -lm'
                       % (ENG_M, flags, os.path.abspath(out), ENG_SRC), shell=True, cwd=cl, check=True)
    return out


def fit(engs):
    ref = engs[0]
    g = os.environ.get('GRID', '0.09,0.10,0.11;0.315,0.322,0.33').split(';')
    C1 = [float(a) for a in g[0].split(',')]; C2 = [float(a) for a in g[1].split(',')]
    cases = [('o2%+d %s k%d' % (s2, sn, k), osc(2, sh, s2), k) for sn, sh in (('saw', SAW), ('pulse', PULSE))
             for s2 in (0, 24) for k in (36, 60, 84) if k + s2 <= 108]
    d = os.path.join(mlab.ROOT, 'build', 'treble', 'fit'); os.makedirs(d, exist_ok=True)
    cands = [('base', engs[1])] + [('%.4f/%.4f' % (a, b), build(os.path.join(d, 'o2_%.4f_%.4f' % (a, b)),
             '-DSY_O2_TOP=1 -DCO_O2_C1=%.4ff -DCO_O2_C2=%.4ff' % (a, b))) for a in C1 for b in C2]
    S = mspec([ref] + [c[1] for c in cands], cases)
    tb = [i for i in range(len(CB)) if 3900 < CB[i] < 21000]
    print('osc 2 alone, %d cases: engine minus reference (aligned on 0.2-1.6 kHz), mean per band and the rms' % len(cases))
    print('%-16s %6s ' % ('C1/C2', 'rms') + ''.join('%6s' % ('%.1fk' % (CB[i] / 1000)) for i in tb))
    for j, (nm, _) in enumerate(cands):
        D = []
        for c, _, _ in cases:
            r = bandv(S[c][0]); x = bandv(S[c][j + 1]); dd = x - r; m = r > r.max() - 50
            D.append(np.where(m[tb], dd[tb] - dd[AL & m].mean(), np.nan))
        D = np.array(D)
        print('%-16s %6.3f ' % (nm, np.sqrt(np.nanmean(D ** 2))) + ''.join('%+6.2f' % v for v in np.nanmean(D, 0)))


def main():
    a = sys.argv[1:]
    what, engs = a[0], a[1:]
    {'bands': bands, 'lines': lines, 'fit': fit, 'delay': delay}[what](engs)


if __name__ == '__main__':
    main()
