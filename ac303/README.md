# AC303: a 303 bass voice for InfeKt-FM1

A monophonic 303-style voice on its own MIDI channel, beside the two Virus parts and the drums. It is not a mode of a
part: it is a third sound source, dry and centred, added to the mix after the drums (as `dr_render`), so the Virus
engine is untouched.

- Channel: 9 as shipped (`AC_CH_DEF` in `ac303.h`; 0 = off; the host test builds it with 4). Its notes, controls, Program Change and pitch bend never
  reach a part or a sequencer, so a part set to OMNI does not hear channel 9.
- Notes: velocity above 110 is accented. A note that starts while another is held slides to it (SLIDE above 0);
  letting go of the newer one while an older is held goes back to it. Pitch bend: +-2 semitones.
- CC: 74 CUTOFF, 71 RESONANCE, 79 ENV MOD, 72 DECAY, 73 ACCENT, 5 SLIDE, 78 DRIVE, 80 WAVE (0-31 SAW, 32-63 SQR,
  64-95 SAW HI, 96-127 SQR HI), 7 LEVEL, 120 / 123 all off, 121 the program's values again. Knob CCs: 0-127 -> 0-31.
- Program Change 0-5: ACID, SQUELCH, ROUND SQR, DRIVEN, SLIDER, DEEP.
- Muted by ENGINE > MIDI ONLY, like the drums. No page on the screen yet: it is played and edited from MIDI.

The DSP is Smileyface's (pbarilla, GPL-3.0-only), through the integer port in this project's ACID engine for the
FMini-1 / Felucca firmware. Files: `ac303.h`, `ac303_tables.h` (copied into `firmware/cleaner/fm1/`),
`app-ac303.patch` (28 lines in `app.c`: the include, the MIDI hook, the render call, the idle / meter checks, the
init), `ac303_test.c` (a host test: pitch, gate, accent, slide, an overflow fuzz under ASan and UBSan).
