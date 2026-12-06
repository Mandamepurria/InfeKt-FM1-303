# SPDX-License-Identifier: GPL-3.0-only
"""lfo_trig_mode.py ENGINE ...: a key-triggered LFO (B 73 > 0) in LFO mode 0 and 1 (A 70), every engine rendered as a
black box ('ref' = MLAB_REFENG; docs/user-patches-2026-12.md, "step2it"). The init patch (INIT=FILE), a saw (osc 1
shape 64), filter 1 a high pass (A 51 = 1) at cutoff 65, resonance 83, LFO 1 a saw (A 68 = 2) on cutoff 1 through
matrix slot 1 (LFO 1 -> CUTOFF 1, amount 112), clocked to 4 beats (B 18 = 17) or free at rate 30 (CLK=0); the saw's
fall opens the high pass at once: a burst above 8 kHz marks each cycle's end. Note lists:
  one    key 60 at 0 s, held 5 s, start blocks 30 / 61 / 100
  held   key 60 at 0 s, key 67 at 0.7 s, both held
  gap    key 60 at 0 s, off at 0.5 s, key 67 at 0.7 s
  three  keys 60 / 67 / 72 at 0, 0.7 and 1.5 s, held
Printed the times of the bursts (s after the first note-on) per engine, for TRIG (default 1, 64) x mode 0 / 1."""
import os, sys
import numpy as np
from scipy import signal
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
HP = signal.butter(4, 8000, 'hp', fs=FS, output='sos')


def init():
    f = os.environ.get('INIT') or os.path.join(mlab.REF, 'data', 'init_patch.raw')
    return bytearray(open(f, 'rb').read())


def edges(x):
    h = signal.sosfilt(HP, x.sum(1)); n = int(0.01 * FS)
    e = np.array([10 * np.log10(np.mean(h[i:i + n] ** 2) + 1e-20) for i in range(0, len(h) - n, n)])
    out = []
    for i in range(1, len(e)):
        if e[i] - np.median(e[max(0, i - 30):i]) > 15 and (not out or i * 0.01 - out[-1] > 0.5): out.append(round(i * 0.01, 2))
    return out


def patch(mode, trig):
    p = init()
    p[17] = 64; p[51] = 1; p[40] = 65; p[42] = 83; p[33] = 0
    p[67] = 30; p[68] = 2; p[70] = mode; p[73] = trig
    p[128 + 18] = int(os.environ.get('CLK', '17'))
    p[192], p[193], p[194] = 21, 24, 112
    return p


U = mlab.units
LISTS = {
    'one': [('on', 60, 100), ('run', U(5)), ('off', 60), ('run', 10)],
    'held': [('on', 60, 100), ('run', U(.7)), ('on', 67, 100), ('run', U(5)), ('off', 60), ('off', 67), ('run', 10)],
    'gap': [('on', 60, 100), ('run', U(.5)), ('off', 60), ('run', U(.2)), ('on', 67, 100), ('run', U(5)), ('off', 67), ('run', 10)],
    'three': [('on', 60, 100), ('run', U(.7)), ('on', 67, 100), ('run', U(.8)), ('on', 72, 100), ('run', U(4)),
              ('off', 60), ('off', 67), ('off', 72), ('run', 10)]}

if __name__ == '__main__':
    engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in (sys.argv[1:] or ['ref', mlab.CLN])]
    for trig in [int(a) for a in os.environ.get('TRIG', '1,64').split(',')]:
        for mode in (0, 1):
            p = patch(mode, trig)
            for nm, ev in LISTS.items():
                for pre in ((30, 61, 100) if nm == 'one' else (30,)):
                    r = [edges(mlab.render(e, p, ev, pre=pre)) for e in engs]
                    print('trig %3d mode %d %-5s pre %3d  ' % (trig, mode, nm, pre)
                          + ' | '.join('%s %s' % (os.path.basename(e)[:10], v) for e, v in zip(engs, r)), flush=True)
