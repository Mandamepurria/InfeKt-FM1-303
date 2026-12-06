# SPDX-License-Identifier: GPL-3.0-only
"""arp_chord.py ENGINE ...: the arpeggiator's chord mode (B 1 = 6) against mode 1, the probe patch of arp_probe.py,
every engine rendered as a black box ('ref' = MLAB_REFENG; docs/user-patches-2026-12.md part 5). Per case
('pat:clk:tempo:swing', CASES, default below) the onsets (the level's rises, 1 ms) of the first 12 steps in mode 6 and
in mode 1, each engine; printed per engine the chords' onsets minus mode 1's (ms, step by step) and the chords'
onsets minus the reference's chords' (ms)."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import arp_probe as A

CASES = os.environ.get('CASES', '0:4:57:0,0:3:57:0,0:5:57:0,0:4:97:0,0:4:17:0,1:4:57:0,1:4:57:64,2:4:57:41,1:3:97:87').split(',')
L = int(os.environ.get('LEN', '40'))


def onsets(x):
    m = x.sum(1); n = int(0.001 * A.FS)
    d = 10 * np.log10(np.array([np.mean(m[i:i + n] ** 2) for i in range(0, len(m) - n, n)]) + 1e-14)
    on = d > np.percentile(d, 99) - 30
    return [i * 0.001 for i in range(1, len(on)) if on[i] and not on[i - 1]]


if __name__ == '__main__':
    engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in sys.argv[1:]]
    jobs = [(c, m, e) for c in CASES for m in (6, 1) for e in engs]
    def one(j):
        c, m, e = j; pat, clk, tp, sw = (int(a) for a in c.split(':'))
        return onsets(A.render(e, A.setb(A.probe(), 'B1=%d,B2=%d,B17=%d,B16=%d,B6=%d,B5=%d' % (m, pat, clk, tp, sw, L)), A.KEYS))
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        R = dict(zip([(j[0], j[1], j[2]) for j in jobs], ex.map(one, jobs)))
    for c in CASES:
        print('pattern:clock:tempo:swing %s' % c)
        ref6 = R[(c, 6, engs[0])]
        for e in engs:
            a, b = R[(c, 6, e)], R[(c, 1, e)]
            n = min(len(a), len(b), 12); k = min(len(a), len(ref6), 12)
            print('  %-10s chord - mode 1: %s' % (os.path.basename(e)[:10], ' '.join('%+4.0f' % ((a[i] - b[i]) * 1000) for i in range(n))))
            if e != engs[0]:
                print('  %-10s chord - ref chord: %s' % ('', ' '.join('%+4.0f' % ((a[i] - ref6[i]) * 1000) for i in range(k))))
