/* host test of ac303.h: pitch, gate, accent, slide, overflow fuzz; writes demo.wav */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#define PLAT_POOL
#include "ac303.h"
#define FS 44100
static int fails;
#define CHECK(c, ...) do { if (!(c)) { printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); fails++; } } while (0)
static uint32_t pkt(uint32_t st, uint32_t a, uint32_t b) { return (st << 8) | (a << 16) | (b << 24) | 0x09u; }
static void midi(uint32_t st, uint32_t a, uint32_t b) { ac_mi_in(pkt(st, a, b)); }
static float *rendern(uint32_t frames, int *peak)   /* mono float out in -1..1 of 24 bit */
{
    float *o = malloc(frames * sizeof(float));
    static int32_t lr[2 * 128];
    uint32_t i, k, p = 0;
    for (i = 0; i < frames; i += 128) {
        memset(lr, 0, sizeof lr);
        ac_render(lr, 128, 8388607.f);
        for (k = 0; k < 128 && i + k < frames; k++) {
            o[i + k] = (float)lr[2 * k] / 8388607.f;
            if (lr[2 * k] != lr[2 * k + 1]) { printf("FAIL channels differ\n"); fails++; }
            { uint32_t a = (uint32_t)(lr[2 * k] < 0 ? -lr[2 * k] : lr[2 * k]); if (a > p) p = a; }
        }
    }
    if (peak) *peak = (int)p;
    return o;
}
static double freq_of(const float *x, uint32_t n)   /* zero crossings of the signal high-passed by a long mean */
{
    uint32_t i, c = 0; double m = 0, last = 0; int first = -1, lastc = -1;
    for (i = 0; i < n; i++) m += x[i];
    m /= n;
    for (i = 1; i < n; i++) if ((x[i - 1] - m) < 0 && (x[i] - m) >= 0) { if (first < 0) first = i; lastc = i; c++; }
    (void)last;
    return c > 1 ? (double)FS * (c - 1) / (lastc - first) : 0;
}
static double rms(const float *x, uint32_t n) { double s = 0; uint32_t i; for (i = 0; i < n; i++) s += x[i] * x[i]; return sqrt(s / n); }
static void wav(const char *fn, const float *x, uint32_t n)
{
    FILE *f = fopen(fn, "wb"); uint32_t i, b = n * 2, sr = FS, br = FS * 2, ck = 36 + b; uint16_t fmt = 1, ch = 1, ba = 2, bits = 16;
    uint32_t sixteen = 16;
    fwrite("RIFF", 1, 4, f); fwrite(&ck, 4, 1, f); fwrite("WAVEfmt ", 1, 8, f); fwrite(&sixteen, 4, 1, f);
    fwrite(&fmt, 2, 1, f); fwrite(&ch, 2, 1, f); fwrite(&sr, 4, 1, f); fwrite(&br, 4, 1, f); fwrite(&ba, 2, 1, f); fwrite(&bits, 2, 1, f);
    fwrite("data", 1, 4, f); fwrite(&b, 4, 1, f);
    for (i = 0; i < n; i++) { float v = x[i] * 1.5f; int16_t s = (int16_t)(v > 1 ? 32767 : v < -1 ? -32767 : v * 32767); fwrite(&s, 2, 1, f); }
    fclose(f);
}
int main(void)
{
    uint32_t t, i; int pk; float *x;
    /* 1. silence, and the channel filter */
    ac_init();
    x = rendern(2048, &pk); CHECK(pk == 0, "silent before a note: %d", pk); free(x);
    CHECK(ac_mi_in(pkt(0x91, 60, 100)) == 0, "channel 2 is not the 303's (4)");
    CHECK(ac_mi_in(pkt(0xF8, 0, 0)) == 0, "real time passes");
    CHECK(ac_mi_in(pkt(0x93, 60, 100)) == 1, "channel 4 taken");
    midi(0x83, 60, 0);
    /* 2. pitch: open filter, no env, SAW and SQR */
    for (t = 0; t < 2; t++) {
        static const int notes[] = {33, 45, 57, 69};
        for (i = 0; i < 4; i++) {
            double want = 440.0 * pow(2.0, (notes[i] - 69) / 12.0), got;
            ac_init(); ac.kn.cut = 31; ac.kn.env = 0; ac.kn.res = 0; ac.kn.drv = 8; ac.kn.wave = (uint8_t)t;
            midi(0x93, notes[i], 90);
            x = rendern(FS / 2, &pk);
            got = freq_of(x + FS / 4, FS / 4);
            CHECK(fabs(got - want) / want < 0.02, "wave %u note %d: %.2f Hz, wanted %.2f", t, notes[i], got, want);
            CHECK(pk > 400000, "level too low %d", pk);
            CHECK(pk < 8388607, "clipped at the full scale: %d", pk);
            free(x);
        }
    }
    /* 3. gate: closes on the note off and ends (live 0) */
    ac_init(); midi(0x93, 40, 90); free(rendern(8192, 0)); CHECK(ac.live, "live on");
    midi(0x83, 40, 0); free(rendern(4410, 0));
    CHECK(!ac.live, "tail over after 100 ms (vs %d)", ac.vs);
    x = rendern(1024, &pk); CHECK(pk == 0, "silent again: %d", pk); free(x);
    /* 4. accent is louder */
    {
        double r0, r1;
        ac_init(); midi(0x93, 36, 100); x = rendern(FS / 4, 0); r0 = rms(x + 4000, 6000); free(x);
        ac_init(); midi(0x93, 36, 127); x = rendern(FS / 4, 0); r1 = rms(x + 4000, 6000); free(x);
        CHECK(r1 > r0 * 1.05, "accent %.4f vs plain %.4f", r1, r0);
    }
    /* 5. slide: legato note moves in time; SLIDE 0 jumps */
    {
        double f1, f2, f3;
        ac_init(); ac.kn.cut = 31; ac.kn.env = 0; ac.kn.res = 0; ac.kn.sld = 24;
        midi(0x93, 45, 90); free(rendern(FS / 4, 0));
        midi(0x93, 57, 90);
        x = rendern(FS / 40, 0); f1 = freq_of(x, FS / 40); free(x);       /* 25 ms after */
        free(rendern(FS / 2, 0));
        x = rendern(FS / 8, 0); f2 = freq_of(x, FS / 8); free(x);
        CHECK(f1 > 110 * 0.95 && f1 < 220 * 0.98, "slide in progress: %.1f Hz (110 .. 220)", f1);
        CHECK(fabs(f2 - 220) < 5, "slide arrived: %.1f Hz", f2);
        ac_init(); ac.kn.cut = 31; ac.kn.env = 0; ac.kn.res = 0; ac.kn.sld = 0;
        midi(0x93, 45, 90); free(rendern(FS / 4, 0));
        midi(0x93, 57, 90);
        x = rendern(FS / 20, 0); f3 = freq_of(x + 800, FS / 20 - 800); free(x);
        CHECK(fabs(f3 - 220) < 6, "no slide: jumps at once: %.1f Hz", f3);
    }
    /* 6. back to the held note on a release */
    ac_init(); midi(0x93, 45, 90); midi(0x93, 57, 90); midi(0x83, 57, 0); CHECK(ac.note == 45 && ac.gate, "back to 45");
    midi(0x83, 45, 0); CHECK(!ac.gate && ac.nh == 0, "gate closed");
    /* 7. CC / PC */
    ac_init(); midi(0xB3, 74, 127); CHECK(ac.kn.cut == 31, "cc cut"); midi(0xB3, 80, 40); CHECK(ac.kn.wave == 1 && !ac.kn.hir, "cc wave sqr");
    midi(0xB3, 80, 100); CHECK(ac.kn.wave == 1 && ac.kn.hir, "cc wave sqr hi"); midi(0xC3, 2, 0); CHECK(ac.kn.cut == 10 && ac.kn.wave == 1, "pc 2");
    midi(0x93, 40, 90); midi(0xB3, 123, 0); CHECK(!ac.gate && !ac.nh, "all notes off");
    /* 8. a pattern for the ear + fuzz under UBSan: random notes, params, every knob extreme */
    {
        uint32_t seed = 1, n = 0, total = FS * 8; float *w = malloc(total * sizeof(float)); int worst = 0;
        ac_init();
        while (n + FS / 8 <= total) {
            uint32_t r, step = FS / 8;
            seed = seed * 1664525u + 1013904223u; r = seed >> 8;
            ac.kn.cut = (uint8_t)((r >> 0) % 32); ac.kn.res = (uint8_t)((r >> 5) % 32); ac.kn.env = (uint8_t)((r >> 10) % 32);
            ac.kn.dec = (uint8_t)((r >> 15) % 32); ac.kn.acc = (uint8_t)((r >> 3) % 32); ac.kn.sld = (uint8_t)((r >> 7) % 32);
            ac.kn.drv = (uint8_t)((r >> 12) % 32); ac.kn.wave = (uint8_t)(r >> 1 & 1); ac.kn.hir = (uint8_t)(r >> 2 & 1);
            midi(0x93, 24 + (r >> 4) % 36, (r & 8) ? 120 : 80);
            if (r & 16) midi(0x93, 24 + (r >> 9) % 36, 100);
            { int p2; float *o = rendern(step, &p2); memcpy(w + n, o, step * sizeof(float)); n += step; if (p2 > worst) worst = p2; free(o); }
            midi(0x83, 0, 0); { uint32_t k; for (k = 0; k < 128; k++) midi(0x83, k, 0); }
        }
        CHECK(worst <= 8388607, "peak %d", worst);
        printf("fuzz peak %d of 8388607\n", worst);
        free(w);
    }
    /* the demo: a classic line, ACID then SQUELCH, slides and accents */
    {
        static const int line[] = {36, 36, 48, 36, 39, 36, 51, 43, 36, 36, 48, 34, 36, 46, 38, 41};
        static const int acc[]  = { 0,  0,  1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 0};
        static const int sl[]   = { 0,  0,  1, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 1, 0};
        uint32_t total = FS * 16, n = 0, st = 0, step = FS * 60 / 128 / 4; float *w = malloc(total * sizeof(float));
        ac_init(); ac_prog_set(1);
        while (n < total) {
            uint32_t k = st % 16, prev = (st + 15) % 16, c;
            if (st == 32) { ac_prog_set(0); ac.kn.res = 24; }
            if (sl[prev] && st) { midi(0x93, line[k], acc[k] ? 120 : 90); midi(0x83, line[prev], 0); }
            else { midi(0x93, line[k], acc[k] ? 120 : 90); }
            { float *o = rendern(step * 7 / 10, 0); memcpy(w + n, o, step * 7 / 10 * sizeof(float)); free(o); }
            c = step * 7 / 10;
            if (!sl[k]) { midi(0x83, line[k], 0); }
            { float *o = rendern(step - c, 0); memcpy(w + n + c, o, (step - c) * sizeof(float)); free(o); }
            if (sl[k]) { /* slide into the next: its note on comes while this is held */ }
            n += step; st++;
            if (n + step > total) break;
        }
        wav("demo303.wav", w, n);
        free(w);
    }
    printf(fails ? "%d FAILED\n" : "all ok\n", fails);
    return fails != 0;
}
