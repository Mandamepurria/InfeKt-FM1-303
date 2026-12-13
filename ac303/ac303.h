/* SPDX-License-Identifier: GPL-3.0-only
 * AC303: a 303-style monophonic bass voice for InfeKt-FM1, played from its own MIDI channel beside the synth's parts and
 * the drums. The DSP is Smileyface's (pbarilla, GPL-3.0-only, firmware/src/voice.c; built on Chipbox, Dinghy and Felucca):
 * one oscillator (saw or square, polyBLEP), a four-pole ladder with a squashed feedback, an RC-shaped filter envelope that
 * decays, accent and slide. Taken from the ACID engine of the FMini-1 / Felucca firmware of this project (eng_acid.c), which
 * ported it to integers: this file keeps those integers (no 64-bit multiply, no float, no division in the audio loop beyond
 * constants) and adds what the engine left to its host: a VCA that closes with the gate, the note stack (legato, slide),
 * pitch bend, the controls by MIDI CC and six programs. The synth's engine and its parts are not touched.
 *
 * Header only: `#include "ac303.h"` once in app.c, after the drums (it needs nothing of them).
 *   ac_init()                          at start-up
 *   ac_mi_in(pkt)                      audio interrupt: a MIDI packet in; 1 = the 303's channel's message, taken
 *   ac_render(lr, n, g)                audio interrupt: the voice added (centred) to n stereo frames of 24-bit samples; g is
 *                                      the master scale (as dr_render's), n a multiple of 8
 *
 * The controls (CC on AC_CH, 0 .. 127 -> the knob's 0 .. 31): 74 CUTOFF, 71 RESONANCE, 79 ENV MOD, 72 DECAY, 73 ACCENT,
 * 5 SLIDE (0 = no slides), 78 DRIVE, 80 WAVE (0 SAW, 1 SQR, 2 SAW HI, 3 SQR HI: value >> 5), 7 LEVEL, 120 / 123 all off,
 * 121 the program's values again. Program Change 0 .. 5: ACID, SQUELCH, ROUND SQR, DRIVEN, SLIDER, DEEP.
 * A note with velocity above 110 is accented; a note that starts while another is held slides to it (SLIDE > 0);
 * letting go of the newer one while an older is held goes back to it. */
#ifndef AC303_H
#define AC303_H
#include <stdint.h>
#include "ac303_tables.h"

#ifndef AC_CH_DEF
#define AC_CH_DEF 9u            /* the MIDI channel as shipped (1 .. 16; 0 off): part 4 of the 1,2,10,9 layout */
#endif
#define AC_ACC_VEL 110u         /* a velocity above this is an accented note */
#define AC_HELD 8u              /* the notes held (a stack: the last wins) */
#define AC_NP 8u                /* the knobs: CUT RES ENV DEC ACC SLD DRV WAVE */

typedef struct {
    uint8_t cut, res, env, dec, acc, sld, drv, wave, hir;   /* 0 .. 31 (wave: bit 0 the square) */
} ac_kn_t;

typedef struct {
    uint32_t ph, ph2, incT;
    int32_t p, tp;              /* the pitch now and wanted, 1/65536 semitone */
    uint32_t gate, acc, env_pos, note;
    int32_t drv, xp, dcs, acc_cap, vca, s[4], G, G2, G3, G4, omG, R, k, bl, bl2, bl3, ci, v1, vs;
    uint32_t tick, rs, nz;
    uint32_t live;              /* sounding: a note started and its tail has not died */
    ac_kn_t kn;
    uint8_t ch;                 /* the MIDI channel, 1 .. 16 (0 off) */
    uint8_t prog;               /* the program last taken */
    uint8_t lvl;                /* 0 .. 127 */
    uint8_t nh;                 /* the notes held */
    uint8_t held[AC_HELD];
    uint8_t held_v[AC_HELD];
    int16_t bend;               /* -8192 .. 8191 */
    uint8_t pad[2];
} ac_t;

static ac_t ac PLAT_POOL;
#ifndef AC_ATTR
#define AC_ATTR                  /* (app.c: UI_LATE, as the drums' audio-interrupt code) */
#endif

static const uint8_t AC_PROG[6][AC_NP] = {      /* CUT RES ENV DEC ACC SLD DRV WAVE (the ACID engine's presets) */
    {14, 20, 18, 12, 16, 14, 4, 0},     /* ACID */
    {8, 28, 26, 8, 24, 14, 6, 0},       /* SQUELCH */
    {10, 14, 14, 14, 14, 16, 2, 1},     /* ROUND SQR */
    {12, 24, 20, 10, 20, 12, 18, 0},    /* DRIVEN */
    {13, 22, 16, 16, 18, 24, 5, 0},     /* SLIDER */
    {5, 16, 12, 18, 12, 14, 3, 1},      /* DEEP */
};

static inline int32_t ac_mulq(int32_t a, int32_t g)    /* a * g >> 15, g <= 32768, no 64 bit */
{
    return (a >> 15) * g + (((a & 32767) * g) >> 15);
}
static int32_t ac_soft(int32_t x)                      /* a cubic knee: x - x^3 / 3, flat past 1.0 (Q15) */
{
    if (x > 32767)
        x = 32767;
    if (x < -32767)
        x = -32767;
    return x - ac_mulq(ac_mulq(x, x), x) / 3;
}
static int32_t ac_blep(uint32_t t, uint32_t dt)        /* polyBLEP residue, Q15; t, dt are Q16 */
{
    int32_t x;
    if (!dt)
        return 0;
    if (t < dt) {
        x = (int32_t)((t << 15) / dt);
        return 2 * x - ac_mulq(x, x) - 32768;
    }
    if (t > 65536u - dt) {
        x = (int32_t)(((int32_t)t - 65536) * 32768 / (int32_t)dt);
        return ac_mulq(x, x) + 2 * x + 32768;
    }
    return 0;
}
static inline int32_t ac_clampi(int32_t x, int32_t lo, int32_t hi)
{
    return x < lo ? lo : x > hi ? hi : x;
}

static void ac_prog_set(uint32_t n)                    /* a program's knob values */
{
    const uint8_t *p = AC_PROG[n < 6u ? n : 0u];
    ac_kn_t *k = &ac.kn;
    ac.prog = (uint8_t)(n < 6u ? n : 0u);
    k->cut = p[0];
    k->res = p[1];
    k->env = p[2];
    k->dec = p[3];
    k->acc = p[4];
    k->sld = p[5];
    k->drv = p[6];
    k->wave = (uint8_t)(p[7] & 1u);
    k->hir = (uint8_t)(p[7] >> 1 & 1u);
}

static void ac_init(void)
{
    uint32_t i;
    for (i = 0; i < sizeof ac; i++)
        ((uint8_t *)&ac)[i] = 0;
    ac.ch = AC_CH_DEF;
    ac.lvl = 100;
    ac.rs = 12345u;
    ac_prog_set(0);
}

static void ac_gate_on(uint32_t note, uint32_t accent, uint32_t slide_in)
{
    ac.tp = (int32_t)(note < 127u ? note : 126u) << 16;
    ac.note = note;
    if (!slide_in || !ac.gate || !ac.p)
        ac.p = ac.tp;
    if (!slide_in || !ac.gate)
        ac.env_pos = 0;                 /* a slid note keeps its filter sweep */
    ac.acc = accent;
    ac.acc_cap += accent ? (32767 - ac.acc_cap) / 3 : 0;
    ac.gate = 1;
    ac.live = 1;
}

static void ac_note_on(uint32_t key, uint32_t vel)
{
    uint32_t i;
    const uint32_t slide = ac.kn.sld && ac.gate && ac.live && ac.nh;
    if (ac.nh >= AC_HELD) {             /* full: the oldest goes */
        for (i = 1; i < AC_HELD; i++) {
            ac.held[i - 1u] = ac.held[i];
            ac.held_v[i - 1u] = ac.held_v[i];
        }
        ac.nh = AC_HELD - 1u;
    }
    ac.held[ac.nh] = (uint8_t)key;
    ac.held_v[ac.nh] = (uint8_t)vel;
    ac.nh++;
    ac_gate_on(key, vel > AC_ACC_VEL, slide);
}

static void ac_note_off(uint32_t key)
{
    uint32_t i, j = 0;
    const uint32_t was_top = ac.nh && ac.held[ac.nh - 1u] == key;
    for (i = 0; i < ac.nh; i++)
        if (ac.held[i] != key) {
            ac.held[j] = ac.held[i];
            ac.held_v[j] = ac.held_v[i];
            j++;
        }
    if (j == ac.nh)
        return;                         /* not held */
    ac.nh = (uint8_t)j;
    if (!j)
        ac.gate = 0;                    /* the last key up: the VCA closes */
    else if (was_top)                   /* back to the note still held (a slide, if SLIDE) */
        ac_gate_on(ac.held[j - 1u], ac.held_v[j - 1u] > AC_ACC_VEL, ac.kn.sld != 0u);
}

static void ac_all_off(void)
{
    ac.nh = 0;
    ac.gate = 0;
}

static void ac_cc(uint32_t cc, uint32_t v)
{
    const uint8_t k = (uint8_t)(v >> 2);   /* 0 .. 31 */
    switch (cc) {
    case 74: ac.kn.cut = k; break;
    case 71: ac.kn.res = k; break;
    case 79: ac.kn.env = k; break;
    case 72: ac.kn.dec = k; break;
    case 73: ac.kn.acc = k; break;
    case 5: ac.kn.sld = k; break;
    case 78: ac.kn.drv = k; break;
    case 80:
        ac.kn.wave = (uint8_t)(v >> 5 & 1u);
        ac.kn.hir = (uint8_t)(v >> 6 & 1u);
        break;
    case 7: ac.lvl = (uint8_t)v; break;
    case 120: case 123: ac_all_off(); break;
    case 121: ac_prog_set(ac.prog); break;
    default: break;
    }
}

static AC_ATTR uint32_t ac_mi_in(uint32_t pkt)   /* audio interrupt: 1 = the 303's channel's message, taken */
{
    const uint32_t st = pkt >> 8 & 0xFFu, d1 = pkt >> 16 & 0x7Fu, d2 = pkt >> 24 & 0x7Fu;
    if (!ac.ch || st < 0x80u || st >= 0xF0u || (st & 15u) + 1u != ac.ch)
        return 0;
    switch (st & 0xF0u) {
    case 0x90u:
        if (d2) {
            ac_note_on(d1, d2);
            break;
        }
        /* a note on with velocity 0 is an off */
        /* fall through */
    case 0x80u:
        ac_note_off(d1);
        break;
    case 0xB0u:
        ac_cc(d1, d2);
        break;
    case 0xC0u:
        ac_prog_set(d1);
        break;
    case 0xE0u:
        ac.bend = (int16_t)((int32_t)(d1 | d2 << 7) - 8192);
        break;
    default:
        break;
    }
    return 1;
}

static inline __attribute__((always_inline)) int32_t ac_core_step(void)        /* one step of the oscillator and the ladder; x out */
{
    const ac_kn_t *kn = &ac.kn;
    int32_t s, x, fb;
    uint32_t t, dt;
    t = ac.ph >> 16;
    dt = ac.incT >> 17;                  /* (the oscillator runs twice a sample: half the increment each) */
    ac.ph += ac.incT >> 1;
    if (kn->wave & 1u) {
        s = t < 32768u ? 22000 : -22000;
        s += ac_mulq(ac_blep(t, dt), 22000);
        s -= ac_mulq(ac_blep((t + 32768u) & 65535u, dt), 22000);
    } else {
        s = ((int32_t)t - 32768) * 22000 / 32768;
        s -= ac_mulq(ac_blep(t, dt), 22000);
        s = -s;
    }
    {
        int32_t S, u, o;
        S = ac_mulq(ac_mulq(ac.s[0], ac.G3) + ac_mulq(ac.s[1], ac.G2) + ac_mulq(ac.s[2], ac.G) + ac.s[3], ac.omG);
        fb = (S >> 4) * ac.k >> 12;
        if (ac.drv < 3) {                /* a whisper, so the filter can ring on its own */
            ac.nz = ac.nz * 1664525u + 1013904223u;
            fb -= (int32_t)(ac.nz >> 27) - 16;
        }
        u = ac_soft(ac_mulq(((s >> 2) * (int32_t)ACID_DRV_G[ac.drv & 31] >> 6) - fb, ac.R)) * 16;
        o = ac_mulq(u, ac.G) + ac_mulq(ac.s[0], ac.omG);
        ac.s[0] = 2 * o - ac.s[0];
        u = o;
        o = ac_mulq(u, ac.G) + ac_mulq(ac.s[1], ac.omG);
        ac.s[1] = 2 * o - ac.s[1];
        u = o;
        o = ac_mulq(u, ac.G) + ac_mulq(ac.s[2], ac.omG);
        ac.s[2] = 2 * o - ac.s[2];
        u = o;
        o = ac_mulq(u, ac.G) + ac_mulq(ac.s[3], ac.omG);
        ac.s[3] = 2 * o - ac.s[3];
        x = o;                           /* (POL 31 of the ACID engine: the fourth pole) */
    }
    return x;
}

static AC_ATTR void ac_ctl(void)                 /* the control rate (every 8 samples, 5.5 kHz) */
{
    const ac_kn_t *kn = &ac.kn;
    const uint32_t accx = ac.acc;
    int32_t tg = accx ? 32767 : 24000, e, idx, qi, amt, pp, k;
    uint32_t ep;
    int32_t want = ac.tp + (int32_t)ac.bend * 16;   /* the bend: +-2 semitones */
    want = want < 0 ? 0 : want > 126 * 65536 ? 126 * 65536 : want;
    {
        int32_t d = want - ac.p, st = ac_mulq(d, ACID_GLIDE_G[kn->sld]);
        ac.p += (!st && d) ? (d > 0 ? 1 : -1) : st;      /* (the last 1/65536 semitones still arrive) */
    }
    pp = ac.p >> 8;                                      /* 1/256 semitone: the tables' resolution */
    pp = pp < 0 ? 0 : pp > 126 * 256 ? 126 * 256 : pp;
    {
        const uint32_t nn = (uint32_t)pp >> 8, na = ACID_NOTE_INC[nn], nb = ACID_NOTE_INC[nn + 1u];
        ac.incT = (uint32_t)ac_mulq((int32_t)(na + (((nb - na) >> 8) * ((uint32_t)pp & 255u))), ACID_TUNE_R[16]);
    }
    {                                                    /* the VCA: opens fast, closes with the gate */
        const int32_t vr = ac.gate ? (accx ? 9000 : (int32_t)ACID_ATK_G[2]) : (int32_t)ACID_ATK_G[8];
        if (!ac.gate)
            tg = 0;
        ac.v1 += ac_mulq(tg - ac.v1, vr);
        ac.vca += ac_mulq(ac.v1 - ac.vca, vr);
    }
    ep = ac.env_pos >> 16;
    e = ACID_ENV_T[ep < 767u ? ep : 767u];
    ac.env_pos += ACID_DEC_STEP[accx ? 4 : kn->dec];
    ac.acc_cap -= ac.acc_cap >> (12 - 12 / 6);
    amt = ACID_ENV_AMT[kn->env];
    if (accx)
        amt += ac_mulq(amt + 30, 8192 + (ac.acc_cap >> 1) + (int32_t)kn->acc * 1000);
    idx = ac_clampi((int32_t)kn->cut * 7 + ac_mulq(e, amt), 0, 255);
    qi = idx << 8;
    {                                                    /* TRK 12: the cutoff follows the note, in Hz */
        int32_t hz = (int32_t)ACID_CUT_HZ[idx] + ((((pp - 37 * 256) >> 2) * 87) >> 8), lo = 0, hi = 255;   /* (= x 348 / 1024, in
                                                          * smaller numbers: the build's ROM check flags a folded constant) */
        if (hz <= (int32_t)ACID_CUT_HZ[0]) {
            qi = 0;
        } else if (hz >= (int32_t)ACID_CUT_HZ[255]) {
            qi = 255 << 8;
        } else {
            while (hi - lo > 1) {
                const int32_t mid = (lo + hi) >> 1;
                if ((int32_t)ACID_CUT_HZ[mid] <= hz)
                    lo = mid;
                else
                    hi = mid;
            }
            qi = (lo << 8) + (hz - (int32_t)ACID_CUT_HZ[lo]) * 256 / ((int32_t)ACID_CUT_HZ[lo + 1] - (int32_t)ACID_CUT_HZ[lo]);
        }
    }
    ac.ci += (qi - ac.ci) / 3;                           /* the cutoff does not jump when a note starts */
    idx = ac_clampi(ac.ci >> 8, 0, 255);
    k = ACID_RES_K[kn->res];
    ac.drv = kn->drv;
    if (kn->hir)
        k *= 2;
    ac.G = ACID_CUT_G2[idx];
    ac.G2 = ac_mulq(ac.G, ac.G);
    ac.G3 = ac_mulq(ac.G2, ac.G);
    ac.G4 = ac_mulq(ac.G3, ac.G);
    ac.omG = 32768 - ac.G;
    ac.k = k;
    ac.R = (int32_t)((4096u << 15) / (uint32_t)(4096 + (k * ac.G4 >> 15)));
}

static AC_ATTR void ac_render(int32_t *lr, uint32_t n, float g)   /* audio interrupt */
{
    uint32_t i;
    float gain;
    if (!ac.live)
        return;
    gain = (float)ac.lvl * (1.f / 127.f);
    gain = gain * gain * g * (1.f / 32768.f);             /* (a square law, as the parts' volumes) */
    for (i = 0; i < n; i++) {
        int32_t s, x, xa, xb;
        if ((ac.tick++ & 7u) == 0u)
            ac_ctl();
        xa = ac_core_step();
        xb = ac_core_step();
        x = (ac.xp + 2 * xa + xb) >> 2;                  /* [1 2 1] down to 44.1 kHz */
        ac.xp = xb;
        ac.vs += (ac.vca - ac.vs) >> 3;
        s = ac_mulq(x >> 4, ac.vs);
        s = s * (4096 + (ac.k >> 2)) >> 12;
        s = ac_soft(s * 6 / 4) * 7 / 8;
        ac.dcs += (s * 16 - ac.dcs) >> 9;
        s -= ac_mulq(ac.dcs >> 4, ac.vs * 4 > 32768 ? 32768 : ac.vs * 4);
        s = ac_clampi(s, -32000, 32000);
        {
            const int32_t o = (int32_t)((float)((s * 11) >> 3) * gain);
            int32_t *p = lr + 2u * i, l = p[0] + o, r = p[1] + o;
            p[0] = l > 8388607 ? 8388607 : l < -8388607 ? -8388607 : l;
            p[1] = r > 8388607 ? 8388607 : r < -8388607 ? -8388607 : r;
        }
    }
    if (!ac.gate && ac.vs < 4 && ac.vca < 16) {           /* the tail is over: nothing left to run */
        ac.live = 0;
        ac.vca = ac.v1 = ac.vs = ac.xp = ac.dcs = 0;
        ac.s[0] = ac.s[1] = ac.s[2] = ac.s[3] = 0;
    }
}
#endif
