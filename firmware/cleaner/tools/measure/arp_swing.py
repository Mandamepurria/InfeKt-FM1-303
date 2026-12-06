# SPDX-License-Identifier: GPL-3.0-only
"""arp_swing.py ENGINE ...: the arpeggiator's swing (B 6), the probe patch of arp_probe.py (pattern 1, straight
sixteenths of the pattern), every engine rendered as a black box ('ref' = MLAB_REFENG; docs/user-patches-2026-12.md
parts 4 and 5). Per clock and tempo (CT 'clk:tempo,...', default 2:57,3:57,3:97,4:57,5:57,5:97) and swing value
(SWINGS, default 0 and the six thresholds' values 11, 32, 54, 75, 97, 118): the mean delay of the notes on the odd
sixteenths against the same engine at swing 0 (ms), each engine; and the delay in 48ths of a beat for the first."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import arp_probe as A

CT = [tuple(int(b) for b in a.split(':')) for a in os.environ.get('CT', '2:57,3:57,3:97,4:57,5:57,5:97').split(',')]
SW = [int(a) for a in os.environ.get('SWINGS', '0,11,32,54,75,97,118').split(',')]

if __name__ == '__main__':
    engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in sys.argv[1:]]
    jobs = [(e, c, t, w) for e in engs for c, t in CT for w in SW]
    def one(j):
        e, clk, tp, w = j
        N = A.notes(A.render(e, A.setb(A.probe(), 'B1=1,B2=1,B17=%d,B16=%d,B6=%d,B5=20' % (clk, tp, w)), A.KEYS), A.KEYS)
        return np.array([n[0] for n in N[:16]])
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        R = dict(zip(jobs, ex.map(one, jobs)))
    for clk, tp in CT:
        t48 = 60.0 / (tp + 63) / 48 * 1000
        print('clock %d, %d BPM (a 48th %.2f ms): swing -> delay of the odd sixteenths, ms (48ths for the first engine)' % (clk, tp + 63, t48))
        for w in SW:
            out = []
            for i, e in enumerate(engs):
                b, t = R[(e, clk, tp, 0)], R[(e, clk, tp, w)]
                n = min(len(t), len(b)); d = np.mean((t[:n] - b[:n])[1::2]) * 1000
                out.append('%5.1f' % d + (' (%.2f)' % (d / t48) if i == 0 else ''))
            print('  %3d  %s' % (w, ' | '.join(out)), flush=True)
