# b1-attitude: how far does the boot tip?

Code: `src/edgehold/analysis/attitude.py` (numpy only), rungs `r5c_axis.py` and `r5e_suit.py`, tests and study in `tests/attitude/`.
Written 25 December 2026. No sensor of ours has been on snow, and nowhere is there a boot sensor beside an angle reference.

**Changed on 26 December by [b2-attitude](b2-attitude.md):** how the long axis is found (section 2, point 3), the flat reference, the check that the sensor has not moved, and the stated errors. The numbers below are those of
round 1. The newer ones are in b2-attitude.md, section 4.

## 1. What you get

```python
from edgehold.analysis.attitude import attitude, learn_mount
att = attitude(recording, clocks)          # {"left": Attitude, "right": Attitude}; clocks from analysis.align
mount = learn_mount([rec1, rec2], [c1, c2])  # plain dict; pass as mount= to keep one mounting over the day
```

**Edge travel** (half the way from one peak to the opposite one) can be shown. **Peak edge, wedge and left/right difference are withheld**, with the
reason in words, unless the skier gave a flat reference that day. They are never reported as 0.

| Travel error against the true edge, deg | median | 90 % below | what it is |
|---|---|---|---|
| Real giant slalom shins A to C, Smart Band 10 model with ski chatter (`r5e.suit_travel`, limit 5) | **2.3** | 5.8 | seen, 781 turn pairs, skier A 1.8, B 3.8, C 1.4 |
| the same with all of Red | 4.5 | 9.0 | |
| peak edge, same runs: without / with Red | 3.2 / 6.0 | 8.1 / 12.8 | why it stays withheld |
| Drawn turns, Band 10: without / with Red | 0.8 / 2.8 | 1.9 / 4.8 | verification |
| 1 s complementary filter, given our mounting | 4.3 | | baseline |
| prior project `slope`, its own code | 3.8 | | baseline |
| sensor assumed perfectly mounted | 35 | | baseline |

`r5e.suit_travel` passes but is marked **WEAK**, because the filter and `slope` also stay below 5°.
The reference is a suit whose zeros were set by symmetry; it can judge travel, not absolute edge.

## 2. How it works

1. **Gyro bias** from moments of real stillness, followed as it drifts. The run itself adds a little: force turned into a fixed frame and summed must equal
   gravity plus a velocity along the ski.
2. The gyro is integrated inside each unbroken stretch. **Nothing crosses a gap**, a restart, or a silent clock step.
3. **Long axis of the ski**: the one direction in the sensor that stays in the snow surface while the ski turns. Pooled over the day. The toe end follows from two
   facts: people lean into their turns while moving forwards, and mostly travel downhill.
4. **Snow plane** around each moment: the plane that axis sweeps in a 6 s bell. Too little change of heading means no plane and no tilt (NaN).
5. Tilt = asin(n · y). Its zero is the middle of the range (`"boot"`), or a flat reference (`"flat"`).

If the two halves of the data disagree by more than 20° about how the sensor sits, reference is `"none"` and travel is withheld too.

**Flat reference.** At least four still moments, at headings that differ enough for the side slope to cancel. The stated 95 % error always contains 1.5° (one sigma) for stance.
On drawn data with skis flat on 1.5° uneven ground, a true 8° difference between the boots came back within 3°. The data cannot prove that the skier really stood flat.

## 3. Real recordings

**Boots** (`load("boots")`: one sensor on each cuff, 25 Hz over Bluetooth, no reference). Each boot is solved alone. Left and right tilt agree at r = 0.97 and 0.98, travel is 33.7 against
34.4° and 30.8 against 31.2°, and the axis stays in one plane within 1.5 to 2.2°. That is agreement, not accuracy. The axis differs by 6 to 8° between the two files; whether the straps were
moved is not known.

**Skis** (Hrasko, development session, nine runs, one skier):

| Rung | Limit | Ours | slope | 1 s filter | always 45° |
|---|---|---|---|---|---|
| `r5c.axis`, worst run | ≤ 4° | 3.5 pass | 15.8 | – | – |
| `r5c.null_pairs` | ≥ 0.95 | 0.972 pass | 0.53 | 0.56 | 1.0 |
| `r5c.travel_gain` | ≤ 4° | **5.7 MISS** | 12.4 | 3.4 | 6.7 |

**Held out: all three rows miss.** The locked session (S IZOLACIOU) was scored once, at commit 176eb5e2f723:

| Rung | Limit | Scored | After the fact, without runs 6 and 11 |
|---|---|---|---|
| `r5c.axis` | ≤ 4° | **90, MISS** | 4.2 left, 6.4 right: still a miss |
| `r5c.null_pairs` | ≥ 0.95 | **0.42, MISS** | 0.64 left, 0.81 right: still a miss |
| `r5c.travel_gain` | ≤ 4° | **no number, MISS** | 6.1: still a miss |

- In "run 11" both sensors lie motionless. There is no axis to find, and the rung counts that as 90°. Nobody could know before opening the session.
- Run 6 was slower and half as long. Travel really was lower there, on both skis.
- In the other nine runs travel still ranges from 35 to 45° on the left and 28 to 35° on the right. The two skis are measured and solved separately, yet rise and fall together
  (r = 0.88). So much of this is probably the skier, not the estimator. That is an explanation found afterwards, not a pass.
- **What it means:** one run of 25 to 35 s fixes the long axis to about 6° at worst, not 4°. Pool the day, as `learn_mount` does. And ordinary runs by one skier on one slope can differ
  by more than 4° of travel, so `edge_travel_deg` stays context: never a win, never a cue.

**Why `travel_gain` misses.** The test multiplies one gyro axis by 1.15 and expects 15 % more travel. A ski on snow must turn about the snow's normal, so the *ratio* of its turning rates
already fixes its tilt. Our snow plane uses that, and undoes most of a gyro gain error: 15 % too much gain costs 0.8 to 1.1° instead of 6.3° on exact drawn turns of 4 to 6 s per left-right pair, and 3.0 to 4.1° on fast ones of 3 s.
Beside the scored number we print a motion a ski can make, rolling 15 % further with all rates consistent: there the change is found **within 0.1°**. That check is built from our own tilt, so
it shows that the estimator responds, not that it is accurate. The limit and the scored test are unchanged; the miss stands.

## 4. The two open misses, explained

**Why was the whole-run vertical 5.4° off on real skis?** Mostly the method. It took the mean force over 10 s as vertical. On real giant slalom motion with a *perfect* sensor that method
is 4.4 to 4.8° off (12 cases), because skiers change speed and direction. Ours is 0.6° off on the same motion (8 stretches of 28 s, attitude errors small to begin with).
On top of that, the old code integrated across 20 to 35 gaps per run, up to 0.74 s long.

**Why is the bias at rest not the bias while skiing?** Four causes found, and some ruled out:

| Cause | Evidence |
|---|---|
| The file rounds | Beuken's gyro is stored in steps of 0.01 rad/s = 0.57°/s, and at rest most boards read exactly 0. Rest fixes the bias only to ±0.29°/s there |
| Vibration sampled too slowly | Neighbouring boards on one ski drift apart 2.2° in 4 s at 714 Hz, 2.8, 4.0 and 6.0° with every 2nd, 4th, 7th sample. A random walk, not a bias |
| One gyro reacts to load or vibration | Hrasko's right unit repeats at rest within 0.1°/s, but while skiing its yaw is 3.3°/s off against GPS (2.0 to 4.9, nine runs, same sign). The left unit agrees with GPS (gain 1.02, 0.4°/s). It grows with load, side force and vibration; they cannot be separated |
| Gain error looks like bias | 10 % gain looks like 2.5°/s about the ski's sideways axis. The run alone cannot tell them apart, and the code now says so |
| Clipping, scale, acceleration on the boards near the boot | No gain on held-out halves. Clipping does matter at the ski ends, where 2 to 5 % of samples clip |

Tested and wrong: a time offset between accelerometer and gyro inside the left unit. A tight bias prior had already failed in an earlier trial.
The run-only bias was 4 to 8 times further from the resting bias than its formal error, on 18 real ski-runs, so it now counts for a fiftieth. **Practical advice: stand still for ten seconds before each run.**

## 5. Is 50 Hz enough?

Yes for tilt, if the sensor filters before it thins out. Real ski vibration, my result on the full recording against the thinned one, rms tilt difference:

| | 100 Hz | 50 Hz | 25 Hz |
|---|---|---|---|
| Hrasko (100 Hz original), filtered first | – | 0.1° | 0.3° |
| Hrasko, unfiltered | – | 1.1–1.7° | 2.9–3.9° |
| Beuken underfoot (714 Hz original), filtered first | 0.1° | 0.3° | 0.6° |
| Beuken, unfiltered | 1.3° | 2.5–2.8° | 5.7–5.9° |

These are on skis, which shake harder than cuffs. Through the sensor model on real shins, travel is 2.3° at 100 Hz and 2.4° at 50 Hz. At 25 Hz (g5) it is 2.3°, but only 55 % of the turns on real shins and
72 % of the drawn ones get a value, because of that grade's data losses.
Without a gyro there is no tilt at all.

## 6. What moves travel (Band 10 model, three seeds)

Computed just before the last small change to the plane window. Checks with the final code (one or two seeds) agree: band 1.9 to 2.1° on real shins, gain 3.1, all of Red 4.7.

| | real shins: median, 90 % | drawn: median, 90 % |
|---|---|---|
| ideal sensor, rigid cuff | 0.8, 2.0 | 0.7, 1.3 |
| band without cuff bend | 1.1, 2.5 | 0.7, 1.9 |
| band | 2.3, 5.7 | 0.8, 1.9 |
| + forward bend 4.6°, any phase | 2.2–2.4, 6.0 | 0.8–0.9, 2.2 |
| + strap roll, ringing, rate error, clock step | 2.3–2.4, 5.8 | 0.8–0.9, 2.1 |
| + 3°/s that appears only while skiing | 2.3, 5.8 | 1.0, 2.5 |
| + snow that rolls 5° in the turn | 2.7, 6.7 | 1.2, 2.9 |
| + stronger sideways cuff bend | 3.0, 6.5 | 0.8, 1.9 |
| + 10 % gyro gain | 4.3, 8.1 | 3.0, 4.7 |
| all of Red | 5.5, 9.9 | 2.8, 4.8 |

- **Sideways cuff bend** goes straight into travel, always as too much (+2.5° here). Its stiffness (25 N·m per degree) is assumed. Only a cuff sensor beside a ski sensor can settle it (`r5d`).
- **Gyro gain** matters mainly without a still moment; with the bias known the 10 % costs under 2° on drawn turns.
- The plane window was chosen on these data: 4 s gives 2.9°, 6 s 1.9°, 8 s 1.7° without Red, but with Red 5.0, 4.5 and 5.4°. We use 6 s.

**The phone's slope as a weak prior** (`attitude(..., gnss=True)`, off by default). Drawn turns, one seed; the suit cannot judge this, because its own reference assumes level snow.
Median (90 %) in degrees:

| | plane across the slope: off / weight 0.06 / 0.2 | travel: off / 0.06 / 0.2 |
|---|---|---|
| band | 1.0 (2.5) / 1.2 (4.1) / 1.7 (6.5) | 0.9 / 1.0 / 1.1 |
| snow rolls 5° in the turn | 2.9 (6.3) / 2.4 (5.4) / 2.4 (6.4) | 1.2 / 1.2 / 1.3 |
| forward bend in step with heading | 8.4 (12.0) / 5.7 (9.2) / 3.9 (9.1) | 1.0 / 1.0 / 1.1 |
| all of Red | 5.7 (12.6) / 5.3 (10.2) / 4.7 (9.7) | 2.7 / 3.1 / 3.5 |

It helps where the cuff bends in step with heading, hurts a clean recording, and does nothing for travel, the number we show. So it stays off.

## 7. Known limits

- A constant strap roll, cuff bend in step with heading and sideways bend cannot be seen by any filter.
- Gentle, narrow turns (20° of heading) at 25 Hz with heavy losses can give a wrong axis. The half-against-half check caught the case we found; it is not a guarantee.
- Nothing about angles is validated: every `r5c` row missed on held-out data, and `r5e.suit_travel` is on seen data.
- One competent skier on skis, one on boots, five instructors in a suit. No beginner, no wedge, no moguls.
- Swapped boots cannot be noticed here. Each boot is solved alone and keeps the name it was given.
- Speed: about 2 s of CPU for 3 minutes of two boots at 100 Hz.

## 8. Reproduce

```
python -m edgehold validate r5c r5e.suit
python tests/attitude/study.py items|grades|thin|gnss|spans 3
pytest tests/attitude -m "not data"      # add the data tests with ./check.sh all
```
The one-off scripts behind section 4 and 5 are in `tests/attitude/causes.py`.
