/* The recorder without its hardware. Three callers, which never wait for each other:
 *   sensor reader  rc_block, rc_gap      only memory, never flash or radio
 *   storer         rc_store              writes the flash, then offers the frame to the radio
 *   radio link     rc_link_*, rc_cmd     sends beats, live frames, then frames the phone asked for
 * Bytes on air: ../PROTOCOL.md. SPDX-License-Identifier: Apache-2.0 */
#ifndef RECORDER_H
#define RECORDER_H
#include "frame.h"
#include "sclock.h"
#ifdef __cplusplus
extern "C" {
#endif
#define RC_Q 64                  /* frames in memory between reader and storer: 8 s at 104 Hz, 2 s at 416 Hz. Power of two */
#define RC_LIVE 16               /* frames waiting for the radio. Power of two */
#define RC_SECTORS 504           /* of 512; the last 32 KiB stay free */
#define RC_REQ 8
#define RC_REP 4                 /* Power of two */
enum { RC_NONE, RC_CONTROL, RC_BEAT, RC_LIVEF, RC_STORED };                       /* what rc_link_next offers */
enum { RF_FULL = 1, RF_FLASH = 2, RF_LOW = 4, RF_COLD = 8, RF_SENSOR = 16, RF_CHARGER = 32 };   /* beat flags */
typedef struct { uint32_t boot, first, last; uint8_t used; } rc_sector;           /* first and last frame index, 24 bits */
typedef struct {
    /* fixed after rc_begin */
    uint32_t boot; uint8_t cfg, side;
    /* sensor reader */
    sclock_t clk; uint32_t index, lost_q, gap_tick; uint8_t gap, gap_known; int8_t temp; uint8_t unstamped;
    /* reader -> storer */
    frame_t q[RC_Q]; uint32_t q_wr, q_rd;
    /* storer */
    ring_t ring; rc_sector sec[RC_SECTORS]; uint32_t lost_s; uint32_t next_index;
    void (*lock)(void *, int); void *lock_ctx;                                    /* 1 take, 0 give; guards ring and sec */
    /* storer -> link */
    uint8_t live[RC_LIVE][FR_SIZE]; uint32_t l_wr, l_rd; uint8_t live_on;
    /* link */
    struct { uint32_t boot, first, count, done, sent; } req[RC_REQ]; int n_req;
    struct { uint8_t len, b[180]; } rep[RC_REP]; uint32_t p_wr, p_rd;
    uint8_t out[FR_SIZE]; int out_len, out_kind; uint32_t beat_at, cycle, rnd; uint16_t mv; uint8_t low, charger;
    uint8_t set, set_cfg, set_side;                                               /* the phone asked for new settings: save, then restart */
    uint8_t f_full, f_flash, f_sensor, narrow;
} recorder_t;

/* Start of a restart. boot must be fresh random. cfg must pass rc_cfg_ok. */
int rc_cfg_ok(uint8_t cfg);
void rc_begin(recorder_t *r, uint32_t boot, uint8_t cfg, uint8_t side);
int rc_mount(recorder_t *r, const rg_flash *f, void (*lock)(void *, int), void *ctx);

/* 13 samples, gyro first. stamped: tick is when the 13th was ready. temp_raw: 256 per degree, 0 at 25 C. */
void rc_block(recorder_t *r, int16_t s[FR_N][6], int stamped, uint32_t tick, int16_t temp_raw);
void rc_gap(recorder_t *r);      /* samples were lost before the next block; how many follows from its stamp */

int rc_store(recorder_t *r);     /* handles one frame; 0 if there was none */

void rc_link_reset(recorder_t *r, uint32_t now);                                  /* on connect and disconnect */
void rc_live(recorder_t *r, int on);                                              /* the phone subscribed to live frames */
void rc_mtu(recorder_t *r, int mtu);                                                /* below 183 no frame is sent */
void rc_power(recorder_t *r, uint16_t mv, int charger);
void rc_cmd(recorder_t *r, const uint8_t *d, int len);
int rc_cmd_ready(const recorder_t *r);                                            /* 0: replies are waiting, call rc_cmd later */
/* Returns what to send next (RC_NONE: nothing), in r->out, r->out_len. Offer it again until it went out, then call rc_link_sent. */
int rc_link_next(recorder_t *r, uint32_t now, uint8_t ahead);
void rc_link_sent(recorder_t *r, uint32_t now);
void rc_info(const recorder_t *r, uint8_t out[20], const uint8_t id[8], uint16_t reset_reason);
uint8_t rc_flags(const recorder_t *r);
#ifdef __cplusplus
}
#endif
#endif
