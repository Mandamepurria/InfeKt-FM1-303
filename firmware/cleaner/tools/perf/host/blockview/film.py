#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# (1.19.33) film.py HOST_BINARY OUTDIR PREFIX: GLO > BLOCK VIEW TABS, every list stepped through by SELECT from its first
# place to its last, each step rendered by the host simulator (OUTDIR/PREFIX_film_<list>_<step>.png) and its row read
# as text by the "tbis" check (OUTDIR/PREFIX_film.txt: one line a step, FAIL if a previous / next name exists but none
# is in view). Lists: HOME (its 5 blocks, then EDIT), SEL's FILTERS and OSCS, FX in a delay mode (its longest), ENV, LFO,
# ARP (no EDIT), the LFO 1 group (3 rows, BACK), the LFO 3 group (a 2-place list: 1 row, BACK)
import sys, os, subprocess
H, O, P = sys.argv[1], os.path.abspath(sys.argv[2]), sys.argv[3]
os.makedirs(O, exist_ok=True)
# (name, the commands that open the list on its first place, its places)
L = [('home', 'tap HOME\nwait 300\nspin SELECT -9\nwait 200\nspin SELECT 1', 6),
     ('filters', 'tap SEL\nwait 300\nspin SELECT -9', 5),
     ('oscs', 'tap HOME\nwait 300\ntap SEL\nwait 300\ntap SEL\nwait 300\nspin SELECT -9', 8),
     ('fx', 'tap FX\nwait 400\nspin SELECT -9\nwait 200\nspin K1 1\nwait 200\nspin K1 1\nwait 3000\ntap FX\nwait 400\n'
            'spin SELECT -9', 9),
     ('env', 'tap ENV\nwait 300\nspin SELECT -9', 4),
     ('lfo', 'tap LFO\nwait 300\nspin SELECT -9', 5),
     ('arp', 'tap ARP\nwait 300\nspin SELECT -9', 3),
     ('grp_lfo1', 'tap LFO\nwait 300\nspin SELECT 9\nwait 200\nspin SELECT -1\nwait 200\ntap REC\nwait 300\ntap REC', 4),
     ('grp_lfo3', 'tap LFO\nwait 300\nspin SELECT 9\nwait 200\nspin SELECT -1\nwait 200\ntap REC\n'
                  'wait 300\nspin SELECT 2\nwait 300\ntap REC', 2)]
sc = ['wait 1500']
for n, op, k in L:
    sc += [op, 'wait 400']
    for i in range(k):
        if i:
            sc += ['spin SELECT 1', 'wait 400']
        sc += ['echo %s %d' % (n, i + 1), 'tbis -', 'shot ../%s_film_%s_%d.png' % (P, n, i + 1)]
    sc += ['tap HOME', 'wait 300']
os.makedirs(O + '/run_film_' + P, exist_ok=True)
f = O + '/run_film_' + P + '/s.txt'
open(f, 'w').write('\n'.join(sc) + '\n')
r = subprocess.run([H, f, O + '/run_film_' + P], capture_output=True, text=True)
lines = [l for l in r.stdout.splitlines() if 'tbis' in l or l.startswith('==') or l[:1].isalpha() and ' ' in l and
         l.split()[0] in [x[0] for x in L]]
open('%s/%s_film.txt' % (O, P), 'w').write('\n'.join(lines) + '\n')
bad = [l for l in r.stdout.splitlines() if l.startswith('FAIL')]
print(P, 'film rc', r.returncode, len(bad), 'FAIL', bad[:4])
