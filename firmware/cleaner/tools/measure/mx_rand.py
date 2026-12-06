# SPDX-License-Identifier: GPL-3.0-only
"""mx_rand.py WHAT [ENGINE ...]: the matrix's sources 27 and up, and what a patch of an older version loads, rendered on
each ENGINE as a black box (default: the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN). The init patch
(INIT=file, else mlab.init_preset()). WHAT:
  src     slot 5 (B 106-108) from source SRC (27) to osc 1's semitone (destination 9) at amount AMT (72), osc 1 a sine, N
          notes (18) of 0.5 s at C4 from the start block PRE (30); CH=2: both channels (with SET=97=1,98=0,99=127 a
          unison pair's two voices apart): each note's source value, semitones / ((AMT - 64) x 2) through the just scale
  vers    bytes set one at a time (each with what makes it audible), the patch stored as version 7 and as version V (6):
          the difference of the renders (dB; -inf: bit-identical), version 7 against the byte's default and V against 7
The laws read (1.19.27, docs/v1.19.27.md): the sources 27 and up are a value per voice drawn at its note's start, -0.5 ..
+0.5; versions 5 and 6 load with the EQ's gains at 64 and slots 4-6 off."""
import os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
PB = mlab.PB
REFE = os.environ.get('MLAB_REFENG', '')
JI = [0, 105.03, 203.97, 315.84, 386.04, 497.99, 582.11, 701.99, 813.88, 884.04, 968.62, 1088.04, 1200]


def init():
    f = os.environ.get('INIT')
    return bytearray(open(f, 'rb').read()) if f else mlab.init_preset()


def semi(c):                            # (cents -> the matrix's semitones, the just scale inverted)
    o = np.floor(c / 1200.); r = c - 1200 * o
    for i in range(12):
        if JI[i] <= r <= JI[i + 1]: return 12 * o + i + (r - JI[i]) / (JI[i + 1] - JI[i])
    return np.nan


def src(engs):
    A, sv, N = int(os.environ.get('AMT', '72')), int(os.environ.get('SRC', '27')), int(os.environ.get('N', '18'))
    p = init(); p[17] = 0; p[PB + 106] = sv; p[PB + 107] = 9; p[PB + 108] = A
    for kv in filter(None, os.environ.get('SET', '').split(',')):
        a, v = kv.split('='); p[int(a)] = int(v)
    ev = []
    for i in range(N): ev += [('on', 60, 100), ('run', mlab.units(.5)), ('off', 60), ('run', mlab.units(.1))]
    for e in engs:
        X = mlab.render(e, p, ev, None, int(os.environ.get('PRE', '30')))
        for ch in range(int(os.environ.get('CH', '1'))):
            out = []
            for i in range(N):
                o = i * (mlab.units(.5) + mlab.units(.1)) * mlab.BLOCK
                s = X[o + int(.1 * FS):o + int(.45 * FS), ch]
                z = np.where((s[:-1] < 0) & (s[1:] >= 0))[0]; fz = z + s[z] / (s[z] - s[z + 1])
                f = (len(fz) - 1) / ((fz[-1] - fz[0]) / FS)
                out.append(semi(1200 * np.log2(f / 261.6256)) / ((A - 64) * 2.))
            print('%-10s ch %d src %d amt %d: %s  (mean %+.3f)' % (os.path.basename(e)[:10], ch, sv, A,
                  ' '.join('%+.3f' % v for v in out), np.mean(out)))


def vers(engs):
    V = int(os.environ.get('V', '6'))
    ev = [('on', 60, 100), ('run', mlab.units(.6)), ('off', 60), ('run', 30)]
    base_set = {33, 37, 105, 113, 27, PB + 42, PB + 43, PB + 84, PB + 79, PB + 81}   # (the bytes that make a test audible)
    tests = [('slot 4 (B 103)', {PB + 103: 27, PB + 104: 9, PB + 105: 72}), ('slot 5 (B 106)', {PB + 106: 27, PB + 107: 9, PB + 108: 72}),
             ('slot 6 (B 109)', {PB + 109: 27, PB + 110: 9, PB + 111: 72}), ('slot 1 (B 64)', {PB + 64: 27, PB + 65: 9, PB + 66: 72}),
             ('EQ mid gain B 92', {PB + 92: 120}), ('EQ low gain B 95', {PB + 95: 120}), ('EQ high gain B 96', {PB + 96: 120}),
             ('ring 38', {38: 100, 33: 64}), ('noise colour 39', {37: 80, 39: 20}), ('delay mode 112', {112: 1, 113: 100}),
             ('osc 3 B 41', {PB + 41: 2, PB + 42: 100, PB + 43: 76}), ('FM mode B 34', {27: 60, PB + 34: 1, 33: 127}),
             ('LFO 1 assign B 80', {PB + 79: 9, PB + 80: 100}), ('LFO 2 assign B 82', {PB + 81: 9, PB + 82: 100}),
             ('phaser B 85', {PB + 85: 100, PB + 84: 4}), ('boost B 97', {PB + 97: 127}), ('boost tune B 98', {PB + 97: 127, PB + 98: 120}),
             ('B 58', {PB + 58: 1}), ('chorus feedback 109', {105: 64, 109: 120}), ('input ring B 99', {PB + 99: 64}),
             ('distortion B 100/101', {PB + 100: 3, PB + 101: 100}), ('punch B 36', {PB + 36: 127})]
    for e in engs:
        print(os.path.basename(e)[:10])
        for nm, d in tests:
            p0, p1 = init(), init()
            for a, v in d.items():
                p1[a] = v
                if a in base_set: p0[a] = v
            pv = bytearray(p1); pv[0] = V
            x0, x1, xv = (mlab.render(e, q, ev) for q in (p0, p1, pv))
            print('  %-22s v7 against the default %7.1f dB   v%d against v7 %7.1f dB' % (nm, mlab.diff_db(x1, x0), V, mlab.diff_db(xv, x1)))


def main():
    what = sys.argv[1]
    engs = [REFE] + (sys.argv[2:] or [mlab.CLN])
    {'src': src, 'vers': vers}[what](engs)


if __name__ == '__main__':
    main()
