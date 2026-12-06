/* SPDX-License-Identifier: MPL-2.0
 * Copyright (C) 2026 J0KERPACK; the host and flash model from fm1-base tests/ldr_test.c (Charles Vestal, Leo Kuroshita) */
/* The layout study's update path on the host (cleaner/docs/flash-layout-study.md): felucca-bsp's update loader
 * (bsp/loader/ldr_core.c, built with -DFM1_UPDATE_END=0x93000u or 0x97000u: the loader a package brings) installs
 * NEW.fwsc over a device that holds OLD.fwsc's flash.bin, user data in the data area and the extra windows, an update
 * record at 0xE4F00 and (STALE=1) leftovers in 0x93000..0x96FFF, one of them shaped as an update record; (STOCK=1,
 * 1.19.62) the stock firmware's record at 0xE8F00, inside the SDK's VM sector, which a loader with felucca-bsp 249f81d
 * (built with -DLDR_KILL=1) must make invalid in place, the rest of that sector kept (an older one erases the sector).
 *   ldr_slot_test OLD.fwsc NEW.fwsc
 * Checks: the session completes; [0x4000, end) == NEW's flash.bin, end = 0x97000 when this loader is the extension's
 * and NEW's flash.bin reaches it, else 0x93000; the head and everything above end untouched (but the update record's
 * sector, and with STOCK the record's first bytes or, without LDR_KILL, its sector); no write outside the loader's
 * windows (programs: below end, or a record's first 80 bytes in [0xE0000, 0xFC000)); the same package again erases
 * nothing.
 * Build: cc -w -I PLATFORM/fm1-base/tests -DFM1_UPDATE_END=0x97000u -o t ldr_slot_test.c (from the platform's tests
 * folder's parent: the includes are ldr_test.c's). */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define FELUCCA_ID "ota-FM-1_900"
#define FELUCCA_OTA_DRYRUN 0
#ifndef FM1_UPDATE_END
#define FM1_UPDATE_END 0x93000u
#endif
#ifndef LDR_KILL
#define LDR_KILL 0                              /* (1.19.62) the loader clears a record in place (felucca-bsp 249f81d) */
#endif

static uint8_t nor[0x100000], *logical;
static size_t logical_len;
static uint8_t rx[1024];
static uint32_t rx_len, rx_full, now_ms, requests, erases, bad_range, record_cleared, f0_asked;
static uint32_t erased_e8;                      /* (STOCK) the stock record's sector erased */

static uint32_t pack7(const uint8_t *in, uint32_t n, uint8_t *out)
{
    uint32_t acc = 0, nb = 0, o = 0;
    while (n--) {
        acc |= (uint32_t)*in++ << nb;
        nb += 8;
        while (nb >= 7) { out[o++] = acc & 0x7F; acc >>= 7; nb -= 7; }
    }
    if (nb) out[o++] = acc & 0x7F;
    return o;
}
static uint32_t unpack7h(const uint8_t *in, uint32_t n, uint8_t *out)
{
    uint32_t acc = 0, nb = 0, o = 0;
    while (n--) {
        acc |= (uint32_t)*in++ << nb;
        nb += 7;
        if (nb >= 8) { out[o++] = (uint8_t)acc; acc >>= 8; nb -= 8; }
    }
    return o;
}
static int ota_wire_send(const uint8_t *p, uint32_t n)
{
    uint8_t u[64], m[600];
    uint32_t addr, len, i, s = 0;
    unpack7h(p + 1, n - 2, u);
    if (u[2] == 0x11) return 0;
    addr = u[7] | u[8] << 8 | u[9] << 16 | (uint32_t)u[10] << 24;
    len = u[11] | u[12] << 8 | u[13] << 16;
    requests++;
    memcpy(m, "\x00\x59\x30", 3);
    m[3] = (uint8_t)(len + 8); m[4] = (uint8_t)((len + 8) >> 8); m[5] = 0; m[6] = 0;
    memcpy(m + 7, &addr, 4);
    m[11] = (uint8_t)len; m[12] = (uint8_t)(len >> 8); m[13] = 0;
    if (addr >= 0xE0000000u) {
        f0_asked += addr == 0xF0000000u;
        memset(m + 14, 0, len);
        memcpy(m + 14, "success", 8);
    } else {
        if (addr + len > logical_len) { printf("read past the package %#x\n", addr); exit(1); }
        memcpy(m + 14, logical + addr, len);
    }
    for (i = 6; i < 14 + len; i++) s += m[i];
    m[14 + len] = (uint8_t)~s;
    rx_len = pack7(m, 15 + len, rx);
    rx_full = 1;
    return 0;
}
static int ota_frame_get(const uint8_t **p, uint32_t *n) { if (!rx_full) return 0; *p = rx; *n = rx_len; return 1; }
static void ota_frame_done(void) { rx_full = 0; }
static uint32_t ota_now_ms(void) { return now_ms; }
static void ota_idle(void) { now_ms++; }
static int ota_erase(uint32_t off) { (void)off; return -1; }
static int ota_prog(uint32_t off, const void *p, uint32_t n) { (void)off; (void)p; (void)n; return -1; }
static int ota_fread(uint32_t off, void *p, uint32_t n) { memcpy(p, nor + off, n); return 0; }
static void ota_show(uint32_t step, int32_t code) { (void)step; (void)code; }
static void ota_commit(const uint8_t *parm) { (void)parm; }
#include "../bsp/chip/ota.c"

static int ldr_fread(uint32_t off, void *p, uint32_t n) { memcpy(p, nor + off, n); return 0; }
static int ldr_erase(uint32_t off)              /* loader.c's FL_RANGE_OK: [0x4000, 0x97000) and [0xE0000, 0xFC000) */
{
    if ((off & 0xFFFu) || !((off >= 0x4000u && off < 0x97000u) || (off >= 0xE0000u && off < 0xFC000u))) bad_range++;
    if (off < 0x4000u) { printf("ERASE IN THE HEAD %#x\n", off); exit(1); }
    erases++;
    erased_e8 += off == 0xE8000u;
    memset(nor + off, 0xFF, 0x1000);
    return 0;
}
static int ldr_prog(uint32_t off, const void *p, uint32_t n)
{
    const uint8_t *s = p;
    uint32_t i;
    if (off < 0x4000u || ((off & 0xFFu) + n) > 256u ||
        (off + n > FM1_UPDATE_END && !(off >= 0xE0000u && off + n <= 0xFC000u && (off & 0xFFFu) == 0xF00u && n <= 80u)))
        bad_range++;                            /* (a program above the app: only over a record, 1.19.62's loader) */
    for (i = 0; i < n; i++) nor[off + i] &= s[i];
    return 0;
}
static void ldr_record_clear(void) { record_cleared++; }
static void ldr_progress(uint32_t done, uint32_t total) { (void)done; (void)total; }
#include "../bsp/loader/ldr_core.c"

static uint8_t *load_logical(const char *path, size_t *len)
{
    FILE *f = fopen(path, "rb");
    uint8_t *raw = malloc(0x200000), *lg;
    size_t n, i;
    if (!f) { perror(path); exit(2); }
    n = fread(raw, 1, 0x200000, f);
    fclose(f);
    lg = malloc(n);
    for (i = 0; i < 20; i++) memcpy(lg + i * 47, raw + i * 48, 47);
    memcpy(lg + 20 * 47, raw + 20 * 48, n - 20 * 48);
    *len = n - 20;
    free(raw);
    return lg;
}
static void flash_entry(const uint8_t *lg, uint32_t *off, uint32_t *len)   /* flash.bin in the logical image */
{
    uint8_t h[0x400];
    uint32_t i, n;
    memcpy(h, lg, sizeof h);
    ota_jl_enc(h, 0x40);
    n = ota_rd16(h + 8);
    for (i = 0; i < n; i++) {
        uint8_t *e = h + 0x40 + i * 0x50u;
        ota_jl_enc(e, 0x50);
        if (ota_rd16(e) == 0) { *off = ota_rd32(e + 8); *len = ota_rd32(e + 12); return; }
    }
    *off = *len = 0;
}
static int check(const char *what, int ok) { printf("  %-66s %s\n", what, ok ? "ok" : "FAIL"); return ok ? 0 : 1; }
static void record(uint32_t at)                 /* an update record (ota.c's UPDATA_PARM shape) */
{
    uint8_t r[112] = {0};
    r[2] = 0x0D; r[3] = 0x5A; r[4] = 0x01; r[5] = 0x5A; r[6] = 0x41; r[7] = 0x54;
    if (at == 0xE8F00u) {                       /* (the stock firmware's: its fields filled, a file name, addresses) */
        uint32_t i;
        memcpy(r + 8, "update.ufw", 10);
        for (i = 24; i < 80u; i++) r[i] = (uint8_t)(i * 13u + 5u);
    }
    ota_wr16(r, ota_crc16(r + 2, 78, 0));
    memcpy(nor + at, r, sizeof r);
}

int main(int argc, char **argv)
{
    static uint8_t before[0x100000];
    uint8_t *old;
    size_t olen;
    uint32_t ofo, ofl, nfo, nfl, end, i;
    int bad = 0, rc;
    if (argc < 3) { printf("usage: ldr_slot_test OLD.fwsc NEW.fwsc\n"); return 2; }
    old = load_logical(argv[1], &olen);
    logical = load_logical(argv[2], &logical_len);
    flash_entry(old, &ofo, &ofl);
    flash_entry(logical, &nfo, &nfl);
    end = FM1_UPDATE_END == 0x97000u && nfl >= 0x97000u ? 0x97000u : 0x93000u;
    printf("loader FM1_UPDATE_END %#x; OLD flash.bin %#x B, NEW %#x B: expect [0x4000, %#x) written\n",
           FM1_UPDATE_END, ofl, nfl, end);
    /* the device: user data everywhere above 0x97000 (a pattern), OLD's flash.bin over it, a record at 0xE4F00 */
    for (i = 0x93000u; i < 0x100000u; i++) nor[i] = (uint8_t)(i * 7u + (i >> 12));
    for (i = 0x93000u; i < 0x100000u; i += 0x1000u) nor[i + 0xF06] = 0xFF;   /* (no "AT": an app keeps them so) */
    if (getenv("STALE")) record(0x93F00u);      /* leftovers in XDATA0 shaped as a record */
    memcpy(nor, old + ofo, ofl);
    record(0xE4F00u);
    if (getenv("STOCK")) record(0xE8F00u);      /* the stock firmware's record, in the SDK's VM sector 0xE8000 */
    memcpy(before, nor, sizeof nor);
    rc = ldr_session();
    printf("  rc %d, %u requests, %u sector erases\n", rc, requests, erases);
    bad += check("install completes", rc == 0);
    bad += check("[0x4000, end) == NEW's flash.bin", !memcmp(nor + 0x4000, logical + nfo + 0x4000, end - 0x4000));
    bad += check("flash head [0, 0x4000) untouched", !memcmp(nor, before, 0x4000));
    if (getenv("STOCK")) {                      /* (the stock record: its first bytes zeroed, or its sector erased) */
        uint32_t k = 0, i, rest = 1;            /* (k: the zeroed bytes at its start; every other byte as before) */
        while (k < 80u && !nor[0xE8F00u + k]) k++;
        for (i = 0xE8000u; i < 0xE9000u; i++)
            if (nor[i] != before[i] && !(i >= 0xE8F00u && i < 0xE8F00u + k)) rest = 0;
        if (LDR_KILL)
            bad += check("the stock record at 0xE8F00 made invalid in place, its sector kept",
                         k >= 8u && rest && !(ota_rd16(nor + 0xE8F06) == 0x5441u) &&
                         ota_crc16(nor + 0xE8F02, 78, 0) != 0 && !erased_e8);
        else
            printf("  (note: the stock record's sector 0xE8000 %s)\n", nor[0xE8000] == 0xFF && nor[0xE8F06] == 0xFF ?
                   "was erased whole (this loader erases a record's sector)" : "stays");
        memcpy(before + 0xE8000, nor + 0xE8000, 0x1000);   /* (the rest compared below as it is now) */
    }
    bad += check("above end untouched but the record's sector 0xE4000",
                 !memcmp(nor + end, before + end, 0xE4000u - end) &&
                 !memcmp(nor + 0xE5000, before + 0xE5000, 0x100000 - 0xE5000));
    bad += check("update record cleared (RAM + flash)", record_cleared && nor[0xE4F06] == 0xFF);
    bad += check("no write outside the loader's windows", bad_range == 0);
    if (getenv("STALE") && end == 0x93000u)
        printf("  (note: the stale record at 0x93F00 %s)\n", nor[0x93F06] == 0xFF ? "was erased (this loader scans "
               "0x93000 up)" : "stays");
    erases = 0;
    rc = ldr_session();
    bad += check("the same package again erases nothing", rc == 0 && erases == 0);
    printf("%s\n", bad ? "SLOT LOADER TEST FAILED" : "slot loader test passed");
    return bad != 0;
}
