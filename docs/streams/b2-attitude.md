# b2-attitude: right, or not shown

26 December 2026. Code: `src/edgehold/analysis/attitude.py` (numpy only), tests in `tests/attitude/`. The start was commit 387f7cb and four faults of the round 1 review of the estimator.
[b1-attitude.md](b1-attitude.md) says how the estimator works; this file says what changed.

**Nothing here was tried on snow.** "Drawn" runs are curves with exact truth, not physics. "Real motion" is the measured giant slalom of skiers A to C. Both go through our model of the Smart Band 10,
whose properties are guesses. A "real recording" comes from a sensor on a real boot, leg or ski. There we know no true angle, only whether results agree.
**Nobody has a recording of a real walk in ski boots.** Every walk below is drawn.

## 1. The four faults, before and after

Same files, old code against new, counted per boot.

| Case | Boots | Before | After |
|---|---|---|---|
| **Walking** 2 or 5 min in the same file, before or after a drawn run: axis more than 10° off | 96 | 90, up to 91° | 0, worst 9.4° |
| the same beside real giant slalom motion | 48 | 46, up to 91° | 0, worst 8.3° |
| six other ways of walking, 3 min | 144 | 96, up to 91° | 0, worst 5.9° |
| **Skidded** drawn turns, 5° of cuff bend: travel more than 4° off | 24 | 24, up to 13.6° | 0, worst 2.3° |
| **One stand** of 4 to 20 min, with or without shuffling: false flat reference | 120 | 79 | 0 |
| **Slip** of 20° in mid-run on the two real boot recordings, three axes, both ways: noticed | 24 | 0 | 24 |

Without the phone's speed and height the axis was never more than 9.9° off after a walk either (288 boots, 23 withheld; run on an earlier commit of today).

What it costs, and what it gives:

| | Before | After |
|---|---|---|
| healthy drawn runs, gentle to steep: boots without edge travel | 0 of 72 | 0 of 72 |
| end-to-end table, seeds 1 to 10 with b2-scoring's skidding skiers: runs with an edge travel | 172 of 180 | 173 of 180 |
| of those, within 4° | 146, worst 16.1° | **all 173**, worst 3.8° |
| boot lag within 0.06 s | 112 of 144 | 130 of 150 |
| wedge angle shown (24 runs have one); all shown were within 5° | 9 | 20 |
| true flat references found in healthy drawn runs | 32 of 72 | 61 of 72 |

In the end-to-end rows only `attitude.py` differs. This is verification of our own chain, not validation.

## 2. What changed

**Learn only from skiing.** A stretch counts if the boot tips to the side slowly and in step with its turning rate. Walking rocks it forwards, and fast. All 109 windows inside real ski runs (Hrasko, both skis) passed.
If the phone has fixes, its median speed over 11 s must also exceed 3 m/s and its height must not climb. The same step shows which side is left, so the toe can no longer be mistaken for a side of the boot.

**The cuff bends.** At small tilts a cuff that bends forwards in every turn looks like an axis that points up or down: 5° of bend at 20° of tilt looks like 40°. No longer recording can part the two. So the
bend is fitted with the axis, and one more fact goes in: a ski points downhill by about the slope, on average. The mean force on the boot shows that, to about 2° on drawn turns and real shins. The slope comes
from the phone's height, or is taken as 11° ± 6°.

On the giant slalom motion the bend of the shin was measured, so the fit can be checked (12 boots, one seed). The axis lies between 2.7° below and 0.5° above that of a flat ski. The fitted bend is 6.6, 5.3, 2.2 and 3.1°
where 6.4, 6.0, 3.6 and 3.8° is true (skier B), but −1 to 4° where −7 to −1° is true (skier A).

**One stop counts once.** Two stops must face at least 120° apart and belong together: no skiing in between, and no hole in the signal longer than 1.5 s. Three stops are enough. The zero was within its stated 95 % error
on 117 of 118 boots, at worst 4.8° off.

**Has it moved?** The part before is compared with the part after, at up to 16 places: pitch from the mean force, twist from the long axis, roll from the middle between the peaks. What both boots share is the
skier or the slope, so only the difference counts. Stops before and after that look the same clear a sensor. A slip is refused, not repaired.

**Stated errors** are 95 % figures. `axis_err_deg` used to say 1 to 4°. Now it is 6 to 12° for most runs and up to 25° for gentle ones. Most of that is a twist, which does not change the tilt. `travel_err_deg` says
what reaches edge travel; above 4° travel is withheld.

## 3. False slips

The first limits were set on real files, and there they looked perfect. On the opened Hrasko session, which I had not used, **5 of 10 runs cried wolf**, all on the left ski. b2-real-data showed that this sensor did not move: its
accelerometer goes wrong when shaken. In part of its turns it says that the snow pulls. That is now recognised (`accelerometer_ok`), and pitch is not used then, nor on skis at all.

| Untouched recordings, last count | False slips |
|---|---|
| Hrasko, first and second session | 0 of 9 runs, 1 of 10 |
| boots and leg | 0 of 3 |
| b2-metrics' edited real motion with all of Red, by grade g2, g3, g4, g5 | 1, 0, 1, 5 of 128 each |
| the same, drawn | 0 of 512 |

None of these is fresh data any more. **Short runs hide slips.** In drawn runs of a dozen quick turns 50 of 72 slips of 20° were noticed. For 18 the code says itself that it could not tell (`slip_checked` is False), and 4 were missed.

## 4. Did anything get worse?

| Check, all on seen data | Before | After |
|---|---|---|
| `r5e.suit_travel`, limit 5° | 2.3 | **1.8** (A 1.7, B 2.4, C 1.2) |
| the same with all of Red | 4.5 | 3.8 |
| `r5c.axis`, first session, limit 4° | 3.5 | 2.5 |
| `r5c.null_pairs`, first session, limit 0.95 | 0.972 | 0.972 |
| `r5c.travel_gain`, first session, limit 4° | 5.7, miss | 5.7, miss |
| second session, axis, worst real run, left and right | 4.2, 6.5 | **8.7**, 5.9 |
| second session, `null_pairs` | 0.42, miss | 0.42, miss |
| real 47 min day with lifts and queues: axis of each run against the whole day | within 3° | within 2.8° |
| CPU for those 47 min | 11.5 s | 18 s |

- One run of the second session got worse. It is one with the bad accelerometer.
- **An exact sensor on a rigid cuff reads up to 1.5° wrong**, where it was 0.3°, because the code expects some bend. On skis it expects none and stays within 0.5°. Two old tests were loosened for this and say so.

## 5. What it still cannot do

- **A larger bend.** At 10°, twice our model, 3 of 24 boots read more than 4° too high, up to 4.4°.
- **A bend in step with edge** twists the axis by up to 18° (stated error 9 to 15°). Travel stays within 2.5°.
- **Sideways bend and gyro gain** go straight into travel, and no stated error shows it. With all of Red on real motion 6 of 11 boots shown are more than 4° off, up to 6.9° (before: 9 of 12). On b2-metrics' edited **braking** runs with Red, travel
  reads about 7° too high in the median; on the runs I compared, the old code was about 11° off. So edge travel stays context, never a win.
- **Resting on the inside edges at two opposite headings** gives a false zero, and no data can show it. The skier has to stand flat.
- **Whether real walking fails the skiing test.** Record a few minutes of it on the first day.

## 6. For b2-metrics

The docstring of `attitude()` lists what `Attitude.quality` holds. A carried mounting that does not fit is reported (`moved`, `axis_shift_deg`, `zero_shift_deg`), not dropped; the pipeline drops it and asks the skier. `zero_shift_deg` never sets
`moved`, because a steady wedge moves the zero too, on both boots in opposite directions.

## 7. Reproduce

```
pytest tests/attitude                       # test_faults.py: one test per fault, each fails on 387f7cb
pytest tests/attitude -m "slow or data"     # more seeds, bend of 0 to 10 deg, five phases, real boots, walks beside real motion
python -m edgehold validate r5c r5e.suit
python -m edgehold endtoend --seed 1        # to 10
```
The larger tables came from a set of about 590 drawn cases that is not in git; its cases are those of `tests/attitude/motions.py` with twelve seeds.
