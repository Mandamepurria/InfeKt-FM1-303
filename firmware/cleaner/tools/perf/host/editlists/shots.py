#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# (1.19.42) shots.py BEFORE_SIM AFTER_SIM OUTDIR: each block menu's EDIT list before (1.19.41's tables) and after
# (1.19.42: only what no block holds), rendered by the two host simulators: the list, then each group's rows (REC on
# its line, SELECT through its rows); FX with the delay / reverb in a reverb mode (A 112 = 2: DELAY/REVERB's clock is
# the pre-delay's there), SEL page 1, SEL page 2, LFO (unchanged). OUTDIR/<b|a>_<menu>_<n>.png (240 x 240), OUTDIR/3x/,
# and the contact sheet sheet_edit.png (per menu: before above, after below)
import sys, os, subprocess
from PIL import Image, ImageDraw, ImageFont
HB, HA, O = sys.argv[1], sys.argv[2], os.path.abspath(sys.argv[3])
# per menu: how to open it at its first block, its blocks (SELECT detents to the EDIT list's first line), its groups'
# rows before / after
MENUS = [
    ('fx', 'FX (reverb mode)', ['pset 112 2', 'wait 200', 'tap FX', 'wait 300'], 7,
     [('DELAY/REVERB', 3), ('PHASER', 2), ('CHORUS', 2), ('DIST/BOOST', 1), ('EQ', 2), ('INPUT', 1), ('OUTPUT', 1),
      ('SHIMMER', 2)],
     [('DELAY/REVERB', 1), ('PHASER', 1), ('CHORUS', 1), ('EQ', 2), ('INPUT', 1), ('SHIMMER', 2)]),
    ('sel1', 'SEL page 1', ['tap SEL', 'wait 300'], 4,
     [('SATURATION', 1), ('ENV POLARITY', 1), ('CUTOFF LINK', 1), ('KEY BASE', 1)],
     [('ENV POLARITY', 1), ('CUTOFF LINK', 1), ('KEY BASE', 1)]),
    ('sel2', 'SEL page 2', ['tap SEL', 'wait 300', 'tap SEL', 'wait 300'], 8,
     [('OSC 2 MORE', 1), ('PHASE/PUNCH', 1), ('VELOCITY', 2), ('UNISON', 1)],
     [('OSC 2 MORE', 1), ('PHASE/PUNCH', 1), ('VELOCITY', 2), ('UNISON', 1)]),
    ('lfo', 'LFO', ['tap LFO', 'wait 300'], 8, [('LFO 1', 1), ('LFO 2', 1)], [('LFO 1', 1), ('LFO 2', 1)]),
]
os.makedirs(O + '/raw', exist_ok=True)
os.makedirs(O + '/3x', exist_ok=True)
rows = []
for key, title, opn, nb, gb, ga in MENUS:
    for tag, h, groups in (('b', HB, gb), ('a', HA, ga)):
        sc = ['wait 1500'] + opn + ['spin SELECT -30', 'wait 300', 'spin SELECT %d' % nb, 'wait 400']
        shots = [('%s_%s_0' % (tag, key), 'the EDIT list')]
        sc.append('shot ../raw/%s.png' % shots[-1][0])
        for gi, (g, nr) in enumerate(groups):
            if gi:
                sc += ['spin SELECT 1', 'wait 300']
            sc += ['tap REC', 'wait 400']
            for r in range(nr):
                if r:
                    sc += ['spin SELECT 1', 'wait 400']
                shots.append(('%s_%s_%d' % (tag, key, len(shots)), '%s%s' % (g, ' (%d/%d)' % (r + 1, nr) if nr > 1 else '')))
                sc.append('shot ../raw/%s.png' % shots[-1][0])
            sc += ['tap HOME', 'wait 400']
        d = '%s/run_%s_%s' % (O, tag, key)
        os.makedirs(d, exist_ok=True)
        open(d + '/s.txt', 'w').write('\n'.join(sc) + '\n')
        r = subprocess.run([h, d + '/s.txt', d], capture_output=True, text=True)
        print(tag, key, 'rc', r.returncode, [l for l in r.stdout.splitlines() if l.startswith('FAIL') or 'unknown' in l][:4])
        for n, _ in shots:
            im = Image.open('%s/raw/%s.png' % (O, n)).convert('RGB')
            im.save('%s/%s.png' % (O, n))
            im.resize((480, 480), Image.NEAREST).save('%s/3x/%s.png' % (O, n))
        rows.append(('%s, %s' % (title, '1.19.41' if tag == 'b' else '1.19.42'), shots))
try:
    F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 18)
    FB = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 26)
except Exception:
    F = FB = ImageFont.load_default()
G, CH, S = 16, 52, 480
cols = max(len(s) for _, s in rows)
W = Image.new('RGB', (cols * (S + G) + G, 60 + len(rows) * (S + CH + G)), (30, 30, 32))
dr = ImageDraw.Draw(W)
dr.text((G, 14), '1.19.42 EDIT lists: only what no block holds (each menu: 1.19.41 above, 1.19.42 below; 2x host renders)',
        font=FB, fill=(235, 235, 235))
for j, (cap, shots) in enumerate(rows):
    y = 60 + j * (S + CH + G)
    for i, (n, c) in enumerate(shots):
        x = G + i * (S + G)
        dr.text((x, y + 2), cap if not i else '', font=F, fill=(250, 200, 120))
        dr.text((x, y + 26), c, font=F, fill=(200, 200, 205))
        W.paste(Image.open('%s/3x/%s.png' % (O, n)), (x, y + CH))
W.save(O + '/sheet_edit.png')
print(O + '/sheet_edit.png', W.size)
