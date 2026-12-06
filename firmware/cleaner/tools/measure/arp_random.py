# SPDX-License-Identifier: GPL-3.0-only
"""arp_random.py ENGINE ...: the arpeggiator's random mode (B 1 = 5) by its statistics, the probe patch of
arp_probe.py, every engine rendered as a black box ('ref' = MLAB_REFENG; docs/user-patches-2026-12.md part 5). Per case
(KEYSETS, default 60,64 / 60,64,67 / 60,64,67,71 / 60,62,64,67,69; octaves B 3 = OCTS, default 0-3) one long render
(SECS, default 40 s; clock B 17 = 3, tempo B 16 = 97: a step of 94 ms) and the sequence of notes (keys with their
octaves). Printed per engine:
  n        the notes read
  chi2     the uniformity over the n x oct values (chi-square / degrees of freedom; ~1 uniform)
  rep      the share of immediate repeats (independent uniform draws: 1 / (n x oct); a shuffle: ~0)
  maxgap   the longest run between two plays of one value against 2 x n x oct - 1 (a shuffle's limit)
  cyc      the share of windows of n x oct steps, aligned to the start, holding every value once (a shuffle: 1)
  oct      the octaves' shares, keys' shares
Determinism (DET=1): the first 16 notes after each of 6 key presses (released 0.5 s between), and the same for a render
started at another block (PRE): printed as strings for comparison."""
import os, sys
import numpy as np
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import arp_probe as A
import mlab

KEYSETS = [[int(k) for k in a.split(',')] for a in os.environ.get('KEYSETS', '60,64;60,64,67;60,64,67,71;60,62,64,67,69').split(';')]
OCTS = [int(a) for a in os.environ.get('OCTS', '0,1,2,3').split(',')]
SECS = float(os.environ.get('SECS', '40'))
SPEC = os.environ.get('SPEC', 'B1=5,B17=3,B16=97,B5=64')


def seq(e, keys, oc, secs=SECS, pre=30, presses=1):
    p = A.setb(A.probe(), SPEC + ',B3=%d' % oc)
    ev = []
    for _ in range(presses):
        ev += [('on', k, 100) for k in keys] + [('run', mlab.units(secs))] + [('off', k) for k in keys] + [('run', mlab.units(0.5))]
    x = mlab.render(e, p, ev, pre=pre)
    allk = sorted(set(k + 12 * o for k in keys for o in range(oc + 1)))
    N = A.notes(x, keys)
    return [(t, k) for t, k, g in N], allk


def stats(S, allk):
    s = [k for t, k in S]
    ok = [k for k in s if k in allk]
    c = Counter(ok); m = len(allk); n = len(ok)
    exp = n / m
    chi = sum((c[k] - exp) ** 2 / exp for k in allk) / max(1, m - 1)
    rep = np.mean([a == b for a, b in zip(ok, ok[1:])]) if n > 1 else float('nan')
    last, gaps = {}, []
    for i, k in enumerate(ok):
        if k in last: gaps.append(i - last[k])
        last[k] = i
    cyc = np.mean([len(set(ok[i:i + m])) == m for i in range(0, n - m, m)]) if n > m else float('nan')
    return n, chi, rep, (max(gaps) if gaps else 0), cyc, c, len(s) - n


if __name__ == '__main__':
    engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in sys.argv[1:]]
    if os.environ.get('DET'):
        keys = KEYSETS[min(1, len(KEYSETS) - 1)]
        for e in engs:
            for pre in (30, 77):
                S, allk = seq(e, keys, 1, secs=1.6, pre=pre, presses=6)
                # split by the presses: a gap of more than 0.3 s
                runs, cur, lt = [], [], None
                for t, k in S:
                    if lt is not None and t - lt > 0.3: runs.append(cur); cur = []
                    cur.append(k); lt = t
                runs.append(cur)
                print('%s pre %d: ' % (os.path.basename(e)[:10], pre) + ' | '.join(''.join('%x' % allk.index(k) if k in allk else '?' for k in r[:16]) for r in runs))
        sys.exit(0)
    cases = [(k, o) for k in KEYSETS for o in OCTS]
    jobs = [(c, e) for c in cases for e in engs]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        R = list(ex.map(lambda j: seq(j[1], *j[0]), jobs))
    i = 0
    for keys, oc in cases:
        m = len(keys) * (oc + 1)
        print('keys %s octaves %d (%d values; uniform repeat share %.3f, shuffle max gap %d)' % (keys, oc + 1, m, 1 / m, 2 * m - 1))
        for e in engs:
            S, allk = R[i]; i += 1
            n, chi, rep, mg, cyc, c, bad = stats(S, allk)
            octs = [sum(c[k + 12 * o] for k in keys) / max(1, n) for o in range(oc + 1)]
            ks = [sum(c[k + 12 * o] for o in range(oc + 1)) / max(1, n) for k in keys]
            print('  %-10s n %4d (unread %d)  chi2 %5.2f  rep %.3f  maxgap %3d  cyc %.2f  oct %s  keys %s' % (
                os.path.basename(e)[:10], n, bad, chi, rep, mg, cyc, ' '.join('%.2f' % x for x in octs), ' '.join('%.2f' % x for x in ks)), flush=True)
