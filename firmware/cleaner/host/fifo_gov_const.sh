#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# fifo_gov_const.sh APP_C: the overload handling's constants as app.c defines them, a header for fifo_gov_test.c
# (make fifogov); fails if one is missing
set -e
for c in GRD_PK GRD_N GRD_FADE GRD_GAP GRD_GAP_AVG GOV_XR_BLOCKS BUD_ON BUD_ONN BUD_FADE BUD_GAP; do
    l=$(grep -m1 -E "^#define $c [0-9]+u?( |\$)" "$1" | awk '{print $1, $2, $3}')
    [ -n "$l" ] || { echo "fifo_gov_const.sh: $c not found in $1" >&2; exit 1; }
    echo "$l"
done
