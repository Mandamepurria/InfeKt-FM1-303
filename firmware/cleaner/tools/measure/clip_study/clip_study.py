# SPDX-License-Identifier: GPL-3.0-only
"""clip_study.py: does the reference clip on loud patches, and do we clip earlier? (docs/clip-study.md)

Every engine is a black box behind the lab's command line (mlab.render): audio in, audio out.

  clip_study.py all                  screen + detail + curve + eurosub, then the report (markdown on stdout)
  clip_study.py screen|detail|curve|eurosub|knee|report|plots

Environment
  REFENG   the measuring instrument (default: work/ref_engine.sh of the main checkout, found upwards from here)
  BANKDIR  the factory banks (default: work/bank of the same checkout): */NNN.raw, 256-byte patches
  CLN      our host engine (default cleaner/build/engine: `make -C cleaner`)
  CLNFW    our engine built as the firmware's (16 voices, two parts, unison caps; see docs/clip-study.md), optional
  OUT      results folder (default build/clip_study of the checkout; private: band names only, no patch bytes)
  PLOTDIR  where `plots` writes the PNGs (default OUT)
  JOBS     parallel renders (default 4)

Tests (velocity 127 unless said, key numbers as MIDI notes):
  note   key 60 held 2 s, 0.5 s after the release
  chord  keys 48 55 60 64 67 72 held 2 s, 0.5 s after the release
Before the notes: CC 7 (part volume) then 20 blocks. "A" = CC 7 127 (the factory state), "B" = CC 7 40 (about
-25 dB, after the part's distortion): B scaled by the least-squares gain k (fitted on the samples where |A| < 0.5)
predicts what A would be without anything nonlinear after the part volume. From the pair:
  peak     dBFS of A (both channels); pred  the peak k x B would have (above 0: the overload the output must take)
  rms      dBFS of A over 0.05 .. 2 s after the note-on
  nfs      samples of A (both channels) within 0.01 dB of full scale; run: the longest run of samples pinned at
           full scale (+8388607 / -8388608) on one channel
  res      the residual A - k B against A, dB: the distortion that happens after the part volume (the output stage)
"""
import hashlib, json, os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import mlab

ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))


def up_find(rel):
    d = ROOT
    while d != '/':
        if os.path.exists(os.path.join(d, rel)):
            return os.path.join(d, rel)
        d = os.path.dirname(d)
    return None


REFENG = os.environ.get('REFENG') or up_find('work/ref_engine.sh')
BANKDIR = os.environ.get('BANKDIR') or up_find('work/bank')
CLN = os.environ.get('CLN', os.path.join(ROOT, 'cleaner', 'build', 'engine'))
CLNFW = os.environ.get('CLNFW', os.path.join(ROOT, 'cleaner', 'build', 'engine_fw'))
OUT = os.environ.get('OUT', os.path.join(ROOT, 'build', 'clip_study'))
PLOTDIR = os.environ.get('PLOTDIR', OUT)
JOBS = int(os.environ.get('JOBS', '4'))
ENG = {'ref': REFENG, 'cln': CLN}
if os.path.exists(CLNFW):
    ENG['fw'] = CLNFW
FS1 = 8388607 / 8388608.0                 # the positive full scale of a 24-bit word
NEAR = 10 ** (-0.01 / 20)                 # within 0.01 dB of full scale
CC_LO = 40
CHORD = [48, 55, 60, 64, 67, 72]
CURVE_KEYS = [48, 55, 60, 64, 67, 72, 76, 79]
PRE = 30


def bank():
    out = []
    for sub, tag in (('factory_InfeKt_A_001-128', 'A'), ('factory_InfeKt_B_001-128', 'B')):
        d = os.path.join(BANKDIR, sub)
        for f in sorted(os.listdir(d)):
            if f.endswith('.raw'):
                p = open(os.path.join(d, f), 'rb').read()
                nm = ''.join(chr(c) if 32 <= c < 127 else ' ' for c in p[240:250]).strip()
                out.append(('%s%03d' % (tag, int(f[:3])), nm, p))   # (A000 = the first, as the other docs count)
    return out


def events(keys, vel=127, cc=127, hold=2.0, rel=0.5):
    return ([('midi', 0xB0, 7, cc), ('run', 20)] + [('on', k, vel) for k in keys] + [('run', mlab.units(hold))]
            + [('off', k) for k in keys] + [('run', mlab.units(rel))])


def render(eng, p, keys, vel=127, cc=127, hold=2.0, pre=PRE):
    return mlab.render(ENG[eng], p, events(keys, vel, cc, hold), pre=pre)


def runlen(m):
    best = 0
    for c in m.T:
        if not c.any():
            continue
        d = np.diff(np.concatenate(([0], c.astype(np.int8), [0])))
        s, e = np.where(d == 1)[0], np.where(d == -1)[0]
        best = max(best, int((e - s).max()))
    return best


def single(x, hold):
    on = 20 * mlab.BLOCK
    y = np.abs(x)
    pk = float(y.max())
    w = x[on + int(0.05 * mlab.FS):on + int(hold * mlab.FS)]
    r = float(np.sqrt(np.mean(w ** 2)))
    return dict(peak=mlab.db(pk) if pk > 0 else -240.0, rms=mlab.db(r) if r > 0 else -240.0,
                nfs=int((y >= NEAR).sum()), pin=int((y >= FS1).sum()), run=runlen(y >= FS1))


def pair(eng, p, keys, vel=127, hold=2.0, pre=PRE):
    a = render(eng, p, keys, vel, 127, hold, pre)
    b = render(eng, p, keys, vel, CC_LO, hold, pre)
    m = single(a, hold)
    n = min(len(a), len(b)); a, b = a[:n], b[:n]
    msk = (np.abs(a) < 0.5) & (np.abs(b) > 1e-5)
    k = float((a[msk] * b[msk]).sum() / max((b[msk] ** 2).sum(), 1e-30)) if msk.sum() > 100 else float('nan')
    bpk = float(np.abs(b).max())
    m['bpeak'] = mlab.db(bpk) if bpk > 0 else -240.0
    m['k_db'] = mlab.db(k) if k == k and k > 0 else None
    m['pred'] = mlab.db(bpk * k) if k == k and k > 0 and bpk > 0 else None
    ea = float((a ** 2).sum())
    m['res'] = float(10 * np.log10(max(((a - k * b) ** 2).sum(), 1e-30) / ea)) if ea > 0 and k == k else None
    m['brun'] = runlen(np.abs(b) >= bpk * (1 - 1e-6)) if bpk > 0 else 0   # flat tops in B: a clip before CC 7
    return m


def cached(key, fn):
    os.makedirs(os.path.join(OUT, 'cache'), exist_ok=True)
    f = os.path.join(OUT, 'cache', hashlib.sha1(key.encode()).hexdigest() + '.json')
    if os.path.exists(f):
        return json.load(open(f))
    v = fn()
    json.dump(v, open(f, 'w'))
    return v


def ekey(eng):
    return '%s:%d' % (eng, int(os.path.getmtime(ENG[eng])))


def run_jobs(jobs):
    with ThreadPoolExecutor(JOBS) as ex:
        return list(ex.map(lambda j: cached(j[0], j[1]), jobs))


def phash(p):
    return hashlib.sha1(p).hexdigest()[:12]


# ---- stages

def screen():
    B = bank()
    jobs, idx = [], []
    for num, nm, p in B:
        for eng in ENG:
            for test, keys in (('note', [60]), ('chord', CHORD)):
                jobs.append(('screen|%s|%s|%s' % (ekey(eng), phash(p), test),
                             (lambda e=eng, pp=p, kk=keys: single(render(e, pp, kk), 2.0))))
                idx.append((num, nm, eng, test))
    res = run_jobs(jobs)
    out = {}
    for (num, nm, eng, test), m in zip(idx, res):
        out.setdefault(num, {'name': nm})[eng + '_' + test] = m
    json.dump(out, open(os.path.join(OUT, 'screen.json'), 'w'), indent=0)
    return out


def selection(S):
    nums = sorted(S, key=lambda n: (-S[n]['cln_chord']['nfs'], -S[n]['cln_chord']['peak']))
    top = nums[:15]
    rest = sorted([n for n in S if n not in top and S[n]['cln_chord']['peak'] > -60], key=lambda n: S[n]['cln_chord']['peak'])
    ctl = [rest[int(len(rest) * q)] for q in (0.3, 0.4, 0.5, 0.6, 0.7)]
    eu = [n for n in S if S[n]['name'].lower().startswith('eurosub')]
    return top, ctl, eu


def detail():
    S = json.load(open(os.path.join(OUT, 'screen.json')))
    top, ctl, eu = selection(S)
    B = {n: (nm, p) for n, nm, p in bank()}
    jobs, idx = [], []
    for num in top + ctl + [e for e in eu if e not in top + ctl]:
        p = B[num][1]
        for eng in ('ref', 'cln'):
            for test, keys in (('note', [60]), ('chord', CHORD)):
                jobs.append(('pair|%s|%s|%s' % (ekey(eng), phash(p), test), (lambda e=eng, pp=p, kk=keys: pair(e, pp, kk))))
                idx.append((num, eng, test))
    res = run_jobs(jobs)
    out = {'top': top, 'ctl': ctl, 'eu': eu, 'rows': {}}
    for (num, eng, test), m in zip(idx, res):
        out['rows'].setdefault(num, {'name': B[num][0]})[eng + '_' + test] = m
    json.dump(out, open(os.path.join(OUT, 'detail.json'), 'w'), indent=0)
    return out


CURVE_PRE = [30, 41, 47]


def curve(nums=None):
    D = json.load(open(os.path.join(OUT, 'detail.json')))
    if nums is None:
        r = D['rows']
        nums = sorted(D['top'], key=lambda n: -(r[n]['ref_chord']['pred'] or -99))[:3]
    B = {n: (nm, p) for n, nm, p in bank()}
    jobs, idx = [], []
    for num in nums:
        p = B[num][1]
        for eng in ('ref', 'cln'):
            for n in range(1, 9):
                for pre in CURVE_PRE:
                    keys = CURVE_KEYS[:n]
                    jobs.append(('curve|%s|%s|%d|%d' % (ekey(eng), phash(p), n, pre),
                                 (lambda e=eng, pp=p, kk=keys, q=pre: pair(e, pp, kk, pre=q))))
                    idx.append((num, eng, n, pre))
    res = run_jobs(jobs)
    out = {}
    for (num, eng, n, pre), m in zip(idx, res):
        out.setdefault(num, {'name': B[num][0]}).setdefault(eng, {}).setdefault(str(n), []).append(m)
    json.dump(out, open(os.path.join(OUT, 'curve.json'), 'w'), indent=0)
    return out


EU_SETS = {'cluster': [36, 37, 38, 39, 40, 41], 'stack': [24, 31, 36, 43, 48, 55], 'minor': [36, 39, 43, 48, 51, 55]}
EU_HOLD = 3.0
EU_PRE = [30, 41, 47, 71]          # four starts: the start phases differ, so does the peak


def eurosub():
    S = json.load(open(os.path.join(OUT, 'screen.json')))
    eu = [n for n in S if S[n]['name'].lower().startswith('eurosub')]
    B = {n: (nm, p) for n, nm, p in bank()}
    jobs, idx = [], []
    for num in eu:
        p = B[num][1]
        for eng in ENG:
            for s, keys in EU_SETS.items():
                for vel in (127, 100):
                    for n in range(1, 7):
                        kk = keys[:n]
                        for pre in EU_PRE:
                            if eng == 'fw':
                                jobs.append(('eus|%s|%s|%s|%d|%d|%d' % (ekey(eng), phash(p), s, vel, n, pre),
                                             (lambda e=eng, pp=p, k2=kk, v=vel, q=pre: single(render(e, pp, k2, v, hold=EU_HOLD, pre=q), EU_HOLD))))
                            else:
                                jobs.append(('eup|%s|%s|%s|%d|%d|%d' % (ekey(eng), phash(p), s, vel, n, pre),
                                             (lambda e=eng, pp=p, k2=kk, v=vel, q=pre: pair(e, pp, k2, v, hold=EU_HOLD, pre=q))))
                            idx.append((num, eng, s, vel, n))
    res = run_jobs(jobs)
    out = {}
    for (num, eng, s, vel, n), m in zip(idx, res):
        out.setdefault(num, {'name': B[num][0]}).setdefault(eng, {}).setdefault('%s/%d' % (s, vel), {}).setdefault(str(n), []).append(m)
    json.dump(out, open(os.path.join(OUT, 'eurosub.json'), 'w'), indent=0)
    return out


KNEE_CASES = [('A032', [24, 31, 36]), ('A032', [36, 37, 38, 39]), ('A091', [48, 55, 60]), ('B054', [48, 55])]
KNEE_BINS = [(0.5, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 0.95), (0.95, 1.0), (1.0, 1.1), (1.1, 1.3), (1.3, 1.6), (1.6, 9.0)]


def knee_one(eng, p, keys):
    a = render(eng, p, keys, 127, 127, EU_HOLD)
    b = render(eng, p, keys, 127, 100, EU_HOLD)
    m = (np.abs(a) < 0.5) & (np.abs(b) > 1e-5)
    k = (a[m] * b[m]).sum() / (b[m] ** 2).sum()
    kb = (k * b).ravel(); s = np.sign(kb); x = np.abs(kb); y = a.ravel() * s
    out = []
    for lo, hi in KNEE_BINS:
        q = (x >= lo) & (x < hi)
        out.append([float(np.median(y[q])), float(np.median(x[q]))] if q.sum() > 20 else None)
    return out


def knee():
    B = {n: (nm, p) for n, nm, p in bank()}
    jobs, idx = [], []
    for num, keys in KNEE_CASES:
        for eng in ('ref', 'cln'):
            jobs.append(('knee|%s|%s|%s' % (ekey(eng), phash(B[num][1]), keys), (lambda e=eng, pp=B[num][1], kk=keys: knee_one(e, pp, kk))))
            idx.append((num, keys, eng))
    res = run_jobs(jobs)
    out = [dict(num=n, name=B[n][0], keys=k, eng=e, bins=r) for (n, k, e), r in zip(idx, res)]
    json.dump(out, open(os.path.join(OUT, 'knee.json'), 'w'), indent=0)
    return out


# ---- report

def f1(v, w=6):
    return ('%*.1f' % (w, v)) if isinstance(v, (int, float)) and v is not None else '-'


def report():
    S = json.load(open(os.path.join(OUT, 'screen.json')))
    D = json.load(open(os.path.join(OUT, 'detail.json')))
    C = json.load(open(os.path.join(OUT, 'curve.json')))
    E = json.load(open(os.path.join(OUT, 'eurosub.json')))
    L = []
    P = L.append
    # bank screen
    P('### Bank screen (%d patches, factory state, no CC 7 lowered)\n' % len(S))
    P('| test | engine | reach full scale (>=1 sample within 0.01 dB) | pinned runs >= 4 samples | peak >= -1 dBFS | median peak dBFS |')
    P('| --- | --- | --- | --- | --- | --- |')
    for test in ('note', 'chord'):
        for eng in ENG:
            k = eng + '_' + test
            v = [S[n][k] for n in S if k in S[n]]
            P('| %s | %s | %d | %d | %d | %.1f |' % (test, eng, sum(m['nfs'] > 0 for m in v), sum(m['run'] >= 4 for m in v),
                                                 sum(m['peak'] >= -1 for m in v), float(np.median([m['peak'] for m in v]))))
    both = [(n, S[n]) for n in S]
    d_pk = [s['cln_chord']['peak'] - s['ref_chord']['peak'] for n, s in both if s['ref_chord']['peak'] > -60]
    d_rms = [s['cln_chord']['rms'] - s['ref_chord']['rms'] for n, s in both if s['ref_chord']['rms'] > -60]
    d_rms1 = [s['cln_note']['rms'] - s['ref_note']['rms'] for n, s in both if s['ref_note']['rms'] > -60]
    P('\nOurs minus the reference over the bank (patches with a level): chord peak median %+.2f dB (quartiles %+.2f / %+.2f), '
      'chord rms median %+.2f dB (quartiles %+.2f / %+.2f), note rms median %+.2f dB.\n' % (
          np.median(d_pk), np.percentile(d_pk, 25), np.percentile(d_pk, 75), np.median(d_rms), np.percentile(d_rms, 25),
          np.percentile(d_rms, 75), np.median(d_rms1)))
    clipr = [n for n in S if S[n]['ref_chord']['nfs'] > 0 or S[n]['ref_note']['nfs'] > 0]
    clipc = [n for n in S if S[n]['cln_chord']['nfs'] > 0 or S[n]['cln_note']['nfs'] > 0]
    P('Reach full scale in either test: reference %d, ours %d, both %d, ours only %d, reference only %d.\n' % (
        len(clipr), len(clipc), len(set(clipr) & set(clipc)), len(set(clipc) - set(clipr)), len(set(clipr) - set(clipc))))
    # detail
    P('### Selected patches: both engines (A = factory part volume; pred = the peak without the output stage)\n')
    for test in ('chord', 'note'):
        P('\n**%s** (%s)\n' % (test, 'keys ' + ' '.join(map(str, CHORD)) if test == 'chord' else 'key 60'))
        P('| patch | name | set | ref peak | ref pred | ref rms | ref nfs | ref run | ref res | ours peak | ours pred | ours rms | ours nfs | ours run | ours res | d rms | d pred |')
        P('| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |')
        for num in D['top'] + D['ctl'] + [e for e in D['eu'] if e not in D['top'] + D['ctl']]:
            r = D['rows'][num]
            a, b = r['ref_' + test], r['cln_' + test]
            st = 'top' if num in D['top'] else ('control' if num in D['ctl'] else 'EuroSub')
            dp = (b['pred'] - a['pred']) if a['pred'] is not None and b['pred'] is not None else None
            P('| %s | %s | %s | %s | %s | %s | %d | %d | %s | %s | %s | %s | %d | %d | %s | %s | %s |' % (
                num, r['name'], st, f1(a['peak']), f1(a['pred']), f1(a['rms']), a['nfs'], a['run'], f1(a['res']),
                f1(b['peak']), f1(b['pred']), f1(b['rms']), b['nfs'], b['run'], f1(b['res']), f1(b['rms'] - a['rms']), f1(dp)))
    # curves
    P('\n### Peak against the number of notes (keys %s, first n; velocity 127; mean of %d starts)\n' % (
        ' '.join(map(str, CURVE_KEYS)), len(CURVE_PRE)))
    for num, c in C.items():
        P('\n**%s %s**\n' % (num, c['name']))
        P('| notes | ref peak | ref pred | ref nfs | ref res | ours peak | ours pred | ours nfs | ours res |')
        P('| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |')
        for n in range(1, 9):
            row = []
            for eng in ('ref', 'cln'):
                ms = c[eng][str(n)]
                row += [f1(np.mean([m['peak'] for m in ms])), f1(np.mean([m['pred'] for m in ms if m['pred'] is not None])),
                        '%d' % np.mean([m['nfs'] for m in ms]), f1(np.mean([m['res'] for m in ms if m['res'] is not None]))]
            P('| %d | %s |' % (n, ' | '.join(row)))
    # eurosub
    for num, e in E.items():
        P('\n### %s %s: low notes held (3 s), %d starts each\n' % (num, e['name'], len(EU_PRE)))
        P('Sets: ' + '; '.join('%s %s' % (s, ' '.join(map(str, k))) for s, k in EU_SETS.items()) + ' (first n keys). '
          'peak, pred, rms: means over the starts (dB); FS: starts (of %d) that reach full scale; nfs: mean count; run: '
          'longest over the starts.\n' % len(EU_PRE))
        P('| set / vel | n | ref peak | ref pred | ref rms | ref FS | ref nfs | ref run | ours peak | ours pred | ours rms | ours FS | ours nfs | ours run | d rms | fw FS | fw nfs |')
        P('| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |')
        for sv in e['ref']:
            for n in range(1, 7):
                row = []
                agg = {}
                for g in ('ref', 'cln'):
                    ms = e[g][sv][str(n)]
                    agg[g] = ms
                    row += [f1(np.mean([m['peak'] for m in ms])), f1(np.mean([m['pred'] for m in ms if m['pred'] is not None])),
                            f1(np.mean([m['rms'] for m in ms])), '%d' % sum(m['nfs'] > 0 for m in ms),
                            '%d' % np.mean([m['nfs'] for m in ms]), '%d' % max(m['run'] for m in ms)]
                row.append(f1(np.mean([m['rms'] for m in agg['cln']]) - np.mean([m['rms'] for m in agg['ref']])))
                fw = e.get('fw', {}).get(sv, {}).get(str(n))
                row += ['%d' % sum(m['nfs'] > 0 for m in fw), '%d' % np.mean([m['nfs'] for m in fw])] if fw else ['-', '-']
                P('| %s | %d | %s |' % (sv, n, ' | '.join(row)))
    # knee
    K = json.load(open(os.path.join(OUT, 'knee.json')))
    P('\n### Transfer near full scale (output A against the prediction k x B, CC 7 100 for B; medians per bin)\n')
    P('| case | engine | ' + ' | '.join('%.2f-%.2f' % b for b in KNEE_BINS) + ' |')
    P('| --- | --- | ' + ' | '.join('---:' for b in KNEE_BINS) + ' |')
    for c in K:
        P('| %s %s keys %s | %s | %s |' % (c['num'], c['name'], ' '.join(map(str, c['keys'])), c['eng'],
                                          ' | '.join(('%.3f / %.3f' % tuple(v)) if v else '-' for v in c['bins'])))
    print('\n'.join(L))


def plots():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    os.makedirs(PLOTDIR, exist_ok=True)
    C = json.load(open(os.path.join(OUT, 'curve.json')))
    E = json.load(open(os.path.join(OUT, 'eurosub.json')))
    col = {'ref': '#2a6fdb', 'cln': '#d9534f'}
    lab = {'ref': 'reference', 'cln': 'ours'}
    mean = lambda ms, k: np.mean([m[k] for m in ms if m[k] is not None])
    # 1: peak against the number of notes: EuroSub's three sets (velocity 127) and the curve patches
    panels = []
    for num, e in E.items():
        for sv in ('stack/127', 'minor/127', 'cluster/127'):
            keys = EU_SETS[sv.split('/')[0]]
            panels.append(('%s %s: %s (keys %s), vel 127' % (num, e['name'], sv.split('/')[0], ' '.join(map(str, keys))),
                           {g: [e[g][sv][str(n)] for n in range(1, 7)] for g in ('ref', 'cln')}))
    for num, c in C.items():
        panels.append(('%s %s: keys %s, vel 127' % (num, c['name'], ' '.join(map(str, CURVE_KEYS))),
                       {g: [c[g][str(n)] for n in range(1, 9)] for g in ('ref', 'cln')}))
    nc = 3
    nr = (len(panels) + nc - 1) // nc
    fig, axs = plt.subplots(nr, nc, figsize=(4.6 * nc, 3.4 * nr), squeeze=False)
    for ax, (t, d) in zip(axs.flat, panels):
        for g, ms in d.items():
            x = np.arange(1, len(ms) + 1)
            ax.plot(x, [mean(m, 'pred') for m in ms], '--', color=col[g], alpha=0.7, label=lab[g] + ': the signal before the clip')
            ax.plot(x, [mean(m, 'peak') for m in ms], '-o', color=col[g], ms=4, label=lab[g] + ': output peak')
        ax.axhline(0, color='k', lw=0.8)
        ax.set_title(t, fontsize=8.5)
        ax.set_xlabel('notes held (the first n keys)')
        ax.set_ylabel('peak, dBFS (mean of the starts)')
        ax.grid(alpha=0.3)
    for ax in list(axs.flat)[len(panels):]:
        ax.axis('off')
    axs.flat[0].legend(fontsize=7, loc='upper left')
    fig.suptitle('Both engines clip hard at 0 dBFS: the output peak stops there while the signal before the clip keeps rising', fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(PLOTDIR, 'peak_vs_notes.png'), dpi=110)
    # 2: waveform close-up: EuroSub, the case with the most samples at full scale on ours, first start
    for num, e in E.items():
        sv, n = max(((sv, n) for sv in e['cln'] for n in range(1, 7)), key=lambda q: mean(e['cln'][q[0]][str(q[1])], 'nfs'))
        s, vel = sv.split('/')
        p = {nn: pp for nn, nm, pp in bank()}[num]
        keys = EU_SETS[s][:n]
        xs = {g: render(g, p, keys, int(vel), hold=EU_HOLD) for g in ('ref', 'cln')}
        on = 20 * mlab.BLOCK
        fig, axs = plt.subplots(3, 1, figsize=(11, 8.5))
        t0 = on + int(0.5 * mlab.FS)
        ax = axs[0]
        for g in ('ref', 'cln'):
            w = xs[g][t0:t0 + int(0.25 * mlab.FS), 0]
            ax.plot(np.arange(len(w)) / mlab.FS * 1000 + 500, w, color=col[g], lw=0.7, alpha=0.8, label=lab[g])
        ax.axhline(1, color='k', lw=0.6, ls=':'); ax.axhline(-1, color='k', lw=0.6, ls=':')
        ax.set_title('%s %s, %s keys %s, velocity %s: 250 ms of the left channel from 0.5 s after the note-on'
                     % (num, e['name'], s, ' '.join(map(str, keys)), vel), fontsize=9)
        ax.set_ylim(-1.15, 1.15); ax.legend(fontsize=8, loc='lower right'); ax.grid(alpha=0.3)
        for ax, g in zip(axs[1:], ('ref', 'cln')):
            seg = np.abs(xs[g][on:on + int(EU_HOLD * mlab.FS), 0]) >= FS1
            d = np.diff(np.concatenate(([0], seg.astype(np.int8), [0])))
            st, en = np.where(d == 1)[0], np.where(d == -1)[0]
            i0 = on + (st[np.argmax(en - st)] if len(st) else int(np.argmax(np.abs(xs[g][on:, 0]))))
            a, b = i0 - int(0.008 * mlab.FS), i0 + int(0.012 * mlab.FS)
            tt = (np.arange(a, b) - on) / mlab.FS * 1000
            ax.plot(tt, xs[g][a:b, 0], color=col[g], lw=1)
            ax.axhline(1, color='k', lw=0.6, ls=':'); ax.axhline(-1, color='k', lw=0.6, ls=':')
            m = single(xs[g], EU_HOLD)
            ax.set_title('%s, close-up at its longest flat top: peak %.2f dBFS, %d samples at full scale in the render, longest run %d samples (%.1f ms)'
                         % (lab[g], m['peak'], m['nfs'], m['run'], m['run'] / mlab.FS * 1000), fontsize=8.5)
            ax.set_ylim(-1.15, 1.15); ax.grid(alpha=0.3)
            ax.set_ylabel('1 = full scale')
        axs[2].set_xlabel('ms after the note-on')
        fig.tight_layout()
        fig.savefig(os.path.join(PLOTDIR, 'eurosub_waveform.png'), dpi=110)


def main():
    os.makedirs(OUT, exist_ok=True)
    a = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if a in ('screen', 'all'):
        screen()
    if a in ('detail', 'all'):
        detail()
    if a in ('curve', 'all'):
        curve()
    if a in ('eurosub', 'all'):
        eurosub()
    if a in ('knee', 'all'):
        knee()
    if a in ('report', 'all'):
        report()
    if a in ('plots', 'all'):
        plots()


if __name__ == '__main__':
    main()
