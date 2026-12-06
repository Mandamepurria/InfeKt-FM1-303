# SPDX-License-Identifier: GPL-3.0-only
"""arp_rel2.py ENGINE ...: the arpeggiator's last note at the keys' release, swept over the release's phase in the
step (docs/user-patches-2026-12.md part 5); the probe patch of arp_probe.py, pattern 0, mode 1, every engine a black
box ('ref' = MLAB_REFENG). The chord is released at T (blocks, from T0 to T1 s in steps of DT ms); per release: the
last onset's time against the release (ms; > 0: a step that started after the keys were up) and the end of the
sound against the release (ms). Summarised per case: the latest release before a step that still lets it play, as a
phase of the step, and the sound's end. CASES 'clk:tempo:len[:hold]'."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import arp_probe as A
import mlab

CASES = os.environ.get('CASES', '4:57:64').split(',')
T0, T1, DT = float(os.environ.get('T0', '1.0')), float(os.environ.get('T1', '1.52')), float(os.environ.get('DT', '4'))


def levels(x):
    m = x.sum(1); n = int(0.001 * A.FS)
    d = 10 * np.log10(np.array([np.mean(m[i:i + n] ** 2) for i in range(0, len(m) - n, n)]) + 1e-14)
    return d


def one(e, spec, tr, pre):
    p = A.setb(A.probe(), spec)
    blk = int(round(tr * A.FS / mlab.BLOCK))
    ev = [('on', k, 100) for k in A.KEYS] + [('run', blk)] + [('off', k) for k in A.KEYS] + [('run', mlab.units(1.2))]
    d = levels(mlab.render(e, p, ev, pre=pre))
    on = d > -60
    tr = blk * mlab.BLOCK / A.FS
    ons = [i * 0.001 for i in range(1, len(on)) if on[i] and not on[i - 1] and d[i] > d.max() - 30]
    end = max(i for i in range(len(on)) if on[i]) * 0.001
    return tr, ons[-1] - tr, end - tr


if __name__ == '__main__':
    engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in sys.argv[1:]]
    pre = int(os.environ.get('PRE', '30'))
    trs = np.arange(T0, T1, DT / 1000)
    for c in CASES:
        f = [int(a) for a in c.split(':')]
        clk, tp, L = f[:3]; hold = f[3] if len(f) > 3 else 0
        spec = 'B1=1,B2=0,B17=%d,B16=%d,B5=%d,B4=%d' % (clk, tp, L, hold)
        print('== clock:tempo:length:hold %s' % c)
        for e in engs:
            with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
                R = list(ex.map(lambda t: one(e, spec, t, pre), trs))
            # the held render's step onsets
            held = levels(A.render(e, A.setb(A.probe(), spec), A.KEYS))
            on = held > -60
            steps = np.array([i * 0.001 for i in range(1, len(on)) if on[i] and not on[i - 1] and held[i] > held.max() - 30])
            print('  %s: release (s) -> last onset after it (ms) / sound end after it (ms); [phase = release before the next step, ms]' % os.path.basename(e)[:10])
            rows = []
            for tr, lo, en in R:
                nxt = steps[steps > tr]
                ph = (nxt[0] - tr) * 1000 if len(nxt) else float('nan')
                rows.append('%.3f:%+.0f/%.0f[%.0f]' % (tr, lo * 1000, en * 1000, ph))
            print('    ' + ' '.join(rows), flush=True)
