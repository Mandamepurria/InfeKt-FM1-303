#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# (1.19.35) sheets.py OUTDIR: shots.py's renders (OUTDIR/raw) as native 240 x 240 PNGs (OUTDIR/<name>.png), 3x
# nearest-neighbour copies (OUTDIR/3x/), the contact sheets sheet_tabs.png and sheet_stack.png (the situations),
# film_<menu>_<view>.png (the walks into the EDIT lists and back) and play_proposal.png (PLAY mode's labels)
import sys, os, glob
from PIL import Image, ImageDraw, ImageFont
O = os.path.abspath(sys.argv[1])
os.makedirs(O + '/3x', exist_ok=True)
for f in glob.glob(O + '/raw/*.png'):
    n = os.path.basename(f)
    im = Image.open(f).convert('RGB')
    im.save(O + '/' + n)
    im.resize((720, 720), Image.NEAREST).save(O + '/3x/' + n)
try:
    F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 22)
    FB = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 32)
except Exception:
    F = FB = ImageFont.load_default()
G, CH = 24, 36
def sheet(name, title, items, cols):
    rows = (len(items) + cols - 1) // cols
    W = Image.new('RGB', (cols * (720 + G) + G, 70 + rows * (720 + CH + G)), (30, 30, 32))
    d = ImageDraw.Draw(W)
    d.text((G, 16), title, font=FB, fill=(235, 235, 235))
    for i, (n, cap) in enumerate(items):
        x, y = G + (i % cols) * (720 + G), 70 + (i // cols) * (720 + CH + G)
        d.text((x, y + 4), cap, font=F, fill=(200, 200, 205))
        W.paste(Image.open('%s/3x/%s.png' % (O, n)), (x, y + CH))
    W.save('%s/%s.png' % (O, name))
    print(O + '/' + name + '.png', W.size)
S = [('home_p1', 'HOME page 1: USER 1'), ('amp_env', 'HOME page 3: AMP ENV'), ('filter1', 'SEL: FILTER 1'),
     ('turned', 'FILTER 1: K3 turned (frame, strip)'), ('osc1', 'SEL page 2: OSC 1'), ('lfo1', 'LFO 1 (the LFO light)'),
     ('fx_off', 'FX off: DLY/REV, TIME idle'), ('dly_rev', 'FX DELAY: DLY/REV'), ('phaser', 'FX: PHASER'),
     ('list_open', 'FLT MODES: a value list open'), ('user3', 'HOME page 2: USER 3 (mixed)'),
     ('partb', 'part B: FILTER 1'), ('partb_a', "part B: DLY/REV (part A's knobs)")]
for vw, nm in (('t', 'TABS'), ('s', 'STACK')):
    sheet('sheet_' + nm.lower(), '1.19.35 BLOCK VIEW %s: short labels in FONT_M (3x, host simulator renders)' % nm,
          [('%s_%s' % (vw, n), c) for n, c in S], 5)
    for m in ('home', 'sel', 'fx'):
        fr = sorted(glob.glob('%s/raw/%s_walk_%s_*.png' % (O, vw, m)), key=lambda f: int(f.rsplit('_', 1)[1][:-4]))
        sheet('film_%s_%s' % (m, nm.lower()), '1.19.35 %s: SELECT from the first block into the EDIT list and back (%s)'
              % (m.upper(), nm), [(os.path.basename(f)[:-4], 'step %d' % i) for i, f in enumerate(fr)], len(fr))
sheet('play_proposal', "PLAY mode's page: as built (FONT_XS, full labels) / proposal: short names in FONT_B / in FONT_M",
      [('play_0', 'as built'), ('play_1', 'proposal FONT_B'), ('play_2', 'proposal FONT_M'),
       ('play_0_turn', 'as built, K1 turned'), ('play_1_turn', 'FONT_B, K1 turned'), ('play_2_turn', 'FONT_M, K1 turned')], 3)
