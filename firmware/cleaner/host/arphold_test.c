/* SPDX-License-Identifier: GPL-3.0-only */
/* arphold_test: 1.19.15, ARP HOLD (patch byte B_ARP_HOLD = PB + 4, synth.c ped_release / ARP_HOLD_ON), on the host
 * engine.   arphold_test [-v]   (make arphold: built plain and with HYB_MULTI as the firmware's engine)
 * The rule as built is an ASSUMPTION (not measured on the reference): the arpeggiator's keys let go stay latched while
 * the arpeggiator and the byte are on; a key after ALL keys were let go starts a new set; a key while others are down
 * is added; the byte off / the arpeggiator off / a patch change / CC 120 / CC 123 end the latched keys. Checked here
 * by the notes the arpeggiator fires (its arp_note each block) over a window, and at the end of each "off" case: no
 * voice gated, the arpeggiator stopped, the output silent after the release. Two-part build: the same on part A while
 * part B (LAYER, the same keys, its byte off) stops at the release: per part. Exit 1 on a failed check. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "synth.h"
#include "../fm1/init_patch.h"

#define FS 46875.f
#define PB 128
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
static uint8_t P[256];

static void check(int ok, const char *what)
{
    if (!ok) { printf("FAIL %s\n", what); fails++; }
    else if (verbose) printf("  ok %s\n", what);
}

static void load(int hold)
{
    memcpy(P, INIT_PATCH, 256);
    P[PB + 1] = 1;                      /* the arpeggiator on (up), pattern 0 */
    P[PB + 4] = (uint8_t)hold;
    P[PB + 16] = 57;                    /* tempo 120 */
    sy_all_off(&S);
    sy_load_patch(&S, P);
#ifdef HYB_MULTI
    P[PB + 4] = 0;
    sy_all_off(&SB);
    sy_load_patch(&SB, P);              /* (part B: the same, its byte off) */
#endif
}

static void setup(void)
{
#ifdef HYB_MULTI
    memset(&M, 0, sizeof M);
    sy_multi_init(&M, &S, &SB, &SH, CH_A, CH_B, SAT_B, FS);
    M.mode = SY_M_LAYER;
#else
    memset(&S, 0, sizeof S);
    sy_init(&S, FS);
#endif
    S.opt = 0;
    load(1);
}

static void key(int on, int k)          /* a key to both parts (LAYER) */
{
    sy_midi(&S, on ? 0x90 : 0x80, (uint8_t)k, on ? 100 : 0);
#ifdef HYB_MULTI
    sy_midi(&SB, on ? 0x90 : 0x80, (uint8_t)k, on ? 100 : 0);
#endif
}

static uint8_t seen[128], seen_b[128];
static double peak;
static void run(double secs)            /* render; the notes each part's arpeggiator fires, the output's peak */
{
    int n = (int)(secs * FS / SY_BLOCK), b, k;
    memset(seen, 0, sizeof seen); memset(seen_b, 0, sizeof seen_b); peak = 0.;
    for (b = 0; b < n; b++) {
        RENDER();
        if (S.arp_note >= 0 && S.arp_note < 128) seen[S.arp_note] = 1;
#ifdef HYB_MULTI
        if (SB.arp_note >= 0 && SB.arp_note < 128) seen_b[SB.arp_note] = 1;
#endif
        for (k = 0; k < SY_BLOCK; k++) { if (fabs(L[k]) > peak) peak = fabs(L[k]); if (fabs(R[k]) > peak) peak = fabs(R[k]); }
    }
}

static int set_is(const uint8_t *s, const int *want, int nw)   /* the notes fired are exactly want (pitch classes
                                         * of one octave: the patch's octaves byte 0) */
{
    int k, i, n = 0;
    for (k = 0; k < 128; k++) if (s[k]) {
        for (i = 0; i < nw; i++) if (want[i] == k) break;
        if (i == nw) { if (verbose) printf("    note %d not wanted\n", k); return 0; }
        n++;
    }
    if (verbose) printf("    %d notes fired\n", n);
    return n == nw;
}

#ifndef SY_NV
#ifdef HYB_MULTI
#define SY_NV(s) ((s)->nv)
#else
#define SY_NV(s) SY_MAX_VOICES
#endif
#endif
static int gated(sy_synth *s)
{
    int i, g = 0;
    for (i = 0; i < SY_NV(s); i++) if (s->v[i].on && s->v[i].gate) g++;
    return g;
}

static void silent(const char *what)    /* the arpeggiator stopped, nothing gated, silent after the release */
{
    char t[160];
    run(0.6);
    snprintf(t, sizeof t, "%s: nothing gated, arpeggiator off (A gated %d, arp_on %d)", what, gated(&S), S.arp_on);
    check(gated(&S) == 0 && !S.arp_on && S.arp_n == 0, t);
    run(3.0);
    run(0.5);
    snprintf(t, sizeof t, "%s: silent (peak %.2g)", what, peak);
    check(peak < 1e-4, t);
#ifdef HYB_MULTI
    check(gated(&SB) == 0 && !SB.arp_on, "part B quiet");
#endif
}

int main(int argc, char **argv)
{
    static const int c1[] = {60, 64}, c2[] = {67}, c3[] = {67, 72}, c4[] = {72, 76}, c5[] = {60, 64, 67, 72, 76};
    verbose = argc > 1 && !strcmp(argv[1], "-v");
    setup();
    run(0.5);

    if (verbose) printf("== hold on: a chord, let go, the arpeggio plays on\n");
    key(1, 60); key(1, 64); run(1.0);
    check(set_is(seen, c1, 2), "keys down: 60 64 fired");
    key(0, 60); key(0, 64); run(0.3); run(2.0);
    check(set_is(seen, c1, 2), "let go: 60 64 still fired");
#ifdef HYB_MULTI
    check(!SB.arp_on && gated(&SB) == 0, "part B (its byte off) stopped at the release");
#endif
    if (verbose) printf("== a key after all were let go: a new set\n");
    key(1, 67); run(0.2); run(1.0);
    check(set_is(seen, c2, 1), "new key: 67 alone");
    if (verbose) printf("== a key while another is down: added\n");
    key(1, 72); run(0.2); run(1.0);
    check(set_is(seen, c3, 2), "added: 67 72");
    key(0, 67); key(0, 72); run(0.2); run(1.5);
    check(set_is(seen, c3, 2), "let go: 67 72 latched");
    if (verbose) printf("== the same key again after all let go: itself alone\n");
    key(1, 72); key(0, 72); run(0.2); run(1.0);
    check(set_is(seen, (const int[]){72}, 1), "72 again: 72 alone");
    key(1, 72); key(1, 76); key(0, 72); key(0, 76); run(0.2); run(1.0);
    check(set_is(seen, c4, 2), "72 76 struck together: a new set");

    if (verbose) printf("== sustain pedal under HOLD: keys added (to the latched 72 76 too: the pedal counts as keys held), pedal up keeps them\n");
    sy_midi(&S, 0xB0, 64, 127);
    key(1, 60); key(0, 60); key(1, 64); key(0, 64); key(1, 67); key(0, 67); run(0.2); run(2.0);
    check(set_is(seen, c5, 5), "pedal: 60 64 67 added to 72 76");
    sy_midi(&S, 0xB0, 64, 0); run(0.2); run(2.0);
    check(set_is(seen, c5, 5), "pedal up: 60 64 67 72 76 latched");
    key(1, 72); key(0, 72); run(0.2); run(1.0);
    check(set_is(seen, (const int[]){72}, 1), "after pedal up, a key: 72 alone");

    if (verbose) printf("== HOLD off: the latched keys go\n");
    sy_set_param(&S, PB + 4, 0);
    silent("hold off");
    if (verbose) printf("== HOLD off with a key down: it plays on, ends at its release\n");
    sy_set_param(&S, PB + 4, 1);
    key(1, 60); key(0, 60); key(1, 64); run(0.2);
    sy_set_param(&S, PB + 4, 0); run(0.2); run(1.0);
    check(set_is(seen, (const int[]){64}, 1), "hold off, 64 down: 64 alone");
    key(0, 64);
    silent("hold off, key up");

    if (verbose) printf("== the arpeggiator off: the latched keys go\n");
    sy_set_param(&S, PB + 4, 1);
    key(1, 60); key(1, 64); key(0, 60); key(0, 64); run(1.0);
    sy_set_param(&S, PB + 1, 0);
    silent("arp off");
    sy_set_param(&S, PB + 1, 1);

    if (verbose) printf("== a patch change\n");
    key(1, 60); key(0, 60); run(1.0);
    check(set_is(seen, (const int[]){60}, 1), "latched before the change");
    load(1);
    silent("patch change");

    if (verbose) printf("== CC 123, CC 120 (PANIC)\n");
    key(1, 60); key(0, 60); run(1.0);
    sy_midi(&S, 0xB0, 123, 0);
    silent("CC 123");
    key(1, 62); key(0, 62); run(1.0);
    sy_midi(&S, 0xB0, 120, 0);
    silent("CC 120");

    if (verbose) printf("== pedal down, HOLD off: pedal up still ends the keys (as 1.19.14)\n");
    sy_set_param(&S, PB + 4, 0);
    sy_midi(&S, 0xB0, 64, 127);
    key(1, 60); key(0, 60); run(1.0);
    check(set_is(seen, (const int[]){60}, 1), "pedal holds 60");
    sy_midi(&S, 0xB0, 64, 0);
    silent("pedal up, hold off");
    if (verbose) printf("== HOLD on under the pedal, HOLD off, pedal up\n");
    sy_set_param(&S, PB + 4, 1);
    sy_midi(&S, 0xB0, 64, 127);
    key(1, 60); key(0, 60); run(0.5);
    sy_set_param(&S, PB + 4, 0); run(0.5);
    check(set_is(seen, (const int[]){60}, 1), "pedal still holds 60");
    sy_midi(&S, 0xB0, 64, 0);
    silent("hold off under the pedal, pedal up");
    if (verbose) printf("== arp off under the pedal with HOLD: plain notes until pedal up\n");
    sy_set_param(&S, PB + 4, 1);
    sy_midi(&S, 0xB0, 64, 127);
    key(1, 60); key(0, 60); run(0.5);
    sy_set_param(&S, PB + 1, 0); run(0.5);
    check(gated(&S) == 1, "arp off: 60 a plain note under the pedal");
    sy_midi(&S, 0xB0, 64, 0);
    silent("arp off under the pedal, pedal up");

    printf("%s arphold_test%s\n", fails ? "FAIL" : "  ok",
#ifdef HYB_MULTI
           " (two parts)"
#else
           ""
#endif
    );
    return fails != 0;
}
