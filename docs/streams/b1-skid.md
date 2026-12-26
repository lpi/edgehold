# b1-skid: can boot sensors tell a carve from a skid or a wedge?

*Changed since by [b2-metrics](b2-metrics.md): the skid part uses `align.to_host` like everybody else, and the washing tail was rerun after the axis repair of b2-attitude.*

**Short answer: not well enough to tell a skier, yet.** On the only real turns with style labels, a frozen score separated carved from skidded recordings with AUC 0.73 (0.5 is chance, 1 is perfect).
I had predicted 0.93 and set the miss line at 0.80, so this is a miss. The score measures something real, but one turn at a time it is too noisy, and those labels do not show that it works inside one skier.
Everything here stays **research, never shown**. The first ski day can settle it.

## The idea

A carving ski travels along its own long axis. A skidding ski is turned into the turn by an angle, the **slip angle**, which changes sign with the turn direction.
For each boot and each window of about three turns, `skid.py` does this:

1. It rotates the accelerometer readings into one frame with the gyro and adds them up. That gives velocity, apart from the start velocity and gravity.
2. It finds the start velocity, gravity and a slip curve that together keep the ski on the snow and moving along its axis, slip apart.
3. Sensor errors are unknowns too, each with an assumed size, so they widen the stated error.

It needs a gyro. It does not need a roll zero, the sidecut or vibration. Comparing the velocity changes of both boots gives the angle between the skis.

```python
from edgehold.analysis.skid import skid, run_level
turns = skid(recording, clocks, attitude, turns)   # one SkidTurn per TurnSeg: cls, confidence, index, index_sd, reason, signals
run = run_level(turns)                             # one SkidTurn for the run: the steadier number
```

`index` is the share of the speed that goes sideways: 0 is clean, 0.35 is a 20° skid. The rule is short. Skis more than 18° apart: wedge. Otherwise slip under 4° is carved and over 8° is skidded.
Each needs 70 % probability, else the answer is "unknown". "Mixed" is almost never given, because the error is wider than its band.

## Real data

### Labelled turns (calf sensor, 10 Hz, one leg, no speed)

An instructor's style label per recording, from the phone set. The recording is the unit. Predictions were committed before each look.

| | Open half, first look (7c68857) | Open half, after tuning (f0af5ce) | **Locked half, scored once (f0af5ce)** |
|---|---|---|---|
| AUC, carving against skidded | 0.96 (predicted 0.80) | 0.92 | **0.73** (predicted 0.93, miss below 0.80) |
| 95 % interval, resampling recordings | – | 0.80 to 1.00 | 0.55 to 0.90 |
| Median slip, carving / skidded | 0.3° / 14.4° | 0.0° / 12.8° | 5.3° / 14.2° |
| Carving called skidded, or the reverse | – | 0 | **2** (miss at 2) |
| Recordings that got a class | – | 20 of 41 | 14 of 50 |

- b1-turns opened the lock and ran my frozen code. Rows: `validation/results/phone_skid_locked.txt`.
- Between the two open-half columns I compared about 15 settings on that half. The attitude module also changed.
- **Inside one skier the locked half shows no clear gap.** Median slip, carving then skidded: 13.1 / 15.8, 12.2 / 11.8, 3.4 / 2.4, 8.4 / 10.1. Part of the pooled result may be telling skiers apart, not styles.
  "Carving" is also what the skier was asked or judged to do, not a measured track.
- Snowplough is always "unknown". One leg cannot show the angle between the skis.
- Simple signals on the open half: load 0.90, tilt range 0.85, yaw-to-tilt delay 0.87, turn time 0.79. Load and tilt range failed inside skiers. None was scored on the locked half.

### Turns without labels

| Data | What I found |
|---|---|
| Giant slalom, 3 instructors, 78 turns, through the Band 10 model | Slip follows the energy lost per turn: r = 0.69 to 0.75 inside runs, 0.58 to 0.71 with speed, edge and turn time taken out. The suit's own attack angle gives 0.75. The measured loss needs about 7° of slip; the fit reads 5.4 to 6.0° |
| Beuken, sensor on a ski, runs 4 and 5 | 21° and 18°, "skidded". b1-vibration found by its own calculation that this skier pivots and skids (#359) |
| Hrasko, sensor on each ski, 9 runs | Median 4 to 7° per run. 4 % of turns read below −3°, which is impossible. The two skis differ by 9.5° (SD) in one turn |
| Real boots, 25 Hz, 2 runs | 18° and 10°, most single turns "unknown". No video, so not checkable |

Both the energy and the simulated recording come from the same measured motion, so the first row is support, not proof.

## What else moves the number

| Confounder | Effect on slip | How known |
|---|---|---|
| **Forward bend of the cuff that grows with load** | reads 4 to 5° too low for 5° of bend at peak edge | drawn turns, sensor model |
| **Wrong long axis** (attitude module) | about 0.6° per degree; the same in every turn, so it never averages out | geometry; now part of the stated error |
| Cuff twisting about the leg with edge, ±5° | about −2 / +3° | drawn turns. **The fit cannot see this at all** |
| No phone speed | scatter in skids from 3.9 to 5.7° | drawn turns |
| Crooked strap | under 0.6° for +20 / −10° | unit test |
| Bias, noise, chip delay, clock, sample rate, camber | under 0.5° each | one effect at a time |

I first claimed on the board that cuff bend drops out. That was wrong: on an edged ski, forward bend turns the measured axis inside the snow plane by bend × sin(edge).
I tried to solve for the bend as an extra unknown. It did not help, so it is not in the code.

## Trained on one source, tested on another

Class limits were set on drawn runs only. The test is real giant slalom motion that b1-scenarios edited (skiers A to C), 72 runs per column. Both go through the sensor model with ski vibration added,
and the real attitude module; turn times are the true ones with 50 ms of scatter.

| | Drawn, band+Red | Edited real, band+Red | Edited real, 50 Hz+Red |
|---|---|---|---|
| Slip error per turn: mean, 90 % within | −2.8°, 8.6° | **−6.1°**, 12.9° | −5.9°, 13.1° |
| Slip error per run: 90 % within | 5.3° | 9.1° | 9.0° |
| Follows the true slip, r | 0.88 | 0.89 | 0.89 |
| True carve turns: carved / skidded / unknown | 83 / 0 / 17 % | none in this source | none |
| True skid turns: skidded / carved / unknown | 69 / 1 / 30 % | 35 / 5 / 61 % | 39 / 3 / 58 % |
| Wedge turns: wedge / unknown | 42 / 53 % | 65 / 27 % | 60 / 26 % |
| Speed only, turn by turn: another class | 0 % | 0 % | 0 % |
| Speed only: moved to or from "unknown" | 28 % | 30 % | 33 % |
| Braking on purpose, runs called skidded | 6 of 6 | 5 of 6, one unknown | 6 of 6 |

- **The speed test passes only if "unknown" is not counted as a class.** Counted as one, it misses the 5 % limit by far.
- Without Red, speed swapped 0 % in both sources; the drawn 50 Hz runs reached 2.8 %.
- 50 Hz costs nothing visible here, even without a low pass. That is a model result with an assumed level of vibration.
- The reading is 3 to 6° too low. Cuff bend explains most of it, and real leg motion bends more than the model assumed.
- The angle between the skis separates wedges here (AUC 0.97 and 1.00). On real parallel skis it still read up to 12° on boots and −15° on skis, hence the 18° limit.

### A third source, and conditions outside the range

b1-skier-sim's skier (v0, core A) makes its skids from forces on snow, and nothing here was set on it. Runs of 11 s give three or four turns each, through the Band 10 model with ski vibration and Red.

| Simulated runs | Turns read | Slip error | Classes |
|---|---|---|---|
| skid, braking, faster skid, carve; recreational snow | 16 | −0.7 ± 5.1°, r = 0.88 | 6 of 13 skids named, 7 unknown; carve: 1 carved, 2 unknown; none swapped |
| skid on race snow, spring snow, 12 m and 20 m sidecut | 12 | −2.4 ± 1.4° | 4 of 12 named, 8 unknown; none swapped |

These are 28 turns from one simulated skier and few seeds, so they show no more than that a second kind of motion does not break the method. True slip was 13 to 27° in the skids and 1° in the carve.
A carve on race snow fell after 4 s, and one on spring snow had not finished when I stopped.

Strap far outside the usual range, 91 simulated and edited turns: rolled 45°, leaned 40° or twisted 25° moved the mean error from −5.8° to between −5.0 and −7.8°, with the same 2 swaps as a straight strap.
Doubling the cuff bend changed little there, but the edited runs carry their own measured bend, so that is only a weak test. All vibration instead of half: 3 swaps.

## The tail that washes out (#427)

Two signals. **A**, `slip_growth_outside_deg`: slip in the second half of the turn minus the first half. **B**: turning beyond what the edge explains (b1-metrics, #428).
Tested on real giant slalom motion that b1-scenarios edited, Band 10 with Red errors and added ski vibration. AUC against the same skier's run without the fault, 5 runs per cell:

| Cause that was drawn | True growth | One turn: A, B | Mean of about 14 turns: A, B |
|---|---|---|---|
| too little edge | 9.4° / 5.7° | 0.83, 0.76 / 0.73, 0.63 | 1.00, 1.00 / 0.84, 0.72 |
| edge released early | 8.6° / 5.2° | 0.87, 0.87 / 0.72, 0.79 | 1.00, 1.00 / 0.96, 1.00 |
| load off the outside ski | 5.9° / 3.6° | 0.82, 0.77 / 0.57, 0.61 | 1.00, 1.00 / 0.56, 0.80 |
| edge held too long | 2.2° / 1.0° | 0.60, 0.72 / 0.52, 0.72 | 0.60, 1.00 / 0.48, 1.00 |
| short bursts on ice | 2.8° / 2.1° | 0.46, 0.39 / 0.51, 0.42 | 0.48, 0.28 / 0.44, 0.36 |

- **One washed turn cannot be called.** A run full of clear ones can probably be told from the skier's own clean runs.
- On real unlabelled turns A wanders by about ±7° and B by ±5 to ±10°, and the two do not agree with each other (r near 0). Neither is proven.
- Boots cannot say why the tail goes. The causes here were drawn, so I claim nothing about telling them apart, and nothing about pressure or fore-aft.

## Signals side by side

Drawn turns, sensor model for the Band 10 with real ski vibration added, real attitude module. AUC per turn, 6 runs per style. **This compares signals. It does not show that any works on snow.**
"Speed" and "Red" are how far the median moves, as a share of the gap between carve and skid: speed from 7 to 12 m/s, or strap, bend, gain and clock errors switched on. The smaller, the better.

| Signal | Carve-skid: clean / band+Red / 50 Hz+Red / 25 Hz+Red | Skid-wedge, band+Red | Speed moves carve, skid | Red moves carve, skid |
|---|---|---|---|---|
| **Slip fit** | 1.00 / 1.00 / 1.00 / 1.00 | 0.99 | −0.03, −0.01 | +0.01, +0.03 |
| Energy loss per turn (phone speed and height) | 0.99 / 0.99 / 0.99 / 0.99 (a) | 0.91 | +0.04, +0.07 | 0, 0 |
| Turning beyond the edge (B) | 1.00 / 1.00 / 1.00 / 1.00 (a) | 1.00 | −0.12, +0.01 | +0.09, +0.18 |
| Turning done while the ski is flat | 0.89 / 0.92 / 0.90 / 0.76 | 0.87 | −0.73, −0.23 | −0.05, −0.11 |
| Growth of slip (A) | 0.75 / 0.72 / 0.74 / 0.62 | 0.79 | −0.04, −0.11 | +0.04, +0.19 |
| Turn rate and speed against sidecut × cos(edge), sidecut known | 0.59 / 0.52 / 0.57 / 0.51 | 0.91 | +2.0, +16 | +0.30, +0.14 |
| Same, 15 m assumed | 0.56 / 0.66 / 0.62 / 0.69 | 0.82 | −7, −57 | −2, +11 |
| Angle between the skis | 0.69 / 0.65 / 0.67 / 0.59 | 0.78 (b) | – | – |
| How that angle closes in a turn | 0.53 / 0.53 / 0.56 / 0.57 | 0.51 | – | – |
| Boots rolled opposite ways, no flat reference | 0.50 / 0.52 / 0.59 / 0.53 | 0.50 | – | – |
| 8.5 to 35 Hz vibration | not tested: no labelled cuff data, and simulated snow may not set a threshold | | turning is 5 to 7 dB above gliding on real skis, speed not controlled (#359) | strap ringing up to ×1.2 on a relative level (imu-a) |
| Any of these without a gyro | "unknown" | | | |

(a) Too good to be believed: I drew the energy loss per style and I drew carves on exactly that turn-rate law.
(b) Depends on how the cuff bends. My drawn wedges have a true angle near 26° and read 2°, because the assumed forward bend pulls the long axis off by about 10° per boot.
b1-scenarios' drawn wedges read 26° for a true 47°. Its edited real motion, with real leg bend, reads 47° for 45°. A mounting learned from parallel turns on the same day should remove this; I have not tested that.

The perfect scores of the slip fit on drawn turns and 0.73 on real labelled ones are the main lesson: **a perfect score on drawn motion says almost nothing about snow.**

## Recommendation

| Metric | Advice |
|---|---|
| `skid_index` per run | **research**. First candidate to become a trend if the ski day supports it |
| `skid_class` per turn | **research, never show**. Too often "unknown", and 2 of 3 classes given to locked carving runs were wrong |
| Wedge from the angle between the skis | **research**. Needs both boots and a same-day mounting from parallel turns |
| Growth of slip, extra turning (washing tail) | **research**, as a run mean against the skier's own clean runs |
| Energy loss per turn from the phone | **research, worth testing on the ski day**: it needs no boot sensor and is what a skid physically does |
| Curve ratio against sidecut × cos(edge) | **drop** for skids: tight skidded turns and wide ones cancel, and it follows speed |
| Roll apart without a flat reference; closing angle for stems | **drop** |
| Vibration | **research**, needs labels |

`report.py` needs no change: both skid metrics are already "research".

## What the first ski day must record

Sent to b1-ski-day (#443) and taken over nearly whole (#453).

- **The truth is the track, not a style word.** A ski that slips by angle b leaves a band about contact length × sin(b) wide: roughly 0.12, 0.3 and 0.6 m at 5, 12 and 25°. Measure 40 bands at the middle of the turn. b1-ski-day expects that to fix the scale to ±0.36.
- **Blocks of 8 to 12 linked turns, in shuffled order:** clean slow, clean brisk, skidded slow, skidded brisk, wedge. Speed must not go with style. Three blocks each on the first round, six each after the second.
  With about 5° of scatter between blocks, six against six gives about ±6° on the difference.
- **Same skier for both styles.** That is what the labelled set could not settle.
- Ten seconds straight, skis parallel, in both directions, first and last: the zero for the angle between the skis.
- One sensor on the ski beside the one on the cuff: does the cuff twist or bend with the edge? That is the error my fit cannot see.
- Washing tails: labelled from film and tracks, washed against held turns within the same steeper run.

**It fails if** tracks 0.3 m wide go with a sensor slip under 5°, or narrow tracks with more than 12°, or if slow clean blocks read higher than brisk skidded ones.

## Where things are

| File | What it does |
|---|---|
| `src/edgehold/analysis/skid.py` | the estimator, numpy only, about 7 ms per boot and turn on this desk |
| `tests/skid/test_skid.py` | 12 fast tests and one on the labelled recordings (`slow`, `data`) |
| `tests/skid/labelled.py`, `real.py`, `energy.py`, `tails.py` | the real-data checks above |
| `tests/skid/signals.py`, `cross.py` + `score.py`, `simulated.py`, `washout.py`, `score_wash.py` | the tables above |
| `tests/skid/sources.py` | my own drawn turns and a small sensor model, for fast tests |

Stand-ins still in use: a simple clock fit and a simple turn finder in the test scripts, instead of `align.py` and `turns.py`. In the pipeline, b1-metrics calls the real ones.
