/* SPDX-License-Identifier: Apache-2.0 */
#include "recorder.h"
#include <string.h>
#define GET(p) __atomic_load_n(&(p), __ATOMIC_ACQUIRE)
#define PUT(p, v) __atomic_store_n(&(p), (v), __ATOMIC_RELEASE)
#define M24 0xFFFFFFu
#define HZ 32768u
#define FIRMWARE 1
static void p16(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static void p24(uint8_t *p, uint32_t v) { p16(p, v); p[2] = (uint8_t)(v >> 16); }
static void p32(uint8_t *p, uint32_t v) { p24(p, v); p[3] = (uint8_t)(v >> 24); }
static uint32_t g24(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16; }
static uint32_t g32(const uint8_t *p) { return g24(p) | (uint32_t)p[3] << 24; }
static int32_t d24(uint32_t a, uint32_t b) { return (int32_t)((a - b) << 8) >> 8; }      /* a - b across the wrap */
static void lock(recorder_t *r, int on) { if (r->lock) r->lock(r->lock_ctx, on); }

int rc_cfg_ok(uint8_t cfg) { int o = cfg & 15; return o >= 3 && o <= 6; }
static uint32_t nominal(uint8_t cfg) { return 64 * HZ / (52u << ((cfg & 15) - 3)); }
void rc_begin(recorder_t *r, uint32_t boot, uint8_t cfg, uint8_t side) {
    memset(r, 0, sizeof *r); r->boot = boot; r->cfg = cfg; r->side = side; r->rnd = boot | 1; r->temp = -128;
    sc_init(&r->clk, nominal(cfg));
}
int rc_mount(recorder_t *r, const rg_flash *f, void (*lk)(void *, int), void *ctx) {
    r->lock = lk; r->lock_ctx = ctx;
    if (f->sectors > RC_SECTORS || rg_mount(&r->ring, f)) return -1;
    for (uint32_t s = 0; s < f->sectors; s++) {
        uint8_t b[FR_SIZE]; frame_t a; rc_sector *t = &r->sec[s];
        if (!rg_held(&r->ring, s)) continue;
        for (uint32_t k = 0; k < RG_PER && !t->used; k++)
            if (!rg_read(&r->ring, s, k, b, &a)) { t->used = 1; t->boot = a.boot_id; t->first = t->last = a.index; }
        for (uint32_t k = RG_PER; t->used && k-- > 0;) if (!rg_read(&r->ring, s, k, b, &a)) { t->last = a.index; break; }
    }
    rg_fresh(&r->ring); return 0;
}

/* ---- sensor reader ---- */
void rc_gap(recorder_t *r) {
    if (r->gap != 1) { r->gap = 1; r->gap_known = !sc_at(&r->clk, r->index * FR_N, &r->gap_tick); }
    sc_gap(&r->clk);
}
void rc_block(recorder_t *r, int16_t s[FR_N][6], int stamped, uint32_t tick, int16_t temp_raw) {
    if (stamped) {
        uint32_t p = sc_period(&r->clk);
        if (r->gap == 1) {                                  /* missing time, in whole frames, so that index x 13 stays a sample number */
            int64_t miss = r->gap_known ? (int32_t)(tick - r->gap_tick) * (int64_t)64 / p - (FR_N - 1) : 0;
            uint32_t k = miss > FR_N ? (uint32_t)((miss + FR_N / 2) / FR_N) : 1;
            r->index += k; r->lost_q += k; r->gap = 2;      /* counted; the next frame still carries the flag */
        }
        sc_add(&r->clk, r->index * FR_N + FR_N - 1, tick); r->unstamped = 0; __atomic_store_n(&r->f_sensor, 0, __ATOMIC_RELAXED);
    } else if (r->unstamped < 255 && ++r->unstamped > 32) __atomic_store_n(&r->f_sensor, 1, __ATOMIC_RELAXED);   /* interrupt line dead: times only run on the old fit */
    int t = (temp_raw + (temp_raw >= 0 ? 64 : -64)) / 128; t = t > 127 ? 127 : t < -127 ? -127 : t;
    __atomic_store_n(&r->temp, (int8_t)t, __ATOMIC_RELAXED);
    uint32_t first, wr = r->q_wr;
    if (sc_at(&r->clk, r->index * FR_N, &first)) return;    /* no stamp yet since the start or the gap; the next stamp will count this block as missing */
    if (wr - GET(r->q_rd) >= RC_Q) { r->index++; r->lost_q++; return; }
    frame_t *f = &r->q[wr % RC_Q];
    f->cfg = r->cfg; f->flags = (uint8_t)((r->gap ? 1 : 0) | (sc_settled(&r->clk) ? 0 : 2)); f->n = FR_N; f->clip = 0;
    f->boot_id = r->boot; f->index = r->index & M24; f->tick = first; f->lost = r->lost_q; f->period = (uint16_t)sc_period(&r->clk); f->temp = (int8_t)t;
    memcpy(f->s, s, sizeof f->s);
    r->gap = 0; r->lost_q = 0; r->index++; PUT(r->q_wr, wr + 1);
}

/* ---- storer ---- */
int rc_store(recorder_t *r) {
    uint32_t rd = r->q_rd; if (rd == GET(r->q_wr)) return 0;
    static union { uint32_t align; uint8_t b[FR_SIZE]; } u;
    frame_t *f = &r->q[rd % RC_Q]; uint32_t idx = f->index;
    f->lost += r->lost_s; r->lost_s = f->lost; fr_pack(u.b, f); PUT(r->q_rd, rd + 1);
    lock(r, 1);
    int e = rg_append(&r->ring, u.b);
    if (e == 0) {
        rc_sector *t = &r->sec[r->ring.head];
        if (r->ring.slot == 1 || !t->used) { t->used = 1; t->boot = r->boot; t->first = idx; }
        t->last = idx; r->lost_s = 0;
    } else r->lost_s++;
    lock(r, 0);
    __atomic_store_n(&r->f_full, e == 1, __ATOMIC_RELAXED); __atomic_store_n(&r->f_flash, e < 0, __ATOMIC_RELAXED);
    PUT(r->next_index, (idx + 1) & M24);
    uint32_t w = r->l_wr;
    if (GET(r->live_on) && w - GET(r->l_rd) < RC_LIVE) { memcpy(r->live[w % RC_LIVE], u.b, FR_SIZE); PUT(r->l_wr, w + 1); }
    return 1;
}

/* ---- radio link ---- */
void rc_link_reset(recorder_t *r, uint32_t now) {
    rc_live(r, 0); r->n_req = 0; r->p_rd = r->p_wr; r->out_len = r->out_kind = 0; r->beat_at = r->cycle = now;
}
void rc_mtu(recorder_t *r, int mtu) { r->narrow = mtu < FR_SIZE + 3; }
void rc_live(recorder_t *r, int on) {
    if (r->narrow) on = 0;
    if (on && !r->live_on) PUT(r->l_rd, GET(r->l_wr));
    PUT(r->live_on, (uint8_t)on);
}
uint8_t rc_flags(const recorder_t *r) {
    int8_t t = __atomic_load_n(&r->temp, __ATOMIC_RELAXED);
    return (uint8_t)((__atomic_load_n(&r->f_full, __ATOMIC_RELAXED) ? RF_FULL : 0) | (__atomic_load_n(&r->f_flash, __ATOMIC_RELAXED) ? RF_FLASH : 0) |
        (r->low ? RF_LOW : 0) | (__atomic_load_n(&r->f_sensor, __ATOMIC_RELAXED) ? RF_SENSOR : 0) | (r->charger ? RF_CHARGER : 0) |
        /* A cell must not be charged below 0 C. The chip may read 15 C too warm (datasheet table 5), so call it cold below 15 C. Unknown is cold. */
        (t < -20 ? RF_COLD : 0));
}
void rc_power(recorder_t *r, uint16_t mv, int charger) { r->mv = mv; r->charger = (uint8_t)charger; r->low = mv < (r->low ? 3600 : 3500); }
void rc_info(const recorder_t *r, uint8_t o[20], const uint8_t id[8], uint16_t why) {
    o[0] = 1; o[1] = r->side; o[2] = r->cfg; o[3] = FIRMWARE; p32(o + 4, r->boot); memcpy(o + 8, id, 8);
    p16(o + 16, r->ring.f.sectors * RG_PER); p16(o + 18, why);
}
static uint8_t *reply(recorder_t *r, uint8_t op, int len) {
    uint8_t *b = r->rep[r->p_wr % RC_REP].b; r->rep[r->p_wr++ % RC_REP].len = (uint8_t)len; b[0] = op; return b;
}
static void refuse(recorder_t *r, uint8_t op, uint8_t why) { uint8_t *b = reply(r, 0xFF, 3); b[1] = op; b[2] = why; }
int rc_cmd_ready(const recorder_t *r) { return r->p_wr - r->p_rd < RC_REP; }
static uint32_t release(recorder_t *r, uint32_t boot, int all, uint32_t upto) {
    uint32_t n = 0;
    for (uint32_t s = 0; s < r->ring.f.sectors; s++) {
        lock(r, 1); rc_sector *t = &r->sec[s];                /* one sector at a time, so the storer gets its turn */
        if (t->used && t->boot == boot && (all || d24(t->last, upto) <= 0) && !rg_release(&r->ring, s)) { t->used = 0; n++; }
        lock(r, 0);
    }
    return n;
}
static void list(recorder_t *r) {
    uint8_t *b = reply(r, 0x81, 2); int n = 0; b[1] = 0;
    lock(r, 1);
    for (uint32_t i = 1; i <= r->ring.f.sectors; i++) {       /* oldest first */
        const rc_sector *t = &r->sec[(r->ring.head + i) % r->ring.f.sectors]; int j = 0;
        if (!t->used) continue;
        while (j < n && g32(b + 2 + 10 * j) != t->boot) j++;
        if (j == 17) continue;
        if (j == n) { p32(b + 2 + 10 * n, t->boot); p24(b + 6 + 10 * n, t->first); n++; }
        p24(b + 9 + 10 * j, t->last);
    }
    lock(r, 0);
    b[1] = (uint8_t)n; r->rep[(r->p_wr - 1) % RC_REP].len = (uint8_t)(2 + 10 * n);
}
void rc_cmd(recorder_t *r, const uint8_t *d, int len) {
    static const uint8_t want[7] = {0, 1, 11, 8, 1, 3, 5};
    if (len < 1) return;
    if (d[0] < 1 || d[0] > 6) { refuse(r, d[0], 1); return; }
    if (len != want[d[0]]) { refuse(r, d[0], 2); return; }
    uint8_t *b; uint32_t boot = len >= 5 ? g32(d + 1) : 0, n;
    switch (d[0]) {
    case 1: list(r); break;
    case 2:
        if (r->narrow) { refuse(r, 2, 5); break; }
        if (r->n_req == RC_REQ) { refuse(r, 2, 4); break; }
        r->req[r->n_req].boot = boot; r->req[r->n_req].first = g24(d + 5); r->req[r->n_req].count = g24(d + 8);
        r->req[r->n_req].done = r->req[r->n_req].sent = 0; r->n_req++; break;
    case 3: n = release(r, boot, 0, g24(d + 5)); b = reply(r, 0x83, 10); memcpy(b + 1, d + 1, 7); p16(b + 8, n); break;
    case 4: r->n_req = 0; if (r->out_kind == RC_STORED) r->out_len = r->out_kind = 0; reply(r, 0x84, 1); break;
    case 5:
        if (!rc_cfg_ok(d[1]) || d[2] > 2) { refuse(r, 5, 3); break; }
        r->set_cfg = d[1]; r->set_side = d[2]; r->set = 1; reply(r, 0x85, 1); break;
    default: n = release(r, boot, 1, 0); b = reply(r, 0x86, 7); memcpy(b + 1, d + 1, 4); p16(b + 5, n);
    }
}
/* Next stored frame of the first request into r->out. 0 if the request is finished. */
static int fetch(recorder_t *r) {
    uint32_t boot = r->req[0].boot; int ok = 0;
    lock(r, 1);
    while (!ok && r->req[0].done < r->req[0].count) {
        uint32_t want = (r->req[0].first + r->req[0].done) & M24, skip = M24, at = RC_SECTORS;
        for (uint32_t s = 0; s < r->ring.f.sectors; s++) {    /* the sector with this frame, or else the next one that has any */
            const rc_sector *t = &r->sec[s];
            if (!t->used || t->boot != boot || d24(t->last, want) < 0) continue;
            uint32_t k = d24(t->first, want) > 0 ? (uint32_t)d24(t->first, want) : 0;
            if (k < skip) { skip = k; at = s; }
        }
        if (at == RC_SECTORS || skip >= r->req[0].count - r->req[0].done) { r->req[0].done = r->req[0].count; break; }
        want = (want + skip) & M24; r->req[0].done += skip;
        const rc_sector *t = &r->sec[at]; frame_t f; uint32_t guess = (uint32_t)d24(want, t->first), best = M24, slot = 0;
        if (guess < RG_PER && !rg_read(&r->ring, at, guess, r->out, &f) && f.boot_id == boot && f.index == want) ok = 1;
        else {                                                /* frames that were never stored shift the slots: take the next one there is */
            for (uint32_t k = 0; k < RG_PER; k++)
                if (!rg_read(&r->ring, at, k, r->out, &f) && f.boot_id == boot && d24(f.index, want) >= 0 && (uint32_t)d24(f.index, want) < best) {
                    best = (uint32_t)d24(f.index, want); slot = k;
                }
            if (best == M24) best = (uint32_t)d24(t->last, want);
            else if (best < r->req[0].count - r->req[0].done) ok = !rg_read(&r->ring, at, slot, r->out, &f);
            r->req[0].done += best;
        }
        r->req[0].done++;
    }
    if (r->req[0].done > r->req[0].count) r->req[0].done = r->req[0].count;
    lock(r, 0);
    return ok;
}
int rc_link_next(recorder_t *r, uint32_t now, uint8_t ahead) {
    if (r->out_len && r->out_kind != RC_BEAT) return r->out_kind;
    r->out_len = r->out_kind = 0;
    if (r->p_rd != r->p_wr) {
        r->out_len = r->rep[r->p_rd % RC_REP].len; memcpy(r->out, r->rep[r->p_rd % RC_REP].b, (size_t)r->out_len);
        return r->out_kind = RC_CONTROL;
    }
    if ((int32_t)(now - r->beat_at) >= 0) {
        uint8_t *b = r->out; p32(b, r->boot); p32(b + 4, now); p24(b + 8, GET(r->next_index)); b[11] = ahead; p16(b + 12, r->mv);
        b[14] = (uint8_t)__atomic_load_n(&r->temp, __ATOMIC_RELAXED); b[15] = rc_flags(r); r->out_len = 16; return r->out_kind = RC_BEAT;
    }
    if (r->l_rd != GET(r->l_wr)) {
        memcpy(r->out, r->live[r->l_rd % RC_LIVE], FR_SIZE); PUT(r->l_rd, r->l_rd + 1); r->out_len = FR_SIZE; return r->out_kind = RC_LIVEF;
    }
    if (now - r->cycle >= 15 * HZ) r->cycle = now;
    if (r->n_req && now - r->cycle >= 2 * HZ) {               /* quiet for 2 s in every 15 s, so that some beats are not stuck in a queue */
        if (fetch(r)) { r->req[0].sent++; r->out_len = FR_SIZE; return r->out_kind = RC_STORED; }
        uint8_t *b = reply(r, 0x82, 14); p32(b + 1, r->req[0].boot); p24(b + 5, r->req[0].first); p24(b + 8, r->req[0].count); p24(b + 11, r->req[0].sent);
        memmove(&r->req[0], &r->req[1], sizeof r->req[0] * (size_t)(--r->n_req));
        return rc_link_next(r, now, ahead);
    }
    return RC_NONE;
}
void rc_link_sent(recorder_t *r, uint32_t now) {
    if (r->out_kind == RC_CONTROL) r->p_rd++;
    if (r->out_kind == RC_BEAT) {                             /* 150 to 350 ms: a fixed spacing could always miss the radio slot by the same amount */
        r->rnd ^= r->rnd << 13; r->rnd ^= r->rnd >> 17; r->rnd ^= r->rnd << 5; r->beat_at = now + HZ * 3 / 20 + r->rnd % (HZ / 5);
    }
    r->out_len = r->out_kind = 0;
}
