/* SPDX-License-Identifier: Apache-2.0 */
#include "sclock.h"
#include <string.h>
#define FR 18                      /* fraction bits of the slope */
#define SPAN 1024                  /* samples; keeps every product below 2^62 */
void sc_init(sclock_t *c, uint32_t p) { memset(c, 0, sizeof *c); c->nominal = c->held = p; }
static int64_t rdiv(int64_t a, int64_t b) { return (a >= 0 ? a + b / 2 : a - b / 2) / b; }
/* Line through the stamps, relative to the newest one: tick = newest + (off + slope * x) >> FR */
static int line(const sclock_t *c, int64_t *off, int64_t *slope) {
    if (!c->k) return -1;
    int64_t sx = 0, sy = 0, sxx = 0, sxy = 0; int k = 0, last = (c->at + SC_W - 1) % SC_W;
    for (int i = 0; i < c->k; i++) {
        int j = (last + SC_W - i) % SC_W; int64_t x = (int32_t)(c->n[j] - c->n[last]), y = (int32_t)(c->t[j] - c->t[last]);
        if (x < -SPAN) break;
        sx += x; sy += y; sxx += x * x; sxy += x * y; k++;
    }
    int64_t den = k * sxx - sx * sx, s = (int64_t)c->held << (FR - 6);
    if (den > 0) {
        int64_t f = rdiv((k * sxy - sx * sy) << FR, den), nom = (int64_t)c->nominal << (FR - 6);
        if (f > nom - nom / 8 && f < nom + nom / 8) s = f;     /* a fit more than 12.5 % off is a fault, not a rate */
    }
    *slope = s; *off = rdiv((sy << FR) - s * sx, k); return 0;
}
void sc_gap(sclock_t *c) { c->held = sc_period(c); c->k = c->at = 0; }
void sc_add(sclock_t *c, uint32_t n, uint32_t t) { c->n[c->at] = n; c->t[c->at] = t; c->at = (c->at + 1) % SC_W; if (c->k < SC_W) c->k++; }
int sc_at(const sclock_t *c, uint32_t n, uint32_t *tick) {
    int64_t o, s; if (line(c, &o, &s)) return -1;
    int last = (c->at + SC_W - 1) % SC_W;
    *tick = c->t[last] + (uint32_t)((o + s * (int32_t)(n - c->n[last]) + (1 << (FR - 1))) >> FR); return 0;
}
uint32_t sc_period(const sclock_t *c) { int64_t o, s; return line(c, &o, &s) ? c->held : (uint32_t)((s + (1 << (FR - 7))) >> (FR - 6)); }
int sc_settled(const sclock_t *c) { return c->k >= 4; }
