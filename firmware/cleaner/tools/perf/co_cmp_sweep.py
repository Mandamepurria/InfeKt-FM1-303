# co_cmp_sweep.py ENGINE OUT [TH] [N] [SEED]: the host test of co_runs against co_rung (sy_cln_osc.inc CO_CMP: an engine
# built with -DCO_CMP, e.g. release/mkeng.sh . DIR cmp -DCO_CMP); a sweep of patches from A053 (file 052) with osc 1 / osc 2 shapes, waves, widths,
# ring, osc 2's interval, keys 36-108, single notes (no 6-voice state unless the load model takes it) and chords of 2
# notes with unison 4 (8 voices: the 6-voice state); CO_CMP_TH=TH; the engine's table appended to OUT
import os, random, subprocess, sys, tempfile
eng, out = sys.argv[1:3]
th = sys.argv[3] if len(sys.argv) > 3 else '6'
N = int(sys.argv[4]) if len(sys.argv) > 4 else 200
rnd = random.Random(int(sys.argv[5]) if len(sys.argv) > 5 else 1)
base = bytearray(open(os.environ.get('BANK_DIR', os.path.dirname(os.path.abspath(__file__)) + '/../../../build/bank')
                      + '/factory_InfeKt_A_001-128/052.raw', 'rb').read())   # (CavePizzMS, A053 on the unit)
tmp = tempfile.mkdtemp()
SH = [0, 0, 10, 20, 38, 50, 63, 64, 70, 80, 100, 127]
WV = [0, 0, 0, 1, 64]
fails = 0
for n in range(N):
    p = bytearray(base)
    p[17] = rnd.choice(SH); p[18] = rnd.choice([0, 0, 30, 90, 127, 200, 160]) & 0x7f; p[19] = rnd.choice(WV)
    p[22] = rnd.choice(SH); p[23] = rnd.choice([0, 0, 30, 90, 127]); p[24] = rnd.choice(WV)
    p[25] = rnd.choice([64, 76, 76, 71, 88, 52, 67, 100]); p[26] = rnd.choice([64, 103, 70, 127, 0])
    p[38] = rnd.choice([0, 72, 72, 127])
    p[33] = rnd.choice([0, 64, 127, 64])
    p[29] = rnd.choice([70, 64, 64, 100, 20])   # osc 2's pitch by the filter envelope
    p[97] = rnd.choice([0, 3, 3])
    k = rnd.randint(36, 108)
    vel = rnd.choice([30, 100, 127])
    f = os.path.join(tmp, 'p.raw'); open(f, 'wb').write(p)
    ev = ['on', str(k), str(vel)]
    if rnd.random() < 0.6: ev += ['on', str(min(127, k + rnd.choice([3, 7, 12]))), str(vel)]
    ev += ['run', '60', 'off', str(k), 'run', '10']
    env = dict(os.environ, CO_CMP_TH=th, CO_CMP_OUT=out, CO_CMP_V='1')
    if rnd.random() < 0.5: env['SY_FS'] = '44100'
    r = subprocess.run([eng, os.path.join(tmp, 'x.wav'), 'preset', f] + ev, env=env, capture_output=True, text=True)
    for l in r.stderr.splitlines():
        if l.startswith('co_cmp'):
            fails += 1
            print('case', n, 'key', k, list(p[17:27]), p[33], p[38], p[97], ':', l)
print('fails', fails)
