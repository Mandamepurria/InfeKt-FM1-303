#!/usr/bin/env python3
"""ld_an.py CASE_DIR ELF_A ELF_B [CTL_PER_S]: an emu_load.sh case folder (a_*_7800.d, a_*_8200.d, b_...) split as
docs/v1.19.54.md section 5 reports it: the ISR figure; the controller path's functions in the audio interrupt (exact, a
block; per controller with CTL_PER_S, the stream's rate); the engine's functions; the main loop's edit and display
functions (a second; 1.19.55: with app_frame, where the column draw is inlined, and cx_cols). Uses
../../release/emu_an.py's reading of the histograms."""
import glob
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
ARGS = sys.argv[1:]
exec(open(os.path.join(HERE, '../../release/emu_an.py')).read().replace('\nmain()\n', '\n'))
d, ea, eb = ARGS[:3]
cps = float(ARGS[3]) if len(ARGS) > 3 else 0.


def runs(v):
    s = sorted(glob.glob(os.path.join(d, v + '_*_7800.d')))[0]
    return s, s.replace('_7800.d', '_8200.d')


A, B = one(*runs('a'), ea), one(*runs('b'), eb)
ISRF = ('app_render', 'cm_in', 'cx_put', 'cm_par', 'param_ix', 'pm_cc_bad', 'pv_cc', 'pv_cc_of', 'eng_to', 'in_parts',
        'p_byte', 'p_max', 'rt_byte', 'en_count', 'tp_set', 'plat_midi_in', 'dr_mi_in', 'pc_in', 'sq_midi_in', 'xk_rt',
        'sy_midi', 'sy_multi_play', 'sy_multi_midi', 'multi_route')
ONLY = ('app_render', 'cm_in', 'cx_put', 'cm_par', 'eng_to', 'sy_midi')   # (the audio interrupt's alone)
ENG = ('co_', 'filt_', 'osc_', 'voice', 'vr_', 'sy_', 'lfo_', 'mix_', 'chorus', 'ctl', 'env', 'fx', 'rv_', 'hyb_', 'lpn',
       'dist', 'apply_event', 'arp')
MLF = ('cx_drain', 'cx_take', 'cx_cols', 'app_frame', 'edit_put', 'edit_set', 'em_set', 'ed_diff', 'cs_run', 'cs_shut', 'cm_run', 'tw_', 'lit_col',
       'cm_line', 'param_of', 'cs_text', 'shx_', 'home_', 'draw', 'cv_', 'lcd', 'text', 'glyph', 'u_', 'row_',
       'value_text', 'strip_text', 'p_name', 'p_short', 'put_', 'ann_', 'knob', 'hm_', 'qa_', 'tb_', 'py_', 'col_', 'fnv',
       'mirror')
bl = B['bl'] / B['sec']
fs = set(A['fcn']) | set(B['fcn'])
print('ISR/block %.0f -> %.0f; halves %s / %s; fault %s / %s' % (A['isr'], B['isr'], A['halves'], B['halves'], A['fault'],
                                                               B['fault']))
ia = {f: A['fcn'].get(f, 0) / bl for f in fs if f in ISRF}
ib = {f: B['fcn'].get(f, 0) / bl for f in fs if f in ISRF}
print('  controller path (a block): %.1f -> %.1f (%+.1f); the audio interrupt\'s alone %+.1f' % (
    sum(ia.values()), sum(ib.values()), sum(ib.values()) - sum(ia.values()),
    sum(ib.get(f, 0) - ia.get(f, 0) for f in ONLY)))
print('    ' + ', '.join('%s %.1f->%.1f' % (f, ia.get(f, 0), ib.get(f, 0)) for f in sorted(set(ia) | set(ib))
                         if abs(ia.get(f, 0) - ib.get(f, 0)) >= 0.05 or ib.get(f, 0) > 0.5))
if cps:
    print('    per controller (%.0f a second, %.3f a block): the audio interrupt\'s alone %+.1f instructions' % (
        cps, cps / bl, sum(ib.get(f, 0) - ia.get(f, 0) for f in ONLY) / (cps / bl)))
e0 = sum(A['fcn'].get(f, 0) for f in fs if f.startswith(ENG)) / bl
e1 = sum(B['fcn'].get(f, 0) for f in fs if f.startswith(ENG)) / bl
print('  engine functions (a block): %.1f -> %.1f (%+.1f)' % (e0, e1, e1 - e0))
ma = {f: A['fcn'].get(f, 0) for f in fs if f.startswith(MLF)}
mb = {f: B['fcn'].get(f, 0) for f in fs if f.startswith(MLF)}
print('  main loop, edit and display functions (a second): %.0f -> %.0f (%+.0f)' % (
    sum(ma.values()), sum(mb.values()), sum(mb.values()) - sum(ma.values())))
mv = sorted(((f, mb.get(f, 0) - ma.get(f, 0)) for f in set(ma) | set(mb)), key=lambda x: -abs(x[1]))
print('    movers: ' + ', '.join('%s %+.0f' % x for x in mv[:16]))
