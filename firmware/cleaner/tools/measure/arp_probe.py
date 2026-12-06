# SPDX-License-Identifier: GPL-3.0-only
"""arp_probe.py: the arpeggiator measured by its notes, every engine rendered as a black box ('ref' = MLAB_REFENG;
docs/user-patches-2026-12.md part 4). Band errors over an arpeggio mostly measure timing; this compares the notes:
each note's onset (s after the first key), its key (the chord's keys and their octaves) and its gate (onset to the
level's fall), engine against reference, note by note.

  arp_probe.py sweep ENGINE ...
      a probe patch: the init patch, a saw, filters open, amp attack 0 / decay 0 / sustain 127 / release 0, no effects,
      the arpeggiator on; a chord (KEYS, default 60,64,67, velocity 100) held HOLD s (default 3). CASES: a list of
      byte settings separated by ';' (default: the arpeggiator's bytes one at a time over the values the player bank
      uses, see DEFAULT below); a=v, a in 0-255 (B n = 128 + n). Per case: the notes' count, the onsets' rms and
      largest difference (ms) over the notes both have, the keys that differ, the gates' median ratio, and the first
      notes of both.
  arp_probe.py arpof FILE.raw ENGINE ...
      the probe patch with FILE's arpeggiator bytes (B 1-6, 16, 17; ARPOF_EXTRA=a,b,..: more bytes, e.g. 94 the key
      mode, 97 unison, 5 portamento): the arpeggiator of a patch without its sound.
  arp_probe.py patch FILE.raw ENGINE ...
      a patch as it is (SET=a=v,... to change bytes), the chord held: the same comparison; with its own sound the
      onsets come from the level, the keys from the strongest of the candidates' fundamentals and their harmonics.
Env: KEYS, HOLD, VEL, PRE (start block, default 30), SHOW (notes listed, default 12), JOBS."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
KEYS = [int(a) for a in os.environ.get('KEYS', '60,64,67').split(',')]
HOLD = float(os.environ.get('HOLD', '3'))
VEL = int(os.environ.get('VEL', '100'))
PB = 128
DEFAULT = ';'.join(['B1=%d' % m for m in (1, 2, 3, 4, 5, 6)] +
                   ['B1=1,B2=%d' % p for p in (0, 1, 2, 3, 4, 6, 11, 12, 17, 19, 23, 27)] +
                   ['B1=1,B3=%d' % o for o in (0, 1, 2, 3)] +
                   ['B1=1,B5=%d' % L for L in (0, 19, 22, 27, 44, 64, 84, 100, 127)] +
                   ['B1=1,B6=%d' % w for w in (0, 10, 21, 41, 87, 127)] +
                   ['B1=1,B17=%d' % c for c in (1, 2, 3, 4, 5, 7, 9)] +
                   ['B1=1,B16=%d' % t for t in (0, 17, 57, 97, 127)] +
                   ['B1=1,B4=1', 'B1=4,B4=1', 'B1=1,B6=21,B2=1', 'B1=1,B6=41,B2=0,B17=3'])


def setb(p, spec):
    for it in filter(None, spec.split(',')):
        a, v = it.split('=')
        p[PB + int(a[1:]) if a[0] in 'Bb' else int(a)] = int(v)
    return p


def probe():
    f = os.environ.get('INIT') or os.path.join(mlab.REF, 'data', 'init_patch.raw')
    p = bytearray(open(f, 'rb').read())
    p[17] = 64; p[33] = 0; p[40] = 127; p[41] = 127; p[44] = 64; p[45] = 64
    p[59] = 0; p[60] = 0; p[61] = 127; p[63] = 0; p[112] = 0; p[113] = 0; p[105] = 0
    p[PB + 1] = 1; p[PB + 2] = 0; p[PB + 3] = 0; p[PB + 5] = 64; p[PB + 6] = 0; p[PB + 17] = 4
    return p


def notes(x, keys):
    """[(onset s, key, gate s)]: onsets where the 1 ms level rises 12 dB within 3 ms, or the key changes"""
    m = x.sum(1)
    n = int(0.001 * FS)
    e = np.array([np.mean(m[i:i + n] ** 2) for i in range(0, len(m) - n, n)]) + 1e-14
    d = 10 * np.log10(e)
    top = np.percentile(d, 99)
    on = d > top - 30
    cand = sorted(set(k + 12 * o for k in keys for o in range(-1, 5)))
    def keyat(i):                       # i in ms: the 25 ms from 3 ms after
        s = m[(i + 3) * n:(i + 28) * n]
        if len(s) < 256: return -1
        S = np.abs(np.fft.rfft(s * np.hanning(len(s)), 16384)) ** 2; fr = np.fft.rfftfreq(16384, 1 / FS)
        sc = []
        for k in cand:
            f0 = 440 * 2 ** ((k - 69) / 12)
            sc.append(sum(S[int(round(h * f0 / fr[1]))] / h for h in (1, 2, 3) if h * f0 < 0.48 * FS))
        return cand[int(np.argmax(sc))]
    out, i = [], 1
    while i < len(d) - 30:
        if on[i] and (not on[i - 1] or (d[i] - d[max(0, i - 3)] > 12)):
            j = i
            while j < len(d) and on[j]: j += 1
            out.append([i * 0.001, keyat(i), (j - i) * 0.001])
            i = max(j, i + 15)
        else:
            i += 1
    # legato runs (no level gap): split where the key changes, every 10 ms
    res = []
    for t, k, g in out:
        a = int(t * 1000); b = a + int(g * 1000)
        cur, st = k, a
        for q in range(a + 10, b - 25, 10):
            kk = keyat(q)
            if kk != cur and kk == keyat(q + 10):
                res.append([st * 0.001, cur, (q - st) * 0.001]); cur, st = kk, q
        res.append([st * 0.001, cur, (b - st) * 0.001])
    return [r for r in res if r[2] >= 0.008]   # (a level blip under 8 ms is no note)


def render(e, p, keys):
    ev = [('on', k, VEL) for k in keys] + [('run', mlab.units(HOLD))] + [('off', k) for k in keys] + [('run', mlab.units(1))]
    return mlab.render(e, p, ev, pre=int(os.environ.get('PRE', '30')))


def compare(A, B):
    n = min(len(A), len(B))
    if n == 0: return 'no notes (%d / %d)' % (len(A), len(B))
    dt = np.array([B[i][0] - A[i][0] for i in range(n)]) * 1000
    keys = sum(1 for i in range(n) if A[i][1] != B[i][1])
    gr = np.median([B[i][2] / A[i][2] for i in range(n) if A[i][2] > 0])
    gd = np.array([B[i][2] - A[i][2] for i in range(n)]) * 1000
    return 'notes %d / %d  onset rms %5.1f max %6.1f ms  keys differ %d  gate ratio %.2f, diff rms %.1f ms' % (
        len(A), len(B), np.sqrt(np.mean(dt ** 2)), np.abs(dt).max(), keys, gr, np.sqrt(np.mean(gd ** 2)))


def show(nm, N, k):
    return '%s: ' % nm + ' '.join('%.3f/%d/%.0f' % (t, kk, g * 1000) for t, kk, g in N[:k])


def main():
    what = sys.argv[1]
    if what == 'sweep':
        engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in sys.argv[2:]]
        cases = os.environ.get('CASES', DEFAULT).split(';')
        jobs = [(c, e) for c in cases for e in engs]
        def one(j):
            return notes(render(j[1], setb(probe(), j[0]), KEYS), KEYS)
        with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
            R = list(ex.map(one, jobs))
        k = int(os.environ.get('SHOW', '8'))
        for i, c in enumerate(cases):
            A = R[i * len(engs)]
            print('%-22s ' % c + ' | '.join(compare(A, R[i * len(engs) + j]) for j in range(1, len(engs))))
            for j, e in enumerate(engs):
                print('    ' + show(os.path.basename(e)[:8], R[i * len(engs) + j], k))
    else:
        f = sys.argv[2]; engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in sys.argv[3:]]
        p = bytearray(open(f, 'rb').read())
        if what == 'arpof':             # the patch's arpeggiator bytes (and ARPOF_EXTRA) on the probe patch
            q = probe()
            for b in [PB + i for i in (1, 2, 3, 4, 5, 6, 16, 17)] + [int(a) for a in os.environ.get('ARPOF_EXTRA', '').split(',') if a]:
                q[b] = p[b]
            p = q
        p = setb(p, os.environ.get('SET', ''))
        with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
            R = list(ex.map(lambda e: notes(render(e, p, KEYS), KEYS), engs))
        for j in range(1, len(engs)):
            print(compare(R[0], R[j]))
        for j, e in enumerate(engs):
            print('  ' + show(os.path.basename(e)[:8], R[j], int(os.environ.get('SHOW', '12'))))


if __name__ == '__main__':
    main()
