/* SPDX-License-Identifier: GPL-3.0-only */
/* Copyright (C) 2026 J0KERPACK */
/* make fifogov (1.19.42): a model of the render FIFO (fm1-base device/main_fm1.c: the audio interrupt takes a block a
 * half, the render's lower-priority interrupt fills up to the depth) with the app's overload handling after each
 * block (app.c rvq_tick's guard, the governor's dropout step, the budget's early fades), fed with load patterns: how
 * many halves of silence (xruns) each pattern gives at 1, 2 and 3 blocks ahead (LATENCY LOW, MED, HIGH), without the
 * overload handling and with it. The constants are app.c's (the Makefile reads them into build/fifo_gov_const.h).
 *
 * A model, not the firmware: the time is in block periods (128 frames, 2.902 ms); a block's render time is the
 * pattern's load (at 16 voices) scaled by the voices sounding: load = F + (P - F) * v / 16, F the part no voice
 * makes (30 %). The audio interrupt's own time and the other interrupts are not modelled (they are inside the
 * measured loads on the device). The guard (REVERB FULL, as shipped: no HALF step): after each block, the load as the
 * platform smooths it (cpu_q12, 15/16 per block, of the blocks before: app_render reads it before render_block adds
 * this one) at GRD_PK or an xrun since the last block sheds GRD_N voices (faded over GRD_FADE blocks, still rendered
 * meanwhile), then waits GRD_GAP_AVG blocks; never under 8 voices (SY_SHED_KEEP: each of the 8 notes keeps one). The
 * governor's limit only acts on new notes (none here); its dropout step and the budget's (BUD_ON for BUD_ONN blocks,
 * then a voice over the limit faded every BUD_GAP blocks over BUD_FADE) are modelled with the limit as the guard and
 * the dropouts leave it (the governor's own estimate is not: the patterns hold no new note).
 * The FM-1 emulator is not real-time and cannot show these xruns; nor does this model know the device's margins:
 * it shows how the depth and the handling's reaction times relate, for the patterns given */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "fifo_gov_const.h"

#define NB 1200                          /* blocks rendered per run */
#define F_PCT 30.0                       /* the part of the load no voice makes, % of a block */
#define V0 16                            /* the voices sounding at the start (8 notes, 2 a note) */
#define VKEEP 8                          /* the guard keeps each note a voice */

typedef struct { const char *name; double base, peak; int start, len; } pattern_t;   /* P = peak for len blocks */

typedef struct {
    int xruns, first_xr, sheds, bud_sheds, v_end;
} result_t;

static double pat_load(const pattern_t *p, int b) { return b >= p->start && b < p->start + p->len ? p->peak : p->base; }

static result_t run(const pattern_t *p, int depth, int handling)
{
    result_t r = {0, -1, 0, 0, 0};
    double t = 0.0;                      /* the render's clock (block periods); tick k at t = k */
    int k = 1;                           /* the next tick (the audio interrupt) */
    unsigned w = depth, rd = 0;          /* blocks finished, taken: the FIFO full at the start (steady state) */
    unsigned q12 = 0;                    /* the platform's smoothed load (cpu_q12) */
    int v = V0, fading[64] = {0};        /* voices sounding; fading[i]: voices that end after block i */
    int b, xr_seen = 0, grd_blk = -1000, grd_gap = GRD_GAP, gov_xr_blk = -1000, bud_run = 0, bud_on = 0, bud_blk = -1000;
    int lim = V0;                        /* the governor's limit (GOV_MAX) as the guard and the dropouts leave it */
    { /* the smoothed load in its steady state at the base */
        int i;
        for (i = 0; i < 200; i++) q12 = (q12 * 15u + (unsigned)(p->base * 40.96 + 0.5) + 8u) / 16u;
    }
    for (b = 0; b < NB; b++) {
        /* the render of block b starts when the FIFO has room (w - rd < depth), at time t at the earliest */
        while (w - rd >= (unsigned)depth) {   /* the render waits: the next tick takes a block */
            if (t < k) t = k;
            if (w - rd) rd++; else { r.xruns++; if (r.first_xr < 0) r.first_xr = b; }
            k++;
        }
        {
            const double P = pat_load(p, b), L = F_PCT + (P - F_PCT) * (double)v / V0;   /* % of a block */
            const double t_end = t + L / 100.0;
            int x;
            /* the ticks while it renders: each takes a finished block or finds none (an xrun: a half of silence) */
            while ((double)k <= t_end) {
                if (w - rd) rd++; else { r.xruns++; if (r.first_xr < 0) r.first_xr = b; }
                k++;
            }
            t = t_end;
            w++;
            /* app_render's end: the guard and the governor with the load as smoothed so far (this block not yet) */
            x = r.xruns != xr_seen;
            xr_seen = r.xruns;
            if (handling) {
                const unsigned pct = (q12 * 100u + 2048u) >> 12;
                const int over = pct >= GRD_PK || x;
                if (x && b - gov_xr_blk >= (int)GOV_XR_BLOCKS) {   /* the governor: a dropout, the limit a voice down */
                    gov_xr_blk = b;
                    if (lim > VKEEP) lim--;
                }
                if (over && b - grd_blk >= grd_gap) {
                    int i, n = v - VKEEP;
                    for (i = 1; i < 64; i++) n -= fading[(b + i) & 63];   /* (those fading already) */
                    n = n > GRD_N ? GRD_N : n;
                    if (n > 0) {
                        fading[(b + GRD_FADE) & 63] += n;   /* (rendered GRD_FADE more blocks, then gone) */
                        grd_blk = b;
                        grd_gap = GRD_GAP_AVG;
                        r.sheds += n;
                        if (lim > v - n) lim = v - n;
                    }
                }
                bud_run = pct >= BUD_ON ? bud_run + 1 : 0;
                if (bud_run >= (int)BUD_ONN) bud_on = 1;
                if (bud_on && b - bud_blk >= (int)BUD_GAP) {
                    int i, live = v;
                    for (i = 1; i < 64; i++) live -= fading[(b + i) & 63];
                    if (live > lim && live > VKEEP) {
                        fading[(b + BUD_FADE) & 63]++;
                        bud_blk = b;
                        r.bud_sheds++;
                    }
                }
            }
            q12 = (q12 * 15u + (unsigned)(L * 40.96 + 0.5) + 8u) / 16u;   /* render_block: the block's time */
            v -= fading[b & 63];
            fading[b & 63] = 0;
        }
    }
    r.v_end = v;
    return r;
}

int main(int argc, char **argv)
{
    static const pattern_t P[] = {
        {"one block 150 %", 70, 150, 100, 1},
        {"one block 250 %", 70, 250, 100, 1},
        {"one block 350 %", 70, 350, 100, 1},
        {"5 blocks 120 %", 70, 120, 100, 5},
        {"10 blocks 120 %", 70, 120, 100, 10},
        {"20 blocks 120 %", 70, 120, 100, 20},
        {"10 blocks 150 %", 70, 150, 100, 10},
        {"step to 110 %", 70, 110, 100, 100000},
        {"step to 120 %", 70, 120, 100, 100000},
        {"step to 150 %", 70, 150, 100, 100000},
        {"5 blocks 120 % from 90 %", 90, 120, 100, 5},
        {"step 90 % to 110 %", 90, 110, 100, 100000},
    };
    const int np = (int)(sizeof P / sizeof P[0]);
    int i, d, h, bad = 0;
    (void)argc; (void)argv;
    printf("fifogov: %d blocks a run, the load at 16 voices (F %.0f %%), 8 notes of 2 voices; xruns (halves of silence), "
           "the first at block, voices shed by the guard + the budget, voices at the end\n", NB, F_PCT);
    printf("%-26s %-8s %-28s %-28s %-28s\n", "pattern", "handling", "LOW (1 block ahead)", "MED (2)", "HIGH (3)");
    for (i = 0; i < np; i++)
        for (h = 0; h < 2; h++) {
            char col[3][40];
            for (d = 1; d <= 3; d++) {
                const result_t r = run(&P[i], d, h);
                if (h) snprintf(col[d - 1], sizeof col[0], "%d xr (from %d) shed %d+%d, v %d", r.xruns, r.first_xr, r.sheds,
                                r.bud_sheds, r.v_end);
                else snprintf(col[d - 1], sizeof col[0], "%d xr (from %d)", r.xruns, r.first_xr);
            }
            printf("%-26s %-8s %-28s %-28s %-28s\n", h ? "" : P[i].name, h ? "on" : "off", col[0], col[1], col[2]);
        }
    /* the model's own checks: a steady load under a block never runs dry; a deeper FIFO never gives more xruns */
    for (i = 0; i < np; i++)
        for (h = 0; h < 2; h++)
            for (d = 1; d < 3; d++) bad += run(&P[i], d + 1, h).xruns > run(&P[i], d, h).xruns;
    {
        const pattern_t calm = {"calm", 95, 95, 0, 0};
        for (d = 1; d <= 3; d++) bad += run(&calm, d, 1).xruns != 0;
    }
    printf("fifo_gov_test: %s\n", bad ? "FAIL" : "ok");
    return bad != 0;
}
