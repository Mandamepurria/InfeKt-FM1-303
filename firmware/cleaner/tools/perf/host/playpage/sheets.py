#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# (1.19.34) sheets.py OUTDIR [TAG [TAG2]]: shots.py's renders (OUTDIR/raw/<TAG>_*.png) as native 240 x 240 PNGs
# (OUTDIR/<situation>.png), 3x copies (OUTDIR/3x/), the contact sheet (OUTDIR/contact_sheet.png); with TAG2 also
# OUTDIR/layouts.png: the status area of TAG and TAG2 side by side in the same situations
import sys, os
from PIL import Image, ImageDraw, ImageFont
O = os.path.abspath(sys.argv[1])
T = sys.argv[2] if len(sys.argv) > 2 else 'p'
T2 = sys.argv[3] if len(sys.argv) > 3 else None
S = [('default', 'defaults (patch A001 SilverBell, 3 notes held; CPU shown 34 %)'),
     ('turn', 'K1 turned (framed)'),
     ('text', 'SELECT SMART -> SYNC, K3 TIME idle "--", K4 SHAPE text'),
     ('master_vol', 'MASTER on the volume, moved (framed): dB'),
     ('master_pick', 'MASTER on CUTOFF, not picked up: dim, ghost mark'),
     ('master_took', 'MASTER crossed the value: picked up, follows'),
     ('hold_clock', 'HOLD on, MIDI clock in at 132, a note-on (lamp)'),
     ('list_open', 'K4 on FX MODE turned: its value list (full)'),
     ('longest_name', 'PRESET: the widest 10-letter name (cut)'),
     ('empty_slot', 'PRESET on an empty slot: INIT'),
     ('partb', 'part B (green): INIT patch')]
os.makedirs(O + '/3x', exist_ok=True)
try:
    F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 20)
    FB = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 32)
except Exception:
    F = FB = ImageFont.load_default()
for t in [x for x in (T, T2) if x]:
    for s, _ in S:
        im = Image.open('%s/raw/%s_%s.png' % (O, t, s)).convert('RGB')
        n = s if t == T else '%s_%s' % (t, s)
        im.save('%s/%s.png' % (O, n))
        im.resize((720, 720), Image.NEAREST).save('%s/3x/%s.png' % (O, n))
G, CH, cols = 24, 34, 4
rows = (len(S) + cols - 1) // cols
W = Image.new('RGB', (cols * (720 + G) + G, 70 + rows * (720 + CH + G)), (30, 30, 32))
d = ImageDraw.Draw(W)
d.text((G, 16), "1.19.34: PLAY mode's page (3x, host simulator)", font=FB, fill=(235, 235, 235))
for i, (s, cap) in enumerate(S):
    x, y = G + (i % cols) * (720 + G), 70 + (i // cols) * (720 + CH + G)
    d.text((x, y + 4), cap, font=F, fill=(200, 200, 205))
    W.paste(Image.open('%s/3x/%s.png' % (O, s)), (x, y + CH))
W.save(O + '/contact_sheet.png')
print(O + '/contact_sheet.png', W.size)
if T2:
    C = ['default', 'hold_clock', 'partb']
    W = Image.new('RGB', (2 * len(C) * (720 + G) + G, 70 + 720 + CH + G), (30, 30, 32))
    d = ImageDraw.Draw(W)
    d.text((G, 16), 'the status area: five lines (the lamp its own line) | four lines (the lamp on BPM\'s line) (3x)', font=FB,
           fill=(235, 235, 235))
    for j, s in enumerate(C):
        for i, (t, nm) in enumerate(((T, s), (T2, '%s_%s' % (T2, s)))):
            x = G + (2 * j + i) * (720 + G)
            d.text((x, 74), '%s: %s' % ('five lines' if i == 0 else 'four lines', s), font=F, fill=(200, 200, 205))
            W.paste(Image.open('%s/3x/%s.png' % (O, nm)), (x, 70 + CH))
    W.save(O + '/layouts.png')
    print(O + '/layouts.png', W.size)
