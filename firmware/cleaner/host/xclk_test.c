/* SPDX-License-Identifier: GPL-3.0-only */
/* xclk_test: 1.19.10, the external MIDI clock's tempo over whole windows of ticks (synth.c sy_xclk_tick, tempo_bpm,
 * arp_bpm; sy_fx.c fx_vals: the delay's own tempo dl_bpm), on the host engine.
 *   xclk_test [-v]        (make xclk: built plain and with HYB_MULTI as the firmware's engine)
 * Each case sends START and then clock ticks (0xF8) at given times; as on the FM-1 a tick is taken at the start of the
 * block after it arrives (S.opt 0: no queue latency), so its spacing as the engine sees it is quantised to 128-frame
 * blocks. Cases: even ticks at 120 BPM, +-1 ms jitter, bunches (every 12th tick 0.95 of a period late: two ticks in
 * one block), 133 BPM, a lost tick, bursts (Bluetooth: each tick sent at the next 7.5 ms connection event), a tempo
 * change 120 -> 140. Measured from the second second on: the engine's tempo (bpm_now) against the clock's, the
 * delay's tempo changes a second (dl_bpm), the arpeggiator's step intervals (a held note, the patch's quarter steps:
 * the spread of the blocks its steps fire in, ms); beside them the per-tick estimate before 1.19.10 (the ticks'
 * spacing smoothed 3:1, which the delay time followed), computed here from the same ticks for comparison. Checks:
 * tempo within 0.6 % (a window's reading is quantised to a block: 128 frames in ~21,000), no delay tempo change once
 * settled, the arpeggiator's steps' spread below 2 ms (a block's quantisation alone: ~0.8 ms); a lost tick keeps the
 * tempo; the tempo change reaches the delay in 1 .. 3 steps (the first window after it taken whole, a later one
 * more than 1 % off it again). Exit 1 on a failed check. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "synth.h"
#include "../fm1/init_patch.h"

#define FS 46875.f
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
static int verbose, fails;

static void check(int ok, const char *what, double a, double b)
{
    if (!ok) { printf("FAIL %s (%g %g)\n", what, a, b); fails++; }
    else if (verbose) printf("  ok %s (%g %g)\n", what, a, b);
}

static void setup(void)
{
    uint8_t p[256];
    memcpy(p, INIT_PATCH, 256);
    p[128 + 1] = 1;                     /* the arpeggiator on (up), pattern 0, 1/16 (its clock byte as the patch has it) */
    p[128 + 16] = 57;                   /* the patch's tempo 120 */
#ifdef HYB_MULTI
    memset(&M, 0, sizeof M);
    sy_multi_init(&M, &S, &SB, &SH, CH_A, CH_B, SAT_B, FS);
    S.channel = 0;
    sy_load_patch(&SB, p);
#else
    memset(&S, 0, sizeof S);
    sy_init(&S, FS);
#endif
    S.opt = 0;
    sy_load_patch(&S, p);
}

typedef struct { const char *name; double bpm, jit; int bunch, burst, lost, change; } xcase_t;

static double urand(void) { return (double)rand() / ((double)RAND_MAX + 1.); }

/* the case's tick times (frames from START), n of them */
static int ticks(const xcase_t *c, double *t, int nmax, double secs)
{
    int n = 0, k = 0;
    double per = 60. * FS / (24. * c->bpm), at = 0.;
    while (n < nmax) {
        double x;
        if (c->change && at > 4. * FS) per = 60. * FS / (24. * 140.);
        at += per;
        if (at > secs * FS) break;
        k++;
        if (c->lost && k == c->lost) continue;          /* (that tick never arrives) */
        x = at;
        if (c->jit > 0.) x += (urand() * 2. - 1.) * c->jit * FS * 1e-3;
        if (c->bunch && k % c->bunch == 0) x += 0.95 * per;   /* (late: with the next one in a block) */
        if (c->burst) x = ceil(x / (7.5e-3 * FS)) * (7.5e-3 * FS);   /* (the next connection event) */
        t[n++] = x;
    }
    return n;
}

/* a change of the delay's tempo: any (with XCLK_DL_GLIDE, the default since 1.19.58 as in sy_int.h, its slow one-pole
 * moves it a little each block: a jump is then a step of more than 0.1 %; -DXCLK_DL_GLIDE=0: the rule up to 1.19.57) */
#if !defined(XCLK_DL_GLIDE) || XCLK_DL_GLIDE
#define DL_JUMP(a, b) (fabs((double)(a) - (b)) > 1e-3 * (b))
#else
#define DL_JUMP(a, b) ((double)(a) != (b))
#endif

static int dcmp(const void *a, const void *b) { double x = *(const double *)a, y = *(const double *)b; return x < y ? -1 : x > y; }

static void run(const xcase_t *c)
{
    static double t[4000];
    const double secs = c->change ? 8. : 6.;
    int n, i = 0, blk, nb = (int)(secs * FS / SY_BLOCK), dch = 0, och = 0, steps = 0, settled;
    double maxerr = 0., ldl = 0., per_o = 0., fr_o = -1e9, bpm_o = 0., lastb_o = 0., last_fire = -1., s1 = 0., s2 = 0.;
    float arp_t_last = 0.f;
    srand(1);
    n = ticks(c, t, 4000, secs);
    qsort(t, (size_t)n, sizeof *t, dcmp);
    setup();
    sy_midi(&S, 0xFA, 0, 0);
    sy_midi(&S, 0x90, 60, 100);
    for (blk = 0; blk < nb; blk++) {
        const double b0 = (double)blk * SY_BLOCK;
        double want = 60. * FS / (24. * c->bpm);
        while (i < n && t[i] < b0) {    /* (the ticks arrived during the last block: taken at this one's start) */
            sy_midi(&S, 0xF8, 0, 0);
            if (fr_o > 0. && fr_o < FS) per_o = per_o > 0. ? 0.75 * per_o + 0.25 * fr_o : fr_o;   /* (before 1.19.10) */
            fr_o = 0.;
            i++;
        }
        RENDER();
        fr_o += SY_BLOCK;
        if (c->change && b0 > 4. * FS) want = 60. * FS / (24. * 140.);
        settled = b0 > 2. * FS && !(c->change && b0 > 4. * FS && b0 < 5. * FS);
        if (c->change && b0 > 2. * FS && DL_JUMP(S.dl_bpm, ldl)) dch += 100;   /* (the change case: every change counted) */
        if (settled) {
            const double e = fabs((double)S.bpm_now - 60. * FS / (24. * want)) / (60. * FS / (24. * want));
            if (e > maxerr) maxerr = e;
            if (DL_JUMP(S.dl_bpm, ldl)) dch++;
            bpm_o = per_o > 0. ? 60. * FS / (24. * per_o) : 0.;
            if (bpm_o != lastb_o) och++;
        }
        ldl = S.dl_bpm;
        lastb_o = per_o > 0. ? 60. * FS / (24. * per_o) : 0.;
        if (S.arp_t < arp_t_last) {     /* (a step fired in this block: its time counted back) */
            const double now = b0;
            if (settled && last_fire >= 0. && !c->change) {
                const double d = (now - last_fire) * 1000. / FS;
                s1 += d; s2 += d * d; steps++;
            }
            last_fire = now;
        }
        arp_t_last = S.arp_t;
    }
    {
        const double secs_m = secs - 2. - (c->change ? 1. : 0.), mean = steps ? s1 / steps : 0.,
                     sd = steps > 1 ? sqrt(fabs(s2 / steps - mean * mean)) : 0.;
        printf("%-14s bpm err max %.3f %%  delay changes %.2f/s (before 1.19.10: %.1f/s)  arp steps %d, %.2f ms +- %.2f\n",
               c->name, 100. * maxerr, (dch % 100) / secs_m, och / secs_m, steps, mean, sd);
        if (c->change) printf("%-14s the delay's tempo changed %d times from the second second on\n", "", dch / 100);
        check(maxerr < 0.006, c->name, 100. * maxerr, 0.6);
        if (!c->change) {
            check(dch == 0, "no delay tempo change once settled", dch, 0);
            check(steps > 10 && sd < 2., "arp step spread below 2 ms", sd, steps);
        } else check(dch / 100 >= 1 && dch / 100 <= 3, "the tempo change reaches the delay (1 .. 3 steps)", dch / 100, 3);
    }
}

int main(int argc, char **argv)
{
    static const xcase_t C[] = {
        {"even 120", 120., 0., 0, 0, 0, 0},
        {"jitter 1ms", 120., 1., 0, 0, 0, 0},
        {"bunches", 120., 0., 12, 0, 0, 0},
        {"133 BPM", 133., 0., 0, 0, 0, 0},
        {"lost tick", 120., 0., 0, 0, 100, 0},
        {"bursts 7.5ms", 120., 0., 0, 1, 0, 0},
        {"120 -> 140", 120., 0., 0, 0, 0, 1},
    };
    unsigned k;
    verbose = argc > 1 && !strcmp(argv[1], "-v");
    for (k = 0; k < sizeof C / sizeof *C; k++) run(&C[k]);
    printf("%s\n", fails ? "xclk_test: FAILED" : "xclk_test: ok");
    return fails != 0;
}
