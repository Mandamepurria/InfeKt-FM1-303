# SPDX-License-Identifier: GPL-3.0-only
"""treble_bands.py: the signed treble survey (docs/treble-survey.md). Every engine is rendered as a black box
(mlab.render), the first ENGINE is the reference (MLAB_REFENG).

  treble_bands.py run OUT.json REF ENGINE [ENGINE2 ...] -- SRC ...
  treble_bands.py report OUT.json [ENGINE_INDEX]     (tables from a run's file; ENGINE_INDEX default 1)

SRC: a bank folder of 256-byte raw patches, a .syx file of singles (267-byte dumps, any checksum), or .raw files.

Per patch and start block (PRE, default 6 starts 30,41,47,71,97,113), one render of the event list
  key 60, 48, 72, 84 (velocity 100), each held HOLD (2.5 s) and released for GAP (2.0 s), then the chord 55+60+64
  held HOLD, released, 1 s
(key 60 first: bank_bands' first note after the start; the later keys meet the state the notes before left; the
chord: more voices, the load state). Per case (k60, k48, k72, k84, chord) the third-octave band powers of both
channels in the window 0.3 s .. HOLD after the note-on, power-averaged over the starts.

  absolute   engine minus reference, dB, per band
  aligned    the same minus the mean difference of the bands 200 Hz - 1.6 kHz (centres) that count, so a pure level
             error is not read as brightness ('off': that offset)
  counts     a band counts when the reference's level there is within 40 dB of its loudest band (per case)
  TE         treble excess: the mean of the aligned difference over the counting bands 5.1, 6.4, 8.1, 10.2, 12.8 kHz
  floor      the reference against itself: its starts split into two halves (every split), each band / TE of half A
             against half B, the rms over the splits / sqrt(2): what an engine with the reference's statistics would
             show at this number of starts
The patch's numbers are the means over the cases. CACHE: a folder for the band powers (private: keep it under
build/ or work/meas/). JOBS (default 4). SET=a=v,... (a@B for page B) bytes set in every patch (feature-off tests).
ONLY=name1,name2 (patch names or file stems) restricts the patches."""
import hashlib, itertools, json, os, sys, warnings
warnings.filterwarnings("ignore")
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
CB = 25 * 2 ** (np.arange(31) / 3)
PRE = [int(a) for a in os.environ.get('PRE', '30,41,47,71,97,113').split(',')]
HOLD, GAP = float(os.environ.get('HOLD', '2.5')), float(os.environ.get('GAP', '2.0'))
KEYS = [int(a) for a in os.environ.get('KEYS', '60,48,72,84').split(',')]
CHORD = [int(a) for a in os.environ.get('CHORD', '55,60,64').split(',') if a]
ALIGN = (CB >= 199) & (CB <= 1600)          # 200 Hz .. 1.6 kHz centres
TB = (CB >= 1999) & (CB < 17000)            # 2 kHz .. 16 kHz reported
TE_B = (CB >= 5000) & (CB < 13000)          # 5.1 .. 12.8 kHz: the treble excess
B20 = int(np.argmin(np.abs(CB - 20319)))


def events():
    ev, ons, names, t = [], [], [], 0
    for k in KEYS:
        ons.append(t); names.append('k%d' % k)
        ev += [('on', k, 100), ('run', mlab.units(HOLD)), ('off', k), ('run', mlab.units(GAP))]
        t += mlab.units(HOLD) + mlab.units(GAP)
    if CHORD:
        ons.append(t); names.append('chord')
        ev += [('on', k, 100) for k in CHORD] + [('run', mlab.units(HOLD))] + [('off', k) for k in CHORD] + \
              [('run', mlab.units(1.0))]
    return ev, ons, names


def bands(x, b0):
    s = x[b0 * mlab.BLOCK + int(.3 * FS):b0 * mlab.BLOCK + int(HOLD * FS)]
    f = np.fft.rfftfreq(len(s), 1 / FS)
    S = sum(np.abs(np.fft.rfft(s[:, c] * np.hanning(len(s)))) ** 2 for c in range(2))
    return np.array([S[(f >= a / 2 ** (1 / 6)) & (f < a * 2 ** (1 / 6))].sum() + 1e-20 for a in CB])


def render_bands(e, p, ev, ons, pre):
    c = os.environ.get('CACHE')
    fn = None
    if c:
        st = os.stat(e)
        k = hashlib.sha1(repr((os.path.abspath(e), st.st_size, st.st_mtime, bytes(p), ev, ons, pre, HOLD, 'tb1'))
                         .encode()).hexdigest()
        fn = os.path.join(c, k + '.npy')
        if os.path.exists(fn):
            return np.load(fn)
    x = mlab.render(e, p, ev, None, pre)
    r = np.array([bands(x, o) for o in ons])
    if fn:
        os.makedirs(c, exist_ok=True); np.save(fn, r)
    return r


def singles(path):
    d = open(path, 'rb').read()
    out, i = [], 0
    while True:
        a = d.find(b'\xf0', i)
        if a < 0: break
        b = d.find(b'\xf7', a)
        if b < 0: break
        m = d[a + 1:b]
        if len(m) == 265 and m[:4] == b'\x00\x20\x33\x01' and m[5] == 0x10:
            out.append(bytes(m[8:264]))
        i = b + 1
    return out


def sources(args):
    out = []
    for a in args:
        if os.path.isdir(a):
            tag = os.path.basename(a.rstrip('/'))
            for f in sorted(os.listdir(a)):
                if f.endswith('.raw'):
                    out.append((tag, f[:-4], open(os.path.join(a, f), 'rb').read()))
        elif a.endswith('.syx'):
            tag = os.path.basename(a)[:-4]
            out += [(tag, '%03d' % i, p) for i, p in enumerate(singles(a))]
        else:
            out.append(('file', os.path.basename(a)[:-4], open(a, 'rb').read()))
    return out


def apply_set(p):
    q = bytearray(p)
    for it in filter(None, os.environ.get('SET', '').split(',')):
        a, v = it.split('=')
        a = int(a.split('@')[0]) + (128 if a.upper().endswith('@B') else 0)
        q[a] = int(v)
    return bytes(q)


def pname(p):
    return p[240:250].decode('latin1').strip()


def run(out, engs, args):
    src = sources(args)
    only = set(filter(None, os.environ.get('ONLY', '').split(',')))
    if only:
        src = [s for s in src if s[1] in only or pname(s[2]) in only or '%s/%s' % (s[0], s[1]) in only]
    ev, ons, names = events()
    jobs = [(e, apply_set(p), ev, ons, s) for _, _, p in src for e in engs for s in PRE]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        rs = list(ex.map(lambda j: render_bands(*j), jobs))
    res, k = [], 0
    for tag, stem, p in src:
        P = []
        for e in engs:
            P.append(np.array(rs[k:k + len(PRE)])); k += len(PRE)    # [start][case][band]
        res.append({'bank': tag, 'stem': stem, 'name': pname(p), 'patch': list(apply_set(p)),
                    'pow': [x.tolist() for x in P]})
    json.dump({'engs': engs, 'pre': PRE, 'cases': names, 'set': os.environ.get('SET', ''), 'patches': res},
              open(out, 'w'))
    print('%d patches, %d renders -> %s' % (len(src), len(jobs), out))


# ---- analysis
REG = {'low': CB < 360, 'mid': (CB >= 360) & (CB < 2000), 'treble': TE_B}
RN = ['low', 'body', 'mid', 'treble']


def db10(x):
    return 10 * np.log10(np.asarray(x) + 1e-20)


def region_vals(r, x, m, R=None, X=None):
    """r, x: band levels (dB) of reference and engine, m the counting mask. -> {region: (abs, aligned)}; the
    treble aligned on 0.2-1.6 kHz, low and mid on the total level (all bands' power)"""
    d = x - r
    am = m & ALIGN
    offA = d[am].mean() if am.sum() >= 2 else 0.0
    L = 10 * np.log10(np.sum(10 ** (x / 10)) / np.sum(10 ** (r / 10)))
    out = {}
    lo = int(np.argmax(r > r.max() - 20))
    body = m & (np.arange(len(CB)) >= lo) & (CB < 360)
    if body.any():
        a = float(d[body].mean()); out['body'] = (a, a - L)
    else:
        out['body'] = (np.nan, np.nan)
    for k in RN:
        if k == 'body': continue
        q = m & REG[k]
        if not q.any():
            out[k] = (np.nan, np.nan); continue
        a = float(d[q].mean())
        out[k] = (a, a - (offA if k == 'treble' else L))
    return out, d, d - offA, float(offA) if am.sum() >= 2 else np.nan, float(L)


def splits(n):
    h = n // 2
    for a in itertools.combinations(range(n), h):
        if 0 in a:
            yield list(a), [i for i in range(n) if i not in a]


def nanmean(v):
    v = np.asarray(v, float)
    return float(np.nanmean(v)) if np.isfinite(v).any() else np.nan


def patch_stats(rec, ei=1):
    R = np.array(rec['pow'][0]); X = np.array(rec['pow'][ei])     # [start][case][band]
    ns, nc = R.shape[0], R.shape[1]
    st = {k: {'abs': [], 'al': []} for k in RN}
    D, M, OFF, LV, TU = [], [], [], [], []
    single_e = {k: [] for k in RN}; single_r = {k: [] for k in RN}
    for c in range(nc):
        r, x = db10(R[:, c].mean(0)), db10(X[:, c].mean(0))
        m = r > r.max() - 40
        v, d, da, off, L = region_vals(r, x, m)
        for k in RN:
            st[k]['abs'].append(v[k][0]); st[k]['al'].append(v[k][1])
        D.append(np.where(m, da, np.nan)); M.append(m); OFF.append(off); LV.append(L)
        mu = (m | (x > r.max() - 40)) & TE_B      # (the treble bands where either engine is within 40 dB of the
        TU.append(float(da[mu].mean()) if mu.any() else np.nan)   # reference's loudest: an engine-only excess counts)
        # single renders: engine start i against the reference's mean; reference start i against the others' mean
        for i in range(ns):
            ve = region_vals(r, db10(X[i, c]), m)[0]
            ro = db10(np.delete(R[:, c], i, 0).mean(0))
            vr = region_vals(ro, db10(R[i, c]), m)[0]
            for k in RN:
                single_e[k].append((i, c, ve[k][1])); single_r[k].append((i, c, vr[k][1]))
    D = np.array(D); M = np.array(M)
    # floor of the means: the reference's halves
    fl_b = []; fl_r = {k: [] for k in RN}
    for a, b in splits(ns):
        fb = []; fr = {k: [] for k in RN}
        for c in range(nc):
            ra, rb = db10(R[a, c].mean(0)), db10(R[b, c].mean(0))
            v, d, da, off, L = region_vals(rb, ra, M[c])
            fb.append(np.where(M[c], da, np.nan))
            for k in RN: fr[k].append(v[k][1])
        with np.errstate(all='ignore'):
            fl_b.append(np.nanmean(fb, axis=0))
        for k in RN: fl_r[k].append(nanmean(fr[k]))
    out = {'off': nanmean(OFF), 'lvl': nanmean(LV), 'te_u': nanmean(TU)}
    with np.errstate(all='ignore'):
        out['band'] = np.nanmean(D, axis=0)
        out['band_case'] = D
        out['floor_b'] = np.sqrt(np.nanmean(np.array(fl_b) ** 2, axis=0) / 2)
    for k in RN:
        se = np.array([[np.nan] * nc] * ns); sr = se.copy()
        for i, c, v in single_e[k]: se[i, c] = v
        for i, c, v in single_r[k]: sr[i, c] = v
        with np.errstate(all='ignore'):
            out[k] = {'abs': nanmean(st[k]['abs']), 'al': nanmean(st[k]['al']), 'case': st[k]['al'],
                      'case_abs': st[k]['abs'],
                      'floor': float(np.sqrt(np.nanmean(np.array(fl_r[k]) ** 2) / 2)),
                      'sd_e': float(np.nanmean(np.nanstd(se, axis=0))), 'sd_r': float(np.nanmean(np.nanstd(sr, axis=0)))}
        out[k]['kind'] = kind(out[k])
    out['te'] = out['treble']['al']; out['te_abs'] = out['treble']['abs']; out['floor_te'] = out['treble']['floor']
    return out


def kind(s):
    """stable (every note, both signs alike, the starts' spread small) / first (the first note differs) /
    start (the single renders spread more than the mean) / small"""
    v, c = s['al'], np.array(s['case'], float)
    if not np.isfinite(v) or abs(v) < 1: return 'small'
    cf = c[np.isfinite(c)]
    first = np.isfinite(c[0]) and len(cf) > 2 and abs(c[0] - np.nanmean(c[1:])) > max(2.0, abs(v) / 2) \
        and abs(np.nanmean(c[1:])) < abs(v)
    if first: return 'first'
    if max(s['sd_e'], s['sd_r']) > abs(v) / 2: return 'start'
    if np.all(np.sign(cf) == np.sign(v)) and np.min(np.abs(cf)) >= abs(v) / 3: return 'stable'
    return 'mixed'


def feats(p):
    """the patch's probable-cause features (page A bytes; B = 128 + byte)"""
    g = lambda i: p[i]
    f = []
    o2 = g(33) > 8 or g(27) > 0 or g(38) > 0     # osc 2 heard: balance, FM, ring
    s2 = g(25) - 64
    if o2 and s2 >= 12: f.append('o2hi%+d' % s2)
    if g(27) > 0: f.append('fm%d' % g(27) + ('m%d' % g(128 + 34) if g(128 + 34) else ''))
    if g(28): f.append('sync')
    if g(38): f.append('ring')
    if g(37): f.append('noise')
    if g(34): f.append('sub')
    if 1 <= g(49) <= 14: f.append('sat%d' % g(49))
    m1 = min(g(51), 7)
    if m1: f.append('f1m%d' % m1)
    if g(53): f.append('rt%d' % g(53))
    if g(97): f.append('uni%d' % g(97))
    if 1 <= g(94) <= 4: f.append('mono%d' % g(94))
    if g(105): f.append('chorus')
    if g(113) and g(112):
        f.append('rev' if 2 <= g(112) <= 4 else 'delay')
    if g(128 + 85): f.append('phaser')
    if 1 <= g(128 + 100) <= 11: f.append('dist%d' % g(128 + 100))
    if g(128 + 41): f.append('o3m%d' % g(128 + 41))
    if g(128 + 1): f.append('arp')
    return f


def fgroups(p):
    """coarse groups for the cause table"""
    f = feats(p); g = set()
    for x in f:
        for pre, nm in (('o2hi', 'osc2 >= +12'), ('fm', 'FM'), ('sync', 'sync'), ('ring', 'ring'), ('noise', 'noise'),
                        ('sub', 'sub'), ('sat', 'saturation'), ('uni', 'unison'), ('mono', 'mono key mode'),
                        ('chorus', 'chorus'), ('rev', 'reverb'), ('delay', 'delay'), ('phaser', 'phaser'),
                        ('dist', 'distortion'), ('o3m', 'osc 3'), ('arp', 'arpeggiator')):
            if x.startswith(pre): g.add(nm)
        if x in ('f1m5', 'f1m7'): g.add('analog filter 1 (5/7)')
        if x == 'f1m6': g.add('filter 1 mode 6')
        if x in ('f1m1', 'f1m2', 'f1m3', 'f1m4'): g.add('filter 1 HP/BP/notch/4')
    if p[27] >= 96: g.add('FM >= 96')
    if p[33] > 8 and p[25] - 64 >= 24: g.add('osc2 >= +24 heard')
    return sorted(g)


def fmt(v, w=6):
    return ('%+' + str(w) + '.1f') % v if np.isfinite(v) else ' ' * (w - 1) + '.'


def load_rows(fns, ei=1):
    rows = []
    for fn in fns:
        d = json.load(open(fn))
        for rec in d['patches']:
            st = patch_stats(rec, ei); st['rec'] = rec; rows.append(st)
    return d, rows


def report(fns, ei=1):
    d, rows = load_rows(fns, ei)
    print('engine %s against %s; starts %s; cases %s; SET %s' % (d['engs'][ei], d['engs'][0], d['pre'], d['cases'],
                                                                 d['set'] or '-'))
    banks = []
    for r in rows:
        if r['rec']['bank'] not in banks: banks.append(r['rec']['bank'])
    bl = [i for i in range(len(CB)) if CB[i] < 17000]
    hdr = ''.join('%6s' % (('%.0f' % CB[i]) if CB[i] < 1000 else ('%.1fk' % (CB[i] / 1000))) for i in bl)
    pct = lambda v, q: np.nanpercentile(v, q) if np.isfinite(v).any() else np.nan
    for b in banks + (['all'] if len(banks) > 1 else []):
        R = [r for r in rows if b == 'all' or r['rec']['bank'] == b]
        print('\n## %s: %d patches' % (b, len(R)))
        print('%-22s %5s %7s %7s %7s %7s %7s  %s' % ('summary (dB)', 'n', 'mean', 'median', 'p10', 'p90', 'floor', 'kinds (|al|>=1)'))
        for k in RN:
            for lab in ('al', 'abs'):
                v = np.array([r[k][lab] for r in R]); f = np.array([r[k]['floor'] for r in R])
                ks = {}
                if lab == 'al':
                    for r in R: ks[r[k]['kind']] = ks.get(r[k]['kind'], 0) + 1
                    ks.pop('small', None)
                print('%-22s %5d %+7.2f %+7.2f %+7.2f %+7.2f %7.2f  %s' % (
                    '%s %s' % (k, 'aligned' if lab == 'al' else 'absolute'), np.isfinite(v).sum(), np.nanmean(v),
                    np.nanmedian(v), pct(v, 10), pct(v, 90), np.nanmedian(f) if lab == 'al' else np.nan,
                    ' '.join('%s %d' % kv for kv in sorted(ks.items()))))
        v = np.array([r['te_u'] for r in R])
        print('%-22s %5d %+7.2f %+7.2f %+7.2f %+7.2f' % ('treble al, either', np.isfinite(v).sum(), np.nanmean(v), np.nanmedian(v), pct(v, 10), pct(v, 90)))
        v = np.array([r['lvl'] for r in R])
        print('%-22s %5d %+7.2f %+7.2f %+7.2f %+7.2f' % ('total level', len(v), np.nanmean(v), np.nanmedian(v), pct(v, 10), pct(v, 90)))
        for k in RN:
            v = np.array([r[k]['al'] for r in R])
            print('%-22s ' % ('count %s al' % k) + '  '.join('%s %d' % (t, n) for t, n in (
                ('>+1', np.sum(v > 1)), ('>+2', np.sum(v > 2)), ('>+6', np.sum(v > 6)), ('<-1', np.sum(v < -1)),
                ('<-2', np.sum(v < -2)), ('<-6', np.sum(v < -6)))))
        B = np.array([r['band'] for r in R]); F = np.array([r['floor_b'] for r in R])
        print('%-9s' % 'band' + hdr + '   20k')
        with np.errstate(all='ignore'):
            for lab, v in (('mean', np.nanmean(B, axis=0)), ('median', np.nanmedian(B, axis=0)),
                           ('p10', np.nanpercentile(B, 10, axis=0)), ('p90', np.nanpercentile(B, 90, axis=0)),
                           ('floor', np.nanmedian(F, axis=0))):
                print('%-9s' % lab + ''.join(fmt(v[i]) for i in bl) + fmt(v[B20]))
        print('%-9s' % 'n' + ''.join('%6d' % np.sum(np.isfinite(B[:, i])) for i in bl) + '%6d' % np.sum(np.isfinite(B[:, B20])))
    return rows


def lists(fns, ei=1, region='treble', th=(2, 1, -1), bands=None):
    _, rows = load_rows(fns, ei)
    bl = [i for i in range(len(CB)) if (CB[i] >= 1999 and CB[i] < 17000)] if region == 'treble' else \
         [i for i in range(len(CB)) if CB[i] < (360 if region in ('low', 'body') else 2000) and CB[i] >= (20 if region in ('low', 'body') else 360)]
    hdr = ''.join('%6s' % (('%.0f' % CB[i]) if CB[i] < 1000 else ('%.1fk' % (CB[i] / 1000))) for i in bl)
    tail = '   20k' if region == 'treble' else ''
    H = '%-12s %-10s %6s %6s %5s %6s %-6s %-29s|' % ('patch', 'name', 'al', 'abs', 'fl', 'lvl', 'kind', 'k60 k48 k72 k84 chord') + hdr + tail + '  features'
    ok = [r for r in rows if np.isfinite(r[region]['al'])]
    for i, t in enumerate(th):
        if t > 0:
            hi = th[i - 1] if i and th[i - 1] > t else np.inf
            sel = lambda r: t < r[region]['al'] <= hi; lab = '%s aligned above %+g dB' % (region, t) + ('' if hi == np.inf else ' up to %+g' % hi)
        else:
            lo = th[i + 1] if i + 1 < len(th) and th[i + 1] < t else -np.inf
            sel = lambda r: lo <= r[region]['al'] < t; lab = '%s aligned below %+g dB' % (region, t) + ('' if lo == -np.inf else ' down to %+g' % lo)
        L = sorted([r for r in ok if sel(r)], key=lambda r: -r[region]['al'])
        print('\n### %s: %d' % (lab, len(L)))
        print(H)
        for r in L:
            rec = r['rec']; s = r[region]
            bank = {'factory_InfeKt_A_001-128': 'A', 'factory_InfeKt_B_001-128': 'B', 'bank_d': 'D', 'issues': 'I'}.get(rec['bank'], rec['bank'][:3])
            print('%-12s %-10s %+6.2f %+6.2f %5.2f %+6.2f %-6s %-29s|' % ('%s %s' % (bank, rec['stem']), rec['name'][:10], s['al'], s['abs'],
                                                       s['floor'], r['lvl'], s['kind'],
                                                       ' '.join(('%+.1f' % c) if np.isfinite(c) else '.' for c in s['case'])) +
                  ''.join(fmt(r['band'][j]) for j in bl) + (fmt(r['band'][B20]) if region == 'treble' else '') +
                  '  ' + ' '.join(feats(rec['patch'])))


def causes(fns, ei=1):
    """per feature group: n, the regions' mean aligned value with and without, and the share above +1 / below -1"""
    _, rows = load_rows(fns, ei)
    gs = {}
    for r in rows:
        for g in fgroups(r['rec']['patch']): gs.setdefault(g, []).append(r)
    print('%-24s %4s ' % ('group', 'n') + ''.join('%28s' % ('%s: mean / without / >+1 <-1' % k) for k in RN))
    for g in sorted(gs, key=lambda g: -len(gs[g])):
        ids = set(id(r) for r in gs[g]); inn = gs[g]; out = [r for r in rows if id(r) not in ids]
        s = ''
        for k in RN:
            a = np.array([r[k]['al'] for r in inn]); b = np.array([r[k]['al'] for r in out])
            s += '%10.2f %7.2f %4d %4d' % (np.nanmean(a), np.nanmean(b), np.sum(a > 1), np.sum(a < -1))
        print('%-24s %4d ' % (g, len(inn)) + s)


def main():
    a = sys.argv[1:]
    if a and a[0] == 'run':
        i = a.index('--')
        run(a[1], a[2:i], a[i + 1:])
    elif a and a[0] in ('report', 'lists', 'causes'):
        ei = int(os.environ.get('EI', '1'))
        fns = a[1:]
        if a[0] == 'report': report(fns, ei)
        elif a[0] == 'causes': causes(fns, ei)
        else:
            reg = os.environ.get('REGION', 'treble')
            th = tuple(float(x) for x in os.environ.get('TH', '2,1,-1').split(','))
            lists(fns, ei, reg, th)
    else:
        print(__doc__)


if __name__ == '__main__':
    main()
