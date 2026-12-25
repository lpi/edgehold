/* Seeed XIAO nRF52840 Sense: pins, crystal clock, sensor bus, flash, battery. COMPILED, NOT RUN: no board has ever executed this.
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef BOARD_H
#define BOARD_H
#include <Arduino.h>
#include <chip.h>
#include <initializer_list>
void board_begin(void);                      /* crystal counter and flash pins */
uint32_t board_tick(void);                   /* 32768 per second, wraps after 36.4 h. Safe in interrupts */
uint32_t board_random(void);                 /* hardware random number; only before Bluetooth starts */
void bus_begin(chip_t *c, SemaphoreHandle_t wake);   /* I2C, sensor power, interrupt line. wake is given on every INT1 edge */
bool flash_begin(rg_flash *f, uint32_t sectors);
uint16_t battery_mv(void);
bool charger_active(void);
void watchdog_begin(uint32_t seconds);
void watchdog_feed(void);
void led(int pin, bool on);
#endif
