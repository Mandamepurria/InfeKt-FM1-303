# SPDX-License-Identifier: GPL-3.0-only
"""rv_fbcol.py ENGINE ...: the reverb's feedback echo (modes 3 and 4, A 115) against the colour (A 119), every engine
rendered as a black box (rvlib.py; 'ref' = MLAB_REFENG; docs/user-patches-2026-12.md, "Voyager"). An impulse at the
audio input, room 0, decay 0, pre-delay A 114 = 24 (6,144 frames), feedback FBS (default 100, 125), colours COLS
(default 0, 32, 64, 96, 112, 127), mode MODE (default 3). Per case: the first repeat's level (r1), the mean level step
per repeat (repeats 2-8), and the octave levels (125 / 500 / 2,000 / 8,000 Hz) of the 5th repeat against the 1st:
with the colour inside the echo's loop every repeat is filtered again (the reference: at colour 127 the 2 kHz octave
-32 dB after four repeats at feedback 100, against -8.6 dB of the gain alone); with it before the loop only the gain
acts (-8.6 dB in every octave). Printed the first engine's numbers and each other engine's."""
import os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rvlib as R
import rvana as A

P = 6144


def case(exe, mode, col, fb):
    y = R.run(exe, R.patch(mode=mode, room=0, time=24, fb=fb, decay=0, colour=col), R.impulse(6), 6)[640:]
    en = (y ** 2).sum(1)
    sl = [10 * np.log10(en[k * P:(k + 1) * P].sum() + 1e-30) for k in range(1, 12)]
    oc = [[10 * np.log10((A.bandpass(y[k * P:(k + 1) * P], fc) ** 2).sum() + 1e-30) for fc in (125, 500, 2000, 8000)]
          for k in (1, 5)]
    return sl[0], float(np.mean(np.diff(sl[1:8]))), [b - a for a, b in zip(oc[0], oc[1])]


if __name__ == '__main__':
    engs = [os.environ['MLAB_REFENG'] if a == 'ref' else a for a in (sys.argv[1:] or ['ref'])]
    mode = int(os.environ.get('MODE', '3'))
    for fb in [int(a) for a in os.environ.get('FBS', '100,125').split(',')]:
        for col in [int(a) for a in os.environ.get('COLS', '0,32,64,96,112,127').split(',')]:
            row = []
            for e in engs:
                r1, per, oc = case(e, mode, col, fb)
                row.append('r1 %6.1f per %5.2f  r5-r1 %s' % (r1, per, ' '.join('%6.1f' % v for v in oc)))
            print('mode %d fb %3d col %3d  ' % (mode, fb, col) + ' | '.join(row), flush=True)
