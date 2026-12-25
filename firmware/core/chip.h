/* LSM6DS3TR-C reader: buffer (FIFO) in continuous mode, interrupt every 13 samples. Register facts: ST datasheet DocID030071 rev 3 and AN5130 rev 1.
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef CHIP_H
#define CHIP_H
#include "recorder.h"
#ifdef __cplusplus
extern "C" {
#endif
/* cfg byte = chip codes: rate 3 52 Hz, 4 104, 5 208, 6 416 | accelerometer 0 2 g, 1 16 g, 2 4 g, 3 8 g (<< 4) | gyro 0 245 dps, 1 500, 2 1000, 3 2000 (<< 6) */
#define CFG_DEFAULT 0xD4         /* 104 Hz, 16 g, 2000 dps */
typedef struct {
    void *ctx;
    int (*read)(void *, uint8_t reg, uint8_t *, int);          /* 0 ok */
    int (*write)(void *, uint8_t reg, uint8_t);
    void (*sleep_ms)(void *, int);
    int (*stamp)(void *, uint32_t *tick);                      /* time of the last rising edge of INT1, and forget it; 0 if there was none. tick may be 0 */
    int fails;
} chip_t;
int chip_start(chip_t *c, uint8_t cfg);                        /* 0 ok, -1 no answer or wrong chip */
/* Empties the buffer into the recorder. Call on every interrupt, and again after the returned number of ms if none came. */
int chip_service(chip_t *c, recorder_t *r);
#ifdef __cplusplus
}
#endif
#endif
