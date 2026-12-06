# SPDX-License-Identifier: GPL-3.0-only
"""split_pan.py WHAT [ENGINE ...]: the pan law and the split routing's pan, rendered on each ENGINE as a black box (default:
the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN). The init patch (INIT=file, else mlab.init_preset()),
a saw, C3 / C4 held, each channel's level (dB, 0.2-1.1 s). WHAT:
  pan     the patch's pan 0-127 (osc 1 alone): left, right and their power sum per engine
  split   routing 3 (filters open, cutoff 2 unlinked), osc 1 alone (filter 1's side) and osc 2 alone (filter 2's), unison
          0-7 at spread 0-127 and pans 0-127 (CASES=uni:spread:pan,...): each side's left and right level per engine
  lfo     LFO 2 on the pan (rate RATE=38, a triangle) at amounts 80-127 (AMTS): the L/R balance's extremes per engine
The laws read (1.19.27, docs/v1.19.27.md): the right half of the pan law mirrors the left one about 64, 127 counting as
128; in the split each side is panned on its own, filter 1's to uni_pan(P, -T), filter 2's to uni_pan(P, +T), T = 64
without unison and the spread with it, every voice of the note at the centre's level."""
import os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
REFE = os.environ.get('MLAB_REFENG', '')


def init():
    f = os.environ.get('INIT')
    return bytearray(open(f, 'rb').read()) if f else mlab.init_preset()


def lr(e, p, key, dur=1.2):
    x = mlab.render(e, p, [('on', key, 100), ('run', mlab.units(dur)), ('off', key), ('run', 10)])
    s = x[int(.2 * FS):int((dur - .1) * FS)]
    return mlab.db(mlab.rms(s[:, 0])), mlab.db(mlab.rms(s[:, 1]))


def nm(e):
    return os.path.basename(e)[:10]


def pan(engs):
    print('pan  ' + ''.join('| %-10s L      R    sum ' % nm(e) for e in engs))
    for v in [0, 1, 8, 16, 32, 48, 64, 80, 96, 112, 120, 126, 127]:
        p = init(); p[10] = v
        row = []
        for e in engs:
            l, r = lr(e, p, 60, .6)
            row.append('%7.2f %7.2f %6.2f' % (l, r, 10 * np.log10(10 ** (l / 10) + 10 ** (r / 10))))
        print('%3d  ' % v + ' | '.join(row))


def split(engs):
    cases = os.environ.get('CASES', '0:127:0,0:127:32,0:127:64,0:127:96,0:127:127,1:0:64,1:16:64,1:32:64,1:48:64,'
                                    '1:64:64,1:127:64,1:32:32,1:32:96,3:32:64,3:64:64,7:16:64,7:64:64')
    print('uni spread pan   side 1 (osc 1, filter 1): L R per engine   | side 2 (osc 2, filter 2)')
    for c in cases.split(','):
        uni, spr, pn = (int(a) for a in c.split(':'))
        row = []
        for ob in (0, 127):
            p = init(); p[53] = 3; p[40] = 127; p[41] = 127; p[mlab.PB + 32] = 0; p[48] = 64; p[33] = ob
            p[97] = uni; p[98] = 80; p[99] = spr; p[10] = pn
            row.append('  '.join('%6.1f %6.1f' % lr(e, p, 48) for e in engs))
        print('%3d %6d %3d   %s   | %s' % (uni, spr, pn, row[0], row[1]))


def lfo(engs):
    rate = int(os.environ.get('RATE', '38')); dur = 6.
    for a in [int(x) for x in os.environ.get('AMTS', '127,112,96,80').split(',')]:
        p = init(); p[79] = rate; p[80] = 1; p[90] = a
        for e in engs:
            x = mlab.render(e, p, [('on', 60, 100), ('run', mlab.units(dur)), ('off', 60), ('run', 10)])
            b = [mlab.db(mlab.rms(x[int(t * FS):int((t + .05) * FS), 1])) - mlab.db(mlab.rms(x[int(t * FS):int((t + .05) * FS), 0]))
                 for t in np.arange(.1, dur - .1, .05)]
            b = np.clip(b, -60, 60)
            print('amount %3d %-10s balance max %+6.1f min %+6.1f dB' % (a, nm(e), b.max(), b.min()))


def main():
    what = sys.argv[1]
    engs = [REFE] + (sys.argv[2:] or [mlab.CLN])
    {'pan': pan, 'split': split, 'lfo': lfo}[what](engs)


if __name__ == '__main__':
    main()
