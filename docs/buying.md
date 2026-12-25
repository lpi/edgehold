# What to buy

Prices and links were opened on **25 December 2026**. They exclude shipping and import tax, and VAT where noted. Nothing has been bought. Nobody on this project has held any of these
devices, and the printed mount has never been printed or worn.

## Open questions first

1. **Nobody has measured a boot with any of these sensors.** Every claim about them below comes from a maker or from another person's test.
2. **The smallest sensor that is good enough is not known yet.** The table from stream b1-grades will say which numbers survive at 25, 50 or 100 samples a second. Until then, buy one of a thing, not a pair.
3. **Our own recorder's software is compiled but has never run on a board**, and the phone app has never been compiled. Until one of them can fetch the data, a recorder cannot be used on snow.
4. **No route's files can go straight into our software except our own recorder's.** The band, the Movesense and the AX6 each still need a small converter to `.skr`.
5. **Cold is a gap.** The AX6 is rated from 0 °C. We found no temperature rating for the Movesense, the band or the Waveshare watch.

## The short answer

- **Buy today:** the parts for **one** recorder (R1 to R4, about $31) and the meter if you have none. Build it and run the bench tests in the [build guide](build-guide.md).
- **When it passes:** the parts for two or three more. The first ski day wants three: one on each cuff and one on a ski.
- **If you prefer a watch:** buy **one** Smart Band 10 and test it on your iPhone. Do not buy the pair yet.
- **If you will not solder:** buy **one** Movesense HR2 and test it. It is the only ready-made sensor here with a free iPhone app that saves raw data.

## Route 1: cheapest watch worth trying

| Id | Part | Quantity | Price each | Link | Opened |
|---|---|---|---|---|---|
| A1 | Xiaomi Smart Band 10 | 1 now, 2 in the end | $51.90 | [price comparison](https://us.smartprix.com/fitness_bands/xiaomi-smart-band-10-ppd1z7uvxa4m) | 2026-12-25 |
| A2 | Instead: Waveshare ESP32-S3-Touch-AMOLED-2.06 with battery | 1 | $31.99 | [maker's shop](https://www.waveshare.com/esp32-s3-touch-amoled-2.06.htm) | 2026-12-25 |

This is the kind of device the project settled on, so it comes first. In money alone, one recorder of route 2 costs less than one band.

**What others have shown.** The band sends about 100 accelerometer and gyro samples a second to an Android phone. iPhone apps can log in to it. (Stream watch-re, from code and other people's reports.)
**What nobody has shown.** The raw stream arriving on an iPhone, two bands at once, or a band working on a boot. The maker never mentions the stream, so an update could remove it.
**What it also needs.** A small iPhone app that does not exist yet. The band must first be set up in Xiaomi's app with an account.

**Test before buying the second band**
1. Both sensors arrive on the iPhone at 95 or more samples a second for 10 minutes.
2. It keeps going when strapped to a boot, not to a wrist.
3. Knock it hard: the signal must not flatten at a fixed value. The range of its sensor is unpublished.
4. An hour in the freezer while streaming.

The Waveshare is a developer board in a watch case. We would control its software, but nobody has written any for this project, and we found no water rating. Not for snow without a cover.

## Route 2: recommended for the first ski day

Three small recorders that you solder yourself. This route has the full ±16 g range, sample times from a crystal clock, a sealed box, and software we can change. **One condition:** the first recorder must have passed the bench tests **two weeks before** the ski
day. If not, postpone the day or take route 3.

| Id | Part, per recorder | Quantity | Price each | Link | Opened |
|---|---|---|---|---|---|
| R1 | Seeed Studio XIAO nRF52840 **Sense** (the plain one has no motion sensor) | 1 | $15.90 | [Seeed](https://www.seeedstudio.com/Seeed-XIAO-BLE-Sense-nRF52840-p-5253.html) | 2026-12-25 |
| R2 | LiPo cell 350 mAh, 36 × 19.6 × 5.2 mm, JST-PH plug | 1 | $6.95 | [Adafruit 2750](https://www.adafruit.com/product/2750) | 2026-12-25 |
| R3 | JST-PH lead, so that the cell can be unplugged | 1 | $0.75 | [Adafruit 3814](https://www.adafruit.com/product/3814) | 2026-12-25 |
| R4 | Hammond 1551WHFLBK box, 60 × 35 × 22 mm | 1 | $7.69 | [DigiKey](https://www.digikey.com/en/products/detail/hammond-manufacturing/1551WHFLBK/16675377) | 2026-12-25, see note |
| | **One recorder** | | **$31.29** | | |
| | **Three recorders** | | **$93.87** | | |

Note on R4: DigiKey blocks automatic visits, so the price and the 353 in stock come from a search result. Look before ordering. We did read the maker's
[drawing](https://www.hammfg.com/files/parts/pdf/1551WHFLBK.pdf): the inside is 17.3 mm high, and the parts need 16.1 mm by calculation.

Earlier project notes listed a memory card and a 400 mAh cell. Both are dropped: the software does not use a card, and that cell is 2.6 mm thicker.

**Limit to know.** Without a phone or laptop to collect the data, a recorder holds about 23 minutes at 104 samples a second, or about 6 minutes at 416. Then it stops storing.

**Test before building two more:** all of section 5 of the build guide.

## Route 3: no soldering

| Id | Part | Quantity | Price each | Link | Opened |
|---|---|---|---|---|---|
| S1 | Movesense HR2 | 1 now, 2 or 3 in the end | €99 without VAT | [Movesense](https://www.movesense.com/product/movesense-sensor-hr2/) | 2026-12-25 |
| S2 | Instead: Axivity AX6 | 1 now, 2 or 3 in the end | £199 to 209 | [Axivity](https://axivity.com/products) | 2026-12-25 |

| | Movesense HR2 | Axivity AX6 |
|---|---|---|
| Range (maker) | ±16 g, ±2000 °/s | ±16 g, ±2000 °/s |
| Rate (maker) | up to 833 a second in the sensor; Bluetooth may limit it | 12.5 to 1600 a second |
| Where the data goes | live to the phone; a lost link is lost data | into its own 1 GB memory, 7 days at 100 a second |
| iPhone | yes: the free [Showcase app](https://apps.apple.com/us/app/movesense-showcase/id1439876677) connects one or more sensors and shares CSV or JSON files (maker) | no: USB cable and computer |
| Water (maker) | 30 m | 1.5 m for one hour |
| Temperature (maker) | not found | **0 to 65 °C, so skiing is outside its rating** |
| Battery | CR2025 coin cell; no figure for motion streaming found | rechargeable, 250 to 280 mAh |
| Trap | the page says "business customers only", although it has a shop cart | charge only at 10 to 35 °C |

Earlier project notes called the AX6 the best no-solder choice. Its [datasheet](https://axivity.com/files/resources/AX6_Datasheet.pdf) limits it to 0 °C and above, so it is now second. It may well work in the cold, but you would be the one to find out.

**Test before buying more**
1. Movesense: ask the shop whether it sells to private buyers. Record 20 minutes at 104 a second with the phone in a jacket pocket and the sensor on the boot, while walking about. Count missing samples.
2. AX6: check that the maker's software runs on your computer. Then 3 hours in the freezer; the file must have no gaps.
3. Either: the six-face and turning tests of the build guide. They need the converter first.

## For every route: the mount

| Id | Part | Quantity for a pair of boots | Price | Link | Opened |
|---|---|---|---|---|---|
| M1 | PETG filament in blue and orange, or a printing service | about 170 g with one ski plate | $18.99 per kg | [Polymaker](https://shop.polymaker.com/products/petg) | 2026-12-25 |
| M2 | M3 × 10 mm stainless: countersunk bolts 4, plain nuts 4. Recorder box also: pan head bolts 4, washers 4, locking nuts 4 | as listed | not priced | hardware shop | – |
| M3 | Hook-and-loop strap, 20 mm wide, at least 200 mm long. Not needed for the recorder box | 2 | £3.50 for 5 | [Pimoroni](https://shop.pimoroni.com/products/velcro-brand-one-wrap-reusable-ties-multi-colour-pack-of-5), size not stated | 2026-12-25 |
| M4 | Thin non-slip rubber, 0.5 to 1 mm. Not foam: foam lets the sensor shake | 80 × 80 mm | not priced | hardware shop | – |
| M5 | Thin double-sided tape, not foam, for the board inside the box | a little | not priced | hardware shop | – |
| M6 | Outdoor double-sided foam tape, about 1 mm, for the unit on the ski | 200 mm | not priced | hardware shop | – |
| M7 | Cord, 2 to 3 mm, for tethers | 10 m | not priced | outdoor shop | – |
| M8 | Thin foam, 2 mm, and small silica gel bags, for inside the box | a little | not priced | craft shop | – |

No printer? The files in `hardware/parts/` are STL and STEP. [JLC3DP](https://jlc3dp.com/) and similar services take them; we did not ask for a quote. Measure your boot first and make the files for it (build guide, section 1).

## Tools

| Id | Tool | Price | Link | Opened | Needed for |
|---|---|---|---|---|---|
| T1 | Multimeter, any | $21.50 | [SparkFun](https://www.sparkfun.com/digital-multimeter-basic.html), stock unclear | 2026-12-25 | battery polarity. Do not skip |
| T2 | Digital angle gauge, Wixey WR300 Type 2 | $34.99 | [Wixey](https://wixey.com/anglegauge/) | 2026-12-25 | true edge angle on the bench and on a lying ski |
| T3 | Luggage scale, 50 kg | about $11 to 18 | search results only | – | boot flex test |
| T4 | Caliper with depth rod, 300 mm steel ruler | not priced | hardware shop | – | measuring the boot; track depth on the ski day |
| T5 | Bright tape, two colours | not priced | hardware shop | – | marks for strap slip and for the film |
| T6 | USB-A to USB-C **data** cable | $2.95 | [Adafruit 4472](https://www.adafruit.com/product/4472) | 2026-12-25 | loading software, charging |
| T7 | Soldering iron, solder, flush cutters, screwdrivers | – | assumed at hand | – | route 2 |

T2 to T5 are for the measuring day, not for everyday use.

## Whose claims are these?

- **Makers' claims, untested by us:** every water rating, range, rate, battery life and temperature on this page.
- **Read from a drawing or datasheet:** the box's inside size, the AX6's limits, the sizes of the cell, the band and the Movesense.
- **Our calculation:** that everything fits. A script checks it (`hardware/check.py`), on drawings only.
- **Not known to us:** how any of it behaves on a boot.

The machine-readable list is `hardware/parts.csv`. `python3 hardware/check_links.py` opens the links again and says which prices moved.
