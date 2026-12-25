# b1-firmware: reference recorder

**Result.** Firmware for the Seeed XIAO nRF52840 Sense compiles: **compiled, not run**. 132,748 bytes of flash (16 %) and 38,760 bytes of static RAM (16 %), Seeed core 1.1.13, gcc 9.2.1. No device exists, so everything
below was seen on a PC only. Start at `firmware/README.md`; the radio protocol is `firmware/PROTOCOL.md`.

## What it does

- The sensor reader is woken every 13 samples, stamps the moment with the 32768 Hz crystal and only writes to memory. A second task stores to flash; a third sends by radio. The reader calls neither.
- The sample period is fitted from the last 32 stamps, because the chip's datasheet gives no tolerance for its rate.
- The phone acknowledges only what is in a synced file. The boot never overwrites unacknowledged data: when full it drops new frames and says how many.
- A restart gets a new random id, which becomes the epoch in `.skr`.
- Rate, ranges and left/right are settings. Watchdog, battery voltage and a "too cold to charge" flag are in.
- `import_frames.py` reads plain frames, a copy of the flash, or a radio log, for one or both boots.

## Evidence (all on a PC, against fakes we wrote)

| Test | Result |
|---|---|
| Power cut at every programmed byte and five points in each erase | 47,800 cuts, 2,389,468 checks: 0 stored frames lost, 0 corrupt frames accepted |
| Frames through the importer against `SkrWriter` directly | byte-identical file, with a counted gap, an uncounted gap and junk in the input |
| Sensor 4 to 5 % off its label, late interrupts and late reader, flash stalls up to 0.5 s (0.8 s below 416 Hz) | no sample lost; time error at most 0.15 ms after 200 samples, 0.26 ms before |
| Flash dead for 20 s; reader blocked for 6 s; sensor silent for 6 s | one gap each; lost count exact, or within one frame when the sensor itself lost data |
| Frame index past 2²⁴ and clock past 2³² in one recording, also over the radio | one unbroken segment |
| Radio away 5 min, cut again while catching up, then a restart | phone ends with every sample |
| 30 restarts without a phone (31 recordings); flash full; requests across holes | all recovered or counted |
| Reader, storer and link as real threads under a race detector | no race (one found and fixed) |
| 12 deliberate breakages of the code (`host/mutants.py`) | all 12 noticed by a test |

The fakes follow our reading of the datasheets. They cannot show a wrong reading, weak flash bits, radio trouble or real current.

## Faults found on the way

1. The board package's start-up code sets P0.14 **high**, the state Seeed warns about. Setting it low in `setup()` would leave a window at every start, so our `variant/` replaces that function. `build.sh` looks in the
   finished image for our version and refuses the build if the package's is there.
2. The gyro counts 70 m°/s each at 2000 °/s. Range / 32768, as `recording.stream_head` does, is 13 % too small **for this chip**. The importer uses the datasheet scale.
3. My model of the phone took the first live frame as the start of a recording. It then acknowledged past older frames, which would have been lost. Fixed, tested and passed on to b1-phone.

## Budgets

Basis: D datasheet, C computed from it, M measured on the PC, G guess. Print with `firmware/budget.py`.

| | 104 Hz | 416 Hz | Basis |
|---|---|---|---|
| Bytes per second, stored and sent | 1440 | 5760 | C |
| Flash lasts without a phone | 23 min | 6 min | C |
| Catch up after 20 min away, at 8 kB/s | 5 min | 17 min | C, link speed G |
| Average current | 2.2 mA | 3.4 mA | 46 % and 37 % of it G, the rest D and C |
| Hours from a 350 mAh cell at 60 % | 94 | 61 | G |
| Program size, static RAM | 132,748 and 38,760 bytes | same | M, by the compiler |

## Chip facts used (LSM6DS3TR-C datasheet DocID030071 rev 3, AN5130 rev 1; both opened)

0.488 mg and 70 m°/s per count at 16 g and 2000 °/s (table 3). 0.90 mA in high-performance mode (table 4). Thermometer 256 counts per °C, zero at 25 °C, offset up to ±15 °C (table 5). Buffer 2048 words, gyro first
(AN5130 8.5.1). Gyro bandwidth 17, 33, 67, 137 Hz at 52, 104, 208, 416 Hz (AN5130 table 11). The gyro's filter delays it by roughly 10 ms at 104 Hz (75° at 20 Hz with its first filter on); the firmware does not correct this.

## Not done, or unknown

- Nothing has run on hardware, and `receiver.py` has never met a radio. The checks to do first are listed in `firmware/README.md`.
- No pairing: anyone in range can read, delete or change settings. No firmware update by radio, no off switch in software, no memory card.
- Guesses to replace on the bench: battery thresholds (3.5 V low, 3.6 V fine again), battery divider, flash interface current, link speed.
- A bad flash sector would be retried for ever and stop storing; the red LED and beat flag 2 would show it.
- 416 Hz fills the flash in 6 min, so it needs a phone or laptop in range all the time. That does not suit a ski run without a phone in the pocket.
- `./check.sh` does not run these tests, because `firmware/` is outside `tests/`. Whoever integrates can add `firmware` to `testpaths`; they pass from the repository root.
