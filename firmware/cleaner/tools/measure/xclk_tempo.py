#!/usr/bin/env python3
"""xclk_tempo.py CASE OUT.f32 BPM RFS [T0]: the real period of a tempo-derived time in a render of
host/xclk_tempo_test.c (or a WAV of the FM-1 emulator, CASE:wav), as a BPM equivalent and its error against BPM.
  arp: the steps' onsets (1/16: 4 a beat); dl: the echoes' onsets (1 beat); lfo: the envelope's period (1 beat).
Onsets: the first sample over a threshold after a quiet stretch; the period: the least-squares slope over all of them
from T0 s on (default 2 s: the clock's tempo settled). Prints: n, period (ms), BPM equivalent, error %, the spread of
the intervals (ms), the onsets' phase against the beat grid of the first onset (drift, ms over the run)."""
import sys
import numpy as np


def load(path):
    if path.endswith('.wav'):
        raw = open(path, 'rb').read()
        i = raw.index(b'data') + 8
        x = np.frombuffer(raw[i:], dtype='<i2').astype(np.float64) / 32768.
        return x[0::2]
    return np.fromfile(path, dtype=np.float32).astype(np.float64)


def onsets(x, rfs, gap_s):
    a = np.abs(x)
    thr = 0.02 * a.max() if a.max() > 0 else 1.
    idx = np.flatnonzero(a > thr)
    out, last = [], -1e18
    gap = gap_s * rfs
    for i in idx:
        if i - last > gap:
            out.append(i)
        last = i
    return np.array(out, dtype=np.float64) / rfs


def lfo_period(x, rfs, t0):
    n = 32
    a = np.abs(x[: len(x) // n * n]).reshape(-1, n).max(1)
    t = (np.arange(len(a)) + 0.5) * n / rfs
    k = t >= t0
    a, t = a[k], t[k]
    # smooth over ~8 ms to remove the audio-rate ripple
    w = max(1, int(0.008 * rfs / n))
    a = np.convolve(a, np.ones(w) / w, mode='same')
    lo, hi = np.percentile(a, 5), np.percentile(a, 95)
    m, h = 0.5 * (lo + hi), 0.25 * (hi - lo)
    s = a - m
    tc, armed = [], False
    for j in range(1, len(s)):     # rising through the middle, after being below the lower band (hysteresis)
        if s[j] < -h:
            armed = True
        elif armed and s[j - 1] < 0 <= s[j]:
            tc.append(t[j - 1] + (t[j] - t[j - 1]) * (-s[j - 1]) / (s[j] - s[j - 1]))
            armed = False
    return np.array(tc)


def main():
    case, path, bpm, rfs = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
    t0 = float(sys.argv[5]) if len(sys.argv) > 5 else 2.
    x = load(path)
    beats = {'arp': 0.25, 'dl': 1., 'lfo': 1.}[case]
    want = 60. / bpm * beats
    if case == 'lfo':
        tc = lfo_period(x, rfs, t0)
    else:
        tc = onsets(x, rfs, min(0.010, 0.2 * want))
        tc = tc[tc >= t0]
    if case == 'dl':        # the echoes of one note: the first is the dry note's (before T0 it is cut off)
        pass
    if len(tc) < 3:
        print('%s: %d onsets: none to measure' % (case, len(tc)))
        return
    i = np.arange(len(tc))
    per, c = np.polyfit(i, tc, 1)
    d = np.diff(tc)
    res = tc - (c + per * i)
    grid = tc - (tc[0] + want * i)
    eq = 60. / per * beats
    print('%-4s n %3d  period %8.3f ms  = %8.3f BPM  error %+7.3f %%  intervals sd %.2f ms (min %.2f max %.2f)  '
          'drift vs the ideal grid %+.1f ms over %.1f s' % (case, len(tc), per * 1e3, eq, 100. * (eq / bpm - 1.),
                                                             d.std() * 1e3, d.min() * 1e3, d.max() * 1e3,
                                                             grid[-1] * 1e3, tc[-1] - tc[0]))
    _ = res


if __name__ == '__main__':
    main()
