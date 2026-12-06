#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# (1.19.36) status36.py BEFORE_HOST AFTER_HOST OUTDIR: PLAY mode's page in five situations (defaults; HOLD on with
# a MIDI clock in; part B (green); the widest figures: SPLIT, part B edited, part A's HOLD "A ON", BPM 300, the load
# and the voices shown 100 % and 14/14 (host "pyfake 100 14"; 1.19.35's simulator the voices that play); the drums' amber theme, host "pytheme 2") rendered by both simulators: OUTDIR/<tag>_<n>.png
# (240 x 240), OUTDIR/3x/, the contact sheet OUTDIR/play_sheet.png (the after build) and OUTDIR/status_before_after.png
# (the status area, 4x, before above after)
import sys, os, subprocess
from PIL import Image, ImageDraw, ImageFont
HB, HA, O = sys.argv[1], sys.argv[2], os.path.abspath(sys.argv[3])
SETUP = ['wait 1500', 'listen', 'ubput C001 SilverBell 10', 'press PLAY', 'wait 600', 'release PLAY', 'wait 300',
         'turn PRESET 1', 'wait 200', 'turn PRESET 1', 'wait 3800', 'pyfake 34', 'midi 90 30 64', 'midi 90 37 64',
         'midi 90 3C 64', 'wait 300']
NOTES = '\n'.join('midi 90 %02X 64' % (0x30 + i) for i in range(16))
S = [('default', 'defaults (3 notes held, CPU 34 %)', ''),
     ('hold_clock', 'HOLD on, MIDI clock in at 132 (accent state)', 'tap REC\nwait 200\nxm 132\nwait 1500'),
     ('amber', "the drums' amber theme (host pytheme 2), HOLD on, clock", 'pytheme 2\nwait 300'),
     ('partb', 'part B (green), clock', 'pytheme -1\nwait 200\nxm stop\nwait 300\ntap HOME\nwait 400\n'
               'mxgv mode 1\nwait 300\npartedit 1\nwait 3300\npress PLAY\nwait 600\nrelease PLAY\nwait 300\n'
               'press PLAY\nwait 600\nrelease PLAY\nwait 600\ntap REC\nwait 200\nxm 132\nwait 1500'),
     ('widest', 'widest: SPLIT, part A HOLD (A ON), 14/14, 100 %, BPM 300',
      'xm stop\nwait 300\ntap HOME\nwait 400\npartedit 0\nwait 300\nmxgv mode 2\nwait 300\npress PLAY\nwait 600\n'
      'release PLAY\nwait 300\npress PLAY\nwait 600\nrelease PLAY\nwait 600\ntap REC\nwait 300\ntap HOME\nwait 400\n'
      'partedit 1\nwait 3300\npress PLAY\nwait 600\nrelease PLAY\nwait 300\npress PLAY\nwait 600\nrelease PLAY\n'
      'wait 600\n' + NOTES + '\nxm 300\nwait 1500\npyfake 100 14\nwait 1300')]
os.makedirs(O + '/3x', exist_ok=True)
for tag, H in (('before', HB), ('after', HA)):
    sc = list(SETUP)
    for n, _, cmd in S:
        if tag == 'before' and 'pytheme' in cmd: cmd = '\n'.join(l for l in cmd.split('\n') if 'pytheme' not in l)
        if cmd: sc += cmd.split('\n')
        if tag == 'before' and n == 'amber': continue   # (1.19.35's simulator has no "pytheme")
        sc += ['wait 200', 'echo == ' + n, 'pyshow', 'shot ../%s_%s.png' % (tag, n)]
    d = '%s/run_%s' % (O, tag)
    os.makedirs(d, exist_ok=True)
    open(d + '/s.txt', 'w').write('\n'.join(sc) + '\n')
    r = subprocess.run([H, d + '/s.txt', d], capture_output=True, text=True)
    open(d + '/log.txt', 'w').write(r.stdout + r.stderr)
    print(tag, 'rc', r.returncode, [l for l in r.stdout.splitlines() if l.startswith('FAIL') or 'unknown' in l][:4])
    for n, _, _ in S:
        if not os.path.exists('%s/%s_%s.png' % (O, tag, n)): continue
        im = Image.open('%s/%s_%s.png' % (O, tag, n)).convert('RGB')
        im.save('%s/%s_%s.png' % (O, tag, n))
        im.resize((720, 720), Image.NEAREST).save('%s/3x/%s_%s.png' % (O, tag, n))
try:
    F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 20)
    FB = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 30)
except Exception:
    F = FB = ImageFont.load_default()
G, CH = 24, 34
W = Image.new('RGB', (3 * (720 + G) + G, 70 + 2 * (720 + CH + G)), (30, 30, 32))
d = ImageDraw.Draw(W)
d.text((G, 16), "1.19.36: PLAY mode's page, the status area without the lamp, larger and brighter (3x)", font=FB,
       fill=(235, 235, 235))
for i, (n, cap, _) in enumerate(S):
    x, y = G + (i % 3) * (720 + G), 70 + (i // 3) * (720 + CH + G)
    d.text((x, y + 4), cap, font=F, fill=(200, 200, 205))
    W.paste(Image.open('%s/3x/after_%s.png' % (O, n)), (x, y + CH))
W.save(O + '/play_sheet.png')
print(O + '/play_sheet.png', W.size)
# the status area (the body's 117 .. 231, 59 .. 171, on the screen)
BX, BY, BW, BH = 120, 59 + 65, 116, 116
Z = 4
W = Image.new('RGB', (len(S) * (BW * Z + G) + G, 70 + 2 * (BH * Z + CH + G)), (30, 30, 32))
d = ImageDraw.Draw(W)
d.text((G, 16), 'the status area, 1.19.35 (above) / 1.19.36 (below), 4x', font=FB, fill=(235, 235, 235))
for i, (n, cap, _) in enumerate(S):
    for j, tag in enumerate(('before', 'after')):
        x, y = G + i * (BW * Z + G), 70 + j * (BH * Z + CH + G)
        d.text((x, y + 4), '%s: %s' % (tag, n), font=F, fill=(200, 200, 205))
        if not os.path.exists('%s/%s_%s.png' % (O, tag, n)): continue
        im = Image.open('%s/%s_%s.png' % (O, tag, n)).crop((BX, BY, BX + BW, BY + BH))
        W.paste(im.resize((BW * Z, BH * Z), Image.NEAREST), (x, y + CH))
W.save(O + '/status_before_after.png')
print(O + '/status_before_after.png', W.size)
