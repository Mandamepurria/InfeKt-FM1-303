# SPDX-License-Identifier: GPL-3.0-only
"""rv_damp.py WHAT ENGINE ...: the reverb's damping, A 118 in the reverb modes 2-4, every engine rendered as a black box
(rvlib.py; 'ref' = MLAB_REFENG; docs/user-patches-2026-12.md parts 1 and 3). An impulse at the audio input, colour 64,
send 127; per case the T30 of the octaves 125 Hz - 8 kHz (rvana.t60_bands) and the level of 0.05-0.5 s.
  t30    mode MODES (default 2), rooms ROOMS (0-3), decays DECS (64, 100), A 118 = VALS (default 0, 1, 2, 4, 8, 16, 24,
         32, 48, 64, 80, 96, 112, 127): the T30s and, against A 118 = 0 of the same engine, the extra decay per octave
         in dB/s (60 / T - 60 / T0) and the level's change. Printed per engine; JSON=FILE keeps the numbers.
  cmp    the same cases, the first engine (the reference) against each other one: per case the T30 ratios per octave
         (engine / reference) and the level difference; at the end the rms of log2 of the ratios per octave.
Env: RVQ (SY_RVQ for the engines: 1 FULL, 0 HALF; default unset = the engine's default), JOBS (default 4), SECS (6;
longer for long decays). The engine (1.19.47) reads no A 118 in these modes."""
import json, os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rvlib as R
import rvana as A

OCTS = (125, 250, 500, 1000, 2000, 4000, 8000)
L = lambda k, d: [int(a) for a in os.environ.get(k, d).split(',')]
MODES, ROOMS, DECS = L('MODES', '2'), L('ROOMS', '0,1,2,3'), L('DECS', '64,100')
VALS = L('VALS', '0,1,2,4,8,16,24,32,48,64,80,96,112,127')
SECS = float(os.environ.get('SECS', '6'))


def case(e, mode, room, dec, v, fb=0):
    p = R.patch(mode=mode, room=room, decay=dec, fb=fb, time=24 if fb else 0); p[118] = v
    env = {'SY_RVQ': os.environ['RVQ']} if os.environ.get('RVQ') else None
    y = R.run(e, p, R.impulse(SECS), SECS, env)
    t = A.t60_bands(y[640:], bands=OCTS)
    tv = [t[fc]['t30'] if t[fc]['t30'] == t[fc]['t30'] else t[fc]['t20'] for fc in OCTS]
    lv = 10 * np.log10(((y[int(.05 * R.FS):int(.5 * R.FS)]) ** 2).sum(1).mean() + 1e-30)
    return [float(x) for x in tv], float(lv)


def run(engs):
    cases = [(m, r, d, v) for m in MODES for r in ROOMS for d in DECS for v in VALS]
    out = {}
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        for e in engs:
            out[e] = dict(zip(cases, ex.map(lambda c: case(e, *c), cases)))
    return cases, out


def main():
    what, engs = sys.argv[1], [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in sys.argv[2:]]
    cases, out = run(engs)
    if os.environ.get('JSON'):
        json.dump({e: {'%d_%d_%d_%d' % c: v for c, v in r.items()} for e, r in out.items()}, open(os.environ['JSON'], 'w'))
    if what == 't30':
        for e in engs:
            print('== %s   T30 (s) %s | extra decay dB/s against A 118 = 0 | level' % (os.path.basename(e), ' '.join('%5d' % f for f in OCTS)))
            for c in cases:
                t, lv = out[e][c]; t0, l0 = out[e][c[:3] + (VALS[0],)]
                ex = [60 / a - 60 / b for a, b in zip(t, t0)]
                print('mode %d room %d dec %3d A118 %3d  %s | %s | %+5.1f' % (c + (' '.join('%5.2f' % x for x in t),
                      ' '.join('%6.1f' % x for x in ex), lv - l0)))
    else:
        ref = engs[0]
        for e in engs[1:]:
            print('== %s against %s: T30 ratio per octave %s, level difference' % (os.path.basename(e), os.path.basename(ref), OCTS))
            acc = []
            for c in cases:
                (t, lv), (tr, lr) = out[e][c], out[ref][c]
                q = np.log2(np.array(t) / np.array(tr)); acc.append(q)
                print('mode %d room %d dec %3d A118 %3d  %s  %+5.1f dB' % (c + (' '.join('%5.2f' % 2 ** x for x in q), lv - lr)))
            acc = np.array(acc)
            print('rms log2 ratio per octave: ' + ' '.join('%.3f' % x for x in np.sqrt(np.nanmean(acc ** 2, 0))))


if __name__ == '__main__':
    main()
