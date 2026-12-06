# SPDX-License-Identifier: GPL-3.0-only
"""rv_damp_fit.py REF.json TEST_ENGINE: the reverb's damping (A 118) fitted as an extra loss of the tank's one-pole per
line, dB/s at 8 kHz (sy_cln_rv.c, the absorption's al; docs/user-patches-2026-12.md part 3). REF.json: rv_damp.py's
numbers of the reference (JSON=, mode 2, decay 100). TEST_ENGINE: the cleaner's renderer built with -DRV_DAMP_TEST (it
adds the environment's RVDX dB/s to every line's loss at 8 kHz). Per room and A 118 value the RVDX whose octave decay
times, against the same engine at RVDX 0, best follow the reference's against its A 118 = 0 (least squares of log2 of
the T30 ratios over 125 Hz - 8 kHz, the octaves weighted W, default 1 each); a golden-section search over log RVDX.
Prints the table (room x value: dB/s) and the remaining error per octave. RVQ=0: HALF (SY_RVQ), else FULL."""
import json, math, os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rvlib as R
import rvana as A

OCTS = (125, 250, 500, 1000, 2000, 4000, 8000)
W = np.array([float(a) for a in os.environ.get('W', '1,1,1,1,1,1,1').split(',')])
DEC = int(os.environ.get('DEC', '100'))
SECS = float(os.environ.get('SECS', '6'))


def t30(e, room, v, x):
    p = R.patch(mode=2, room=room, decay=DEC); p[118] = v
    env = {'RVDX': '%g' % x}
    if os.environ.get('RVQ'): env['SY_RVQ'] = os.environ['RVQ']
    y = R.run(e, p, R.impulse(SECS), SECS, env)
    t = A.t60_bands(y[640:], bands=OCTS)
    return np.array([t[f]['t30'] if t[f]['t30'] == t[f]['t30'] else t[f]['t20'] for f in OCTS])


def fit(e, ref, room, v):
    tr = np.array(ref['2_%d_%d_%d' % (room, DEC, v)][0]) / np.array(ref['2_%d_%d_0' % (room, DEC)][0])
    t0 = t30(e, room, 0, 0.)
    err = lambda x: float(np.sum(W * (np.log2(t30(e, room, 0, x) / t0) - np.log2(tr)) ** 2))
    if np.all(np.abs(np.log2(tr)) < 0.005):
        return 0., err(0.), np.zeros(len(OCTS))
    a, b = math.log(0.05), math.log(3000.)
    g = (math.sqrt(5) - 1) / 2
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = err(math.exp(c)), err(math.exp(d))
    for _ in range(22):
        if fc < fd: b, d, fd = d, c, fc; c = b - g * (b - a); fc = err(math.exp(c))
        else: a, c, fc = c, d, fd; d = a + g * (b - a); fd = err(math.exp(d))
    x = math.exp((a + b) / 2)
    r = np.log2(t30(e, room, 0, x) / t0) - np.log2(tr)
    return x, float(np.sum(W * r ** 2)), r


if __name__ == '__main__':
    ref = json.load(open(sys.argv[1])); ref = ref[list(ref)[0]]
    e = sys.argv[2]
    rooms = [int(a) for a in os.environ.get('ROOMS', '0,1,2,3').split(',')]
    vals = [int(a) for a in os.environ.get('VALS', '2,4,8,16,24,32,48,64,80,96,112,127').split(',')]
    cases = [(r, v) for r in rooms for v in vals]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        res = list(ex.map(lambda c: fit(e, ref, *c), cases))
    print('room A118  dB/s@8k   residual log2 T ratio per octave %s' % (OCTS,))
    for (r, v), (x, er, rr) in zip(cases, res):
        print('%d %4d  %8.2f   %s' % (r, v, x, ' '.join('%+.3f' % q for q in rr)), flush=True)
    if os.environ.get('OUT'):
        json.dump({'%d_%d' % c: [x, list(map(float, rr))] for c, (x, er, rr) in zip(cases, res)}, open(os.environ['OUT'], 'w'))
