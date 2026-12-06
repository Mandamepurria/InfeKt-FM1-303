# SPDX-License-Identifier: GPL-3.0-only
"""syx_screen.py FILE.syx REF ENGINE [ENGINE2 ...]: screen a bank of single dumps (a player's .syx, 267-byte singles
F0 00 20 33 01 dd 10 bb pp <256> cs F7) against the measuring instrument, every engine rendered as a black box
(mlab.render; REF 'ref' = MLAB_REFENG). Written for player banks (docs/user-patches-2026-12.md): a first pass that
sorts the patches by symptom before the fair protocol (fair_bands.py) is run on the worst ones.

The singles are read from FILE (any checksum: the page and the firmware recompute or reject it, the bytes are used as
they are); nothing is written next to it. Per patch and key (KEYS, default 48,60,72; velocity 100), one note held HOLD
(3 s), released, TAIL (5 s) after it; start block 30 (the first note after the start). Per engine:
  lvL, lvR   each channel's level, dB, 0.05 s .. HOLD (the held part)
  band       the rms third-octave band difference against REF (0.3 s .. HOLD, both channels' power, bands within 40 dB
             of REF's loudest, the key's three renders' powers summed), dB
  tail       the level 2-5 s after the note-off, dB (a sound that does not end: 'stuck')
  clk        clicks on the held note: the largest jump of the 2 kHz high-passed level between 5 ms windows over its
             median, 0.2 s .. HOLD, dB (reported against REF's)
Symptom classes (first engine against REF; thresholds by env):
  SILENT   REF sounds (> -70 dBFS) and the engine is 40 dB below it or less than -100 dBFS
  CHANNEL  a channel REF has (> -70) is 30 dB weaker in the engine (one side missing)
  STUCK    the engine's tail is 20 dB above REF's and above -70 dBFS
  LEVEL    the held level differs by more than 3 dB (power of both channels)
  CLICK    the engine's click figure is 12 dB above REF's
  BAND     the band error is above BAND_BAD (default 4 dB)
and 'ok' else. Also, with BANK=dir1,dir2 (default MLAB_BANK, else work/bank's two factory folders), per patch byte the
values the bank uses outside what those folders' patches have ('never measured' territory: outside their range, or
for a byte with few measured values a value not among them; the patches' indices) and the patch versions (byte 0).
  OUT=FILE.json   the per-patch results (keep it private: under work/ or build/)
  ONLY=i,j,..     the patches by index (0-based) only;  JOBS (default 4)"""
import glob, json, os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from scipy import signal
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
KEYS = [int(a) for a in os.environ.get('KEYS', '48,60,72').split(',')]
HOLD = float(os.environ.get('HOLD', '3'))
TAIL = float(os.environ.get('TAIL', '5'))
BAND_BAD = float(os.environ.get('BAND_BAD', '4'))
CB = 25 * 2 ** (np.arange(31) / 3)
HP = signal.butter(4, 2000, 'hp', fs=FS, output='sos')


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


def name(p):
    return ''.join(chr(c) if 32 <= c < 127 else ' ' for c in p[240:250])


def lvl(x):
    return 10 * np.log10(np.mean(x ** 2) + 1e-20)


def measure(e, p, key):
    ev = [('on', key, 100), ('run', mlab.units(HOLD)), ('off', key), ('run', mlab.units(TAIL))]
    x = mlab.render(e, p, ev)
    h0, h1 = int(0.05 * FS), int(HOLD * FS)
    s = x[int(.3 * FS):h1]; f = np.fft.rfftfreq(len(s), 1 / FS)
    S = sum(np.abs(np.fft.rfft(s[:, c] * np.hanning(len(s)))) ** 2 for c in range(2))
    bands = [float(S[(f >= a / 2 ** (1 / 6)) & (f < a * 2 ** (1 / 6))].sum() + 1e-20) for a in CB]
    hp = signal.sosfilt(HP, x[int(0.2 * FS):h1].sum(1)); n = int(0.005 * FS)
    w = np.array([lvl(hp[i:i + n]) for i in range(0, len(hp) - n, n)])
    clk = float(np.max(np.diff(w)) - np.median(np.abs(np.diff(w)))) if len(w) > 2 else 0.
    t0 = int((HOLD + 2) * FS)
    return dict(l=lvl(x[h0:h1, 0]), r=lvl(x[h0:h1, 1]), lr=lvl(x[h0:h1]), tail=lvl(x[t0:]), clk=clk, bands=bands)


def classify(R, X):
    """R, X: per key dicts (REF, the engine)"""
    cls = set()
    for r, x in zip(R, X):
        if r['lr'] > -70 and (x['lr'] < r['lr'] - 40 or x['lr'] < -100): cls.add('SILENT')
        for c in 'lr':
            if r[c] > -70 and x[c] < r[c] - 30 and not (x['lr'] < r['lr'] - 40): cls.add('CHANNEL')
        if x['tail'] > r['tail'] + 20 and x['tail'] > -70: cls.add('STUCK')
        if abs(x['lr'] - r['lr']) > 3 and 'SILENT' not in cls: cls.add('LEVEL')
        if x['clk'] > r['clk'] + 12: cls.add('CLICK')
    return cls


def band_err(R, X):
    a = np.sum([r['bands'] for r in R], 0); b = np.sum([x['bands'] for x in X], 0)
    m = 10 * np.log10(a) > 10 * np.log10(a.max()) - 40
    return float(np.sqrt(np.mean((10 * np.log10(b[m]) - 10 * np.log10(a[m])) ** 2)))


def territory(ps):
    dirs = os.environ.get('BANK') or os.environ.get('MLAB_BANK') or ''
    fs = [f for d in dirs.split(',') if d for f in glob.glob(os.path.join(d, '*.raw'))]
    if not fs:
        root = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'work', 'bank'))
        fs = glob.glob(os.path.join(root, 'factory_*', '*.raw'))
    if not fs:
        print('(no measured bank found: BANK=dir,dir for the territory list)'); return
    bank = [open(f, 'rb').read() for f in fs]
    seen = [set(b[i] for b in bank) for i in range(256)]
    print('patch versions (byte 0): bank %s; measured banks %s' % (sorted(set(p[0] for p in ps)), sorted(seen[0])))
    print('values never measured, against the %d measured patches (byte: value x patches; the measured range or set): '
          'outside the measured range, or, for a byte with at most 24 measured values (modes, lists), a value not '
          'among them' % len(bank))
    for i in range(1, 240):
        new = {}
        lo, hi = min(seen[i]), max(seen[i])
        for k, p in enumerate(ps):
            if p[i] < lo or p[i] > hi or (len(seen[i]) <= 24 and p[i] not in seen[i]): new.setdefault(p[i], []).append(k)
        if new:
            rng = '{%s}' % ','.join(map(str, sorted(seen[i]))) if len(seen[i]) <= 24 else '[%d..%d]' % (lo, hi)
            print('  %s%3d: %s   %s' % ('A' if i < 128 else 'B', i % 128, ', '.join(
                '%d x%d (%s)' % (v, len(ks), ' '.join(map(str, ks[:6])) + (' ..' if len(ks) > 6 else ''))
                for v, ks in sorted(new.items())), rng))


def main():
    path, ref, engs = sys.argv[1], sys.argv[2], sys.argv[3:]
    ref = os.environ['MLAB_REFENG'] if ref == 'ref' else ref
    ps = singles(path)
    print('%s: %d singles' % (os.path.basename(path), len(ps)))
    territory(ps)
    idx = [int(a) for a in os.environ['ONLY'].split(',')] if os.environ.get('ONLY') else list(range(len(ps)))
    jobs = [(e, ps[i], k) for i in idx for e in [ref] + engs for k in KEYS]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        res = list(ex.map(lambda j: measure(*j), jobs))
    nk, ne = len(KEYS), 1 + len(engs)
    out, counts = [], {}
    hdr = 'idx name        ref L/R dB   ' + '  '.join('e%d: dL dR  band  tail  clk  class' % (j + 1) for j in range(len(engs)))
    print(hdr)
    for n, i in enumerate(idx):
        blk = res[n * nk * ne:(n + 1) * nk * ne]
        R = blk[:nk]
        row, rec = [], dict(idx=i, name=name(ps[i]), engines=[])
        for j in range(len(engs)):
            X = blk[(j + 1) * nk:(j + 2) * nk]
            cls = classify(R, X); be = band_err(R, X)
            if be > BAND_BAD: cls.add('BAND')
            cl = ','.join(sorted(cls)) or 'ok'
            if j == 0:
                for c in (cls or {'ok'}): counts[c] = counts.get(c, 0) + 1
            dl = np.mean([x['l'] - r['l'] for r, x in zip(R, X)]); dr = np.mean([x['r'] - r['r'] for r, x in zip(R, X)])
            tl = max(x['tail'] - r['tail'] for r, x in zip(R, X)); ck = max(x['clk'] - r['clk'] for r, x in zip(R, X))
            row.append('%+5.1f %+5.1f %5.2f %+5.0f %+4.0f  %-14s' % (dl, dr, be, tl, ck, cl))
            rec['engines'].append(dict(dL=float(dl), dR=float(dr), band=be, tail=float(tl), clk=float(ck), cls=cl))
        rec['ref'] = [dict((k, v) for k, v in r.items() if k != 'bands') for r in R]
        out.append(rec)
        print('%3d %-10s %6.1f %6.1f   %s' % (i, name(ps[i]), np.mean([r['l'] for r in R]), np.mean([r['r'] for r in R]),
                                            '  '.join(row)), flush=True)
    print('first engine, classes: ' + ', '.join('%s %d' % kv for kv in sorted(counts.items())))
    for j in range(len(engs)):
        print('engine %d: band error mean %.2f, median %.2f' % (j + 1, np.mean([r['engines'][j]['band'] for r in out]),
                                                               np.median([r['engines'][j]['band'] for r in out])))
    if os.environ.get('OUT'):
        json.dump(out, open(os.environ['OUT'], 'w'), indent=1)


if __name__ == '__main__':
    main()
