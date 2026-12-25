# Boot recorder: reference firmware

**Compiled, not run.** No board exists here. The logic is tested on a PC against a fake sensor, a slow fake flash and a fake radio that we wrote ourselves from the datasheets.

A Seeed XIAO nRF52840 Sense and one LiPo cell on its battery pads. No other parts. It records from power-on, keeps the last frames in its own flash (23 min at 104 Hz, 6 min at 416 Hz) and hands them to a
phone or laptop over Bluetooth. When the flash is full of data nobody has fetched, it keeps the old data, drops new data and counts what it dropped.

| Command | What it does |
|---|---|
| `firmware/test.sh` | host tests, 2 to 3 min. `test.sh all` also cuts the power at every programmed byte (about 15 min) |
| `firmware/build.sh` | fetches arduino-cli and Seeed's board package into `firmware/.tool` (1.3 GB, no sudo) and compiles; upload file in `firmware/out/build` |
| `firmware/receiver.py` | laptop receiver, **untested on a radio** |
| `firmware/import_frames.py` | frames, flash copy or radio log to `.skr` |
| `firmware/budget.py` | byte and current budget |

`core/` is plain C99 without hardware: frame and flash ring, sample clock, sensor reader, phone link. `boot_recorder/` connects it to the board. `variant/` replaces the board package's start-up function.
`PROTOCOL.md` is the radio protocol, `phone.py` a working model of the phone's side.

**LED, every 5 s:** green recording, blue connected, red sensor or flash fault or flash full.
**Settings** (left or right, 52/104/208/416 Hz, ranges) are sent by phone or `receiver.py --set left 104`; the recorder then restarts. Default: 104 Hz, 16 g, 2000 °/s, side not set.

## Battery and cold

- The board charges at 50 mA whenever USB is plugged in. Firmware cannot stop that. **Never plug it in while the box is below 0 °C**; let it warm up indoors first.
- The chip's thermometer may be 15 °C off, so the recorder calls anything it reads below 15 °C "too cold", and then neither phone nor laptop may suggest charging.
- P0.14 stays low from the first instruction of our start-up code. Seeed's own package drives it high at every start, and Seeed's wiki warns that P0.31 can then exceed 3.6 V while charging. In the few milliseconds
  before our code runs (reset and bootloader) the pin floats, which we cannot change.

## First things to check on a real board

1. Average current with and without a phone. The flash interface's idle current is a guess and may dominate.
2. That the interrupt comes with the 13th sample, not the 12th: the datasheet's register table and AN5130 word this differently. An error would shift all times by one sample, equally on both boots.
3. Pull the battery while recording, many times. A real flash chip can leave weak bits that our fake one does not.
4. Whether the watchdog keeps running into the bootloader and disturbs uploading.
5. Battery voltage against a meter. The divider (1 MΩ over 510 kΩ) is from memory, not from an opened drawing.
6. Real link speed through a jacket. Below about 3 kB/s per boot, catching up at 104 Hz takes as long as the outage.
