# b2-real-data: is 50 Hz enough, and clean real recordings

26 December 2026. The short page is [Is 50 readings a second enough?](../../validation/grades/is-50-hz-enough.md). This file says how it was made and what else came out. All data here are seen data.

## 1. 50 Hz

Beuken's ski, sensor under the foot, runs 4 to 10, 714 a second thinned to 102, 51 and 25. Reference: our own answer at 714. Up to five different first samples per run, because what vibration folds into depends on it.

| 90 % of cases (worst) | edge travel | tilt, rms | turn time | rhythm | rhythm, same turns only |
|---|---|---|---|---|---|
| 102, filtered / not | 0.2 (0.2) / 0.7° (1.5) | 0.2 / 1.9° | 0.00 / 0.07 s | 0.00 / 0.07 (0.25) | 0.00 / 0.01 |
| 51, filtered / not | 0.2 (0.2) / 1.6° (2.1) | 0.2 / 3.4° | 0.00 / 0.07 s | 0.00 / 0.09 (0.27) | 0.00 / 0.03 |
| 25, filtered / not | 0.1 (0.2) / 2.1° (3.2) | 0.3 / 6.2° | 0.00 / 0.09 s | 0.00 / 0.17 (0.26) | 0.00 / 0.06 |

- **The logger's holes were half the story.** 34 to 50 holes per run, most under 0.06 s, leave only 37 to 59 % of the turns usable at any rate, against 75 to 90 % without them. I closed those up to 0.1 s at 714 Hz, before thinning, in the reference too. With the
  holes left in, travel at 25 unfiltered moves by 3.7° (5.2), and only rhythm at 25 filtered changes its verdict. Both tables: [fifty.md](../../validation/grades/fifty.md).
- **Why rhythm jumped in run 6 (0.14 to 0.19, also with a filter at 102).** One left "turn" of 6.2 s, really a glide, is counted at 714 and left out at 102. Without the longest turn the number at 714 is 0.37 instead of
  0.52. `rhythm_cv` is SD over mean, and one long turn outweighs forty normal ones. Starting the same 714 Hz recording 1 to 5 s later moves it by up to 0.05. This is for b2-metrics (board #746).
- **"A ski shakes harder than a cuff" is not what our recordings say**, so I did not write it (`grades/shaking.py`). 5 to 12 Hz, all three axes: skis 0.50 to 0.68 g, boot shafts 1.0 to 1.4 g, above the ankle 0.43 to 0.59 g. 25 to 45 Hz: skis 0.20
  to 0.52 g, above the ankle 0.38 to 0.88 g. Different people, snow and sensors, and the slower sensors may fold vibration themselves. So Beuken is not a safe upper bound for a boot.
- With only half of the shaking above 10 Hz, unfiltered 51 a second is 1.0° off in travel and 1.8° in tilt; with a quarter, 0.6° and 0.9°.

## 2. The drop test

`src/edgehold/validate/grades/desk.py`, agreed with b2-band (#749, #752). **Simulated only.** Smoothing bands: 480 of 480 sittings called right. Not smoothing: 451 of 480, 29 undecided, none called
smooth. A weak filter at half the sending rate is undecided about half the time. On the wrong surface it fails: a towel under a band of 100 a second makes most unsmoothed bands look smooth (183 of 240), hence the second try on
half the layers.
Today's noise and knock checks in `bandtool` would call a plain mean "not low-passed", although it protects as well as a sharp filter.
The number uses the order of the samples, not their stamps, so jitter of the stamps cannot change it. A drop with a lost sample does not count.

## 3. Hrasko

**Intervals.** The converter marks intervals 6 and 11 of the second session in `meta["not_runs"]`: GPS track, spread of the raw gyro, the author's own turn count. None in the first session.

| r5c, limits unchanged, estimator of round 2 | limit | recorded locked run | second session, 9 runs | first session | dev row now: worse of both |
|---|---|---|---|---|---|
| axis | ≤ 4° | 90 MISS | 8.6 (round 1: 6.8) | 2.5 (3.5) | **8.6 MISS** (was PASS) |
| null_pairs | ≥ 0.95 | 0.418 MISS | 0.61 (0.64) | 0.97 (0.97) | **0.61 MISS** (was PASS) |
| travel_gain | ≤ 4° | no number, MISS | 6.0 (6.0) | 5.7 (5.7) | **6.0 MISS** |

The held-out result stays what it was. A run without a value now counts as 90° off. While b2-attitude was at work this session showed that a new check for slipped sensors raised a false alarm on 5 of 9 runs
(#788), because the left accelerometer is not sound; fixed there.

**Why the right ski reads 8° less** (18 runs; the review said 19). `python -m edgehold.validate.grades.leftright`, left minus right in degrees, mean (SD over runs):

| | our tilt | roll rate alone | pitch over yaw rate | force direction |
|---|---|---|---|---|
| first session | 8.3 (1.3) | 5.3 (1.4) | 8.9 (4.5) | 6.2 (2.4) |
| second session | 8.9 (1.3) | 7.9 (1.3) | 11.5 (4.8) | not usable |
| check, real giant slalom, equal skis | 0.0 (1.4) | 0.3 | 0.1 | −0.4 |
| check, one ski really tips 20 % further | 10.2 | 10.4 | – | 9.6 |
| check, one gyro reads 20 % too much | 0.2 | 10.5 | 0.1 | −0.4 |

| Suspect | Verdict |
|---|---|
| gyro scale of one unit | **out.** In the author's calibration file both units were moved together by hand: roll scale right over left 0.998, other axes within 2 % |
| crooked mounting, wrong long axis | **out.** 2° of error moves travel by 0.4° at most |
| the 3.3°/s offset of the right unit | **out.** Taking it off, with either sign, moves the gap by 0.4° at most |
| our estimator | adds 3.0° in the first session and 1.0° in the second. The snow plane follows the left ski's turns: a window of 4 s adds more, 12 s less |
| **left: (a) the skier tips the left ski further, or (b) the left sensor or ski gives way under load** | the sensors really rotate by 5 to 8° differently. The force direction agrees in the first session. These recordings cannot separate (a) from (b). A second skier on the same skis, or the units swapped, could |

The force witness is weaker than it looks: the left accelerometer is not sound (0.975 g at rest, a step to 0.945 g in the second session, and an impossible reading near zero in turns there).
The right gyro's resting bias steps by 2 °/s in the second session. Both are in `data/SOURCES.md` and were sent to b2-attitude (#747).

**The clock.** The 0.13 s by which the left ski was said to be late does not hold: it is 0.05 s late in the first session and 0.05 s early in the second. The old figure used the mean accelerometer direction as "up", which on
the left ski leans to the side, and roll leaked into yaw. I can reproduce it that way (0.16 s). The clocks are not tied either way, so boot lag is out of every Hrasko comparison.

## 4. Housekeeping

- `data check` compares the converter's code without comments, docstrings and the name of our package, so the rename no longer warns. All five sets were converted again.
- `load(SET, seen=True)` opens the formerly locked files after their one scoring is on record. `--locked` was not used.
- `data/SOURCES.md`: giant slalom clock −191 to +259 ms (A1 recomputed here; E3 from the review), ten Hrasko traps, seen data named as such.

FINAL_TABLE

## Not known

- Whether a boot shakes like this ski. Whether the band smooths. Whether the drop test works outside a simulation.
- Boot lag at 50 Hz on real data: no set we have holds two boots or skis with tied clocks and a fast sensor.

## Reproduce

```
python -m edgehold.validate.grades.fifty OUT.json --page validation/grades    # 5 minutes on 5 cores
python -m edgehold.validate.grades.desk                                       # simulated drops
python -m edgehold.validate.grades.leftright                                  # needs the Hrasko files, not redistributable
python -m edgehold validate r5c
pytest tests/data tests/grades
```
