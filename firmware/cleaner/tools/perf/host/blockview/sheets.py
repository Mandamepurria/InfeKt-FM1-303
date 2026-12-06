#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# (1.19.32) sheets.py OUTDIR [OLD]: shots.py's renders (OUTDIR/raw, prefixes "tabs" and "stack") as native 240 x 240 PNGs
# (OUTDIR/<view>_<situation>.png), their 3x copies (OUTDIR/3x/) and one contact sheet (OUTDIR/contact_sheet.png: the
# TABS situations, the GLO line, and STACK beside TABS on HOME page 1). (1.19.33) With film.py's renders in OUTDIR/raw
# too: filmstrips (OUTDIR/film_<list>.png, every step of a list, 2x; OUTDIR/filmstrips.png, the rows of all lists, 3x);
# with prefix "a4" (the 4-cell variant, TB_NC=4) and OLD (a directory of 1.19.32's tabs_*.png): OUTDIR/layouts.png
import sys, os
from PIL import Image, ImageDraw, ImageFont
O = os.path.abspath(sys.argv[1])
S = [('home_p1', 'HOME page 1 (1/5): the list\'s start'), ('home_mid', 'HOME middle page (3/5)'),
     ('home_last', 'HOME last page (5/5), EDIT next'), ('home_edit', 'HOME on EDIT (unchanged: no block)'),
     ('sel_filter1', 'SEL on FILTER 1 (1/3)'), ('sel_edit', 'SEL on its EDIT entry'), ('sel_back', 'SEL on BACK: the list\'s end'),
     ('sel_osc1', 'SEL on OSC 1 (1/6)'), ('fx_first', 'FX first (1/7, delay mode)'), ('fx_mid', 'FX middle (4/7)'),
     ('fx_last', 'FX last block (7/7)'), ('env', 'ENV (1/2)'), ('env_end', 'ENV 2/2'), ('partb_sel', 'part B: SEL FILTER 1'),
     ('lfo', 'LFO 1 (1/3)'), ('list_open', 'FLT MODES K1: value list open'), ('glo', 'GLO: the BLOCK VIEW line')]
os.makedirs(O + '/3x', exist_ok=True)
for v in ('tabs', 'stack'):
    for s, _ in S:
        im = Image.open('%s/raw/%s_%s.png' % (O, v, s)).convert('RGB')
        im.save('%s/%s_%s.png' % (O, v, s))
        im.resize((720, 720), Image.NEAREST).save('%s/3x/%s_%s.png' % (O, v, s))
try:
    F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 22)
    FB = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 32)
except Exception:
    F = FB = ImageFont.load_default()
cells = [('tabs_' + s, 'TABS: ' + c) for s, c in S] + [('stack_home_p1', 'STACK (as 1.19.31): HOME page 1'),
                                                       ('stack_fx_mid', 'STACK (as 1.19.31): FX 4/7'),
                                                       ('stack_glo', 'GLO after REC: STACK')]
cols, G, CH = 5, 24, 36
rows = (len(cells) + cols - 1) // cols
W = Image.new('RGB', (cols * (720 + G) + G, 70 + rows * (720 + CH + G)), (30, 30, 32))
d = ImageDraw.Draw(W)
d.text((G, 16), '1.19.33 test build: GLO > BLOCK VIEW TABS, short names in 5 equal cells (3x, host simulator renders)', font=FB, fill=(235, 235, 235))
for i, (n, cap) in enumerate(cells):
    x, y = G + (i % cols) * (720 + G), 70 + (i // cols) * (720 + CH + G)
    d.text((x, y + 4), cap, font=F, fill=(200, 200, 205))
    W.paste(Image.open('%s/3x/%s.png' % (O, n)), (x, y + CH))
W.save(O + '/contact_sheet.png')
print(O + '/contact_sheet.png', W.size)

# (1.19.33) the filmstrips
LISTS = [('home', 6, 'HOME: its 5 blocks, then EDIT'), ('filters', 5, 'SEL page 1 (FILTERS)'),
         ('oscs', 8, 'SEL page 2 (OSCS)'), ('fx', 9, 'FX, delay mode (its longest list)'), ('env', 4, 'ENV'),
         ('lfo', 5, 'LFO'), ('arp', 3, 'ARP (no EDIT)'), ('grp_lfo1', 4, 'LFO > EDIT > LFO 1 (a group: 3 rows)'),
         ('grp_lfo3', 2, 'LFO > EDIT > LFO 3 (a 2-place list)')]
def film(prefix):
    if not os.path.exists('%s/raw/%s_film_home_1.png' % (O, prefix)):
        return
    for n, k, cap in LISTS:
        S2 = Image.new('RGB', (k * (480 + 12) + 12, 480 + 60), (30, 30, 32))
        dd = ImageDraw.Draw(S2)
        dd.text((12, 10), '%s, SELECT step by step (2x)' % cap, font=F, fill=(220, 220, 225))
        for i in range(k):
            im = Image.open('%s/raw/%s_film_%s_%d.png' % (O, prefix, n, i + 1)).convert('RGB')
            S2.paste(im.resize((480, 480), Image.NEAREST), (12 + i * 492, 48))
        S2.save('%s/film_%s%s.png' % (O, '' if prefix == 'tabs' else prefix + '_', n))
    # all lists' rows (the strip's top line y 0..48 and the row's y 168..222), 3x, one list a line
    cw, top, r0, r1 = 240 * 3, 48, 166, 224
    ch = (top + r1 - r0) * 3
    mx = max(k for _, k, _ in LISTS)
    S3 = Image.new('RGB', (300 + mx * (cw + 10), 60 + len(LISTS) * (ch + 20)), (30, 30, 32))
    dd = ImageDraw.Draw(S3)
    dd.text((12, 12), 'TABS (%s): every list stepped through by SELECT; the strip\'s top and the row, 3x' %
            ('5 cells, FONT_B, as built' if prefix == 'tabs' else '4 cells, FONT_M, not built'), font=FB, fill=(235, 235, 235))
    for j, (n, k, cap) in enumerate(LISTS):
        y = 60 + j * (ch + 20)
        dd.text((12, y + ch // 2 - 12), cap.split(' (')[0].split(':')[0], font=F, fill=(200, 200, 205))
        for i in range(k):
            im = Image.open('%s/raw/%s_film_%s_%d.png' % (O, prefix, n, i + 1)).convert('RGB')
            c = Image.new('RGB', (240, top + r1 - r0))
            c.paste(im.crop((0, 0, 240, top)), (0, 0))
            c.paste(im.crop((0, r0, 240, r1)), (0, top))
            S3.paste(c.resize((cw, ch), Image.NEAREST), (300 + i * (cw + 10), y))
    S3.save('%s/filmstrips%s.png' % (O, '' if prefix == 'tabs' else '_' + prefix))
film('tabs')
film('a4')
# (1.19.33) the layouts compared: 1.19.32's row, 5 cells in FONT_B (built), 4 cells in FONT_M (TB_NC=4, not built)
OLD = sys.argv[2] if len(sys.argv) > 2 else None
if OLD and os.path.exists('%s/raw/a4_home_p1.png' % O):
    SIT = [('home_p1', 'HOME 1/5'), ('home_mid', 'HOME 3/5'), ('home_last', 'HOME 5/5'), ('sel_osc1', 'SEL OSC 1'),
           ('fx_mid', 'FX 4/7'), ('fx_last', 'FX 7/7'), ('env_end', 'ENV 2/2'), ('sel_back', 'SEL BACK')]
    V = [('old', '1.19.32: whole full names, arrows'), ('tabs', '1.19.33 (a): 5 cells, FONT_B (built)'),
         ('a4', '(a) variant: 4 cells, FONT_M (not built)')]
    S4 = Image.new('RGB', (360 + len(SIT) * (480 + 12), 70 + len(V) * (480 + 16)), (30, 30, 32))
    dd = ImageDraw.Draw(S4)
    dd.text((12, 12), 'BLOCK VIEW TABS: the layouts compared on the same situations (2x)', font=FB, fill=(235, 235, 235))
    for i, (s, cap) in enumerate(SIT):
        dd.text((360 + i * 492, 44), cap, font=F, fill=(200, 200, 205))
    for j, (v, cap) in enumerate(V):
        y = 70 + j * (480 + 16)
        dd.multiline_text((12, y + 200), cap.replace(': ', ':\n'), font=F, fill=(220, 220, 225))
        for i, (s, _) in enumerate(SIT):
            f = '%s/tabs_%s.png' % (OLD, s) if v == 'old' else '%s/raw/%s_%s.png' % (O, v, s)
            S4.paste(Image.open(f).convert('RGB').resize((480, 480), Image.NEAREST), (360 + i * 492, y))
    S4.save(O + '/layouts.png')
    print(O + '/layouts.png', S4.size)
