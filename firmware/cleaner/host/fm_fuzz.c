/* SPDX-License-Identifier: GPL-3.0-only */
/* fm_fuzz: the oscillators' FM paths and every matrix destination under extreme amounts, for the sanitizer builds
 * (make fmfuzz: ASan + UBSan with float-cast-overflow, the plain engine and the firmware's two-part one).
 *   fm_fuzz [-v] [-n RUNS] [-s SEED] [-b BLOCKS] [fam|dest|all|pw]
 * fam:  the FM bass family of the 1.19.53 crash report: a mono key mode (1-4; also poly), osc 1 and 2 sines, a high FM
 *       amount, the FM mode byte 0-127 (0-4 and the values the engine maps), a matrix slot with the filter envelope
 *       on the FM amount (16) or the envelope's FM amount (18) at an extreme amount of either sign, the filter open,
 *       the mix on osc 2, unison off; random FM-related bytes (LFO 2 -> FM, velocity -> FM, the noise colour, osc 2's
 *       pitch and detune, the envelope's times), legato note streams with any velocity and pitch.
 * dest: every matrix destination 0-127 (120-127: none) with each source class (bend, pressure, a CC, the envelopes,
 *       the LFOs, velocity, key, the random sources 27+) at the amounts 0, 1, 63, 65, 126, 127, two slots summed on one
 *       destination, over random oscillator and FM bytes; the LFO assigns at extreme amounts too.
 * pw:   (not in "all": an open finding of 1.19.53, cleaner/docs/v1.19.53.md) the tick path's pulse widths at their
 *       extremes: osc 1 and 2 pulses, no FM, no sync, the pulse width, LFO 1 -> PW, velocity -> PW and the matrix on
 *       the PW bytes at extreme amounts, low keys.
 * Every output sample must be finite and within +-64 (a NaN or a runaway in the voice path shows there); the sanitizers
 * report out-of-range indices, float->int conversions of values out of range, null reads. Exit 1 on a finding. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "synth.h"
#include "../fm1/init_patch.h"

static sy_synth S;
#ifdef HYB_MULTI
static sy_synth SB;
static sy_shared_t SH;
static float CH_A[2][2048], CH_B[2][2048], SAT_B[512 + 1];
static sy_multi_t M;
#define MIDI(st, d1, d2) sy_multi_midi(&M, st, d1, d2)
#define RENDER(l, r) sy_multi_render(&M, l, r, 0, 0)
#else
#define MIDI(st, d1, d2) sy_midi(&S, st, d1, d2)
#define RENDER(l, r) sy_render(&S, l, r, 0, 0)
#endif
#define PB 128

static uint32_t rs = 1;
static uint32_t rnd(void) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return rs; }
static int ri(int lo, int hi) { return lo + (int)(rnd() % (uint32_t)(hi - lo + 1)); }
static int pick(const int *a, int n) { return a[rnd() % (uint32_t)n]; }

static const int SLOT[9][3] = {{64, 65, 66}, {67, 68, 69}, {67, 70, 71}, {72, 73, 74}, {72, 75, 76}, {72, 77, 78},
                               {103, 104, 105}, {106, 107, 108}, {109, 110, 111}};
static const int AMT[] = {0, 1, 63, 65, 126, 127};
static int verbose, findings;
static float L[SY_BLOCK], R[SY_BLOCK];

static void init_engine(void)
{
#ifdef HYB_MULTI
    memset(&M, 0, sizeof M); memset(&S, 0, sizeof S); memset(&SB, 0, sizeof SB); memset(&SH, 0, sizeof SH);
    sy_multi_init(&M, &S, &SB, &SH, CH_A, CH_B, SAT_B, 46875.f);
    S.channel = 0;
#else
    memset(&S, 0, sizeof S);
    sy_init(&S, 46875.f);
#endif
}

static void fam_patch(uint8_t *p)
{
    static const int SRC_FE[] = {20, 20, 20, 19, 21, 22, 24, 27};
    int s = ri(0, 8);
    memcpy(p, INIT_PATCH, 256);
    p[94] = (uint8_t)pick((const int[]){0, 1, 2, 3, 4, 1, 2}, 7);     /* key mode: mono 1-4, also poly */
    p[17] = 0; p[19] = 0; p[22] = 0; p[24] = 0;                         /* osc 1 and 2 sines */
    p[27] = (uint8_t)ri(48, 127);                                       /* FM amount */
    p[PB + 34] = (uint8_t)(rnd() & 1 ? ri(0, 4) : ri(0, 127));          /* FM mode byte */
    p[40] = p[41] = 127; p[42] = (uint8_t)ri(0, 127);                   /* the filters open */
    p[33] = 127; p[34] = 0; p[37] = 0; p[38] = 0; p[97] = 0;            /* osc 2 alone, unison off */
    p[29] = (uint8_t)(rnd() & 1 ? 64 : ri(0, 127)); p[30] = (uint8_t)ri(0, 127);   /* FE -> pitch, FE -> FM */
    p[25] = (uint8_t)ri(28, 100); p[26] = (uint8_t)ri(0, 127);          /* osc 2 semitone, detune */
    p[54] = (uint8_t)ri(0, 127); p[55] = (uint8_t)ri(0, 127); p[56] = (uint8_t)ri(0, 127);
    p[57] = (uint8_t)ri(0, 127); p[58] = (uint8_t)ri(0, 127);           /* the filter envelope */
    p[39] = (uint8_t)ri(0, 127);                                        /* the noise colour (mode 3's low pass) */
    if (rnd() & 1) p[87] = (uint8_t)pick(AMT, 6);                       /* LFO 2 -> FM */
    if (rnd() & 1) p[PB + 50] = (uint8_t)pick(AMT, 6);                  /* velocity -> FM */
    if (rnd() & 1) p[28] = 1;                                           /* sync */
    p[PB + SLOT[s][0]] = (uint8_t)pick(SRC_FE, 8);
    p[PB + SLOT[s][1]] = (uint8_t)(rnd() & 1 ? 16 : 18);
    p[PB + SLOT[s][2]] = (uint8_t)pick(AMT, 6);
    if (rnd() & 1) {                                                    /* a second slot on an FM byte */
        s = (s + 1 + ri(0, 7)) % 9;
        p[PB + SLOT[s][0]] = (uint8_t)ri(1, 30);
        p[PB + SLOT[s][1]] = (uint8_t)pick((const int[]){16, 18, 53, 75, 91, 14, 15, 13, 11}, 9);
        p[PB + SLOT[s][2]] = (uint8_t)pick(AMT, 6);
    }
}

static void dest_patch(uint8_t *p, int dst)
{
    static const int SRC[] = {1, 2, 3, 10, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 31};
    int s = ri(0, 8), t;
    memcpy(p, INIT_PATCH, 256);
    p[94] = (uint8_t)ri(0, 4);
    p[17] = (uint8_t)ri(0, 127); p[22] = (uint8_t)ri(0, 127); p[19] = (uint8_t)ri(0, 70); p[24] = (uint8_t)ri(0, 70);
    p[27] = (uint8_t)ri(0, 127); p[PB + 34] = (uint8_t)ri(0, 12); p[30] = (uint8_t)ri(0, 127);
    p[33] = (uint8_t)ri(0, 127); p[36] = (uint8_t)ri(0, 127); p[37] = (uint8_t)ri(0, 127); p[38] = (uint8_t)ri(0, 127);
    p[39] = (uint8_t)ri(0, 127); p[28] = (uint8_t)(rnd() & 1); p[PB + 41] = (uint8_t)ri(0, 9);
    p[97] = (uint8_t)(rnd() % 4 ? 0 : ri(0, 3));
    p[PB + SLOT[s][0]] = (uint8_t)pick(SRC, 15);
    p[PB + SLOT[s][1]] = (uint8_t)dst;
    p[PB + SLOT[s][2]] = (uint8_t)pick(AMT, 6);
    if (rnd() & 1) {                                                    /* a second slot on the same destination */
        t = (s + 1 + ri(0, 7)) % 9;
        if (SLOT[t][0] != SLOT[s][0]) {
            p[PB + SLOT[t][0]] = (uint8_t)pick(SRC, 15);
            p[PB + SLOT[t][1]] = (uint8_t)dst;
            p[PB + SLOT[t][2]] = (uint8_t)pick(AMT, 6);
        }
    }
    if (rnd() % 3 == 0) { p[PB + 79] = (uint8_t)dst; p[PB + 80] = (uint8_t)pick(AMT, 6); }   /* LFO 1's assign */
    if (rnd() % 3 == 0) { p[PB + 81] = (uint8_t)dst; p[PB + 82] = (uint8_t)pick(AMT, 6); }   /* LFO 2's */
}

static void pw_patch(uint8_t *p)
{
    int s = ri(0, 8);
    memcpy(p, INIT_PATCH, 256);
    p[94] = (uint8_t)ri(0, 4);
    p[17] = (uint8_t)ri(64, 127); p[22] = (uint8_t)ri(64, 127);         /* shapes towards the pulse */
    p[18] = (uint8_t)pick(AMT, 6); p[23] = (uint8_t)pick(AMT, 6);       /* pulse widths */
    p[27] = 0; p[28] = 0; p[PB + 34] = 0;                               /* no FM, no sync: the tick path */
    p[76] = (uint8_t)pick(AMT, 6); p[PB + 49] = (uint8_t)pick(AMT, 6);  /* LFO 1 -> PW, velocity -> PW */
    p[67] = (uint8_t)ri(0, 127);
    p[PB + SLOT[s][0]] = (uint8_t)pick((const int[]){1, 3, 20, 21, 24, 27}, 6);
    p[PB + SLOT[s][1]] = (uint8_t)pick((const int[]){7, 12, 47, 74}, 4);
    p[PB + SLOT[s][2]] = (uint8_t)pick(AMT, 6);
}

/* a mono legato note stream with CCs, bend and pressure (the sources), checked block by block */
static int play(const uint8_t *p, int blocks, const char *what, int run)
{
    int held[8], nh = 0, b = 0, k;
    init_engine();
    sy_load_patch(&S, p);
    while (b < blocks) {
        int n = ri(12, 108), v = pick((const int[]){1, 40, 100, 127, 64}, 5), len;
        MIDI(0x90, (uint8_t)n, (uint8_t)v);
        if (nh < 8) held[nh++] = n;
        if (nh > 1 && rnd() % 3) { MIDI(0x80, (uint8_t)held[0], 0); memmove(held, held + 1, (size_t)--nh * sizeof *held); }
        if (rnd() % 4 == 0) MIDI(0xb0, (uint8_t)pick((const int[]){1, 2, 11, 64, 74}, 5), (uint8_t)pick(AMT, 6));
        if (rnd() % 6 == 0) MIDI(0xe0, 0, (uint8_t)pick((const int[]){0, 64, 127}, 3));
        if (rnd() % 6 == 0) MIDI(0xd0, (uint8_t)pick(AMT, 6), 0);
        len = pick((const int[]){1, 2, 7, 30, 120}, 5);
        for (; len-- > 0 && b < blocks; b++) {
            RENDER(L, R);
            for (k = 0; k < SY_BLOCK; k++)
                if (!(fabsf(L[k]) <= 64.f) || !(fabsf(R[k]) <= 64.f)) {
                    findings++;
                    printf("FINDING %s run %d block %d: sample %g %g\n", what, run, b, (double)L[k], (double)R[k]);
                    return 1;
                }
        }
        if (nh && rnd() % 5 == 0) { MIDI(0x80, (uint8_t)held[--nh], 0); }
    }
    while (nh) MIDI(0x80, (uint8_t)held[--nh], 0);
    for (k = 0; k < 40; k++) RENDER(L, R);
    return 0;
}

static void dump(const uint8_t *p, const char *what, int run)
{
    int i;
    printf("  %s run %d patch:", what, run);
    for (i = 0; i < 256; i++) printf("%s%d", i ? "," : " ", p[i]);
    printf("\n");
}

int main(int argc, char **argv)
{
    int runs = 200, blocks = 1500, i, d, fam = 1, dest = 1, pw = 0;
    uint32_t seed = 1;
    uint8_t p[256];
    for (i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-v")) verbose = 1;
        else if (!strcmp(argv[i], "-n") && i + 1 < argc) runs = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-s") && i + 1 < argc) seed = (uint32_t)strtoul(argv[++i], 0, 0);
        else if (!strcmp(argv[i], "-b") && i + 1 < argc) blocks = atoi(argv[++i]);
        else if (!strcmp(argv[i], "fam")) dest = 0;
        else if (!strcmp(argv[i], "dest")) fam = 0;
        else if (!strcmp(argv[i], "pw")) { fam = 0; dest = 0; pw = 1; }
        else if (strcmp(argv[i], "all")) { fprintf(stderr, "usage: fm_fuzz [-v] [-n RUNS] [-s SEED] [-b BLOCKS] [fam|dest|all|pw]\n"); return 2; }
    }
    rs = seed ? seed : 1;
    if (fam)
        for (i = 0; i < runs; i++) {
            fam_patch(p);
            if (play(p, blocks, "fam", i)) dump(p, "fam", i);
        }
    if (dest)
        for (d = 0; d < 128; d++)
            for (i = 0; i < (runs + 19) / 20; i++) {
                dest_patch(p, d);
                if (play(p, blocks / 3, "dest", d * 1000 + i)) dump(p, "dest", d * 1000 + i);
            }
    if (pw)
        for (i = 0; i < runs; i++) {
            pw_patch(p);
            if (play(p, blocks / 3, "pw", i)) dump(p, "pw", i);
        }
    printf("fm_fuzz: %s%s%s, %d runs a part, seed %u: %d finding(s)\n", fam ? "fam " : "", dest ? "dest" : "", pw ? "pw" : "", runs,
           (unsigned)seed, findings);
    return findings ? 1 : 0;
}
