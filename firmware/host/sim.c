/* Fake sensor, fake slow flash and virtual time around the real core code, for test_firmware.py. Time unit: crystal ticks (double).
 * The fake sensor has the datasheet's 2048-word buffer, fills word by word also while it is being read, and raises the interrupt line at its true, off-label rate.
 * It is our reading of the datasheet, not a real chip. SPDX-License-Identifier: Apache-2.0 */
#include "chip.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CAP 2046
#define MS 32.768
typedef struct {
    recorder_t r; chip_t c;
    double now, period, next, wake, store_free, reader_off;   /* next: time of the next sample; wake: next reader run */
    uint32_t made, fifo_first; int level, popped, over, on, dead, thr, inton; uint8_t reg[128];
    double edge; int has_edge, late;                            /* late: worst interrupt delay in ticks */
    uint8_t *mem; uint32_t sectors; double busy, stall_p, stall_ms, lag; int flash_dead; uint32_t seed; uint32_t blocks, maxq;
} sim_t;
static double rnd(sim_t *s) { s->seed = s->seed * 1664525u + 1013904223u; return (s->seed >> 8) / 16777216.0; }
static void advance(sim_t *s, double t) {
    while (s->on && s->next <= t) {
        int before = s->level;
        if (s->level + 6 > CAP) { s->over = 1; s->level -= 6; s->fifo_first++; }
        s->level += 6; s->made++;
        if (before < s->thr && s->level >= s->thr && s->inton) {
            s->edge = s->next + 0.2 + (rnd(s) < 0.1 ? rnd(s) * s->late : 0); s->has_edge = 1;
        }
        s->next += s->period;
    }
    if (t > s->now) s->now = t;
}
/* Sample k carries its own number: gyro x, y = low and high half. The rest is a pattern. */
int16_t sim_word(uint32_t k, int a) { return a == 0 ? (int16_t)k : a == 1 ? (int16_t)(k >> 16) : (int16_t)(k * 2654435761u >> (a * 3)); }
static int rd(void *v, uint8_t reg, uint8_t *b, int n) {
    sim_t *s = v; if (s->dead) { advance(s, s->now + 3); return -1; }
    advance(s, s->now + 3 * 0.74);                              /* address bytes: 22.5 us a byte at 400 kHz */
    for (int i = 0; i < n; i++) {
        int g = reg + i;
        if (reg == 0x3E) {
            int w = s->popped % 6; int16_t x = s->level > 0 ? sim_word(s->fifo_first, w) : 0x7FFF;
            b[i] = (uint8_t)(i & 1 ? (uint16_t)x >> 8 : x);
            if (i & 1 && s->level > 0) { s->level--; if (++s->popped == 6) { s->popped = 0; s->fifo_first++; } }
        } else if (g == 0x3A) b[i] = (uint8_t)(s->over ? 0 : s->level);
        else if (g == 0x3B) b[i] = (uint8_t)((s->level >= s->thr ? 0x80 : 0) | (s->over ? 0x40 : 0) | (s->over ? 0 : s->level >> 8));
        else if (g == 0x3C) b[i] = (uint8_t)s->popped;
        else if (g == 0x3D) b[i] = 0;
        else if (g == 0x20) b[i] = 0x80; else if (g == 0x21) b[i] = 0xEC;                 /* -19.5 C from 25 C: 5.5 C */
        else b[i] = g == 0x0F ? 0x6A : s->reg[g & 127];
        advance(s, s->now + 0.74);
    }
    return 0;
}
static int wr(void *v, uint8_t reg, uint8_t x) {
    sim_t *s = v; advance(s, s->now + 2.2); if (s->dead) return -1;
    s->reg[reg & 127] = x; s->thr = s->reg[6] | (s->reg[7] & 7) << 8; s->inton = s->reg[0x0D] & 8;
    if (reg == 0x0A) {
        if ((x & 7) == 0) { s->on = s->level = s->popped = s->over = 0; }
        else { s->on = 1; while (s->next <= s->now) { s->next += s->period; s->made++; } s->fifo_first = s->made; }   /* sampling never stops; the buffer was off */
    }
    return 0;
}
static void slp(void *v, int ms) { sim_t *s = v; advance(s, s->now + ms * MS); }
static int stamp(void *v, uint32_t *t) {
    sim_t *s = v; int ok = s->has_edge && s->edge <= s->now;
    if (ok) { *t = (uint32_t)(int64_t)s->edge; s->has_edge = 0; } return ok;
}
static int fr(void *v, uint32_t a, void *p, uint32_t n) { sim_t *s = v; memcpy(p, s->mem + a, n); return 0; }
static void stall(sim_t *s) { if (rnd(s) < s->stall_p) s->busy += rnd(s) * s->stall_ms * MS; }
static int fp(void *v, uint32_t a, const void *p, uint32_t n) {
    sim_t *s = v; if (s->flash_dead) return -1;
    for (uint32_t i = 0; i < n; i++) s->mem[a + i] &= ((const uint8_t *)p)[i];
    s->busy += MS * (2 + rnd(s)) * (1 + (a % 256 + n > 256)); stall(s); return 0;
}
static int fe(void *v, uint32_t a) { sim_t *s = v; if (s->flash_dead) return -1; memset(s->mem + a, 0xFF, 4096); s->busy += MS * (8 + 12 * rnd(s)); stall(s); return 0; }

sim_t *sim_new(uint32_t sectors, double rate, double t0, uint32_t seed) {
    sim_t *s = calloc(1, sizeof *s); s->mem = malloc(sectors * 4096u); memset(s->mem, 0xFF, sectors * 4096u);
    s->sectors = sectors; s->period = 32768 / rate; s->now = t0; s->seed = seed; s->late = 10; return s;
}
recorder_t *sim_rec(sim_t *s) { return &s->r; }
uint8_t *sim_mem(sim_t *s) { return s->mem; }
double sim_now(sim_t *s) { return s->now; }
double sim_get(sim_t *s, int what) { return what == 0 ? s->made : what == 1 ? s->next : what == 2 ? s->maxq : s->r.index; }
void sim_free(sim_t *s) { free(s->mem); free(s); }
void sim_flash(sim_t *s, double p, double ms, int dead) { s->stall_p = p; s->stall_ms = ms; s->flash_dead = dead; }
void sim_reader_off(sim_t *s, double until) { s->reader_off = until; }
void sim_lag(sim_t *s, double ticks) { s->lag = ticks; }           /* the reader starts late by up to this */
void sim_i2c(sim_t *s, int dead) { s->dead = dead; }
void sim_index(sim_t *s, uint32_t i) { s->r.index = i; }
/* Power on: random memory content outside the flash is not modelled, everything in RAM starts afresh. */
int sim_boot(sim_t *s, uint32_t boot, uint8_t cfg) {
    rg_flash f = {s, s->sectors, fr, fp, fe}; chip_t c = {s, rd, wr, slp, stamp, 0};
    s->c = c; s->has_edge = 0; s->on = s->level = s->popped = s->over = 0; memset(s->reg, 0, sizeof s->reg);
    s->next = s->now + 1; rc_begin(&s->r, boot, cfg, 1); s->busy = 0;
    if (rc_mount(&s->r, &f, 0, 0)) return -1;
    int e = chip_start(&s->c, cfg); s->wake = s->now; s->store_free = s->now; return e;
}
/* Runs reader and storer until `until`. The storer is as slow as its flash; the reader preempts it. */
void sim_run(sim_t *s, double until) {
    while (1) {
        double t = s->wake;                                     /* timeout, or the interrupt if that comes first */
        while (!s->has_edge && s->on && s->next < t && s->next < until) advance(s, s->next);
        if (s->has_edge && s->edge + 1 < t) t = s->edge + 1 + rnd(s) * s->lag;
        if (t < s->reader_off) t = s->reader_off;
        while (s->store_free < t && s->store_free < until) {    /* storer steps that start before the reader runs */
            s->busy = 0; int did = rc_store(&s->r); s->store_free += did ? s->busy + 1 : 33;
        }
        if (t >= until) { advance(s, until); return; }
        advance(s, t); int ms = chip_service(&s->c, &s->r); s->wake = s->now + ms * MS;
        uint32_t q = s->r.q_wr - s->r.q_rd; if (q > s->maxq) s->maxq = q;
    }
}
/* for the Python side */
int sim_link_next(sim_t *s, uint32_t now, int ahead, uint8_t *out, int *kind) { *kind = rc_link_next(&s->r, now, (uint8_t)ahead); memcpy(out, s->r.out, 180); return s->r.out_len; }
