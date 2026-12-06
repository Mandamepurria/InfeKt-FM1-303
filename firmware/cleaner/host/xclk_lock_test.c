/* SPDX-License-Identifier: GPL-3.0-only */
/* xclk_lock_test: 1.19.14, the patch arpeggiator under an external MIDI clock (synth.c arp_cph, arp_step: locked to
 * the ticks' place; sy_xclk_tick: the tempo estimate that always recovers), on the host engine.
 *   xclk_lock_test [-v] [-u]   (make xclk: built plain and with HYB_MULTI; -u: CLK LOCK off, sy_xclk_ul 1)
 * Built with -DXLK_OLD against an older engine (no sy_xclk_ul), for the before / after table.
 * Each case: START, then ticks sent at ideal times (the clock's tempo over time), delivered as the case says (jitter,
 * lost ticks, Bluetooth-like connection events that deliver every tick waiting at once, holds), taken at the start of
 * the block after they arrive (as on the FM-1, S.opt 0). A key is held from the first tick (the beat's 1) on; the
 * arpeggiator plays eighths (the init patch's clock byte, 12 ticks a step). Measured: each step's block against the
 * nearest step of the clock's grid (the ideal times of ticks 1, 13, 25, .. after START; CONTINUE goes on counting):
 * the phase error (ms; a constant part is the tick's way into the engine and the block), its mean over the first and
 * the last 10 s of the case (the drift), its spread, the steps' intervals' spread in steady stretches, and after a
 * tempo change the time until the engine's tempo is within 2 % of the clock's for good (beats of the new tempo) and
 * until the phase error is back within 6 ms of its steady value for good. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "synth.h"
#include "../fm1/init_patch.h"

#define FS 46875.
static sy_synth S;
#ifdef HYB_MULTI
static sy_synth SB;
static sy_shared_t SH;
static float CH_A[2][2048], CH_B[2][2048], SAT_B[512 + 1];
static sy_multi_t M;
#define RENDER() sy_multi_render(&M, L, R, 0, 0)
#else
#define RENDER() sy_render(&S, L, R, 0, 0)
#endif
static float L[SY_BLOCK], R[SY_BLOCK];
static int verbose, unlock, fails, only = -1;

static void setup(void)
{
    uint8_t p[256];
    memcpy(p, INIT_PATCH, 256);
    p[128 + 1] = 1;                     /* the arpeggiator on (up), pattern 0, the init patch's clock (eighths) */
    p[128 + 16] = 57;                   /* the patch's tempo 120 */
#ifdef HYB_MULTI
    memset(&M, 0, sizeof M);
    sy_multi_init(&M, &S, &SB, &SH, CH_A, CH_B, SAT_B, (float)FS);
    S.channel = 0;
    sy_load_patch(&SB, p);
#else
    memset(&S, 0, sizeof S);
    sy_init(&S, (float)FS);
#endif
    S.opt = 0;
    sy_load_patch(&S, p);
#ifndef XLK_OLD
    sy_xclk_ul = (uint8_t)unlock;
#endif
}

/* a case: the tempo as segments (from t0 on: bpm0 .. bpm1 linearly over dur s, then bpm1), delivery */
typedef struct {
    const char *name;
    double secs;
    double seg[4][3];                   /* t0 (s), bpm at t0, ramp to (bpm) over the next segment: {t0, bpm_start, bpm_end} */
    int nseg;
    double jit_ms, lost;                /* +- uniform jitter, a share of ticks lost */
    double ce_ms;                       /* Bluetooth-like: delivered at the next connection event (0 none) */
    double hold_at[2], hold_ms[2];      /* holds: nothing delivered from t for ms, then all at once */
    int ss;                             /* 1: STOP / START and STOP / CONTINUE */
    double ch[3];                       /* times of tempo changes to measure the recovery after (0 none) */
} xc_t;

static double tempo_at(const xc_t *c, double t)
{
    int i;
    for (i = c->nseg - 1; i > 0 && t < c->seg[i][0]; i--)
        continue;
    {
        const double t0 = c->seg[i][0], t1 = i + 1 < c->nseg ? c->seg[i + 1][0] : c->secs;
        return c->seg[i][1] + (c->seg[i][2] - c->seg[i][1]) * (t1 > t0 ? (t - t0) / (t1 - t0) : 0.);
    }
}

enum { EV_TICK, EV_START, EV_STOP, EV_CONT };
typedef struct { double at, ideal; int ty, k; } ev_t;   /* delivered at (frames), its ideal time, type, tick index */
#define NMAX 60000
static ev_t ev[NMAX];
static double grid[NMAX];               /* the ideal times of the grid's steps (frames) */
static int nev, ngrid;
static double urand(void) { return (double)rand() / ((double)RAND_MAX + 1.); }
static int evcmp(const void *a, const void *b)
{
    const ev_t *x = a, *y = b;
    return x->at < y->at ? -1 : x->at > y->at ? 1 : x->ideal < y->ideal ? -1 : x->ideal > y->ideal;
}

static void make(const xc_t *c)
{
    double t = 0.01, ph = 0.;             /* the first tick 10 ms after START */
    int k = 0, h;
    nev = ngrid = 0;
    ev[nev++] = (ev_t){0., 0., EV_START, 0};
    while (t < c->secs && nev < NMAX - 4) {
        double x;
        if (c->ss) {                    /* STOP at 20 s, START at 22 s; STOP at 40 s, CONTINUE at 41 s */
            if (t >= 20. && t < 22.) { ev[nev++] = (ev_t){20. * FS, 20. * FS, EV_STOP, 0}; ev[nev++] = (ev_t){22. * FS, 22. * FS, EV_START, 0}; t = 22.01; k = 0; }
            if (t >= 40. && t < 41.) { ev[nev++] = (ev_t){40. * FS, 40. * FS, EV_STOP, 0}; ev[nev++] = (ev_t){41. * FS, 41. * FS, EV_CONT, 0}; t = 41.01; }
        }
        k++;
        if ((k - 1) % 12 == 0) grid[ngrid++] = t * FS;
        x = t;
        if (!(c->lost > 0. && urand() < c->lost)) {
            if (c->jit_ms > 0.) x += (urand() * 2. - 1.) * c->jit_ms * 1e-3;
            for (h = 0; h < 2; h++)
                if (c->hold_ms[h] > 0. && x >= c->hold_at[h] && x < c->hold_at[h] + c->hold_ms[h] * 1e-3)
                    x = c->hold_at[h] + c->hold_ms[h] * 1e-3;
            if (c->ce_ms > 0.) x = ceil(x / (c->ce_ms * 1e-3)) * (c->ce_ms * 1e-3);
            ev[nev++] = (ev_t){x * FS, t * FS, EV_TICK, k};
        }
        ph = 60. / (24. * tempo_at(c, t));
        t += ph;
    }
    qsort(ev, (size_t)nev, sizeof *ev, evcmp);
}

static double near_grid(double f)       /* the fire's error against the nearest grid step (frames) */
{
    int lo = 0, hi = ngrid - 1;
    while (hi - lo > 1) { const int m = (lo + hi) / 2; if (grid[m] <= f) lo = m; else hi = m; }
    return fabs(f - grid[lo]) < fabs(f - grid[hi]) ? f - grid[lo] : f - grid[hi];
}

typedef struct { double t, e; } fire_t;
static fire_t fr[20000];

static void run(const xc_t *c)
{
    const int nb = (int)(c->secs * FS / SY_BLOCK);
    int i = 0, blk, nf = 0, k, n1 = 0, n2 = 0, ni = 0;
    double m1 = 0., m2 = 0., s1 = 0., s2 = 0., si1 = 0., si2 = 0., emax = 0., settle = 3.;
    double tok[3] = {-1., -1., -1.}, pok[3] = {-1., -1., -1.};
    float arp_t_last = 0.f;
    int keyed = 0, kk = 0;
    srand(7);
    make(c);
    setup();
    for (blk = 0; blk < nb; blk++) {
        const double b0 = (double)blk * SY_BLOCK, tsec = b0 / FS;
        while (i < nev && ev[i].at < b0) {
            static const uint8_t ST[4] = {0xF8, 0xFA, 0xFC, 0xFB};
            sy_midi(&S, ST[ev[i].ty], 0, 0);
            if (ev[i].ty == EV_TICK) kk = ev[i].k;
            if (ev[i].ty == EV_TICK && !keyed) { sy_midi(&S, 0x90, 60, 100); keyed = 1; }
            i++;
        }
        RENDER();
        {   /* the tempo's recovery after each change: the last block it was more than 2 % off */
            const double want = tempo_at(c, tsec), err = fabs((double)S.bpm_now - want) / want;
            for (k = 0; k < 3; k++) if (c->ch[k] > 0. && tsec >= c->ch[k] && tsec < c->ch[k] + 10. && err > (c->ce_ms >= 30. ? 0.07 : 0.02)) tok[k] = tsec;
            if (verbose > 1 && blk % 92 == 0) printf("    t %7.2f  bpm %7.2f  want %7.2f  ticks %u (true %d) pw %.1f\n", tsec, (double)S.bpm_now, want, (unsigned)S.xclk_ticks, kk, (double)S.xclk_pw);
        }
        if (S.arp_t < arp_t_last) {     /* a step fired in this block */
            const double e = near_grid(b0) * 1000. / FS;
            fr[nf].t = tsec; fr[nf].e = e;
            if (nf && tsec > settle && fr[nf - 1].t > settle) {
                int quiet = 1;
                const double d = (tsec - fr[nf - 1].t) * 1000.;
                for (k = 0; k < 3; k++) if (c->ch[k] > 0. && tsec > c->ch[k] - 0.5 && tsec < c->ch[k] + 12.) quiet = 0;
                if (c->nseg > 1 && c->seg[1][1] != c->seg[1][2]) quiet = 0;   /* (a ramp: no steady stretch) */
                if (c->ss && ((tsec > 19.5 && tsec < 26.) || (tsec > 39.5 && tsec < 45.))) quiet = 0;
                if (quiet && d < 400. && d > 100.) {
                    const double want = 60000. / (2. * tempo_at(c, tsec));
                    si1 += d - want; si2 += (d - want) * (d - want); ni++;
                }
            }
            if (nf < 19999) nf++;
        }
        arp_t_last = S.arp_t;
    }
    /* the phase error: its steady value (the last 10 s), the drift (first 10 s after settling against the last) */
    for (k = 0; k < nf; k++) {
        if (fr[k].t > settle && fr[k].t < settle + 10.) { m1 += fr[k].e; n1++; }
        if (fr[k].t > c->secs - 10.) { m2 += fr[k].e; n2++; s1 += fr[k].e; s2 += fr[k].e * fr[k].e; }
    }
    m1 = n1 ? m1 / n1 : 0.; m2 = n2 ? m2 / n2 : 0.;
    {
        const double sd = n2 > 1 ? sqrt(fabs(s2 / n2 - m2 * m2)) : 0., isd = ni > 1 ? sqrt(fabs(si2 / ni - (si1 / ni) * (si1 / ni))) : 0.;
        for (k = 0; k < nf; k++) if (fr[k].t > settle && fabs(fr[k].e - m2) > emax) {
            int skip = 0, j;
            for (j = 0; j < 3; j++) if (c->ch[j] > 0. && fr[k].t > c->ch[j] - 0.5 && fr[k].t < c->ch[j] + 12.) skip = 1;
            if (c->ss && ((fr[k].t > 19.5 && fr[k].t < 26.) || (fr[k].t > 39.5 && fr[k].t < 45.))) skip = 1;
            if (c->nseg > 1 && c->seg[1][1] != c->seg[1][2]) skip = 0;
            if (!skip) emax = fabs(fr[k].e - m2);
        }
        for (k = 0; k < 3; k++) if (c->ch[k] > 0.) {   /* the phase back within 6 ms of its steady value for good */
            int j;
            pok[k] = c->ch[k];
            for (j = 0; j < nf; j++)
                if (fr[j].t >= c->ch[k] && fr[j].t < c->ch[k] + 10. && fabs(fr[j].e - m2) > 6.)
                    pok[k] = fr[j].t;
        }
        printf("%-22s steps %4d  phase %+7.2f ms -> %+7.2f (drift %+7.2f)  spread %5.2f  max dev %6.2f  interval sd %5.2f ms",
               c->name, nf, m1, m2, m2 - m1, sd, emax, isd);
        for (k = 0; k < 3; k++) if (c->ch[k] > 0.) {
            const double nb_ = tempo_at(c, c->ch[k] + 0.01) / 60.;
            printf("  [%.0fs: tempo %.2f beats, phase %.2f beats]", c->ch[k], tok[k] < 0. ? 0. : (tok[k] - c->ch[k]) * nb_,
                   (pok[k] - c->ch[k]) * nb_);
        }
        printf("\n");
        if (verbose) for (k = 0; k < nf; k += nf / 30 + 1) printf("    t %7.2f s  e %+8.2f ms\n", fr[k].t, fr[k].e);
#ifndef XLK_OLD
        if (!unlock && c->lost < 0.1) {   /* (15 % lost: reported, not checked) */
            if (fabs(m2 - m1) > (c->ce_ms >= 30. ? 8. : 3.)) { printf("FAIL %s: drift %.2f ms\n", c->name, m2 - m1); fails++; }
            if (sd > (c->ce_ms >= 30. ? 6. : 4.)) { printf("FAIL %s: phase spread %.2f ms\n", c->name, sd); fails++; }
            for (k = 0; k < 3; k++) if (c->ch[k] > 0.) {
                const double nb_ = tempo_at(c, c->ch[k] + 0.01) / 60.;
                if (tok[k] >= 0. && (tok[k] - c->ch[k]) * nb_ > 3.) { printf("FAIL %s: tempo back after %.2f beats\n", c->name, (tok[k] - c->ch[k]) * nb_); fails++; }
                if ((pok[k] - c->ch[k]) * nb_ > 16.) { printf("FAIL %s: phase back after %.2f beats\n", c->name, (pok[k] - c->ch[k]) * nb_); fails++; }
            }
        }
#endif
    }
}

int main(int argc, char **argv)
{
    static const xc_t C[] = {
        {"a steady 120, 300 s", 300., {{0, 120, 120}}, 1, 0, 0, 0, {0}, {0}, 0, {0}},
        {"b 120>100>133", 60., {{0, 120, 120}, {20, 100, 100}, {40, 133, 133}}, 3, 0, 0, 0, {0}, {0}, 0, {20, 40}},
        {"c ramp 100>140 30 s", 60., {{0, 100, 100}, {15, 100, 140}, {45, 140, 140}}, 3, 0, 0, 0, {0}, {0}, 0, {0}},
        {"d jitter +-3 ms", 60., {{0, 120, 120}}, 1, 3., 0, 0, {0}, {0}, 0, {0}},
        {"e 3 % lost", 60., {{0, 120, 120}}, 1, 0, 0.03, 0, {0}, {0}, 0, {0}},
        {"e' 15 % lost", 60., {{0, 120, 120}}, 1, 0, 0.15, 0, {0}, {0}, 0, {0}},
        {"f STOP/START/CONT", 60., {{0, 120, 120}}, 1, 0, 0, 0, {0}, {0}, 1, {22.01, 41.01}},
        {"g 174>100", 40., {{0, 174, 174}, {20, 100, 100}}, 2, 0, 0, 0, {0}, {0}, 0, {20}},
        {"g 160>80", 40., {{0, 160, 160}, {20, 80, 80}}, 2, 0, 0, 0, {0}, {0}, 0, {20}},
        {"g 140>90", 40., {{0, 140, 140}, {20, 90, 90}}, 2, 0, 0, 0, {0}, {0}, 0, {20}},
        {"h 174>100 ce 7.5", 40., {{0, 174, 174}, {20, 100, 100}}, 2, 0, 0, 7.5, {0}, {0}, 0, {20}},
        {"h 174>100 ce 15", 40., {{0, 174, 174}, {20, 100, 100}}, 2, 0, 0, 15., {0}, {0}, 0, {20}},
        {"h 174>100 ce 30", 40., {{0, 174, 174}, {20, 100, 100}}, 2, 0, 0, 30., {0}, {0}, 0, {20}},
        {"h 140>90 ce 7.5", 40., {{0, 140, 140}, {20, 90, 90}}, 2, 0, 0, 7.5, {0}, {0}, 0, {20}},
        {"h 140>90 ce 15", 40., {{0, 140, 140}, {20, 90, 90}}, 2, 0, 0, 15., {0}, {0}, 0, {20}},
        {"h 140>90 ce 30", 40., {{0, 140, 140}, {20, 90, 90}}, 2, 0, 0, 30., {0}, {0}, 0, {20}},
        {"i holds 250/500 ms", 60., {{0, 120, 120}}, 1, 0, 0, 0, {20., 40.}, {250., 500.}, 0, {20.25, 40.5}},
        {"i holds, ce 15", 60., {{0, 120, 120}}, 1, 0, 0, 15., {20., 40.}, {250., 500.}, 0, {20.25, 40.5}},
    };
    unsigned k;
    for (k = 1; k < (unsigned)argc; k++) {
        if (!strcmp(argv[k], "-v")) verbose++;
        if (argv[k][0] >= '0' && argv[k][0] <= '9') only = atoi(argv[k]);
        if (!strcmp(argv[k], "-u")) unlock = 1;
    }
    for (k = 0; k < sizeof C / sizeof *C; k++) if (only < 0 || (int)k == only) run(&C[k]);
#ifndef XLK_OLD
    if (!unlock) printf("%s\n", fails ? "xclk_lock_test: FAILED" : "xclk_lock_test: ok");
#endif
    return fails != 0;
}
