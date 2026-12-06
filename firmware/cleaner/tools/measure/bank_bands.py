# SPDX-License-Identifier: GPL-3.0-only
"""bank_bands.py DIR ENGINE ... [-- NAMES]: patches of a bank folder (256-byte raw patches, the name at 240-249) rendered by
each ENGINE as a black box, the first ENGINE the reference: C4 velocity 100 held 3 s, released for 1 s, two renders with
other start blocks; per patch and engine the level difference (dB, 0.3-3 s), the largest and the RMS third-octave
band difference (bands within 40 dB of the reference's loudest), and the RMS over the bands within 30 dB (r30: the weak bands'
noise, mostly the effects' low end, left out). The patches: the NAMES given (file stems, or names),
else SEL: 'l3' those with LFO 3 on destination 1 (B 11 = 1, amount above 0), 'env' those with an envelope decay or
release at 114 or more, both by default ('all': every patch); plus every patch whose name is in NAMES."""
import os, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mlab

FS = mlab.FS
EV = [('on', 60, 100), ('run', mlab.units(3.0)), ('off', 60), ('run', mlab.units(1.0))]
CB = 25 * 2 ** (np.arange(31) / 3)


def bands(x):
    s = x[int(.3 * FS):int(3 * FS)]; f = np.fft.rfftfreq(len(s), 1 / FS)
    S = sum(np.abs(np.fft.rfft(s[:, c] * np.hanning(len(s)))) ** 2 for c in range(2))
    return np.array([S[(f >= a / 2 ** (1 / 6)) & (f < a * 2 ** (1 / 6))].sum() + 1e-20 for a in CB])


def chosen(p, sel):
    l3 = p[128 + 11] == 1 and p[128 + 12] > 0
    env = max(p[55], p[58], p[60], p[63]) >= 114
    return 'all' in sel or ('l3' in sel and l3) or ('env' in sel and env)


def main():
    a = sys.argv[1:]
    names = a[a.index('--') + 1:] if '--' in a else []
    a = a[:a.index('--')] if '--' in a else a
    d, engs = a[0], a[1:]
    sel = os.environ.get('SEL', 'l3,env').split(',')
    pats = []
    for fn in sorted(os.listdir(d)):
        if not fn.endswith('.raw'): continue
        p = bytes(open(os.path.join(d, fn), 'rb').read()); nm = p[240:250].decode('latin1').strip()
        if fn[:-4] in names or nm in names or (not names or os.environ.get('SEL')) and chosen(p, sel):
            pats.append((fn[:-4], nm, p))
    jobs = [(e, p, EV, None, pre) for _, _, p in pats for e in engs for pre in (30, 47)]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', '4'))) as ex:
        xs = list(ex.map(lambda j: mlab.render(*j), jobs))
    print('%-16s' % 'patch' + ''.join('%28s' % ('%s: lvl/max/rms/r30' % os.path.basename(e)[:8]) for e in engs[1:]))
    k, tot, t30 = 0, np.zeros(len(engs) - 1), np.zeros(len(engs) - 1)
    for fn, nm, _ in pats:
        B, L = [], []
        for e in engs:
            xx = xs[k:k + 2]; k += 2
            B.append(10 * np.log10(np.mean([bands(x) for x in xx], axis=0)))
            L.append(10 * np.log10(np.mean([np.mean(x[int(.3 * FS):int(3 * FS)] ** 2) for x in xx]) + 1e-30))
        m = B[0] > B[0].max() - 40; m3 = B[0] > B[0].max() - 30; out = []
        for i in range(1, len(engs)):
            dd = B[i][m] - B[0][m]; r = np.sqrt(np.mean(dd ** 2)); tot[i - 1] += r
            r3 = np.sqrt(np.mean((B[i][m3] - B[0][m3]) ** 2)); t30[i - 1] += r3
            out.append('%+6.2f %6.2f %5.2f %5.2f' % (L[i] - L[0], np.abs(dd).max(), r, r3))
        print('%-16s' % ('%s %s' % (fn, nm))[:16] + ''.join('%28s' % o for o in out))
    print('%-16s' % 'mean rms, r30' + ''.join('%22.3f %5.3f' % (t / len(pats), u / len(pats)) for t, u in zip(tot, t30)))


if __name__ == '__main__':
    main()
