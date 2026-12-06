# SPDX-License-Identifier: GPL-3.0-only
"""l3_osc2.py PATCH.raw [ENGINE ...]: which oscillators LFO 3's destination byte (B 11) moves, rendered on each ENGINE as a
black box (default: the reference, MLAB_REFENG, and the cleaner's host engine, mlab.CLN). decomp.py's bare patch, osc 1
alone (balance 0) or osc 2 alone (balance 127, +24 semitones, FM off, sub off), LFO 3 at the patch's rate and shape,
amount 58 and 127, destination 0-6; E4 velocity 100 held 3 s. Per case: the spread of the oscillator's 4th harmonic
(the power-weighted rms frequency deviation in cents over 0.5-3 s, from 4 ms frames' instantaneous peak frequency) and
the line's power in +-1.5 % against amount 0."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab, decomp, line_laws

L3_DEST, L3_AMT = mlab.PB + 11, mlab.PB + 12


def dev(x, fc):
    """rms deviation (cents) of the frequency near fc, frames of 8192 hops 1024 with zero padding"""
    s = x[int(0.5 * mlab.FS):, 0] + x[int(0.5 * mlab.FS):, 1]
    n, h = 4096, 512; w = np.hanning(n); fr = []
    f = np.fft.rfftfreq(8 * n, 1 / mlab.FS); m = np.abs(f / fc - 1) < 0.1
    for a in range(0, len(s) - n, h):
        S = np.abs(np.fft.rfft(s[a:a + n] * w, 8 * n))[m]
        fr.append(f[m][np.argmax(S)])
    c = 1200 * np.log2(np.array(fr) / fc)
    return np.sqrt(np.mean((c - np.median(c)) ** 2))


def main():
    pat = bytearray(open(sys.argv[1], 'rb').read())
    engs = sys.argv[2:] or [os.environ['MLAB_REFENG'], mlab.CLN]
    base = decomp.bare(bytearray(pat))
    cases = []
    for osc in (1, 2):
        for amt in (58, 127):
            for d in [None] + list(range(7)):
                p = bytearray(base); p[33] = 0 if osc == 1 else 127; p[34] = 0
                if d is not None: p[L3_DEST] = d; p[L3_AMT] = amt
                cases.append(((osc, amt, d), p))
    jobs = [(e, p, line_laws.ev(64, 3.0)) for e in engs for _, p in cases]
    with ThreadPoolExecutor(4) as ex:
        xs = list(ex.map(lambda j: mlab.render(*j), jobs))
    f1 = 440 * 2 ** ((64 - 81) / 12)
    print('LFO 3 destination: the oscillator\'s 4th harmonic: rms deviation (cents) / line power re amount 0 (dB)')
    for k, e in enumerate(engs):
        for i, ((osc, amt, d), _) in enumerate(cases):
            fc = 4 * f1 * (1 if osc == 1 else 4)
            x = xs[k * len(cases) + i]
            sp = line_laws.spec(x, 3.0)
            pw = 10 * np.log10(line_laws.band(*sp, fc))
            if d is None: p0 = pw
            print('%-8s osc %d amt %3d dest %s: %6.2f c %+6.2f dB' % (os.path.basename(e)[:8], osc, amt, '-' if d is None else d, dev(x, fc), pw - p0))


if __name__ == '__main__':
    main()
