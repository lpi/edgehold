# What to buy

For two Smart Bands on two ski boots. **Buy one band now, and the second only when the first has passed its tests.** Nothing on this list has to be soldered; how to put it together is in the [build guide](build-guide.md).

Prices were read on the date in the last column. They exclude shipping and import tax. Nobody on this project has held one of these bands yet, and the mount has never been printed or worn.

## Open questions first

1. **No real band has been measured by us.** What we know about its data comes from other people's code and reports.
2. **The software exists, but it has met no real band.** There is a [desk test](streams/band-desk.md) for Linux, an [iPhone app](../ios/README.md) that nobody has compiled on a Mac yet, and both write the `.skr` files that the analysis reads.
   They were tested with a pretend band that we wrote ourselves.
3. **The maker never mentions the raw data stream.** An update could remove it. So do not install firmware updates if you can avoid it.
4. **Nobody has tried** the band on a boot, in the cold, wet in the mount, in a fall, or two at once.
5. **Is 100 samples a second enough?** On simulated and on thinned real recordings most numbers survive ([choosing-a-sensor.md](../validation/grades/choosing-a-sensor.md)). A real band has not been measured.

## Step 1: buy now

| Id | Part | Quantity | Price each | Link | Read |
|---|---|---|---|---|---|
| A1 | Xiaomi Smart Band 10, the regular model | 1 now, 2 in the end | $51.90 | [price comparison](https://us.smartprix.com/fitness_bands/xiaomi-smart-band-10-ppd1z7uvxa4m) | 2026-12-26 |

- The price is Amazon's on that page; Walmart stands there with $69.99. Battery and charging cable are included.
- **Regular model only.** Not the Pro, which is another size. Not the Ceramic Edition: it is 1.4 mm wider and 1.2 mm longer than our insert is made for ([Xiaomi](https://www.mi.com/global/product/xiaomi-smart-band-10/specs/), read 2026-12-26).
- **You also need** an iPhone, and for a short time a Mac: it takes the band's login key out of Xiaomi's app, and it builds our app. We have no Android app. The Linux desk test needs a computer with Bluetooth LE.
- Then do the desk test: build guide, section 2.

## Step 2: the mount

Worth buying once the band has passed the desk test. The quantities are for both boots.

| Id | Part | Quantity | Price | Link | Read |
|---|---|---|---|---|---|
| M1 | PETG or ASA filament in blue and orange, or a printing service | under 100 g | $18.99 per kg of PETG | [Polymaker](https://shop.polymaker.com/products/petg) | 2026-12-25, **not checked again**: the shop refused us on 2026-12-26 |
| M2 | M3 × 10 mm stainless: countersunk bolts 4, plain nuts 4 | as listed | not priced | hardware shop | – |
| M3 | Hook-and-loop strap, 20 mm wide, at least 200 mm long | 2 | £3.50 for 5 | [Pimoroni](https://shop.pimoroni.com/products/velcro-brand-one-wrap-reusable-ties-multi-colour-pack-of-5), size not stated | 2026-12-25, **not checked again**: the shop refused us on 2026-12-26 |
| M4 | Thin non-slip rubber, 0.5 to 1 mm. Not foam: foam lets the sensor shake | 80 × 80 mm | not priced | hardware shop | – |
| M7 | Cord, 2 to 3 mm, for tethers | 2 m | not priced | outdoor shop | – |

No printer? The files are STL and STEP, and [JLC3DP](https://jlc3dp.com/) and similar services take them; we did not ask for a quote. Measure your boots first and make the files for them (build guide, sections 3 and 4).

## Step 3: the second band

Buy the second A1 when the first one has passed the desk test **and** the checks on the boot (build guide, section 6).

## Tools

| Id | Tool | Price | Link | Read | Needed for |
|---|---|---|---|---|---|
| T4 | Caliper with depth rod, 300 mm steel ruler | not priced | hardware shop | – | measuring the boot; track depth on the ski day |
| T5 | Bright tape, two colours | not priced | hardware shop | – | marks that show whether the mount slipped, and marks for the film |
| T2 | Digital angle gauge, Wixey WR300 Type 2 | $34.99 | [Wixey](https://wixey.com/anglegauge/) | 2026-12-26 | first ski day only: true edge angle of a lying ski |
| T3 | Luggage scale, 50 kg | about $11 to 18 | search results of 2026-12-25 only, **not checked again** | – | first ski day only: boot flex test |

## Whose claims are these?

- **The maker's, untested by us:** size, 5 ATM of water resistance when new. We found no temperature limit on Xiaomi's page.
- **Other people's, from code and reports:** about 100 accelerometer and gyro samples a second.
- **Our calculation:** that the band, insert, bolts and strap fit together. A script checks it (`hardware/check.py`), on drawings only.
- **Not known to anybody we found:** how any of it behaves on a boot.

The machine-readable list is `hardware/parts.csv`. `python3 hardware/check_links.py` opens the links again and says which prices moved.

---

## Appendix: other sensors, for reference

**You need none of this for the bands.** The project uses the Smart Band 10 only and does no more work on these.

### The self-built recorder

Soldering needed. Its software compiles but has never run on a board, and the review of it found faults that nobody has repaired. Building it: [appendix of the build guide](build-guide.md#appendix-the-self-built-recorder-a-reference).

| Id | Part, per recorder | Quantity | Price each | Link | Read |
|---|---|---|---|---|---|
| R1 | Seeed Studio XIAO nRF52840 **Sense** (the plain one has no motion sensor) | 1 | $15.90 | [Seeed](https://www.seeedstudio.com/Seeed-XIAO-BLE-Sense-nRF52840-p-5253.html) | 2026-12-26 |
| R2 | LiPo cell 350 mAh, 36 × 19.6 × 5.2 mm, JST-PH plug | 1 | $6.95 | [Adafruit 2750](https://www.adafruit.com/product/2750) | 2026-12-26 |
| R3 | JST-PH lead, so that the cell can be unplugged | 1 | $0.75 | [Adafruit 3814](https://www.adafruit.com/product/3814) | 2026-12-26 |
| R4 | Hammond 1551WHFLBK box, 60 × 35 × 22 mm | 1 | $7.69 | [DigiKey](https://www.digikey.com/en/products/detail/hammond-manufacturing/1551WHFLBK/16675377) | 2026-12-25, from a search result. **Not checked again**: DigiKey refuses automatic visits |
| | **Sum of R1 to R4** | | **$31.29** | | |
| M5 | Thin double-sided tape, not foam, for the board inside the box | a little | not priced | hardware shop | – |
| M6 | Outdoor double-sided foam tape, about 1 mm, for the unit on the ski | 200 mm | not priced | hardware shop | – |
| M8 | Thin foam, 2 mm, and small silica gel bags, for inside the box | a little | not priced | craft shop | – |
| T1 | Multimeter, any. For battery polarity: do not skip | 1 | $21.50 | [SparkFun](https://www.sparkfun.com/digital-multimeter-basic.html) | 2026-12-26 |
| T6 | USB-A to USB-C **data** cable | 1 | $2.95 | [Adafruit 4472](https://www.adafruit.com/product/4472) | 2026-12-26 |
| T7 | Soldering iron, solder, flush cutters, screwdrivers | – | assumed at hand | – | – |

From the mount list it also needs M1, M4 and M7, and per boot the bolts of M2 plus 2 pan head bolts, 2 washers and 2 locking nuts, but no M3. The maker's [drawing](https://www.hammfg.com/files/parts/pdf/1551WHFLBK.pdf) gives 17.3 mm inside height; the parts need 16.1 mm by calculation.
Without a phone or laptop to collect the data it holds about 23 minutes at 104 samples a second, or about 6 at 416.

### Ready-made loggers

Both have an insert, and neither has a converter to `.skr`. The numbers are the makers', read on 25 December 2026; only the prices were read again.

| Id | Sensor | Price each | Link | Read | Range and rate | Trap |
|---|---|---|---|---|---|---|
| S1 | Movesense HR2 | €99 without VAT | [Movesense](https://www.movesense.com/product/movesense-sensor-hr2/) | 2026-12-26 | ±16 g, ±2000 °/s, up to 833 a second in the sensor | live to the phone only; the page says "business customers only" |
| S2 | Axivity AX6 | £199 to 209 | [Axivity](https://axivity.com/products) | 2026-12-26 | ±16 g, ±2000 °/s, 12.5 to 1600 a second, into its own memory | rated **0 to 65 °C** ([datasheet](https://axivity.com/files/resources/AX6_Datasheet.pdf)), so skiing is outside its rating |
