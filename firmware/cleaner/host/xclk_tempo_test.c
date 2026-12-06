/* SPDX-License-Identifier: GPL-3.0-only */
/* xclk_tempo_test: the real periods of the tempo-derived times (the arpeggiator's step, a clocked delay, a clocked LFO)
 * under the internal tempo and under an external MIDI clock, on the host engine built as the firmware's (two parts,
 * HYB_MULTI), with the FM-1's timing model:
 *   - the engine is told fs = 44,100 Hz (app.c sy_multi_init) but its blocks are clocked out at RFS, the I2S's real
 *     rate (12 MHz / 272 = 44,117.6 Hz, fm1-base usb.c; the emulator's FRAME_T4 too);
 *   - the MIDI clock's ticks are sent in real time (24 a beat at BPM), each arriving with a uniform jitter (+-JIT ms) and
 *     / or at the next USB frame (Q ms), and taken at the start of the next audio half (APP frames: app_render polls
 *     MIDI once per half, then renders its SY_BLOCK blocks).
 *   xclk_tempo_test CASE CLOCK BPM SET JIT_MS Q_MS SECS OUT.f32 [APP] [RFS]
 *     CASE arp | dl | lfo; CLOCK int | ext; BPM the master's tempo; SET the unit's tempo (B 16 + 63: the global tempo);
 *     OUT.f32 part A's left output as float32 (the analysis: tools/measure/xclk_tempo.py). Prints the engine's
 *     bpm_now at the end. (Plain C99, the engine of any version from 1.19.8 on.) */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "synth.h"
#include "init_patch.h"

static sy_synth S, SB;
static sy_shared_t SH;
static float CH_A[2][2048], CH_B[2][2048], SAT_B[512 + 1];
static sy_multi_t M;
static float L[SY_BLOCK], R[SY_BLOCK];
static unsigned rs = 1u;
static double urand(void) { rs = rs * 1664525u + 1013904223u; return (double)(rs >> 8) / 16777216.; }

/* a tick sent at t: its arrival (+- jit uniform, then the next USB frame of q s; never before the one before) */
static double arrival(double t, double jit, double q, double last)
{
    double a = t;
    if (jit > 0.) a += (urand() * 2. - 1.) * jit;
    if (q > 0.) a = ceil(a / q - 1e-9) * q;
    return a < last ? last : a;
}

int main(int argc, char **argv)
{
    uint8_t p[256];
    const char *cs, *ck;
    double bpm, set, jit, q, secs, app = 256., rfs;
    double next_t, tper, arr;
    long nb, blk;
    FILE *f;
    int ext, nt = 0;
    if (argc < 9) { fprintf(stderr, "usage: xclk_tempo_test CASE CLOCK BPM SET JIT_MS Q_MS SECS OUT.f32 [APP] [RFS]\n"); return 2; }
    cs = argv[1]; ck = argv[2]; bpm = atof(argv[3]); set = atof(argv[4]); jit = atof(argv[5]) * 1e-3;
    q = atof(argv[6]) * 1e-3; secs = atof(argv[7]);
    if (argc > 9) app = atof(argv[9]);
    rfs = argc > 10 ? atof(argv[10]) : 12e6 / 272.;
    ext = !strcmp(ck, "ext");
    memcpy(p, INIT_PATCH, 256);
    p[59] = 0; p[60] = 30; p[61] = 0; p[63] = 10;  /* the amp envelope: a short pluck (attack 0, decay, sustain 0, release) */
    p[128 + 16] = (uint8_t)(set - 63.);          /* the tempo (B 16: bpm - 63) */
    if (!strcmp(cs, "arp")) {
        p[128 + 1] = 1;                          /* up */
        p[128 + 17] = 3;                         /* 1/16 */
    } else if (!strcmp(cs, "dl")) {
        p[112] = 1; p[113] = 127; p[115] = 127; p[117] = 0;   /* delay mode 1, the send open, feedback, no modulation */
        p[128 + 20] = 5;                         /* 1 beat */
    } else if (!strcmp(cs, "lfo")) {
        p[61] = 127;                             /* sustain: a steady tone */
        p[68] = 0;                               /* LFO 1 shape (the first) */
        p[128 + 18] = 5;                         /* LFO 1 clocked: 1 beat */
        p[128 + 79] = 1; p[128 + 80] = 127;      /* LFO 1 -> the patch volume, full */
    }
    memset(&M, 0, sizeof M);
    sy_multi_init(&M, &S, &SB, &SH, CH_A, CH_B, SAT_B, 44100.f);
    S.channel = 0;
    sy_load_patch(&SB, p);
    sy_load_patch(&S, p);
    f = fopen(argv[8], "wb");
    if (!f) return 1;
    nb = (long)(secs * rfs / SY_BLOCK);
    tper = 60. / (24. * bpm);
    next_t = 0.;
    arr = arrival(0., jit, q, -1.);
    for (blk = 0; blk < nb; blk++) {
        const double fr = (double)blk * SY_BLOCK;
        if (ext && fmod(fr, app) < 0.5) {        /* (an audio half's start: the ticks arrived since are taken) */
            const double now = fr / rfs;
            if (blk == 0) sy_multi_midi(&M, 0xFA, 0, 0);
            while (arr <= now) {
                sy_multi_midi(&M, 0xF8, 0, 0);
                nt++;
                next_t += tper;
                arr = arrival(next_t, jit, q, arr);
            }
        }
        if (blk == (long)(0.5 * rfs / SY_BLOCK)) sy_multi_midi(&M, 0x90, 60, 100);   /* the key at 0.5 s, held */
        if (!strcmp(cs, "dl") && blk == (long)(0.5 * rfs / SY_BLOCK) + 4) sy_multi_midi(&M, 0x80, 60, 0);
        sy_multi_render(&M, L, R, 0, 0);
        fwrite(L, sizeof(float), SY_BLOCK, f);
    }
    fclose(f);
    printf("bpm_now %.3f ticks %d rfs %.1f\n", (double)S.bpm_now, nt, rfs);
    return 0;
}
