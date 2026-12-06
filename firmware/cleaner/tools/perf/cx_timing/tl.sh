#!/bin/sh
# tl.sh FWDIR OUT CC STEP PAGE KEYS: one controller-timing run in the FM-1 emulator (docs/v1.19.54.md section 2).
# FWDIR: a fw_build.sh folder of a CX_TEST_LOG build (1.19.54's tree with --cflag=-DCX_TEST_LOG, for a learned line also
# --cflag=-DCS_TEST_LRN; 1.19.53's tree with tl_log-1.19.53.patch applied, the same flags). KoolSawsMS (A018) as the
# init patch; HOME at 3 s, PAGE "blk" also SEL (FILTER 1) at 3.6 s, "home" HOME left up; KEYS 4: notes 48 55 60 64 at
# 6 s, 0: none; a sweep of CC (40 the fixed map's Cutoff, 74 learned to it) 0..127 up and down every STEP ms from
# 7.0 s to 8.2 s; the log (768 words of .hiram) dumped at 8.4 s into OUT/log.txt. Read with tl_an.py. ~5 min a run.
. "$(dirname "$0")/../../release/common.sh"
D=$(cd "$1" && pwd); O=$2; CC=$3; ST=$4; PG=$5; NK=$6
need_bank || exit 1
mkdir -p "$O"; O=$(cd "$O" && pwd)
[ -f "$D/a018.fwsc" ] || python3 "$ROOT/cleaner/tools/release/emu_patch.py" "$D" "$D/a018.fwsc" A018 >/dev/null || exit 1
K="3000:HOME"
[ "$PG" = blk ] && K="$K,3600:SCL"
[ "$NK" = 4 ] && for n in 48 55 60 64; do K="$K,6000:midi:90$(printf %02x $n)64"; done
t=7000; i=0
while [ $t -le 8200 ]; do
  v=$((i % 254)); [ $v -gt 127 ] && v=$((254 - v))
  K="$K,$t:midi:b0$(printf %02x "$CC")$(printf %02x $v)"; t=$((t + ST)); i=$((i + 1))
done
A=$(nm "$D/cleaner-mble.elf" 2>/dev/null | awk '$3=="tl_log"{print $1}')
[ -n "$A" ] || { echo "tl.sh: no tl_log in $D/cleaner-mble.elf (not a CX_TEST_LOG build)"; exit 2; }
rm -rf "$O/work"; mkdir -p "$O/work"
(cd "$O" && "$FM1_EMU" --fwsc "$D/a018.fwsc" --ms 8400 --snap 8400 --steps 900000000000 --keys "$K" --dump "$A" 770 > log.txt 2>&1)
cp "$O/work/lcd_8400.bmp" "$O/lcd.bmp" 2>/dev/null; rm -rf "$O/work"
