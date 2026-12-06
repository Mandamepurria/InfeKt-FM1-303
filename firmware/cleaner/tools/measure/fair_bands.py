# SPDX-License-Identifier: GPL-3.0-only
"""fair_bands.py REF ENGINE ... -- PATCH.raw ...: bank_bands.py's comparison (third-octave bands, both channels, 0.3-3 s
after a note-on, velocity 100, bands within 40 dB of the reference's loudest) made fair to patches whose first note
after the instrument's start is special (the first glide from key 0, the fresh voices' start phases drawn per block,
docs/v1.19.26.md), every engine rendered as a black box (REF: the reference, MLAB_REFENG).

Each patch is rendered at the start blocks PRE (default 12 starts, 30-151) in two event lists per key (KEYS, default
48,60,72):
  seq     three notes of KEY, each held 3 s and released for 4 s: 'n1' is bank_bands' first note, 'n2' / 'n3' the
          second and third (the tuning counter, the voices and the effects' tails as left by the notes before)
  legato  key-5 held 1 s, KEY on, key-5 off 0.1 s later, KEY held 3 s: 'leg' (a mono patch's legato note, a poly
          patch's overlapping one)
Per case (n1 / n2 / n3 / leg x key), engine:
  E    the rms band difference of the mean spectra over the starts (power means): the engine's expected sound against
       the reference's
  p    single renders: the rms band difference of engine render i against reference render j (all pairs; mean, sd):
       what one comparison at one start sees
and the reference against itself, the noise floor of the method:
  fE   the floor for E: the reference's starts split in two halves (24 random splits), the halves' rms difference
       / sqrt(2) (what E would be for an engine with the reference's statistics)
  fp   reference render i against reference render j (i != j; mean, sd): an engine error per single render below this
       is not resolvable.
The patches' summary: the cases' means of E, fE, p, fp, and bank_bands' old number (n1, key 60, starts 30 and 47).
SET=a=v,a=v...: bytes set in every patch (a variant, e.g. 113=0 the effects' send off); a=v@b: byte a of page B (128+a).
CASES (default n1,n2,n3,leg), CACHE (a folder for the band arrays; private: keep it under work/), JOBS (default 4).
BANK=1: the arguments after -- are bank folders; per patch one summary line, the bank's means, and the patches whose
summary E differs from the second engine's by more than 0.3 dB (with three engines or more)."""
import hashlib, os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
CB = 25 * 2 ** (np.arange(31) / 3)
PRE = [int(a) for a in os.environ.get('PRE', '30,35,41,47,53,62,71,83,97,113,131,151').split(',')]
KEYS = [int(a) for a in os.environ.get('KEYS', '48,60,72').split(',')]
CASES = os.environ.get('CASES', 'n1,n2,n3,leg').split(',')
HOLD, GAP = 3.0, 4.0


def seq_ev(k):
    ev, ons, t = [], [], 0
    for i in range(3):
        ons.append(t)
        ev += [('on', k, 100), ('run', mlab.units(HOLD)), ('off', k), ('run', mlab.units(GAP if i < 2 else 1.0))]
        t += mlab.units(HOLD) + mlab.units(GAP)
    return ev, ons


def leg_ev(k):
    a = mlab.units(1.0)
    return [('on', k - 5, 100), ('run', a), ('on', k, 100), ('run', mlab.units(.1)), ('off', k - 5),
            ('run', mlab.units(HOLD) - mlab.units(.1)), ('off', k), ('run', mlab.units(1.0))], [a]


def bands(x, b0):
    s = x[b0 * mlab.BLOCK + int(.3 * FS):b0 * mlab.BLOCK + int(3 * FS)]; f = np.fft.rfftfreq(len(s), 1 / FS)
    S = sum(np.abs(np.fft.rfft(s[:, c] * np.hanning(len(s)))) ** 2 for c in range(2))
    return np.array([S[(f >= a / 2 ** (1 / 6)) & (f < a * 2 ** (1 / 6))].sum() + 1e-20 for a in CB])


def render_bands(e, p, ev, ons, pre):
    """the band powers of the windows after each note-on in ons (blocks), cached"""
    c = os.environ.get('CACHE')
    fn = None
    if c:
        st = os.stat(e)
        k = hashlib.sha1(repr((os.path.abspath(e), st.st_size, st.st_mtime, bytes(p), ev, ons, pre, 'fb1')).encode()).hexdigest()
        fn = os.path.join(c, k + '.npy')
        if os.path.exists(fn):
            return np.load(fn)
    x = mlab.render(e, p, ev, None, pre)
    r = np.array([bands(x, o) for o in ons])
    if fn:
        os.makedirs(c, exist_ok=True); np.save(fn, r)
    return r


def apply_set(p):
    q = bytearray(p)
    for it in filter(None, os.environ.get('SET', '').split(',')):
        a, v = it.split('=')
        if '@' in v:
            v, pg = v.split('@'); a = int(a) + (128 if pg.upper() == 'B' else 0)
        q[int(a)] = int(v)
    return bytes(q)


def patch_cases(engs, p):
    """{case: [engine][start] band vectors (dB-able powers)}"""
    p = apply_set(p)
    jobs, keys = [], []
    for k in KEYS:
        if any(c in CASES for c in ('n1', 'n2', 'n3')):
            ev, ons = seq_ev(k)
            for ei, e in enumerate(engs):
                for s in PRE:
                    jobs.append((e, p, ev, ons, s)); keys.append(('seq', k, ei, s))
        if 'leg' in CASES:
            ev, ons = leg_ev(k)
            for ei, e in enumerate(engs):
                for s in PRE:
                    jobs.append((e, p, ev, ons, s)); keys.append(('leg', k, ei, s))
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        rs = list(ex.map(lambda j: render_bands(*j), jobs))
    out = {}
    for (kind, k, ei, s), r in zip(keys, rs):
        names = ['n1', 'n2', 'n3'] if kind == 'seq' else ['leg']
        for nm, b in zip(names, r):
            if nm in CASES:
                out.setdefault('%s k%d' % (nm, k), [[] for _ in engs])[ei].append(b)
    return out


def rmsd(a, b, m):
    return float(np.sqrt(np.mean((10 * np.log10(a[m]) - 10 * np.log10(b[m])) ** 2)))


def stats(per_eng):
    """per_eng: [engine][start] band powers. Returns the mask's stats: per engine (E, p mean, p sd), floor (fE, fp mean, sd)"""
    R = np.array(per_eng[0]); n = len(R)
    mR = R.mean(0); m = 10 * np.log10(mR) > 10 * np.log10(mR.max()) - 40
    rng = np.random.default_rng(1)
    fE = []
    for _ in range(24):
        pm = rng.permutation(n); a, b = pm[:n // 2], pm[n // 2:2 * (n // 2)]
        fE.append(rmsd(R[a].mean(0), R[b].mean(0), m) / np.sqrt(2))
    fp = [rmsd(R[i], R[j], m) for i in range(n) for j in range(n) if i != j]
    res = []
    for X in per_eng[1:]:
        X = np.array(X)
        pp = [rmsd(X[i], R[j], m) for i in range(len(X)) for j in range(n)]
        res.append((rmsd(X.mean(0), mR, m), np.mean(pp), np.std(pp)))
    return res, (float(np.mean(fE)), float(np.mean(fp)), float(np.std(fp)))


def old_number(e_ref, e, p):
    """bank_bands' rms: n1, key 60, starts 30 and 47 (from the same cached renders when PRE has them)"""
    ev, ons = seq_ev(60)
    B = [np.mean([render_bands(x, p, ev, ons, s)[0] for s in (30, 47)], axis=0) for x in (e_ref, e)]
    m = 10 * np.log10(B[0]) > 10 * np.log10(B[0].max()) - 40
    return rmsd(B[1], B[0], m)


def nm(e):
    return os.path.basename(e)[:8]


def patch_report(engs, fn, p, verbose=True):
    cs = patch_cases(engs, p)
    title = '%s %s' % (os.path.basename(fn)[:-4], p[240:250].decode('latin1').strip())
    rows = []
    if verbose:
        print('\n%s  (starts %d; E / p mean sd; floor fE / fp mean sd)' % (title, len(PRE)))
        print('%-8s' % 'case' + ''.join('%22s' % nm(e) for e in engs[1:]) + '%22s' % 'ref floor')
    for c in sorted(cs, key=lambda c: (CASES.index(c.split()[0]), c)):
        res, fl = stats(cs[c]); rows.append((res, fl))
        if verbose:
            print('%-8s' % c + ''.join('%7.2f %6.2f %5.2f  ' % r for r in res) + '%7.2f %6.2f %5.2f' % fl)
    E = np.mean([[r[0] for r in res] for res, _ in rows], axis=0)
    P = np.mean([[r[1] for r in res] for res, _ in rows], axis=0)
    F = np.mean([fl for _, fl in rows], axis=0)
    old = [old_number(engs[0], e, apply_set(p)) if ('n1' in CASES and 60 in KEYS and 30 in PRE and 47 in PRE) else np.nan
           for e in engs[1:]]
    if verbose:
        print('%-8s' % 'mean' + ''.join('%7.2f %6.2f        ' % (a, b) for a, b in zip(E, P)) + '%7.2f %6.2f' % (F[0], F[1]))
        print('%-8s' % 'old' + ''.join('%7.2f               ' % o for o in old))
    return title, E, P, F, old


def main():
    a = sys.argv[1:]
    i = a.index('--')
    engs, args = a[:i], a[i + 1:]
    if os.environ.get('BANK'):
        files = [os.path.join(d, f) for d in args for f in sorted(os.listdir(d)) if f.endswith('.raw')]
    else:
        files = args
    allr = []
    if os.environ.get('BANK'):
        print('%-18s' % 'patch' + ''.join('%26s' % ('%s E/p/old' % nm(e)) for e in engs[1:]) + '%14s' % 'floor fE/fp')
    for fn in files:
        p = open(fn, 'rb').read()
        r = patch_report(engs, fn, p, verbose=not os.environ.get('BANK'))
        allr.append(r)
        if os.environ.get('BANK'):
            t, E, P, F, old = r
            print('%-18s' % t[:18] + ''.join('%10.2f %6.2f %6.2f  ' % x for x in zip(E, P, old)) + '%7.2f %6.2f' % (F[0], F[1]),
                  flush=True)
    E = np.mean([r[1] for r in allr], axis=0); P = np.mean([r[2] for r in allr], axis=0)
    O = np.nanmean([r[4] for r in allr], axis=0); F = np.mean([r[3] for r in allr], axis=0)
    print('\nmeans over %d patches: ' % len(allr) + '  '.join('%s E %.3f p %.3f old %.3f' % (nm(e), x, y, z)
                                                       for e, x, y, z in zip(engs[1:], E, P, O)) +
          '  floor fE %.3f fp %.3f' % (F[0], F[1]))
    if len(engs) > 2:
        for j in range(1, len(engs) - 1):
            d = [(r[1][j] - r[1][0], r[0]) for r in allr]
            print('%s against %s, E worse by > 0.3 dB: %s' % (nm(engs[j + 1]), nm(engs[1]),
                  ', '.join('%s (%+.2f)' % (t, x) for x, t in d if x > .3) or 'none'))
            print('%s against %s, E better by > 0.3 dB: %d' % (nm(engs[j + 1]), nm(engs[1]), sum(x < -.3 for x, _ in d)))


if __name__ == '__main__':
    main()
