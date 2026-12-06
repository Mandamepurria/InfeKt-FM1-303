# SPDX-License-Identifier: GPL-3.0-only
"""Settling the open causes of the band survey (docs/band-causes.md) on black-box renders.

    band_causes.py bisect REF ENGINE SRC STEM        a patch's bytes set one at a time to the init patch's: the total
                                                      level and the band summaries, engine minus reference, per flip
    band_causes.py walk REF ENGINE SRC STEM BYTES    the same, cumulative over the BYTES list (a,b@B,...)
    band_causes.py tband REF ENGINE SRC STEM         time-resolved third-octave levels (0.1 s frames) of one note
    band_causes.py voices REF ENGINE                 unison x chord size: level per case

SRC: a bank folder or a .syx of singles (as treble_bands.py); STEM: the patch's file stem / index ('init': the init
patch). SET=a=v,... (a@B page B) applies to the patch first. KEY (60), HOLD (1.5 s), PRE (30,71,113) start blocks.
Renders stay in memory; nothing is written but the printed tables."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mlab
import treble_bands as T

FS = mlab.FS
CB = T.CB
KEY = int(os.environ.get('KEY', '60'))
HOLD = float(os.environ.get('HOLD', '1.5'))
PRE = [int(a) for a in os.environ.get('PRE', '30,71,113').split(',')]
JOBS = int(os.environ.get('JOBS', '4'))
INIT = os.path.join(os.path.dirname(os.environ.get('MLAB_REFENG', '')), 'bank', 'init.raw')


def load(src, stem):
    if stem == 'init':
        return T.apply_set(open(INIT, 'rb').read())
    for tag, st, p in T.sources([src]):
        if st == stem:
            return T.apply_set(p)
    raise SystemExit('no patch %s in %s' % (stem, src))


def setb(p, items):
    q = bytearray(p)
    for it in items:
        a, v = it
        q[a] = v
    return bytes(q)


def addr(s):
    return int(s.split('@')[0]) + (128 if s.upper().endswith('@B') else 0)


def bandpow(x, a, b):
    s = x[int(a * FS):int(b * FS)]
    f = np.fft.rfftfreq(len(s), 1 / FS)
    S = sum(np.abs(np.fft.rfft(s[:, c] * np.hanning(len(s)))) ** 2 for c in range(2))
    return np.array([S[(f >= c / 2 ** (1 / 6)) & (f < c * 2 ** (1 / 6))].sum() + 1e-20 for c in CB])


def note_bands(e, p, keys=None, win=(0.3, None)):
    """power-averaged bands over the starts of one note (or chord) held HOLD s"""
    keys = keys or [KEY]
    ev = [('on', k, 100) for k in keys] + [('run', mlab.units(HOLD))] + [('off', k) for k in keys] + \
         [('run', mlab.units(0.3))]
    P = 0
    for pre in PRE:
        x = mlab.render(e, p, ev, None, pre)
        P = P + bandpow(x, win[0], win[1] or HOLD)
    return P / len(PRE)


def summ(R, X):
    """total level, low / mid / treble (aligned on the total) engine minus reference"""
    m = R > R.max() * 1e-4
    L = 10 * np.log10(X.sum() / R.sum())
    d = 10 * np.log10(X / R) - L
    r = lambda sel: np.mean(d[sel & m]) if np.any(sel & m) else np.nan
    return L, r(CB < 360), r((CB >= 360) & (CB < 2000)), r((CB >= 5000) & (CB < 13000)), 10 * np.log10(R.sum())


def pair(ref, eng, p, keys=None):
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.map(lambda e: note_bands(e, p, keys), (ref, eng))
    return a, b


def fmt_row(nm, s):
    return '%-22s lvl %+7.2f  low %+6.2f  mid %+6.2f  treble %+6.2f   (ref %.1f dB)' % ((nm,) + tuple(s))


def bisect(ref, eng, src, stem):
    p = load(src, stem); I = bytes(open(INIT, 'rb').read())
    diff = [i for i in range(256) if p[i] != I[i] and not 240 <= i < 256]
    print('%s: %d bytes differ from the init patch' % (stem, len(diff)))
    print(fmt_row('patch', summ(*pair(ref, eng, p))))
    jobs = [(i, setb(p, [(i, I[i])])) for i in diff]
    with ThreadPoolExecutor(max(1, JOBS // 2)) as ex:
        res = list(ex.map(lambda j: (j[0], summ(*pair(ref, eng, j[1]))), jobs))
    for i, s in res:
        nm = ('%d' % i if i < 128 else '%d@B' % (i - 128)) + ' %d->%d' % (p[i], I[i])
        print(fmt_row(nm, s))


def walk(ref, eng, src, stem, lst):
    p = load(src, stem); I = bytes(open(INIT, 'rb').read())
    print(fmt_row('patch', summ(*pair(ref, eng, p))))
    for s in lst.split(','):
        a = addr(s.split('=')[0])
        v = int(s.split('=')[1]) if '=' in s else I[a]
        p = setb(p, [(a, v)])
        print(fmt_row('+ %s=%d' % (s.split('=')[0], v), summ(*pair(ref, eng, p))))


def tband(ref, eng, src, stem):
    p = load(src, stem)
    ev = [('on', KEY, 100), ('run', mlab.units(HOLD)), ('off', KEY), ('run', mlab.units(float(os.environ.get('TAIL',
                                                                                                         '1.5'))))]
    fr = float(os.environ.get('FRAME', '0.1')); dur = HOLD + float(os.environ.get('TAIL', '1.5'))
    sel = [i for i, c in enumerate(CB) if c in CB[::3]]
    out = []
    for e in (ref, eng):
        Ps = 0
        for pre in PRE:
            x = mlab.render(e, p, ev, None, pre)
            Ps = Ps + np.array([bandpow(x, t, t + fr) for t in np.arange(0, dur - fr / 2, fr)])
        out.append(10 * np.log10(Ps / len(PRE)))
    R, X = out
    print('time   ref total / eng-ref per band ' + ' '.join('%6.0f' % CB[i] for i in sel))
    for j, t in enumerate(np.arange(0, dur - fr / 2, fr)):
        tot_r = 10 * np.log10(np.sum(10 ** (R[j] / 10))); tot_x = 10 * np.log10(np.sum(10 ** (X[j] / 10)))
        print('%5.2f  %6.1f %+6.2f   ' % (t, tot_r, tot_x - tot_r) + ' '.join('%+6.1f' % (X[j][i] - R[j][i]) for i in sel))


def wet(ref, eng, src, stem):
    """the effect's transfer at the patch's settings: (send S) - (send 0) per band, engine minus reference, for
    SENDS (default the patch's and 127), window 0.3 .. HOLD of the note"""
    p = load(src, stem)
    sends = [int(a) for a in os.environ.get('SENDS', '%d,127' % p[113]).split(',')]
    R0, X0 = pair(ref, eng, setb(p, [(113, 0)]))
    sel = [i for i in range(len(CB)) if CB[i] >= 90 and CB[i] < 21000][::2]
    print('send   ' + ' '.join('%6.0f' % CB[i] for i in sel))
    print('dry ref' + ' '.join('%6.1f' % (10 * np.log10(R0[i])) for i in sel))
    print('dry e-r' + ' '.join('%+6.1f' % (10 * np.log10(X0[i] / R0[i])) for i in sel))
    for sd in sends:
        R, X = pair(ref, eng, setb(p, [(113, sd)]))
        print('%3d ref' % sd + ' '.join('%+6.1f' % (10 * np.log10(R[i] / R0[i])) for i in sel) + '   (re dry)')
        print('%3d e-r' % sd + ' '.join('%+6.1f' % (10 * np.log10(X[i] / R[i])) for i in sel))
        print('%3d tr ' % sd + ' '.join('%+6.1f' % (10 * np.log10(X[i] / X0[i]) - 10 * np.log10(R[i] / R0[i]))
                                        for i in sel) + '   (transfer e-r)')


def fsweep(ref, eng):
    """filter 1 mode x cutoff x resonance x key on the init patch (osc 1 saw, filter 2 off by balance): per case the
    total level and the bands 25 Hz .. 2 kHz (every second), engine minus reference; '.' = the reference's band more
    than 50 dB under its loudest. MODES, CUTS, RESOS, KEYS (comma lists); SET applies first"""
    L = lambda k, d: [int(a) for a in os.environ.get(k, d).split(',')]
    p0 = load(None, 'init')
    sel = [i for i in range(len(CB)) if CB[i] < 2100][::2]
    print('mode cut res key   lvl   ' + ' '.join('%6.0f' % CB[i] for i in sel))
    cases = [(m, c, r, k) for m in L('MODES', '0,5,7') for c in L('CUTS', '0,16,32,64') for r in L('RESOS', '0')
             for k in L('KEYS', '36,48,60')]
    def one(cs):
        m, c, r, k = cs
        p = setb(p0, [(51, m), (40, c), (42, r)])
        return cs, pair(ref, eng, p, [k])
    with ThreadPoolExecutor(max(1, JOBS // 2)) as ex:
        for (m, c, r, k), (R, X) in ex.map(one, cases):
            mk = R > R.max() * 1e-5
            if os.environ.get('ABS'):       # the reference's own levels (dB, the renderer's scale) in a second row
                print('%-19s %6.1f   ' % ('  ref', 10 * np.log10(R.sum())) + ' '.join('%6.1f' % (10 * np.log10(R[i])) for i in sel))
            print('%4d %3d %3d %3d %+6.2f   ' % (m, c, r, k, 10 * np.log10(X.sum() / R.sum())) +
                  ' '.join(('%+6.1f' % (10 * np.log10(X[i] / R[i]))) if mk[i] else '     .' for i in sel))


def nfloor(ref, eng):
    """the voice's noise floor between the harmonics: density (dBFS per Hz, both channels' mean, full scale = a sine
    of amplitude 1 at 0 dBFS) in RANGES (Hz, a-b;...) with the bins within 6 Hz of a harmonic left out, and the
    fundamental's level (dBFS); filter 1 mode x cutoff on the init patch (MODES, CUTS, SHAPES: osc 1 A 17)"""
    L = lambda k, d: [int(a) for a in os.environ.get(k, d).split(',')]
    rg = [tuple(float(b) for b in a.split('-')) for a in os.environ.get('RANGES', '20-60;60-200;400-2000').split(';')]
    p0 = load(None, 'init')
    f0 = 440 * 2 ** ((KEY - 69) / 12)
    ev = [('on', KEY, 100), ('run', mlab.units(HOLD)), ('off', KEY), ('run', mlab.units(0.2))]
    def dens(e, p):
        S = 0
        for pre in PRE:
            x = mlab.render(e, p, ev, None, pre)[int(0.3 * FS):int(HOLD * FS)]
            w = np.hanning(len(x)); f = np.fft.rfftfreq(len(x), 1 / FS)
            S = S + sum(np.abs(np.fft.rfft(x[:, c] * w)) ** 2 for c in range(2)) / 2 / (np.sum(w ** 2) * FS / 2)
        S /= len(PRE)
        h = np.abs(f / f0 - np.round(f / f0)) * f0 < 6
        out = [10 * np.log10(np.mean(S[(f >= a) & (f < b) & ~h]) + 1e-30) for a, b in rg]
        k = np.abs(f - f0) < 6
        fund = 10 * np.log10(np.sum(S[k]) * FS / len(f) / 2 + 1e-30) + 3.01
        return out, fund
    print('shape mode cut | fund ref / e-r | ' + ' | '.join('%g-%g Hz: ref, e-r' % r for r in rg))
    for sh in L('SHAPES', '64'):
        for m in L('MODES', '0,7'):
            for c in L('CUTS', '24,48,127'):
                p = setb(p0, [(17, sh), (51, m), (40, c)])
                (a, fa), (b, fb) = dens(ref, p), dens(eng, p)
                print('%5d %4d %3d | %6.1f %+6.1f | ' % (sh, m, c, fa, fb - fa) +
                      ' | '.join('%7.1f %+6.1f' % (x, y - x) for x, y in zip(a, b)))


def pernote(ref, eng):
    """unison x chord: each chord note's fundamental level (the line at f0 +-3 Hz, window 0.3 .. HOLD s) against
    the same note alone, reference and engine (dB). With the unison detune at 0 the voices of a note add coherently, so
    a note's level counts its voices (20 log10 n). NOTES (48,55,60,64), UNIS; SRC / STEM or the init patch"""
    L = lambda k, d: [int(a) for a in os.environ.get(k, d).split(',')]
    p0 = load(os.environ.get('SRC'), os.environ.get('STEM', 'init'))
    notes = L('NOTES', '48,55,60,64')
    def lines(e, p, ks):
        ev = [('on', k, 100) for k in ks] + [('run', mlab.units(HOLD))] + [('off', k) for k in ks] + [('run', 20)]
        S = 0
        for pre in PRE:
            x = mlab.render(e, p, ev, None, pre)[int(0.3 * FS):int(HOLD * FS)]
            w = np.hanning(len(x)); f = np.fft.rfftfreq(len(x), 1 / FS)
            S = S + sum(np.abs(np.fft.rfft(x[:, c] * w)) ** 2 for c in range(2))
        return [10 * np.log10(np.sum(S[np.abs(f - 440 * 2 ** ((k - 69) / 12)) < 3]) / len(PRE) + 1e-30) for k in notes]
    print('unison chord | each note re alone: ref | engine')
    for u in L('UNIS', '0,7,15'):
        p = setb(p0, [(97, u)])
        alone = [(lines(ref, p, [k])[i], lines(eng, p, [k])[i]) for i, k in enumerate(notes)]
        print('%5d alone  | ref ' % u + ' '.join('%6.1f' % a for a, b in alone) + ' | eng-ref ' +
              ' '.join('%+6.1f' % (b - a) for a, b in alone))
        for n in range(2, len(notes) + 1):
            ks = notes[:n]
            a, b = lines(ref, p, ks), lines(eng, p, ks)
            print('%5d %5d  | ' % (u, n) + ' '.join('%+6.1f' % (a[i] - alone[i][0]) for i in range(n)) + ' | ' +
                  ' '.join('%+6.1f' % (b[i] - alone[i][1]) for i in range(n)))


def rvsine(ref, eng):
    """the effect's response to single sines: the init patch, osc 1 sine, filters open, the effect bytes XSET
    (a=v,...; 112-119), send 127 against send 0; per key (RKEYS a-b) the line at f0 (+-3 Hz), window 0.3 .. HOLD:
    the transfer wet / dry in the reference and the engine, then per octave the mean and spread of each and of the
    difference"""
    p0 = setb(load(None, 'init'), [(17, 0), (40, 127), (41, 127), (63, 0)])
    for it in filter(None, os.environ.get('XSET', '').split(',')):
        a_, v_ = it.split('='); p0 = setb(p0, [(addr(a_), int(v_))])
    k0, k1 = [int(a) for a in os.environ.get('RKEYS', '36-96').split('-')]
    keys = list(range(k0, k1 + 1, int(os.environ.get('RSTEP', '1'))))
    def line(e, p, k):
        ev = [('on', k, 100), ('run', mlab.units(HOLD)), ('off', k), ('run', 10)]
        S = 0
        for pre in PRE:
            x = mlab.render(e, p, ev, None, pre)[int(0.3 * FS):int(HOLD * FS)]
            w = np.hanning(len(x)); f = np.fft.rfftfreq(len(x), 1 / FS)
            S = S + sum(np.abs(np.fft.rfft(x[:, c] * w)) ** 2 for c in range(2))
        f0 = 440 * 2 ** ((k - 69) / 12)
        lw = float(os.environ.get('LINEW', '0'))    # the line's half width re f0 (0: +-3 Hz); 0.025: its sidebands too
        return 10 * np.log10(np.sum(S[np.abs(f - f0) < (lw * f0 if lw else 3)]) + 1e-30)
    def one(k):
        pw, pd = setb(p0, [(113, 127)]), setb(p0, [(113, 0)])
        return k, [line(e, q, k) for e in (ref, eng) for q in (pw, pd)]
    with ThreadPoolExecutor(JOBS) as ex:
        res = list(ex.map(one, keys))
    print('key     f0   tr ref  tr eng   e-r')
    rows = []
    for k, (rw, rd, ew, ed) in res:
        tr, te = rw - rd, ew - ed
        rows.append((k, tr, te))
        print('%3d %7.0f  %+6.1f  %+6.1f  %+6.1f' % (k, 440 * 2 ** ((k - 69) / 12), tr, te, te - tr))
    rows = np.array(rows)
    print('octave from key | ref mean / sd | eng mean / sd | e-r mean / sd')
    for a in range(k0, k1 + 1, 12):
        m = (rows[:, 0] >= a) & (rows[:, 0] < a + 12)
        if m.sum() < 2: continue
        r, e = rows[m, 1], rows[m, 2]
        print('%3d (%5.0f Hz)    | %+6.2f %5.2f | %+6.2f %5.2f | %+6.2f %5.2f' % (a, 440 * 2 ** ((a + 5.5 - 69) / 12),
              r.mean(), r.std(), e.mean(), e.std(), (e - r).mean(), (e - r).std()))


def rvspread(ref, eng):
    """how far the effect smears a sine: the init patch, osc 1 sine, all wet (send 127) with the effect bytes XSET,
    per key (SKEYS) the power outside f0 +- 3 Hz within f0 +- 2.5 %, re the power inside (dB): the reference and the
    engine; per value of the byte VAR (a, values VALS)"""
    p0 = setb(load(None, 'init'), [(17, 0), (40, 127), (41, 127), (63, 0), (113, 127)])
    for it in filter(None, os.environ.get('XSET', '').split(',')):
        a_, v_ = it.split('='); p0 = setb(p0, [(addr(a_), int(v_))])
    keys = [int(a) for a in os.environ.get('SKEYS', '60,72,84,96,108,120').split(',')]
    var = os.environ.get('VAR', '117'); vals = [int(a) for a in os.environ.get('VALS', '0,12,64,127').split(',')]
    def sp(e, p, k):
        ev = [('on', k, 100), ('run', mlab.units(HOLD)), ('off', k), ('run', 10)]
        x = mlab.render(e, p, ev, None, PRE[0])[int(0.3 * FS):int(HOLD * FS)]
        w = np.hanning(len(x)); f = np.fft.rfftfreq(len(x), 1 / FS)
        S = sum(np.abs(np.fft.rfft(x[:, c] * w)) ** 2 for c in range(2))
        f0 = 440 * 2 ** ((k - 69) / 12); d = np.abs(f - f0)
        return 10 * np.log10((np.sum(S[(d >= 3) & (d < 0.025 * f0)]) + 1e-30) / (np.sum(S[d < 3]) + 1e-30))
    print('%s  ' % var + '  '.join('k%d ref/eng' % k for k in keys))
    for v in vals:
        p = setb(p0, [(addr(var), v)])
        with ThreadPoolExecutor(JOBS) as ex:
            r = list(ex.map(lambda k: (sp(ref, p, k), sp(eng, p, k)), keys))
        print('%4d  ' % v + '  '.join('%+5.1f/%+5.1f' % a for a in r))


def voices(ref, eng):
    p0 = load(None, 'init') if not os.environ.get('SRC') else load(os.environ['SRC'], os.environ['STEM'])
    chords = {1: [60], 2: [55, 60], 3: [55, 60, 64], 4: [48, 55, 60, 64]}
    unis = [int(a) for a in os.environ.get('UNIS', '0,1,3,7,11,15').split(',')]
    print('unison chord   lvl ref  lvl eng-ref   low   mid  treble')
    for u in unis:
        for n, ks in chords.items():
            p = setb(p0, [(97, u)])
            R, X = pair(ref, eng, p, ks)
            s = summ(R, X)
            print('%5d %5d   %7.1f   %+7.2f %+6.2f %+6.2f %+6.2f' % (u, n, s[4], s[0], s[1], s[2], s[3]))


def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__); return
    cmd = a[0]
    if cmd == 'bisect': bisect(*a[1:5])
    elif cmd == 'walk': walk(*a[1:6])
    elif cmd == 'tband': tband(*a[1:5])
    elif cmd == 'voices': voices(*a[1:3])
    elif cmd == 'wet': wet(*a[1:5])
    elif cmd == 'fsweep': fsweep(*a[1:3])
    elif cmd == 'nfloor': nfloor(*a[1:3])
    elif cmd == 'pernote': pernote(*a[1:3])
    elif cmd == 'rvsine': rvsine(*a[1:3])
    elif cmd == 'rvspread': rvspread(*a[1:3])
    else: print(__doc__)


if __name__ == '__main__':
    main()
