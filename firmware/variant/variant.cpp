/* COMPILED, NOT RUN. The board package's pin table, but not its start-up function: that one drives P0.14 HIGH, and Seeed's wiki warns that P0.31 can
 * then rise above its 3.6 V limit while charging. Ours takes its place, so P0.14 goes low before anything else and is never touched again.
 * SPDX-License-Identifier: Apache-2.0 */
#define initVariant package_initVariant
#include <Seeed_XIAO_nRF52840_Sense/variant.cpp>
#undef initVariant
#include <nrf_gpio.h>
void initVariant() {
    nrf_gpio_pin_clear(14); nrf_gpio_cfg_output(14); nrf_gpio_pin_clear(14);
    nrf_gpio_cfg_default(13);                                                       /* HICHG floating: 50 mA charge current */
    nrf_gpio_pin_set(25); nrf_gpio_cfg_output(25);                                  /* flash not selected */
    nrf_gpio_pin_set(26); nrf_gpio_cfg_output(26); nrf_gpio_pin_set(30); nrf_gpio_cfg_output(30); nrf_gpio_pin_set(6); nrf_gpio_cfg_output(6);   /* LEDs off */
}
