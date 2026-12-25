/* Boot recorder: raw 180-byte frame and append-only flash ring. C99, no allocation, no floats, no clock, no radio.
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef FRAME_H
#define FRAME_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
#define FR_SIZE 180
#define FR_N 13                 /* samples per frame */
/* 20-byte header + 13 x 12 bytes of samples + CRC = 180. Little endian:
 *  0 u8  version (high 4 bits, 1) and n (low 4 bits, 1..13; unused samples are zero)
 *  1 u8  cfg        bits 0-3 rate, 4-5 accelerometer range, 6-7 gyro range, in the chip's own codes (chip.h)
 *  2 u8  flags (high 4 bits) and clip (low 4 bits: samples with any axis within about 1 % of full scale)
 *  3 i8  temp       die temperature in 0.5 C steps, 0 = 25 C
 *  4 u32 boot_id    random at each reset: a new id means no continuity
 *  8 u32 tick       32768 Hz tick of the first sample (wraps after 36.4 h)
 * 12 u16 period     fitted sample period in 1/64 tick (0.48 us); 1/256 would overflow at 104 Hz
 * 14 u24 index      frame number since reset; first sample = 13 x index. Lasts 6 days at 416 Hz.
 * 17 u24 lost       whole frames just before this one that were never stored (0 = continuous).
 *                   Lets the phone tell 'gone for good' from 'ask again'. After an overrun, drop to a frame boundary.
 * 20 i16 s[13][6]   gyro xyz, accel xyz, raw counts
 * 176 u32 CRC-32 (zlib) */
typedef struct { uint8_t cfg, flags, n, clip; uint32_t boot_id, index, tick, lost; uint16_t period; int8_t temp; int16_t s[FR_N][6]; } frame_t;
uint32_t fr_crc(const uint8_t *p, int n);
void fr_pack(uint8_t out[FR_SIZE], frame_t *f);          /* fills in f->clip */
int fr_unpack(const uint8_t in[FR_SIZE], frame_t *f);    /* 0 ok, -1 bad */

/* Ring. Sector = 16-byte header, 22 frames, then a 4-byte "phone has all of this" mark that is programmed later. */
#define RG_SEC 4096
#define RG_PER 22
typedef struct {
    void *ctx; uint32_t sectors;
    int (*read)(void *, uint32_t addr, void *, uint32_t);
    int (*prog)(void *, uint32_t addr, const void *, uint32_t);
    int (*erase)(void *, uint32_t addr);
} rg_flash;
typedef struct { rg_flash f; uint32_t head, seq, slot; uint32_t dropped; int open; } ring_t;
int rg_mount(ring_t *r, const rg_flash *f);
/* 0 stored; 1 ring is full of frames the phone does not have, frame dropped and counted; -1 flash error */
int rg_append(ring_t *r, const uint8_t fr[FR_SIZE]);
/* Visits stored valid frames, oldest first. */
void rg_scan(ring_t *r, void (*cb)(void *, uint32_t sector, const uint8_t *fr), void *arg);
/* Call once the phone has confirmed every frame in this sector. The sector being written cannot be released. */
int rg_release(ring_t *r, uint32_t sector);
/* The next append starts a new sector, so that every sector holds frames of one restart only. Call after rg_mount. */
void rg_fresh(ring_t *r);
/* 1 if the sector holds frames the phone has not confirmed. */
int rg_held(ring_t *r, uint32_t sector);
/* Reads one slot. 0 if it holds a valid frame, whose raw bytes go to b and fields to f. */
int rg_read(ring_t *r, uint32_t sector, uint32_t slot, uint8_t b[FR_SIZE], frame_t *f);
#ifdef __cplusplus
}
#endif
#endif
