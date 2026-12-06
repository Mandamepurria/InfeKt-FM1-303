#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# (1.19.37) shots.py HOST_BINARY OUTDIR: the parameters' lists in alphabetical order as the host simulator renders
# them: PLAY mode's ASSIGN list at its top, at A (OCT+), at C (OCT+ twice: "LETTER C" in the strip), in the middle
# (LFO3 Rate), at its end; a USER knob's list (on Cutoff); GLO > ALGO KNOB's list (TEMPO); LFO 1's DEST list over
# L3 AMT (59-61 hidden), ENV's SLOPES block (K1 A SLP), SEL 1's FILT VELO and EDIT list; SEL 2 from its first block to
# its last and into EDIT (film_sel2.png). OUTDIR/<name>.png (240 x 240), OUTDIR/3x/ (nearest neighbour), the contact
# sheet sheet_lists.png
import sys, os, subprocess
from PIL import Image, ImageDraw, ImageFont
H, O = sys.argv[1], os.path.abspath(sys.argv[2])
PLAYED = ['press PLAY', 'wait 600', 'release PLAY', 'wait 300', 'press OCT-', 'wait 600', 'tap PLAY', 'release OCT-',
          'wait 300', 'tap REC', 'wait 300']
RUNS = {
    'assign': PLAYED + ['shot ../raw/assign_top.png', 'tap OCT+', 'wait 300', 'shot ../raw/assign_a.png',
                        'tap OCT+', 'wait 200', 'tap OCT+', 'wait 200', 'shot ../raw/assign_c_jump.png',
                        'wait 1500', 'lsgo LFO3_Rate', 'wait 300', 'shot ../raw/assign_mid.png',
                        'lsgo Vel>Shape_2', 'wait 300', 'shot ../raw/assign_end.png'],
    'user': ['spin SELECT 1', 'wait 200', 'spin SELECT 5', 'wait 200', 'spin SELECT 1', 'wait 200', 'lsgo EDIT_USER_1',
             'wait 200', 'tap REC', 'wait 200', 'tap REC', 'wait 300', 'shot ../raw/user_pot.png'],
    'algo': ['tap GLO', 'wait 200', 'glopos ALGO_KNOB', 'tap REC', 'wait 300', 'shot ../raw/algo_knob.png'],
    'dest': ['pset 207 58', 'spin SELECT 4', 'wait 300', 'turn K4 1', 'wait 200', 'shot ../raw/lfo1_dest.png',
             'wait 3000', 'tap ENV', 'wait 300', 'spin SELECT 2', 'wait 400', 'shot ../raw/env_slopes.png'],
    'sel1': ['tap SEL', 'wait 300', 'spin SELECT -9', 'wait 300', 'spin SELECT 3', 'wait 400', 'shot ../raw/sel1_fvelo.png',
             'spin SELECT 1', 'wait 400', 'shot ../raw/sel1_edit.png'],
    'sel2': ['tap SEL', 'wait 300', 'tap SEL', 'wait 300', 'spin SELECT -20', 'wait 400']
            + sum([['shot ../raw/sel2_%d.png' % i, 'spin SELECT 1', 'wait 400'] for i in range(8)], [])
            + ['shot ../raw/sel2_8.png'],
}
SEL2 = ['OSC 1', 'OSC 2', 'OSC 3', 'MIX', 'MIX 2', 'FM/SYNC', 'VOICE (new)', 'BEND (new)', 'EDIT: OSC 2 MORE .. UNISON']
CAP = [('assign_top', 'ASSIGN K1: the fixed choices, then A'), ('assign_a', 'OCT+: A (AEnv Slope)'),
       ('assign_c_jump', 'OCT+ twice more: C, LETTER C'), ('assign_mid', 'the middle: LFO3 Rate'),
       ('assign_end', 'the end: Vel>Shape 2'), ('user_pot', 'USER 1 POT 1: on Cutoff'),
       ('algo_knob', 'GLO > ALGO KNOB: TEMPO, then A'), ('lfo1_dest', 'LFO 1 DEST: 59-61 hidden'),
       ('env_slopes', 'ENV > SLOPES: K1 A SLP, K2 F SLP'), ('sel1_fvelo', 'SEL 1: FILT VELO, its 4th block'),
       ('sel1_edit', 'SEL 1: its EDIT list, no VELOCITY')]
FILM = [('sel2_%d' % i, 'SEL 2, %d: %s' % (i + 1, c)) for i, c in enumerate(SEL2)]
os.makedirs(O + '/raw', exist_ok=True)
os.makedirs(O + '/3x', exist_ok=True)
for k, sc in RUNS.items():
    d = '%s/run_%s' % (O, k)
    os.makedirs(d, exist_ok=True)
    open(d + '/s.txt', 'w').write('\n'.join(['wait 1500'] + sc) + '\n')
    r = subprocess.run([H, d + '/s.txt', d], capture_output=True, text=True)
    print(k, 'rc', r.returncode, [l for l in r.stdout.splitlines() if l.startswith('FAIL') or 'unknown' in l][:4])
for n, _ in CAP + FILM:
    im = Image.open('%s/raw/%s.png' % (O, n)).convert('RGB')
    im.save('%s/%s.png' % (O, n))
    im.resize((720, 720), Image.NEAREST).save('%s/3x/%s.png' % (O, n))
try:
    F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 22)
    FB = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 32)
except Exception:
    F = FB = ImageFont.load_default()
G, CH, COLS = 24, 36, 3
rows = [CAP[i:i + COLS] for i in range(0, len(CAP), COLS)]
W = Image.new('RGB', (COLS * (720 + G) + G, 70 + len(rows) * (720 + CH + G)), (30, 30, 32))
dr = ImageDraw.Draw(W)
dr.text((G, 16), '1.19.37: the parameters\' lists alphabetical, the letter jump, the hidden destinations (3x)', font=FB,
        fill=(235, 235, 235))
for j, row in enumerate(rows):
    for i, (n, cap) in enumerate(row):
        x, y = G + i * (720 + G), 70 + j * (720 + CH + G)
        dr.text((x, y + 4), cap, font=F, fill=(200, 200, 205))
        W.paste(Image.open('%s/3x/%s.png' % (O, n)), (x, y + CH))
W.save(O + '/sheet_lists.png')
print(O + '/sheet_lists.png', W.size)
W = Image.new('RGB', (len(FILM) * (720 + G) + G, 70 + 720 + CH + G), (30, 30, 32))
dr = ImageDraw.Draw(W)
dr.text((G, 16), '1.19.37 SEL page 2: SELECT from the first block to the last (VOICE, BEND new) and into EDIT (3x)', font=FB,
        fill=(235, 235, 235))
for i, (n, cap) in enumerate(FILM):
    x, y = G + i * (720 + G), 70
    dr.text((x, y + 4), cap, font=F, fill=(200, 200, 205))
    W.paste(Image.open('%s/3x/%s.png' % (O, n)), (x, y + CH))
W.save(O + '/film_sel2.png')
print(O + '/film_sel2.png', W.size)
