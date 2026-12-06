#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 J0KERPACK
# build_multi_ble.sh [--release X.Y[.Z][-suffix]]: two parts AND Bluetooth:
# the engine from the sources (make_engine.py), then fm1-base's tools/build.py through build_variant.py: the Bluetooth
# build with -DHYB_MULTI (the two parts; their reverb ring 16-bit, make_engine's default under HYB_MULTI; RAM code
# 92 KB, fm1.toml's 96 is the single build's),
# -DHYB_BANK_PACK (a smaller journal, app.c JR_N) and part B's block buffers in the pool (SY_MX_ATTR), its files cleaner-mble.* (the other builds'
# outputs left as they are); -DHYB_RV_LEND and --lend: Bluetooth off at power-on lends its memory to REVERB FULL's
# float ring (lend_check.py checks the map), -DHYB_RV_PACK the reverb's tables packed,
# -DHYB_ARP_PACK the arpeggiator's patterns without their empty tails, -DHYB_LFOW_PACK (0.86) the LFO waves in 11 bits a
# point (flash: make_engine.py 4b, 4c, 4d). 1.13: -DHYB_RT_SPARE and --rt-spare: RANDOMIZE's and the
# sampled hat's state (app.c HYB_SPARE, 432 B) in the RAM code region's unused end, its pool at the 8 KB spare
# (docs/drum-hat-sample.md "1.13"). 1.19.28: -DSY_OSC_CLEAN=0, the engine's CLEAN oscillators compiled out (the
# sources keep them; GLO > AUDIO > OSC gone). 1.19.58: -DHYB_HAT_EXT, the sampled hat's tables not in the image but in
# the object at PLAT_XDATA0 that the update writes with it (fm1.toml gen, xdata0; app.c hx_*).
# LEND_CFLAGS: more --cflag=... for a test build (-DHYB_TEST_BT_OFF, -DRVQ_HALF_DEF=0).
# 1.19.38: fm1-base's screen mirror over USB-MIDI (device/mirror.c; the viewer FM-1 Big Screen) is built in by
# default: FM1B_MIRROR=0 builds without it (app.h places its memory: FM1B_MIRROR_HI; docs/v1.19.38.md).
# The package is copied to build/infekt-fm1-cleaner-multi-ble.fwsc (a release:
# build/infekt-fm1-cleaner-multi-ble-X.Y.fwsc too).
#   FM1_BASE         fm1-base's checkout (default: fm1-base beside cleaner/, i.e. firmware/fm1-base)
#   JIELI_TOOLCHAIN  the toolchain (default ~/.jieli/toolchain); AC79_SDK the SDK (default /root/fw-AC79_AIoT_SDK)
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
FM1_BASE=${FM1_BASE:-$(cd "$HERE/../.." && pwd)/fm1-base}
JIELI_TOOLCHAIN=${JIELI_TOOLCHAIN:-$HOME/.jieli/toolchain}
AC79_SDK=${AC79_SDK:-/root/fw-AC79_AIoT_SDK}
FM1B_MIRROR=${FM1B_MIRROR:-1}            # (tools/build.py: 1 the mirror built in, 0 not)
export FM1_BASE JIELI_TOOLCHAIN AC79_SDK FM1B_MIRROR
REL=
if [ "$1" = "--release" ]; then REL=$2; fi
python3 "$HERE/make_engine.py" >/dev/null
cd "$FM1_BASE"
python3 "$HERE/build_variant.py" --name CLEANER-MBLE --set ram_text_kb=92 --cflag=-DHYB_MULTI --cflag=-DHYB_BANK_PACK \
    '--cflag=-DSY_MX_ATTR=__attribute__((section(".pool")))' --cflag=-DHYB_RV_LEND --cflag=-DHYB_RV_PACK --cflag=-DHYB_ARP_PACK --cflag=-DHYB_LFOW_PACK --cflag=-DHYB_RT_SPARE --cflag=-DSY_OSC_CLEAN=0 --cflag=-DHYB_HAT_EXT $LEND_CFLAGS --lend --rt-spare --ns-group -- "$HERE" "$@"
python3 "$HERE/lend_check.py" "$HERE/build/cleaner-mble.elf"
python3 "$HERE/rv_slot_check.py" "$HERE/build/cleaner-mble.elf"   # (the reverb's swap slot: CPU plan section 15)
python3 "$HERE/stack_check.py" "$HERE/build/cleaner-mble.dis"   # (the second core's stack: 1.18C4)
if [ -n "$REL" ]; then
    cp "$HERE/build/cleaner-mble-$REL.fwsc" "$HERE/build/infekt-fm1-cleaner-multi-ble-$REL.fwsc"
    cp "$HERE/build/cleaner-mble-$REL.fwsc" "$HERE/build/infekt-fm1-cleaner-multi-ble.fwsc"
else
    cp "$HERE/build/cleaner-mble.fwsc" "$HERE/build/infekt-fm1-cleaner-multi-ble.fwsc"
fi
echo "copied   $HERE/build/infekt-fm1-cleaner-multi-ble.fwsc"
