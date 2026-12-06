# SPDX-License-Identifier: GPL-3.0-only
"""arp_gate.py ENGINE ...: the arpeggiator's gate (B 5, note length) per value, the probe patch of arp_probe.py (a saw,
release 0), every engine rendered as a black box ('ref' = MLAB_REFENG; docs/user-patches-2026-12.md part 4). Per case
(pattern B 2, clock B 17, tempo B 16) and length the median gate of the notes (onset to the level's fall, ms) and its
ratio to the step. CASES: 'pat:clk:tempo' list (default 0:4:57,0:3:57,0:4:97,1:4:57,1:4:97), LENS (default 0, 8, 16,
24, 32, 44, 56, 64, 80, 96, 112, 120, 126)."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import arp_probe as A

CASES = os.environ.get('CASES', '0:4:57,0:3:57,0:4:97,1:4:57,1:4:97').split(',')
LENS = [int(a) for a in os.environ.get('LENS', '0,8,16,24,32,44,56,64,80,96,112,120,126').split(',')]

if __name__ == '__main__':
    engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in sys.argv[1:]]
    jobs = [(c, L, e) for c in CASES for L in LENS for e in engs]
    def one(j):
        c, L, e = j; pat, clk, tp = (int(a) for a in c.split(':'))
        N = A.notes(A.render(e, A.setb(A.probe(), 'B1=1,B2=%d,B17=%d,B16=%d,B5=%d' % (pat, clk, tp, L)), A.KEYS), A.KEYS)
        return np.median([g for t, k, g in N]) * 1000 if N else float('nan')
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        R = list(ex.map(one, jobs))
    i = 0
    for c in CASES:
        print('pattern:clock:tempo %s   gate ms per length: ref | engines' % c)
        for L in LENS:
            r = R[i:i + len(engs)]; i += len(engs)
            print('  L %3d  %6.1f | %s' % (L, r[0], '  '.join('%6.1f (%+5.1f)' % (x, x - r[0]) for x in r[1:])), flush=True)
