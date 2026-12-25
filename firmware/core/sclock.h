/* Turns interrupt stamps into sample times: a straight line through the last 32 (sample number, crystal tick) pairs. Integers only.
 * The chip's real rate is several percent off its label, so the period is fitted, never assumed. SPDX-License-Identifier: Apache-2.0 */
#ifndef SCLOCK_H
#define SCLOCK_H
#include <stdint.h>
#define SC_W 32
typedef struct { uint32_t n[SC_W], t[SC_W]; int k, at; uint32_t nominal, held; } sclock_t;   /* periods in 1/64 tick */
void sc_init(sclock_t *c, uint32_t period64);
void sc_gap(sclock_t *c);                                   /* forget the stamps, keep the period */
void sc_add(sclock_t *c, uint32_t n, uint32_t tick);        /* sample number n was ready at tick */
int sc_at(const sclock_t *c, uint32_t n, uint32_t *tick);   /* time of sample n; -1 if there is no stamp yet */
uint32_t sc_period(const sclock_t *c);                      /* in 1/64 tick */
int sc_settled(const sclock_t *c);                          /* 1 once at least 4 stamps are in */
#endif
