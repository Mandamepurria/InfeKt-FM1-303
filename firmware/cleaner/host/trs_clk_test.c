/* SPDX-License-Identifier: GPL-3.0-only */
/* trs_clk_test: 1.19.13, a MIDI clock on the TRS jack read by the UART's count (1.19.8 .. 1.19.12) and by the ring's
 * content (1.19.13, fm1-base device/midi_uart.c), and what the patch's arpeggiator makes of the ticks (host engine,
 * the firmware's two-part build).
 *   trs_clk_test [-v]        (make trsclk)
 * The line: a clock at 120 BPM (a byte every 20.83 ms), with active sensing (0xFE every 300 ms) beside it as many
 * sources send. Each byte lands in the ring 0.32 ms after it starts (31250 baud), the UART's time-out event 0.33 ms
 * later. The poll runs once per 128-frame block (the TIMER5 poll waits for the render; a block is 2.73 ms) at a random
 * point in it, and its ticks reach the engine at the next block's start (app_render reads the queue there). The count
 * (HRXCNT latched at an event) misses the newest byte with probability P (it is counted at the next latch instead),
 * as seen on FM-1s (a message's last byte held until the next message). Count reader: the poll takes the counted bytes;
 * content reader: every byte landed. Measured over 30 s from the third second: the arpeggiator's step intervals (a held
 * note, quarter steps: 250 ms), their spread and extremes, the engine's tempo at the end. Checks: the content reader
 * is as even as a perfect line (spread below 2 ms, tempo within 0.6 %) for every P. Exit 1 on a failed check. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "synth.h"
#include "../fm1/init_patch.h"

#define FS 46875.
static sy_synth S, SB;
static sy_shared_t SH;
static float CH_A[2][2048], CH_B[2][2048], SAT_B[512 + 1];
static sy_multi_t M;
static float L[SY_BLOCK], R[SY_BLOCK];
static int fails, verbose;

static double urand(void) { return (double)rand() / ((double)RAND_MAX + 1.); }

static void setup(void)
{
    uint8_t p[256];
    memcpy(p, INIT_PATCH, 256);
    p[128 + 1] = 1;                     /* the arpeggiator on (up) */
    p[128 + 16] = 57;                   /* the patch's tempo 120 */
    memset(&M, 0, sizeof M);
    sy_multi_init(&M, &S, &SB, &SH, CH_A, CH_B, SAT_B, (float)FS);
    S.channel = 0;
    sy_load_patch(&SB, p);
    S.opt = 0;
    sy_load_patch(&S, p);
}

#define NB 4000
static double bt[NB];                   /* the bytes' landing times (frames) */
static uint8_t bv[NB];                  /* and their values */

static void run(double pmiss, int content, int fe, double *sd_o, double *bpm_o)
{
    const double secs = 30., tick = 60. * FS / (24. * 120.), byte = 10. / 31250. * FS, ot = 0.33e-3 * FS;
    int n = 0, k, blk, nb = (int)(secs * FS / SY_BLOCK), rd = 0, landed = 0, latched = 0, held = 0, steps = 0, pend = 0;
    double t, nfe = 0.3 * FS, last = -1., s1 = 0., s2 = 0., mn = 1e9, mx = 0.;
    float al = 0.f;
    srand(3);
    for (t = tick; t < secs * FS && n < NB; t += tick) {
        if (fe && nfe < t) { bt[n] = nfe + byte; bv[n++] = 0xFE; nfe += 0.3 * FS; }
        bt[n] = t + byte; bv[n++] = 0xF8;
    }
    setup();
    sy_midi(&S, 0x90, 60, 100);
    for (blk = 0; blk < nb; blk++) {
        const double b0 = (double)blk * SY_BLOCK, tp = b0 + urand() * SY_BLOCK;   /* this block's poll */
        for (k = 0; k < pend; k++) sy_midi(&S, 0xF8, 0, 0);   /* (the last poll's ticks, at this block's start) */
        pend = 0;
        while (landed < n && bt[landed] <= tp) landed++;
        if (content) {
            for (; rd < landed; rd++) pend += bv[rd] == 0xF8;
        } else if (landed > latched && bt[landed - 1] + ot <= tp) {   /* (an event: a byte landed, the line idle since) */
            int c = landed - latched + held;
            held = urand() < pmiss;     /* (the newest byte not in this count: it comes with the next one) */
            latched = landed;
            for (c -= held; c > 0; c--, rd++) pend += bv[rd] == 0xF8;
        }
        sy_multi_render(&M, L, R, 0, 0);
        if (S.arp_t < al) {
            if (b0 > 3. * FS && last >= 0.) {
                const double d = (b0 - last) * 1000. / FS;
                s1 += d; s2 += d * d; steps++;
                if (d < mn) mn = d;
                if (d > mx) mx = d;
            }
            last = b0;
        }
        al = S.arp_t;
    }
    {
        const double m = steps ? s1 / steps : 0., sd = steps > 1 ? sqrt(fabs(s2 / steps - m * m)) : 0.;
        printf("  %-7s P %.2f%s  steps %3d  %6.1f ms +- %5.1f  (%6.1f .. %6.1f)  tempo %6.1f BPM\n", content ? "content" : "count",
               pmiss, fe ? " +FE" : "    ", steps, m, sd, mn, mx, (double)S.bpm_now);
        *sd_o = sd;
        *bpm_o = S.bpm_now;
    }
}

int main(int argc, char **argv)
{
    static const double P[] = {0., 0.1, 0.3, 0.5};
    unsigned i;
    int fe;
    verbose = argc > 1 && !strcmp(argv[1], "-v");
    for (fe = 0; fe < 2; fe++)
        for (i = 0; i < sizeof P / sizeof *P; i++) {
            double sd, bpm;
            run(P[i], 0, fe, &sd, &bpm);
            run(P[i], 1, fe, &sd, &bpm);
            if (!(sd < 2. && fabs(bpm - 120.) < 0.72)) { printf("FAIL content reader P %.2f\n", P[i]); fails++; }
        }
    printf("%s\n", fails ? "trs_clk_test: FAILED" : "trs_clk_test: ok");
    return fails != 0;
}
