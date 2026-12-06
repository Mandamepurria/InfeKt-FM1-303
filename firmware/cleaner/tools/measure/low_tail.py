# SPDX-License-Identifier: GPL-3.0-only
"""low_tail.py MODE ...: the low and in-between energy of short sounds held under a delay, reference (MLAB_REFENG) against
the engines as black boxes (bank_bands.py's events: C4 velocity 100 held 3 s, released 1 s; its analysis: third-octave
bands over 0.3-3 s, both channels, renders at the start blocks PRE, default 30 and 47).
  bands PATCH.raw [ENGINE ...]     the band table: dB re the reference's loudest band, each engine minus the reference
  decomp PATCH.raw [ENGINE ...]    the patch and variants (effects' send 0, chorus 0, portamento 0, unison off, the
                                   delay's time 32 / 100, the first note preceded by another): the power below 200 Hz
                                   (dB re the render's total) per engine, and the engine minus the reference
  attack PATCH.raw [ENGINE ...]    send and chorus off: the level in 2.5 ms windows over the first 40 ms, the first note
                                   after the start and a second one (the first-note state)
  survey DIR [ENGINE ...]          every patch of a bank folder: bank_bands.py's level / max / rms / r30 per engine, and
                                   the "low" signature: the reference minus the engine, mean over the bands below 400 Hz
                                   within 40 dB of the reference's loudest (dB; LOW=6: listed when above it for the
                                   first engine). Renders cached in CACHE (a folder; private: keep it under work/)
The cause found (1.19.26): the reference's first note after the start (its glide from key 0, its fresh voices'
start phases), carried into the window by a long delay; see docs/v1.19.26.md."""
import hashlib, os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
REFE = os.environ.get('MLAB_REFENG', '')
PRE = [int(a) for a in os.environ.get('PRE', '30,47').split(',')]
EV = [('on', 60, 100), ('run', mlab.units(3.0)), ('off', 60), ('run', mlab.units(1.0))]
CB = 25 * 2 ** (np.arange(31) / 3)
LAT = 36


def bands(x, t0=.3, t1=3.):
    s = x[int(t0 * FS):int(t1 * FS)]; f = np.fft.rfftfreq(len(s), 1 / FS)
    S = sum(np.abs(np.fft.rfft(s[:, c] * np.hanning(len(s)))) ** 2 for c in range(2))
    return np.array([S[(f >= a / 2 ** (1 / 6)) & (f < a * 2 ** (1 / 6))].sum() + 1e-20 for a in CB])


def render(e, p, ev=EV, pre=30):
    c = os.environ.get('CACHE')
    if not c:
        return mlab.render(e, p, ev, None, pre)
    st = os.stat(e)
    k = hashlib.sha1(repr((os.path.abspath(e), st.st_size, st.st_mtime, bytes(p), ev, pre)).encode()).hexdigest()
    fn = os.path.join(c, k + '.npy')
    if os.path.exists(fn):
        return np.load(fn)
    x = mlab.render(e, p, ev, None, pre).astype(np.float32)
    os.makedirs(c, exist_ok=True); np.save(fn, x)
    return x


def renders(jobs):
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '8'))) as ex:
        return list(ex.map(lambda j: render(*j), jobs))


def band_db(engs, p, ev=EV):
    xs = renders([(e, bytes(p), ev, pre) for e in engs for pre in PRE])
    n = len(PRE)
    B = [10 * np.log10(np.mean([bands(x) for x in xs[i * n:(i + 1) * n]], axis=0)) for i in range(len(engs))]
    L = [10 * np.log10(np.mean([np.mean(x[int(.3 * FS):int(3 * FS)] ** 2) for x in xs[i * n:(i + 1) * n]]) + 1e-30)
         for i in range(len(engs))]
    return B, L


def name(e):
    return os.path.basename(e)[:8]


def bands_mode(p, engs):
    B, _ = band_db(engs, p)
    m = B[0].max()
    print('%s: dB re the reference\'s loudest band; engine minus reference' % p[240:250].decode('latin1').strip())
    print('%7s %7s' % ('Hz', 'ref') + ''.join('%9s' % name(e) for e in engs[1:]) + ''.join('%9s' % ('d ' + name(e)[:6]) for e in engs[1:]))
    for i, a in enumerate(CB):
        print('%7.0f %7.1f' % (a, B[0][i] - m) + ''.join('%9.1f' % (b[i] - m) for b in B[1:]) + ''.join('%9.1f' % (b[i] - B[0][i]) for b in B[1:]))
    k = B[0] > m - 40
    print('rms (bands within 40 dB) ' + ''.join('%9.2f' % np.sqrt(np.mean((b[k] - B[0][k]) ** 2)) for b in B[1:]))


def low_db(x, f1=200.):
    s = x[int(.3 * FS):int(3 * FS)]; f = np.fft.rfftfreq(len(s), 1 / FS)
    S = sum(np.abs(np.fft.rfft(s[:, c] * np.hanning(len(s)))) ** 2 for c in range(2))
    return 10 * np.log10(S[(f > 20) & (f < f1)].sum() / S.sum() + 1e-30)


def decomp(p, engs):
    pre2 = [('on', 67, 100), ('run', mlab.units(1.0)), ('off', 67), ('run', mlab.units(1.0))]
    V = [('patch', {}, EV), ('send 0', {113: 0}, EV), ('chorus 0', {105: 0}, EV), ('send, chorus 0', {113: 0, 105: 0}, EV),
         ('portamento 0', {5: 0}, EV), ('unison off', {97: 0}, EV), ('delay time 32, clock off', {114: 32, mlab.PB + 20: 0}, EV),
         ('delay time 100, clock off', {114: 100, mlab.PB + 20: 0}, EV), ('second note', {}, pre2 + EV)]
    print('%s: power below 200 Hz over 0.3-3 s, dB re the total; engine minus reference' % p[240:250].decode('latin1').strip())
    print('%-28s %8s' % ('case', 'ref') + ''.join('%9s' % name(e) for e in engs[1:]) + ''.join('%9s' % ('d ' + name(e)[:6]) for e in engs[1:]))
    for nm, d, ev in V:
        q = bytearray(p)
        for a, v in d.items(): q[a] = v
        xs = renders([(e, bytes(q), ev, pre) for e in engs for pre in PRE])
        off = (mlab.units(2.0) * mlab.BLOCK) if ev is not EV else 0
        n = len(PRE)
        L = [10 * np.log10(np.mean([10 ** (low_db(x[off:]) / 10) for x in xs[i * n:(i + 1) * n]])) for i in range(len(engs))]
        print('%-28s %8.1f' % (nm, L[0]) + ''.join('%9.1f' % v for v in L[1:]) + ''.join('%9.1f' % (v - L[0]) for v in L[1:]))


def attack(p, engs):
    q = bytearray(p); q[113] = 0; q[105] = 0
    pre2 = [('on', 60, 100), ('run', mlab.units(1.0)), ('off', 60), ('run', mlab.units(1.0))]
    print('%s, send and chorus off: level (dB) in 2.5 ms windows from the note-on' % p[240:250].decode('latin1').strip())
    for nm, ev, off in (('first note', EV, 0), ('second note', pre2 + EV, mlab.units(2.0) * mlab.BLOCK)):
        xs = renders([(e, bytes(q), ev, 30) for e in engs])
        for e, x in zip(engs, xs):
            m = x[off + 256 + (LAT if e == REFE else 0):]
            m = m[:, 0] + m[:, 1]
            print('%-12s %-9s' % (nm, name(e)) + ' '.join('%6.1f' % mlab.db(mlab.rms(m[int(t * FS):int((t + .0025) * FS)]))
                                                    for t in np.arange(0, .04, .0025)))


def survey(d, engs):
    low = float(os.environ.get('LOW', '6'))
    pats = []
    for fn in sorted(os.listdir(d)):
        if fn.endswith('.raw'):
            p = open(os.path.join(d, fn), 'rb').read(); pats.append((fn[:-4], p[240:250].decode('latin1').strip(), p))
    xs = renders([(e, p, EV, pre) for _, _, p in pats for e in engs for pre in PRE])
    n = len(PRE); k = 0
    tot = np.zeros((len(engs) - 1, 2)); lowl = []
    print('%-16s' % 'patch' + ''.join('%33s' % ('%s: lvl/max/rms/r30/low' % name(e)) for e in engs[1:]))
    for fn, nm, p in pats:
        B, L = [], []
        for e in engs:
            xx = xs[k:k + n]; k += n
            B.append(10 * np.log10(np.mean([bands(x) for x in xx], axis=0)))
            L.append(10 * np.log10(np.mean([np.mean(x[int(.3 * FS):int(3 * FS)] ** 2) for x in xx]) + 1e-30))
        m = B[0] > B[0].max() - 40; m3 = B[0] > B[0].max() - 30; ml = m & (CB < 360)
        out = []
        for i in range(1, len(engs)):
            dd = B[i][m] - B[0][m]; r = np.sqrt(np.mean(dd ** 2)); r3 = np.sqrt(np.mean((B[i][m3] - B[0][m3]) ** 2))
            lo = np.mean(B[0][ml] - B[i][ml]) if ml.any() else 0.
            tot[i - 1] += (r, r3)
            out.append('%+7.2f %6.2f %5.2f %5.2f %+6.1f' % (L[i] - L[0], np.abs(dd).max(), r, r3, lo))
            if i == 1 and lo > low: lowl.append((fn, nm))
        print('%-16s' % ('%s %s' % (fn, nm))[:16] + ''.join('%33s' % o for o in out), flush=True)
    print('%-16s' % 'mean rms, r30' + ''.join('%25.3f %5.3f' % (a / len(pats), b / len(pats)) for a, b in tot))
    print('low above %.0f dB (the first engine): %d: %s' % (low, len(lowl), ', '.join('%s %s' % x for x in lowl)))


def main():
    mode, a = sys.argv[1], sys.argv[2]
    engs = [REFE] + (sys.argv[3:] or [mlab.CLN])
    if mode == 'survey':
        return survey(a, engs)
    p = bytearray(open(a, 'rb').read())
    {'bands': bands_mode, 'decomp': decomp, 'attack': attack}[mode](p, engs)


if __name__ == '__main__':
    main()
