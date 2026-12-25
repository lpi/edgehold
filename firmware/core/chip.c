/* SPDX-License-Identifier: Apache-2.0 */
#include "chip.h"
#define WORDS (FR_N * 6)
enum { CTRL1 = 0x06, INT1 = 0x0D, WHO = 0x0F, XL = 0x10, GY = 0x11, C3 = 0x12, TEMP = 0x20, STATUS = 0x3A, DATA = 0x3E };
static int restart_fifo(chip_t *c, uint8_t cfg) {              /* bypass clears the buffer; then continuous mode at the sensor's rate */
    uint32_t t; int e = c->write(c->ctx, 0x0A, 0);
    c->stamp(c->ctx, &t);
    return e | c->write(c->ctx, 0x0A, (uint8_t)((cfg & 15) << 3 | 6));
}
int chip_start(chip_t *c, uint8_t cfg) {
    uint8_t id = 0, odr = (uint8_t)(cfg << 4);
    if (c->read(c->ctx, WHO, &id, 1) || id != 0x6A) return -1;
    int e = c->write(c->ctx, C3, 0x01); c->sleep_ms(c->ctx, 20);                        /* software reset */
    e |= c->write(c->ctx, C3, 0x44);                                                    /* block update, address increment: both needed for the FIFO */
    e |= c->write(c->ctx, CTRL1, WORDS); e |= c->write(c->ctx, CTRL1 + 1, 0);           /* threshold in 16-bit words */
    e |= c->write(c->ctx, CTRL1 + 2, 0x09); e |= c->write(c->ctx, CTRL1 + 3, 0);        /* gyro and accelerometer, no decimation */
    e |= c->write(c->ctx, XL, (uint8_t)(odr | (cfg >> 4 & 3) << 2)); e |= c->write(c->ctx, GY, (uint8_t)(odr | (cfg >> 6 & 3) << 2));
    c->sleep_ms(c->ctx, 200);                                                           /* gyro: 70 ms and at most 6 samples to discard */
    e |= c->write(c->ctx, INT1, 0x08);                                                  /* threshold on INT1 */
    c->fails = 0; return e | restart_fifo(c, cfg) ? -1 : 0;
}
int chip_service(chip_t *c, recorder_t *r) {
    int block_ms = 1000 * FR_N / (52 << ((r->cfg & 15) - 3));
    for (int i = 0; i < 40; i++) {                                                      /* a full buffer is 26 blocks */
        uint8_t s[4], b[WORDS * 2], tb[2] = {0, 0}; int16_t v[FR_N][6]; uint32_t tick = 0, dummy;
        if (c->read(c->ctx, STATUS, s, 4)) goto bad;
        int n = s[0] | (s[1] & 7) << 8, pattern = s[2] | (s[3] & 3) << 8;
        if (s[1] & 0x40 || pattern % 6) { rc_gap(r); if (restart_fifo(c, r->cfg)) goto bad; return 2 * block_ms; }   /* overrun, or out of step */
        if (n < WORDS) { c->fails = 0; return s[1] & 0x80 ? 2 : 2 * block_ms; }
        int stamped = c->stamp(c->ctx, &tick);
        if (c->read(c->ctx, DATA, b, sizeof b)) goto bad;
        c->stamp(c->ctx, &dummy);                                                       /* an edge during the burst can be a false one: the level dips and rises again */
        if (c->read(c->ctx, TEMP, tb, 2)) goto bad;
        for (int k = 0; k < WORDS; k++) v[k / 6][k % 6] = (int16_t)(b[2 * k] | b[2 * k + 1] << 8);
        rc_block(r, v, stamped, tick, (int16_t)(tb[0] | tb[1] << 8));
    }
    return 1;
bad:                                                                                    /* some words may be gone: start again and let the clock say how much */
    rc_gap(r);
    if (++c->fails >= 3) { __atomic_store_n(&r->f_sensor, 1, __ATOMIC_RELAXED); chip_start(c, r->cfg); }
    else restart_fifo(c, r->cfg);
    return block_ms;
}
