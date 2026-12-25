/* COMPILED, NOT RUN. SPDX-License-Identifier: Apache-2.0 */
#include "board.h"
#include <nrf_gpio.h>
#include <nrfx_qspi.h>
enum { P_CHG = 17, P_SCL = 27, P_SDA = 7, P_INT1 = 11, P_IMU_POWER = 32 + 8,
       P_CS = 25, P_SCK = 21, P_IO0 = 20, P_IO1 = 24, P_IO2 = 22, P_IO3 = 23 };

/* P0.14 (battery divider) is driven low in ../variant/variant.cpp, before anything else runs. */
void led(int pin, bool on) { digitalWrite(pin, on ? LOW : HIGH); }

/* ---- crystal clock: RTC2, 24 bits, extended by its overflow interrupt ---- */
static volatile uint32_t rtc_high;
extern "C" void RTC2_IRQHandler(void) {
    if (NRF_RTC2->EVENTS_OVRFLW) { NRF_RTC2->EVENTS_OVRFLW = 0; (void)NRF_RTC2->EVENTS_OVRFLW; rtc_high += 1u << 24; }
}
uint32_t board_tick(void) {
    uint32_t mask = __get_PRIMASK(); __disable_irq();
    uint32_t c = NRF_RTC2->COUNTER, h = rtc_high;
    if (NRF_RTC2->EVENTS_OVRFLW) { c = NRF_RTC2->COUNTER; h += 1u << 24; }   /* wrapped, interrupt not served yet */
    __set_PRIMASK(mask); return h + c;
}
void board_begin(void) {
    NRF_RTC2->PRESCALER = 0; NRF_RTC2->INTENSET = RTC_INTENSET_OVRFLW_Msk; NRF_RTC2->TASKS_CLEAR = 1;
    NVIC_SetPriority(RTC2_IRQn, 6); NVIC_EnableIRQ(RTC2_IRQn); NRF_RTC2->TASKS_START = 1;
}
uint32_t board_random(void) {
    uint32_t v = 0;
    NRF_RNG->CONFIG = 1; NRF_RNG->EVENTS_VALRDY = 0; NRF_RNG->TASKS_START = 1;
    while (v == 0) for (int i = 0; i < 4; i++) { while (!NRF_RNG->EVENTS_VALRDY) {} NRF_RNG->EVENTS_VALRDY = 0; v = v << 8 | (NRF_RNG->VALUE & 255); }
    NRF_RNG->TASKS_STOP = 1; return v;
}

/* ---- sensor bus: TWIM1 at 400 kHz, the task sleeps during transfers ---- */
static SemaphoreHandle_t bus_done, wake_sem;
static volatile uint32_t edge_tick; static volatile bool edge;
extern "C" void SPIM1_SPIS1_TWIM1_TWIS1_SPI1_TWI1_IRQHandler(void) {
    BaseType_t hp = pdFALSE;
    if (NRF_TWIM1->EVENTS_ERROR) { NRF_TWIM1->EVENTS_ERROR = 0; NRF_TWIM1->TASKS_RESUME = 1; NRF_TWIM1->TASKS_STOP = 1; }
    if (NRF_TWIM1->EVENTS_STOPPED) { NRF_TWIM1->EVENTS_STOPPED = 0; (void)NRF_TWIM1->EVENTS_STOPPED; xSemaphoreGiveFromISR(bus_done, &hp); }
    portYIELD_FROM_ISR(hp);
}
static void twim_on(void) {
    NRF_TWIM1->ENABLE = 0;
    for (int p : {P_SCL, P_SDA}) nrf_gpio_cfg(p, NRF_GPIO_PIN_DIR_INPUT, NRF_GPIO_PIN_INPUT_CONNECT, NRF_GPIO_PIN_PULLUP, NRF_GPIO_PIN_S0D1, NRF_GPIO_PIN_NOSENSE);
    NRF_TWIM1->PSEL.SCL = P_SCL; NRF_TWIM1->PSEL.SDA = P_SDA; NRF_TWIM1->FREQUENCY = TWIM_FREQUENCY_FREQUENCY_K400; NRF_TWIM1->ADDRESS = 0x6A;
    NRF_TWIM1->EVENTS_STOPPED = NRF_TWIM1->EVENTS_ERROR = 0;
    NRF_TWIM1->INTENSET = TWIM_INTENSET_STOPPED_Msk | TWIM_INTENSET_ERROR_Msk; NRF_TWIM1->ENABLE = TWIM_ENABLE_ENABLE_Enabled;
}
static int transfer(uint8_t *tx, int ntx, uint8_t *rx, int nrx) {
    xSemaphoreTake(bus_done, 0); NRF_TWIM1->ERRORSRC = NRF_TWIM1->ERRORSRC;
    NRF_TWIM1->TXD.PTR = (uint32_t)tx; NRF_TWIM1->TXD.MAXCNT = ntx; NRF_TWIM1->RXD.PTR = (uint32_t)rx; NRF_TWIM1->RXD.MAXCNT = nrx;
    NRF_TWIM1->SHORTS = nrx ? TWIM_SHORTS_LASTTX_STARTRX_Msk | TWIM_SHORTS_LASTRX_STOP_Msk : TWIM_SHORTS_LASTTX_STOP_Msk;
    __DSB(); NRF_TWIM1->TASKS_STARTTX = 1;
    if (xSemaphoreTake(bus_done, ms2tick(30)) != pdTRUE) { twim_on(); return -1; }    /* the longest transfer takes 3.6 ms */
    return NRF_TWIM1->ERRORSRC || NRF_TWIM1->TXD.AMOUNT != (uint32_t)ntx || NRF_TWIM1->RXD.AMOUNT != (uint32_t)nrx ? -1 : 0;
}
static int bus_read(void *, uint8_t reg, uint8_t *b, int n) { return transfer(&reg, 1, b, n); }
static int bus_write(void *, uint8_t reg, uint8_t v) { uint8_t b[2] = {reg, v}; return transfer(b, 2, nullptr, 0); }
static void bus_sleep(void *, int ms) { vTaskDelay(ms2tick(ms)); }
static int bus_stamp(void *, uint32_t *t) {
    taskENTER_CRITICAL(); int ok = edge; *t = edge_tick; edge = false; taskEXIT_CRITICAL(); return ok;
}
static void on_int1(void) {
    BaseType_t hp = pdFALSE; edge_tick = board_tick(); edge = true; xSemaphoreGiveFromISR(wake_sem, &hp); portYIELD_FROM_ISR(hp);
}
void bus_begin(chip_t *c, SemaphoreHandle_t wake) {
    wake_sem = wake; bus_done = xSemaphoreCreateBinary();
    nrf_gpio_cfg(P_IMU_POWER, NRF_GPIO_PIN_DIR_OUTPUT, NRF_GPIO_PIN_INPUT_DISCONNECT, NRF_GPIO_PIN_NOPULL, NRF_GPIO_PIN_H0H1, NRF_GPIO_PIN_NOSENSE);
    nrf_gpio_pin_set(P_IMU_POWER); vTaskDelay(ms2tick(50));             /* the chip needs 15 ms to start */
    NVIC_SetPriority(SPIM1_SPIS1_TWIM1_TWIS1_SPI1_TWI1_IRQn, 6); NVIC_EnableIRQ(SPIM1_SPIS1_TWIM1_TWIS1_SPI1_TWI1_IRQn); twim_on();
    pinMode(PIN_LSM6DS3TR_C_INT1, INPUT_PULLDOWN); attachInterrupt(PIN_LSM6DS3TR_C_INT1, on_int1, RISING);
    *c = chip_t{nullptr, bus_read, bus_write, bus_sleep, bus_stamp, 0};
}

/* ---- flash: P25Q16H on QSPI, used with one data line so that its quad setting does not matter ---- */
static uint8_t page[256] __attribute__((aligned(4)));                   /* the peripheral can only read and write RAM, word by word */
static int busy_wait(int limit_ms) {
    for (int i = 0; i <= limit_ms; i++) { nrfx_err_t e = nrfx_qspi_mem_busy_check(); if (e == NRFX_SUCCESS) return 0; if (e != NRFX_ERROR_BUSY) return -1; vTaskDelay(1); }
    return -1;
}
static int f_read(void *, uint32_t a, void *p, uint32_t n) {            /* every address and length used by the ring is a multiple of 4 */
    uint8_t *d = (uint8_t *)p;
    while (n) { uint32_t k = min(n, (uint32_t)sizeof page); if (nrfx_qspi_read(page, k, a) != NRFX_SUCCESS) return -1; memcpy(d, page, k); a += k; d += k; n -= k; }
    return 0;
}
static int f_prog(void *, uint32_t a, const void *p, uint32_t n) {
    const uint8_t *s = (const uint8_t *)p;
    while (n) {
        uint32_t k = min(n, 256 - (a & 255)); memcpy(page, s, k);       /* a program must not cross a 256-byte page */
        if (nrfx_qspi_write(page, k, a) != NRFX_SUCCESS || busy_wait(20)) return -1;
        a += k; s += k; n -= k;
    }
    return 0;
}
static int f_erase(void *, uint32_t a) { return nrfx_qspi_erase(NRF_QSPI_ERASE_LEN_4KB, a) != NRFX_SUCCESS || busy_wait(100) ? -1 : 0; }
bool flash_begin(rg_flash *f, uint32_t sectors) {
    for (int p : {P_IO2, P_IO3}) { nrf_gpio_pin_set(p); nrf_gpio_cfg_output(p); }     /* write protect and hold: off */
    nrfx_qspi_config_t q = NRFX_QSPI_DEFAULT_CONFIG(P_SCK, P_CS, P_IO0, P_IO1, NRF_QSPI_PIN_NOT_CONNECTED, NRF_QSPI_PIN_NOT_CONNECTED);
    q.phy_if.sck_freq = NRF_QSPI_FREQ_DIV4;                             /* 8 MHz: 0.2 ms a frame */
    *f = rg_flash{nullptr, sectors, f_read, f_prog, f_erase};
    if (nrfx_qspi_init(&q, nullptr, nullptr) != NRFX_SUCCESS) return false;
    nrf_qspi_cinstr_conf_t c = NRFX_QSPI_DEFAULT_CINSTR(0xAB, NRF_QSPI_CINSTR_LEN_1B); c.io2_level = c.io3_level = true;
    nrfx_qspi_cinstr_xfer(&c, nullptr, nullptr); delay(1);              /* wake it, in case it was put to sleep */
    c.opcode = 0x9F; c.length = NRF_QSPI_CINSTR_LEN_4B; uint8_t id[3] = {0, 0, 0};
    return nrfx_qspi_cinstr_xfer(&c, nullptr, id) == NRFX_SUCCESS && id[2] == 0x15;   /* 16 Mbit */
}

/* ---- battery: P0.31 behind 1 Mohm over 510 kohm; P0.14 stays low ---- */
uint16_t battery_mv(void) {
    analogReference(AR_INTERNAL_3_0); analogReadResolution(12); analogSampleTime(40);
    uint32_t sum = 0; for (int i = 0; i < 8; i++) sum += analogRead(PIN_VBAT);
    return (uint16_t)(sum * 3000 / 8 * 151 / 51 / 4096);
}
bool charger_active(void) { nrf_gpio_cfg_input(P_CHG, NRF_GPIO_PIN_PULLUP); return !nrf_gpio_pin_read(P_CHG); }

void watchdog_begin(uint32_t s) {
    NRF_WDT->CONFIG = WDT_CONFIG_SLEEP_Msk; NRF_WDT->CRV = 32768 * s - 1; NRF_WDT->RREN = 1; NRF_WDT->TASKS_START = 1;
}
void watchdog_feed(void) { NRF_WDT->RR[0] = WDT_RR_RR_Reload; }
