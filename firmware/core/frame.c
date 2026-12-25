#include "frame.h"
#include <string.h>
static void w32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24); }
static uint32_t r32(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static void w16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static uint16_t r16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }
uint32_t fr_crc(const uint8_t *p, int n) {
    static const uint32_t T[16] = {0, 0x1DB71064, 0x3B6E20C8, 0x26D930AC, 0x76DC4190, 0x6B6B51F4, 0x4DB26158, 0x5005713C,
        0xEDB88320, 0xF00F9344, 0xD6D6A3E8, 0xCB61B38C, 0x9B64C2B0, 0x86D3D2D4, 0xA00AE278, 0xBDBDF21C};
    uint32_t c = ~0u;
    while (n--) { c ^= *p++; c = c >> 4 ^ T[c & 15]; c = c >> 4 ^ T[c & 15]; }
    return ~c;
}
static void w24(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); }
static uint32_t r24(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16; }
#define DATA 20
_Static_assert(DATA + FR_N * 12 + 4 == FR_SIZE, "header, samples and CRC must fill the frame exactly");
/* Near full scale: accelerometer 32439 (16 g is 32787 counts). The gyro counts 70 mdps at 2000 dps, so 2000 dps is only 28571 counts. */
static const int16_t LIM[6] = {28285, 28285, 28285, 32439, 32439, 32439};
void fr_pack(uint8_t o[FR_SIZE], frame_t *f) {
    memset(o, 0, FR_SIZE); f->clip = 0;
    for (int i = 0; i < f->n; i++) {
        int hit = 0;
        for (int a = 0; a < 6; a++) { int v = f->s[i][a]; w16(o + DATA + 12 * i + 2 * a, (uint16_t)v); hit |= v > LIM[a] || v < -LIM[a]; }
        f->clip = (uint8_t)(f->clip + hit);
    }
    o[0] = (uint8_t)(1 << 4 | f->n); o[1] = f->cfg; o[2] = (uint8_t)(f->flags << 4 | f->clip); o[3] = (uint8_t)f->temp;
    w32(o + 4, f->boot_id); w32(o + 8, f->tick); w16(o + 12, f->period); w24(o + 14, f->index);
    w24(o + 17, f->lost > 0xFFFFFF ? 0xFFFFFF : f->lost);
    w32(o + 176, fr_crc(o, 176));
}
int fr_unpack(const uint8_t p[FR_SIZE], frame_t *f) {
    int n = p[0] & 15;
    if (r32(p + 176) != fr_crc(p, 176) || p[0] >> 4 != 1 || n < 1 || n > FR_N) return -1;
    f->n = (uint8_t)n; f->cfg = p[1]; f->flags = p[2] >> 4; f->clip = p[2] & 15; f->temp = (int8_t)p[3];
    f->boot_id = r32(p + 4); f->tick = r32(p + 8); f->period = r16(p + 12); f->index = r24(p + 14); f->lost = r24(p + 17);
    for (int i = 0; i < FR_N; i++) for (int a = 0; a < 6; a++) f->s[i][a] = (int16_t)r16(p + DATA + 12 * i + 2 * a);
    return 0;
}

#define MAGIC 0x31424B53u
#define MARK (16 + RG_PER * FR_SIZE)
static int blank(ring_t *r, uint32_t a, uint32_t n) {
    uint8_t b[64];
    while (n) { uint32_t k = n < 64 ? n : 64; if (r->f.read(r->f.ctx, a, b, k)) return 0; for (uint32_t i = 0; i < k; i++) if (b[i] != 0xFF) return 0; a += k; n -= k; }
    return 1;
}
static int header(ring_t *r, uint32_t s, uint32_t *seq) {
    uint8_t h[16]; if (r->f.read(r->f.ctx, s * RG_SEC, h, 16)) return 0;
    if (r32(h) != MAGIC || r32(h + 12) != fr_crc(h, 12)) return 0;
    *seq = r32(h + 4); return 1;
}
/* Free = never written, half erased, or marked as held by the phone. Any programmed bit in the mark counts as set:
 * the mark is only started after the phone has confirmed. */
static int held(ring_t *r, uint32_t s) { uint32_t q; return header(r, s, &q) && blank(r, s * RG_SEC + MARK, 4); }
static int open_sector(ring_t *r, uint32_t s) {
    uint8_t h[16];
    if (r->f.erase(r->f.ctx, s * RG_SEC)) return -1;
    memset(h, 0xFF, 16); w32(h, MAGIC); w32(h + 4, r->seq + 1); w32(h + 12, fr_crc(h, 12));
    if (r->f.prog(r->f.ctx, s * RG_SEC, h, 16)) return -1;
    r->head = s; r->seq++; r->slot = 0; r->open = 1; return 0;
}
int rg_mount(ring_t *r, const rg_flash *f) {
    memset(r, 0, sizeof *r); r->f = *f; r->head = f->sectors - 1;
    for (uint32_t s = 0; s < f->sectors; s++) { uint32_t q; if (header(r, s, &q) && q > r->seq) { r->seq = q; r->head = s; r->open = 1; } }
    /* Continue after the last touched slot; a torn slot is skipped, never rewritten. */
    if (r->open) for (r->slot = RG_PER; r->slot && blank(r, r->head * RG_SEC + 16 + (r->slot - 1) * FR_SIZE, FR_SIZE);) r->slot--;
    if (r->open && !held(r, r->head)) r->slot = RG_PER;
    return 0;
}
int rg_append(ring_t *r, const uint8_t fr[FR_SIZE]) {
    if (!r->open || r->slot >= RG_PER) {
        uint32_t s = (r->head + 1) % r->f.sectors;
        if (held(r, s)) { r->dropped++; return 1; }
        if (open_sector(r, s)) return -1;
    }
    uint32_t a = r->head * RG_SEC + 16 + r->slot++ * FR_SIZE;
    return r->f.prog(r->f.ctx, a, fr, FR_SIZE) ? -1 : 0;
}
void rg_scan(ring_t *r, void (*cb)(void *, uint32_t, const uint8_t *), void *arg) {
    for (uint32_t i = 1; i <= r->f.sectors; i++) {
        uint32_t s = (r->head + i) % r->f.sectors; uint8_t b[FR_SIZE]; frame_t f;
        if (!held(r, s)) continue;
        for (uint32_t k = 0; k < RG_PER; k++)
            if (!r->f.read(r->f.ctx, s * RG_SEC + 16 + k * FR_SIZE, b, FR_SIZE) && !fr_unpack(b, &f)) cb(arg, s, b);
    }
}
int rg_release(ring_t *r, uint32_t s) {
    static const uint8_t z[4] = {0, 0, 0, 0};
    if (s == r->head && r->slot < RG_PER) return -1;
    return r->f.prog(r->f.ctx, s * RG_SEC + MARK, z, 4);
}
void rg_fresh(ring_t *r) { if (r->open && r->slot) r->slot = RG_PER; }
int rg_held(ring_t *r, uint32_t s) { return held(r, s); }
int rg_read(ring_t *r, uint32_t s, uint32_t k, uint8_t b[FR_SIZE], frame_t *f) {
    return r->f.read(r->f.ctx, s * RG_SEC + 16 + k * FR_SIZE, b, FR_SIZE) || fr_unpack(b, f) ? -1 : 0;
}
