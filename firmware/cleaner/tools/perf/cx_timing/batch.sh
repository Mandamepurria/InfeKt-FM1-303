#!/bin/sh
# batch.sh OUT FIXDIR LRNDIR: the 16 timing runs of one version (fixed: CC 40 with FIXDIR's build; learned: CC 74 with
# LRNDIR's CS_TEST_LRN build; 5 / 20 ms, HOME / block page, idle / 4 keys), 3 at a time; then tl_an.py OUT/*
H=$(cd "$(dirname "$0")" && pwd)
O=$1; F=$2; L=$3
for k in fix lrn; do for st in 5 20; do for pg in home blk; do for nk in 0 4; do
  d=$F; cc=40; [ $k = lrn ] && { d=$L; cc=74; }
  echo "$d $O/$k-$st-$pg-$nk $cc $st $pg $nk"
done; done; done; done | xargs -P 3 -L 1 sh "$H/tl.sh"
python3 "$H/tl_an.py" "$O"/*
