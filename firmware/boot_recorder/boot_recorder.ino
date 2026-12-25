/* Boot recorder for the Seeed XIAO nRF52840 Sense. COMPILED, NOT RUN: no board has ever executed this.
 * Three tasks, highest priority first: sensor reader (never waits for the others), storer (flash), radio link (this file's loop).
 * All logic that could be tested on a PC is in ../core; this file only connects it. Protocol: ../PROTOCOL.md. SPDX-License-Identifier: Apache-2.0 */
#include <Adafruit_TinyUSB.h>
#include <InternalFileSystem.h>
#include <bluefruit.h>
#include "board.h"
using namespace Adafruit_LittleFS_Namespace;
#define UUID(d) "36931c" d "-b708-41a2-ae12-4bc92a294cd3"
#define HVN_QUEUE 3                          /* notifications the radio may hold */
#define SETTINGS "/recorder"

static recorder_t rec;
static chip_t chip;
static SemaphoreHandle_t wake, ring_lock;
static TaskHandle_t loop_task;
static volatile uint32_t reader_alive, storer_alive, sent, delivered;
static BLEService service(UUID("8d"));
static BLECharacteristic c_info(UUID("8e"), BLERead, 20, true), c_live(UUID("8f"), BLENotify, FR_SIZE, true), c_stored(UUID("90"), BLENotify, FR_SIZE, true),
    c_beat(UUID("91"), BLENotify, 16, true), c_control(UUID("92"), BLEWrite | BLENotify, FR_SIZE);
struct command_t { uint8_t len, b[12]; };
static QueueHandle_t commands;

static void lock(void *, int on) { if (on) xSemaphoreTake(ring_lock, portMAX_DELAY); else xSemaphoreGive(ring_lock); }

static void reader(void *) {
    bus_begin(&chip, wake);
    while (chip_start(&chip, rec.cfg)) { __atomic_store_n(&rec.f_sensor, 1, __ATOMIC_RELAXED); reader_alive++; vTaskDelay(ms2tick(500)); }
    int ms = 0;
    while (1) { xSemaphoreTake(wake, ms2tick(ms)); reader_alive++; ms = chip_service(&chip, &rec); }
}
static void storer(void *) {
    while (1) { storer_alive++; if (rc_store(&rec)) xTaskNotifyGive(loop_task); else vTaskDelay(ms2tick(20)); }
}

/* These run in the Bluetooth library's tasks and only pass things on. */
static void on_command(uint16_t, BLECharacteristic *, uint8_t *d, uint16_t n) {
    command_t c; c.len = n > sizeof c.b ? sizeof c.b : n; memcpy(c.b, d, c.len);       /* too long stays too long: 12 is no valid length */
    xQueueSend(commands, &c, 0); xTaskNotifyGive(loop_task);
}
static void on_event(ble_evt_t *e) {
    if (e->header.evt_id == BLE_GATTS_EVT_HVN_TX_COMPLETE) { delivered += e->evt.gatts_evt.params.hvn_tx_complete.count; xTaskNotifyGive(loop_task); }
}
static void on_connect(uint16_t h) {
    BLEConnection *c = Bluefruit.Connection(h);
    c->requestPHY(BLE_GAP_PHY_2MBPS); c->requestDataLengthUpdate(); c->requestMtuExchange(247);
}

void setup() {
    watchdog_begin(10);
    board_begin();
    uint32_t boot = board_random();
    uint8_t set[2] = {CFG_DEFAULT, 0};
    InternalFS.begin();
    { File f(InternalFS); uint8_t v[2]; if (f.open(SETTINGS, FILE_O_READ)) { if (f.read(v, 2) == 2 && rc_cfg_ok(v[0]) && v[1] <= 2) memcpy(set, v, 2); f.close(); } }
    loop_task = xTaskGetCurrentTaskHandle(); wake = xSemaphoreCreateBinary(); ring_lock = xSemaphoreCreateMutex(); commands = xQueueCreate(8, sizeof(command_t));
    rc_begin(&rec, boot, set[0], set[1]);
    xTaskCreate(reader, "reader", 768, nullptr, TASK_PRIO_HIGH, nullptr);              /* first, so that recording does not wait for flash or radio */
    rg_flash f; flash_begin(&f, RC_SECTORS);                                           /* if this fails, storing fails and the beat says so; live radio still works */
    watchdog_feed(); rc_mount(&rec, &f, lock, nullptr);
    xTaskCreate(storer, "storer", 768, nullptr, TASK_PRIO_NORMAL, nullptr);

    Bluefruit.autoConnLed(false);
    Bluefruit.configPrphConn(247, 6, HVN_QUEUE, 1);
    Bluefruit.begin(1, 0);
    Bluefruit.setTxPower(8); Bluefruit.setEventCallback(on_event);
    char name[16]; snprintf(name, sizeof name, "Edgehold %c %04X", "-LR"[set[1]], (unsigned)(NRF_FICR->DEVICEID[0] & 0xFFFF)); Bluefruit.setName(name);
    Bluefruit.Periph.setConnectCallback(on_connect); Bluefruit.Periph.setConnInterval(12, 24);     /* 15 to 30 ms */
    service.begin();
    for (BLECharacteristic *c : {&c_info, &c_live, &c_stored, &c_beat}) { c->setPermission(SECMODE_OPEN, SECMODE_NO_ACCESS); c->begin(); }
    c_control.setPermission(SECMODE_OPEN, SECMODE_OPEN); c_control.setWriteCallback(on_command, false); c_control.begin();
    uint8_t info[20]; rc_info(&rec, info, (const uint8_t *)NRF_FICR->DEVICEID, (uint16_t)readResetReason()); c_info.write(info, sizeof info);
    Bluefruit.Advertising.addFlags(BLE_GAP_ADV_FLAGS_LE_ONLY_GENERAL_DISC_MODE); Bluefruit.Advertising.addService(service); Bluefruit.ScanResponse.addName();
    Bluefruit.Advertising.restartOnDisconnect(true); Bluefruit.Advertising.setInterval(244, 1636); Bluefruit.Advertising.start(0);
}

static void save_and_restart(void) {
    uint8_t v[2] = {rec.set_cfg, rec.set_side};
    InternalFS.remove(SETTINGS); File f(InternalFS); if (f.open(SETTINGS, FILE_O_WRITE)) { f.write(v, 2); f.close(); }
    delay(300); NVIC_SystemReset();                                                     /* let the reply go out and the storer finish */
}

void loop() {
    static bool was; static uint32_t slow, seen_r, seen_s, ok_r, ok_s;
    uint32_t now = board_tick(); bool up = Bluefruit.connected();
    if (up != was) { was = up; sent = delivered = 0; xQueueReset(commands); rc_link_reset(&rec, now); }
    if (up) {
        BLEConnection *c = Bluefruit.Connection(Bluefruit.connHandle());
        rc_mtu(&rec, c ? c->getMtu() : 23); rc_live(&rec, c_live.notifyEnabled());
        command_t cmd;
        while (rc_cmd_ready(&rec) && xQueueReceive(commands, &cmd, 0)) rc_cmd(&rec, cmd.b, cmd.len);
        /* Only when the radio has room: then nothing here ever waits, and a beat's time is the moment it is handed over. */
        while (sent - delivered < HVN_QUEUE) {
            int k = rc_link_next(&rec, board_tick(), (uint8_t)(sent - delivered));
            if (k == RC_NONE) break;
            BLECharacteristic *ch = k == RC_CONTROL ? &c_control : k == RC_BEAT ? &c_beat : k == RC_LIVEF ? &c_live : &c_stored;
            if (ch->notifyEnabled()) { if (!ch->notify(rec.out, rec.out_len)) break; sent++; }      /* not subscribed: drop it */
            rc_link_sent(&rec, board_tick());
        }
        if (rec.set && rec.p_rd == rec.p_wr) save_and_restart();
    }
    if (reader_alive != seen_r) { seen_r = reader_alive; ok_r = now; }
    if (storer_alive != seen_s) { seen_s = storer_alive; ok_s = now; }
    if (now - ok_r < 5 * 32768 && now - ok_s < 5 * 32768) watchdog_feed();              /* a stuck reader or storer means a restart */
    if (now - slow >= 5 * 32768) {                                                      /* every 5 s: battery, and one 20 ms flash */
        slow = now; rc_power(&rec, battery_mv(), charger_active());
        int p = rc_flags(&rec) & (RF_FULL | RF_FLASH | RF_SENSOR) ? LED_RED : up ? LED_BLUE : LED_GREEN;
        led(p, true); delay(20); led(p, false);
    }
    ulTaskNotifyTake(pdTRUE, ms2tick(up ? 50 : 1000));
}
