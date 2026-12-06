#!/usr/bin/env python3
"""tl_an.py RUN_DIR...: the CX_TEST_LOG dump of each run (log.txt): arrivals of the controller (CC 40 / 74) and the values
the engine was given for byte 40, matched in order: latency in audio blocks (128 frames at 44.1 kHz = 2.902 ms),
values dropped (never given to the engine), the largest step between two values given."""
import re, sys, os
BMS = 128 * 1000.0 / 44100.0
def words(p):
    w = []; on = False
    for l in open(p):
        if l.startswith('dump '): on = True; continue
        if on:
            m = re.match(r'\s+0x[0-9a-f]+:((?: [0-9a-f]{8})+)', l)
            if not m: break
            w += [int(x, 16) for x in m.group(1).split()]
    return w[:768]
def pct(a, q):
    a = sorted(a); return a[min(len(a) - 1, int(q * (len(a) - 1) + 0.5))] if a else None
print('%-16s %5s %5s %6s  %-26s %6s %5s' % ('run', 'in', 'taken', 'drop', 'latency blocks min/med/p95/max', 'ms max', 'jump'))
for d in sys.argv[1:]:
    w = words(os.path.join(d, 'log.txt'))
    arr = [(x >> 8, x & 0x7f) for x in w if x and not x >> 30]
    tk = [((x >> 8) & 0x3fffff, x & 0x7f) for x in w if x >> 31]
    bf = [((x >> 8) & 0x3fffff, x & 0x7f) for x in w if x >> 30 == 1]
    i = 0; lat = []; used = 0
    for b, v in tk:
        j = i
        while j < len(arr) and arr[j][1] != v: j += 1
        if j == len(arr): continue
        lat.append(b - arr[j][0]); used += j - i; i = j + 1
    drop = len(arr) - len(lat)
    jump = max((abs(tk[k][1] - tk[k - 1][1]) for k in range(1, len(tk))), default=0)
    full = len(w) and all(w)
    bl = []; i = 0
    for b, v in bf:
        j = i
        while j < len(arr) and arr[j][1] != v: j += 1
        if j == len(arr): continue
        bl.append(b - arr[j][0]); i = j + 1
    bufs = ('  buffer: %d updates, latency blocks med %s max %s (%.1f ms), last %s=%s' % (len(bf), pct(bl, .5), max(bl),
            max(bl) * BMS, bf[-1][1], arr[-1][1])) if bf else ''

    print('%-16s %5d %5d %6d  %3s/%3s/%3s/%3s %15.1f %5d%s' % (os.path.basename(d.rstrip('/')), len(arr), len(tk), drop,
          min(lat) if lat else '-', pct(lat, .5), pct(lat, .95), max(lat) if lat else '-',
          (max(lat) if lat else 0) * BMS, jump, '  LOG FULL' if full else '') + bufs)
