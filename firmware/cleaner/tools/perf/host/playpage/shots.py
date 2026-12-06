#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# (1.19.34) shots.py HOST_BINARY OUTDIR [TAG]: PLAY mode's page (app.c py_*) in a row of situations, rendered by the host
# simulator as OUTDIR/raw/<TAG>_<situation>.png (the simulator's "shot"); the page's text (pyshow) in OUTDIR/run_<TAG>/
# log.txt. TAG names the build (default "p"; e.g. a layout tried). sheets.py makes the native, 3x and contact sheets
import sys, os, subprocess
H, O = sys.argv[1], os.path.abspath(sys.argv[2])
T = sys.argv[3] if len(sys.argv) > 3 else 'p'
SETUP = ['wait 1500', 'listen', 'ubput C001 SilverBell 10', 'ubput C002 WWWWWWWWWW 20',
         'press PLAY', 'wait 600', 'release PLAY', 'wait 300',
         'turn PRESET 1', 'wait 200', 'turn PRESET 1', 'wait 3800',
         'pyfake 34', 'midi 90 30 64', 'midi 90 37 64', 'midi 90 3C 64', 'wait 300']
# (name, the commands that lead there from the one before; "!" at the end: no wait before the shot)
S = [('default', ''),
     ('turn', 'spin K1 40\nwait 300'),
     ('text', 'pset 17 0\npset 27 0\npset 28 1\npset 112 0\npysmart\npyset 2 114\npyset 3 17\nwait 300'),
     ('master_vol', 'master 2600\nwait 300'),
     ('master_pick', 'pyset 7 40\nwait 200\nmaster 3300\nwait 300'),
     ('master_took', 'master 2000\nwait 100\nmaster 1200\nwait 300'),
     ('hold_clock', 'tap REC\nwait 200\nxm 132\nwait 1500\nmidi 90 40 64\nwait 30!'),
     ('list_open', 'xm stop\nwait 300\ntap REC\nwait 2500\npyset 3 112\nwait 200\nturn K4 1\nwait 300'),
     ('longest_name', 'wait 3300\nturn PRESET 1\nwait 200\nturn PRESET 1\nwait 3800'),
     ('empty_slot', 'turn PRESET 1\nwait 200\nturn PRESET 1\nwait 3800'),
     ('partb', 'tap HOME\nwait 400\nmxgv mode 1\nwait 300\npartedit 1\nwait 3300\npress PLAY\nwait 600\nrelease PLAY\nwait 300'
               '\npress PLAY\nwait 600\nrelease PLAY\nwait 3800')]
os.makedirs(O + '/raw', exist_ok=True)
sc = list(SETUP)
for n, cmd in S:
    if cmd: sc += cmd.rstrip('!').split('\n')
    sc += ([] if cmd.endswith('!') else ['wait 200']) + ['echo == ' + n, 'pyshow', 'shot ../raw/%s_%s.png' % (T, n)]
d = '%s/run_%s' % (O, T)
os.makedirs(d, exist_ok=True)
open(d + '/s.txt', 'w').write('\n'.join(sc) + '\n')
r = subprocess.run([H, d + '/s.txt', d], capture_output=True, text=True)
open(d + '/log.txt', 'w').write(r.stdout + r.stderr)
bad = [l for l in r.stdout.splitlines() if l.startswith('FAIL') or 'unknown' in l]
print(T, 'rc', r.returncode, bad[:4])
