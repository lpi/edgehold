# Boot recorder protocol, version 1

One page for whoever writes the phone side. Little endian throughout. No device exists yet: this is checked on a PC only.

**Idea.** The boot stores every frame in its own flash first and sends the same 180 bytes by radio second. The phone writes frames to a file, syncs the file,
then acknowledges. Only then may the boot reuse the space. Whatever was missed can be asked for again.

## Service `36931c8d-b708-41a2-ae12-4bc92a294cd3`

Characteristics have the same UUID with the last digits of the first group changed: `36931c8d` + number.

| Characteristic | UUID starts | Kind | Content |
|---|---|---|---|
| INFO | `36931c8e` | read | 20 bytes, below |
| LIVE | `36931c8f` | notify | one frame, just recorded |
| STORED | `36931c90` | notify | one frame from flash, because the phone asked |
| BEAT | `36931c91` | notify | 16 bytes, about 4 a second at random spacing |
| CONTROL | `36931c92` | write with response, notify | commands and their replies |

A frame needs an ATT MTU of at least 183. If the phone gets less, tell the user; the boot refuses to send cut frames.

**INFO**: protocol u8 (1), side u8 (0 unset, 1 left, 2 right), cfg u8, firmware u8, boot_id u32, device id 8 bytes, frames the flash can hold u16, last reset reason u16.

**BEAT**: boot_id u32, tick u32 (clock when the beat was handed to the radio), next frame index u24, ahead u8 (notifications still queued before this one), battery mV u16,
temperature i8 (as in a frame), flags u8: 1 flash full, new frames are being dropped; 2 flash error; 4 battery low; 8 too cold to charge; 16 sensor error; 32 charger active.
Write each beat as `CLKB`, with the arrival time taken in the Bluetooth callback itself. Beats with `ahead` 0 are the best ones.
**Never tell the user to charge while flag 8 is set.** If 4 and 8 are both set, say "Battery low. Warm the box up indoors before charging."

## Frame, 180 bytes

| Byte | Type | Field |
|---|---|---|
| 0 | u8 | version in the high 4 bits (1), number of samples n in the low 4 (1 to 13) |
| 1 | u8 | cfg: bits 0-3 rate (3: 52, 4: 104, 5: 208, 6: 416 Hz), bits 4-5 accelerometer (0: 2, 1: 16, 2: 4, 3: 8 g), bits 6-7 gyro (0: 245, 1: 500, 2: 1000, 3: 2000 °/s) |
| 2 | u8 | high 4 bits flags (1: the sensor buffer overflowed just before, 2: sample period not fitted yet); low 4 bits: samples near full scale |
| 3 | i8 | chip temperature, °C = 25 + value / 2 |
| 4 | u32 | boot_id, random at every restart |
| 8 | u32 | tick of the first sample, 32768 per second, wraps after 36.4 h |
| 12 | u16 | sample period in 1/64 tick |
| 14 | u24 | index: frame number since restart, lost frames counted too, wraps after 6 days at 416 Hz |
| 17 | u24 | lost: frames just before this one that were never stored and cannot be asked for |
| 20 | i16 × 13 × 6 | **gyro x y z, then accelerometer x y z**, raw counts |
| 176 | u32 | CRC-32 (zlib) of bytes 0 to 175. Discard the frame if it does not match |

## Commands (write to CONTROL; the reply comes as a notification on CONTROL)

| Command | Bytes after the first | Reply |
|---|---|---|
| `01` LIST | – | `81`, n u8, n × (boot_id u32, first index u24, last index u24), oldest first, at most 17 |
| `02` SEND | boot_id u32, first u24, count u24 | frames on STORED, then `82`, boot_id, first, count, frames sent u24. What did not come by then is gone |
| `03` ACK | boot_id u32, up to and including index u24 | `83`, boot_id, index, 4 KiB sectors freed u16 |
| `04` STOP | – | `84`; forgets all waiting SENDs |
| `05` SET | cfg u8, side u8 | `85`, then the boot restarts with a new boot_id. Refused: `FF` |
| `06` FORGET | boot_id u32 | `86`, boot_id, sectors freed u16. Gives up unsaved data: ask the user first |

An unknown or bad command gets `FF`, the command, and a reason: 1 unknown, 2 wrong length, 3 bad value, 4 busy (8 SENDs already waiting), 5 MTU below 183.

## What the phone does

1. Connect to each boot, ask for the largest MTU, read INFO, subscribe to all four notifications, send LIST.
2. For every boot_id in the list, SEND the index ranges it does not have. Also after a live gap: if a frame with index i and `lost` L follows index p, ask for p+1 to i−L−1.
   The last L are gone for good. Until the LIST reply has arrived, only store live frames: do not take the first one for the start of the recording, or older frames are never asked for.
3. Store frames. When the file is **synced**, ACK the highest index up to which nothing is missing except lost frames. Every few seconds is enough. Repeating an ACK is harmless.
4. Keep at most 8 SENDs waiting for their `82`. If LIST returned 17 recordings, ask again after the next ACK.
5. A new boot_id means a restart. Nothing continues across it. After a reconnect start again at 1.

Compare indexes modulo 2²⁴ and ticks modulo 2³²: take the value nearest to what you expect. The boot sends live frames first, then stored ones, and pauses stored ones for 2 s in every 15 s so that
beats get through on time. Settings changed with SET apply to a new boot_id only; use a new file (or stream) then, because `.skr` has one scale per stream.

## Frame to `.skr`

One `IMU_` chunk per frame, 13 samples, no offsets. `import_frames.py` is the reference. `phone.py` is a working model of the phone's side, tested against the real recorder code on a fake radio.

| `.skr` | From the frame |
|---|---|
| epoch | boot_id |
| first sample index | 13 × index, wraps removed |
| device time, ns | (tick × 1953125 + 32) // 64 in integers, wraps removed |
| sample period, ns | period × 476.837158203125 |
| samples lost just before | 13 × lost, but no more than the gap in the file |
| temperature | 25 + value / 2 |
| host arrival | arrival of a LIVE frame; unknown (−2⁶³) for STORED frames, because they say nothing about the clock |
| samples | **accelerometer first, then gyro**: swap the two halves of each row |

Header scales come from the chip's datasheet, **not** from range / 32768: accelerometer 0.061, 0.122, 0.244, 0.488 mg per count at 2, 4, 8, 16 g; gyro 8.75, 17.5, 35, 70 m°/s per count at 245, 500, 1000,
2000 °/s. For the gyro range / 32768 would be 13 % too small. `rate_hz` is the nominal rate; the real one can differ by several percent. Clock: resolution 30518 ns, error_ppm null.

Not in version 1: pairing or encryption (anyone in range can read and send commands), firmware update by radio.
