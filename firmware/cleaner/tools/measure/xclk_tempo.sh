#!/bin/sh
# xclk_tempo.sh ENGINE_BIN [SECS (30)]: (T0=12: measured from that second on; APP=128: the frames between two MIDI polls) the sweep of host/xclk_tempo_test.c (a binary built against an engine tree) through
# the clock cases, each measured by xclk_tempo.py: internal at 128; an external clock at 128 exact, +-1 ms jitter,
# 1 ms USB frames, both; then both with the unit's tempo at 120 and 131. One line per case and quantity.
# Build: cc -O2 -std=c99 -ffp-contract=off -Iengine -Ifm1 -DSY_MAX_VOICES=16 -DHYB_MULTI -DSY_UNI_CAP \
#   -o BIN host/xclk_tempo_test.c engine/synth.c engine/sy_voice.c engine/sy_tables.c engine/sy_fx.c engine/sy_waves.c \
#   engine/sy_dist_tab.c engine/sy_arp_tab.c engine/sy_hyb_lfow.c engine/sy_cln_rv.c -lm      (in cleaner/)
E=$1; T=${2:-30}; T0=${T0:-12}; RFS=${RFS:-44117.647}; APP=${APP:-128}
M=$(cd "$(dirname "$0")" && pwd)/xclk_tempo.py
W=$(mktemp -d)
for cfg in "int 128 128 0 0" "ext 128 128 0 0" "ext 128 128 1 0" "ext 128 128 0 1" "ext 128 128 1 1" \
           "ext 128 120 1 1" "ext 128 131 1 1" "int 131 131 0 0"; do
    for c in arp dl lfo; do
        set -- $cfg
        o=$("$E" $c $cfg "$T" "$W/r.f32" "$APP" "$RFS" | cut -d' ' -f2)
        r=$(python3 "$M" $c "$W/r.f32" 128 "$RFS" "$T0" | sed 's/  intervals.*(min/ (min/')
        printf '%-3s clock %-3s set %-3s jit %s q %s  bpm_now %7.3f  %s\n' "$1" "$2" "$3" "$4" "$5" "$o" "$r"
    done
done
rm -rf "$W"
