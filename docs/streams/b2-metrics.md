# b2-metrics: numbers that are right or withheld, and more faults found

26 December 2026. Owns `analysis/{metrics,pipeline,turns,align,skid,types,filters}.py`, `report.py`, `tests/{metrics,turns,skid}`. It continues [b1-metrics](b1-metrics.md), [b1-turns](b1-turns.md) and
[b1-skid](b1-skid.md), which describe what the numbers mean. Start: commit 387f7cb and the findings of the round 1 review of the estimator, checked again before the repair.

**Nothing here was tried on snow.** "Drawn" runs are curves with exact truth. "Edited" runs are the measured giant slalom of three instructors (A, B, C) with one thing changed. Both go through our model of a wrist band on a boot,
whose properties are guesses. Skiers A to C and all recordings below are seen data, and I tuned on them. Skiers D and E are kept by b2-scoring.

## 1. In short

- The four "fix" findings of r-est that were mine and the counting faults of r-coach are repaired, each with a test (section 2).
- **False cues on edited real motion fell from 10 to 2 of 180 quiet days**, and every one of the five quiet cases is now inside its limit on this panel. On drawn motion there were none before and none now.
- **More faults are found on edited real motion**: stem 67 → 78 %, uneven rhythm 47 → 86 %, flat inside ski 22 → 42 %, wedge 6 → 44 % of days. **Needed are 80 % for each, so rung 6 still misses.**
- The analysis itself finds 89, 86, 56 and 56 %. The rest is lost because the coach holds back when the phone's speed seems to fall. A patch for that is ready; the file is not mine (section 10).
- Drawn stems (56 → 50 %) and drawn wedges (22 → 0 %, 4 → 0 of 18 days) got **worse**, and I say why in section 7.
- Left and right cannot be told apart by the sensors. The skier is asked when the numbers look turned round.
- `r5e.boot_lag` passes by a hair, `r5b` did not move.

## 2. The repairs

Every case is a test that failed before (`tests/metrics/test_days.py`, `tests/turns/test_turns.py`).

| Fault | Now |
|---|---|
| A sensor clipped on again without pressing the button kept the old zero. On all 3 of 15 drawn days that had a flat reference, a parallel skier was told of a 6 to 9° wedge | The flat zero is dropped, the skier is asked ("sits differently than before. Was it clipped on again?"), and the run gets a new mounting number (`day/0+1`), so nothing older is compared with it. 0 of 3 |
| The middle of the range also moves when the skier skis in a wedge, so "it moved" alone would take the flat zero from every wedge skier | A wedge moves both boots by the same amount in opposite directions, a sensor clipped on again moves one. Only the part both share (half the sum) counts |
| A flat reference taken after the button was never carried on | It is, also into later files, in which the app repeats the button |
| The skid part had its own clock, up to 243 ms wrong on the real leg run 1 | It uses `align.to_host` |
| Two waits of 70 s made three "runs" out of one descent | A wait belongs to the descent. A new one starts with 15 m of height gained, or, where no height is known, after 150 s. Reports from two files that are one descent share `RunReport.descent`, and comparisons use at most one report per descent |
| A walk at 0.9 m/s became a run | Slower than 1.5 m/s is not skiing. Without a phone: a boot that rocks more than 1.4 half swings a second for 16 s is walking. On 884 turns of real skiers with a phone on the calf this drops 2 |
| A swinging chairlift was counted as 40 turns (1 of 5 drawn days) | A swing during which the phone climbs 8 m is no turn |
| Research numbers were printed for everybody | Only with `--research` |
| One run had 14, 18 and 21 turns | `metrics["turn_count"]` is the number of turns: without run-in, run-out and swings that may not be turns. `Turn.number` counts them. No text holds another number |
| A cured stem was coached for two more runs, because a level is the mean of three | A level also needs the present run to lie nearer to the limit than to health |
| A sensor that slipped so badly that no tilt was left gave no warning | It does |
| Found on the way: two minutes on foot before a run in slow turns turned "forward" round in the turn finder, and the run was lost (3 of 10 tries) | Up, forward and the gyro's offset are learned where nobody walks. 40 of 40 drawn days with a walk before or after the run are found, 39 of 40 without a phone's speed and height too, there with one turn too many on the last |
| Found on the way: a run-out turn of 5 s behind an ordinary last turn stayed in, and rhythm read 0.35 instead of 0.10 | One of the last three turns that is far too long, short or flat is cut together with what follows it |

## 3. Sensors on the wrong boots

With left and right exchanged a stem of +101 ms reads −101 ms. **The sensors cannot tell by themselves which boot they are on** (`tests/metrics/exchange.py`):

| Test | How often right |
|---|---|
| The inside boot turns on the smaller circle: read the distance between the boots from the difference of the two accelerometers | **Not at all.** In the true motion of A to C, without any sensor, it reads −0.09 to +0.09 m where 0.22 to 0.32 m is true. The feet also slide 11 to 23 cm to and fro against each other, and that is the larger acceleration |
| The same, with the usual lead of the inside foot (12 to 25 cm in all six runs) built in | Edited, whole Red: sign right in 15 of 18 runs, but sure of it (twice its error) in 8, and surely wrong in 1. Drawn, where nobody's foot leads: 17 of 18, sure in 6. **The first of two real boot recordings gives the wrong sign at three times its error**, the second gives nothing, nor does the leg pair. The wrong sign on the skis (Hrasko) proves little, their left clock is late |
| The outside cuff bends more under load, so it seems to tip further | right in 73 % of ordinary edited runs |
| The new inside boot is a little late in good skiers too | right in 85 % of ordinary edited runs |

So the analysis does not refuse or exchange anything by itself. It watches the skier's own numbers: a steady lag of the wrong sign (1.5 times the limit of a stem, in two runs, or three times in one), or an inside ski that steadily tips more than
1.43 times as far as the outside one. Then lag, inside ski, wedge and left/right are withheld, and the skier reads "The two sensors may be swapped. Check left and right".
On the bench below, with left and right exchanged on paper (lag turned round, inside ski inverted):

| Days on which the skier is asked | right boots, edited / drawn | exchanged, edited / drawn |
|---|---|---|
| strong stem | 0 / 0 % | 91 / 78 % |
| flat inside ski | 3 / 6 % | 47 / 50 % |
| no fault | 0 / 0 % | 0 to 6 / 0 %. It hardly matters then |

On the remaining exchanged days wrong advice was given on 3 % (edited) and up to 12 % (drawn) of days. **A sure answer needs a sign from the skier:** shaking the left boot once before the first run would settle it. That is a proposal for the app, not built.

## 4. Short holes

One lost radio block (0.2 to 0.26 s at 50 and 25 samples a second) used to cost about three turns, because nothing was concluded across it. `align.carry()` now gives the estimators, and only them, a copy in which holes of up to 0.32 s are
carried by a cubic through the 0.3 s on either side. The recording, `received` and `gaps` stay as they are, `RunReport.bridged` lists each carried hole with its error, and traces stay open there (SPEC section 5).

**The error**, from holes cut into real gyro signals during movement (`tests/turns/holes.py curve`): rotation lost about one axis, rms degrees.

| Hole | leg | boots | skis | giant slalom | stated |
|---|---|---|---|---|---|
| 0.03 s | 0.9 | 0.9 | 0.5 | 0.8 | 1.0 |
| 0.1 s | 2.3 | 2.0 | 1.6 | 2.6 | 2.5 |
| 0.2 s | 4.5 | 4.1 | 3.0 | 5.3 | 4.7 |
| 0.3 s | 6.4 | 6.2 | 4.8 | 8.0 | 6.9 |
| 0.6 s | 15 | 17 | 15 | 21 | not carried |

**Holes placed where they hurt**, at 40 % of the switches (`holes.py chain`; 36 runs, edited and drawn, Red on). Error against the truth, in brackets the same runs without holes:

| Holes | | Lag given | Lag error, ms | Inside ski given | Edge travel error |
|---|---|---|---|---|---|
| 0.26 s, both boots | left open | 35 % | 88 (68) | 15 % | 3.7° (3.5) |
| | carried | 100 % | 65 (83) | 100 % | 3.6° (3.2) |
| 0.26 s, left boot only | left open | 76 % | 65 (60) | 53 % | 4.2° (3.4) |
| | carried | 100 % | 71 (83) | 100 % | 3.4° (3.2) |
| 0.52 s, both boots | carried on trial | 85 % | **100** (81) | 85 % | **4.8°** (3.2) |

So holes of one block cost nothing that shows, and holes of two blocks do. That is why the limit is 0.32 s. I also tried to carry the finished tilt curve instead of the gyro: worse, 82 % of runs with a lag and a larger error.

## 5. Clocks

- **A backlog is not a clock.** When messages waited and then came late, the end of a recording got a clock line of its own with an error of 0.4 to 3.8 s, and the whole run lost its boot lag. Now such a piece takes over its neighbour's line if none of its messages would be early by it,
  with 50 ms more error. Stretches whose clock is worse than 0.15 s are left out; the rest of the run counts.
- **A clock step is often visible in the stamps**: time runs on by 50 ms more than the sample counter says. The arrivals then only have to decide whether the clock or the counter is wrong.
- **One switch's lag** is read by matching the whole swing of both boots, with the gyro's offset as an unknown, and carries its own error.

`r5e.boot_lag`: 25 ms before, **19.9 ms** now, limit 20. A narrow pass, verification only; 30 % of switches get a lag at 50 Hz (g4), nearly none at 25 Hz.
By grade g2 11, g3 20, g4 29 ms. The row belongs to b2-scoring, who records it.
`r5b.turn_skill` 0.721 as before (limit 0.8, a miss), `r5b.phone_skill` on the open half 0.748 as before.

## 6. Where faults were lost

| Fault | Lost where | What helped |
|---|---|---|
| Flat inside ski | **In the measurement.** The cuff bends forward as the skier tips, 0.05 to 0.4° per degree, differently on each boot. That pulled the learned ski axis 5 to 18° off, and an inside ski at 0.52 to 0.55 read 0.61 to 0.89. With the bend switched off it read 0.46 to 0.67. Red's own items moved it by less than 0.1 each, mostly less than 0.05 | b2-attitude's axis with a bend. Then half turns count, too: they are enough for this number |
| | In the rule: the coach held advice back because the phone's speed seemed to fall, on runs at constant speed | `RunReport.speed_change`, below |
| | What is left: skier B's boot bends 5° more outside than inside, which no boot sensor sees. His inside ski reads 0.69 to 0.75 | nothing. Moving the limit from 0.70 to 0.75 would find him and call 3 of 32 healthy days, so I left it |
| Stem | Missing signal and refused clocks, not the lag itself | sections 4 and 5 |
| | Slow turns: 0.1 s in a turn of 5 s is under the limit | nothing, on purpose. The limit became stricter there: 6 % of the turn time up to 0.18 s, and the boots must stand 6° apart at the switch. Skier B's ordinary turns of 3.5 s read lags of 0.18 to 0.27 s where 0.02 to 0.09 is true, a few degrees of cuff bend, and he was the source of nearly every false stem. On my bench this takes false stems from 6 to 2 of 204 quiet days, edited stems stay at 70 of 77, drawn ones fall from 24 to 21 of 32 |
| Uneven rhythm | **In the comparison.** The chance error of a spread grows with the spread, so an uneven run had to beat its own large error | It is judged by its ratio to the earlier runs. Smallest change still 0.10 |
| Wedge | Three places. The old edited runs lay on 13.7 to 15.7°, where the coach stays quiet by design; b2-scoring's new ones lie on 6 to 11°. My rule withheld a third of the days because of a small lag beside a wedge of 15°. And the four stands of 4.5 s give no flat reference on a third of the days, mostly with many holes | The number is withheld only if the lag could explain it. **On the days on which both boots have a flat reference 25 of 29 wedges are now found.** The missing references are with b2-attitude (#800) |

**Rhythm on real turn times** (leg set, timed by video, single blocks against each other): 13 % of pairs called changed at 15 turns, 6 % at 20, 8 % at 30, half of them "more uneven", against 6, 3 and 4 % before. The cue needs the word "up" only and usually has several
earlier runs. This is the price of finding more, and it is the first thing to watch on real days.

**Is the skier slowing down?** A phone's speed wanders by about 1 m/s within seconds (PMC12349078, built into our sensor model). The line through the speeds of single turns was off by 1.3 (drawn) to 2.2 m/s (edited) over a run, more than the coach's limits.
`speed_change` adds how the ground covered bends over the run: 0.3 and 0.7 m/s. With the coach's limits 96 of 96 runs are called right, half of them wedges that really slow down, against 84; three of the twelve errors had been missed braking.

## 7. Before and after

b2-scoring's panel (`edgehold.validate.saboteurs.panel`): a day is three runs through sensor model, analysis and coach, only the last card counts; Red on; grades g2 to g5 in equal parts. **Before** is commit 387f7cb for analysis, report and coach.
**After** is the final hash 8daf708 with b2-attitude 9f82d05 and b2-coach eabeb2d. So the gains are ours together, not mine alone. The days are the same in both. Development data: A to C were used for tuning, by me too.

| Right cue, % of days | | days | before | **after** | found by the analysis, before → after | after, g2 / g3 / g4 / g5 |
|---|---|---|---|---|---|---|
| stem | edited | 36 | 67 | **78** | 75 → 89 | 89 / 89 / 89 / 44 |
| | drawn | 18 | 56 | **50** | 61 → 61 | 0 / 75 / 80 / 50 |
| flat inside ski | edited | 36 | 22 | **42** | 28 → 56 | 33 / 67 / 22 / 44 |
| | drawn | 18 | 28 | **72** | 39 → 83 | 80 / 50 / 80 / 75 |
| wedge, flat reference given | edited | 36 | 6 | **44** | 6 → 56 | 67 / 67 / 33 / 11 |
| | drawn | 18 | 22 | **0** | 28 → 11 | 0 / 0 / 0 / 0 |
| uneven rhythm | edited | 36 | 47 | **86** | 47 → 86 | 100 / 89 / 89 / 67 |
| | drawn | 18 | 61 | **89** | 61 → 94 | 100 / 75 / 100 / 75 |

| Any cue without a fault, % of days | limit | edited, before | **edited, after** | drawn, before and after |
|---|---|---|---|---|
| like runs | 5 | 8 | **0** | 0 |
| only speed changed | 5 | 3 | **3** | 0 |
| crooked strap | 5 | 6 | **3** | 0 |
| braking on purpose | 2 | 11 | **0** | 0 |
| safety wedge | 2 | 0 | **0** | 0 |

- A cell of 36 days is coarse: 0 of 36 only says that the rate is below 8 % (95 %). Both days that are left are skier B.
- **Drawn wedges got worse, 4 → 0 of 18 days.** On all four the flat reference is gone: 15 of 18 days have none now, 12 before. These days hold only the short stop of the drawn run itself, and b2-attitude asks for more than that since one long stand gave false references.
  On the two days that still have a reference the wedge is found, and the coach stays silent.
- **Drawn stems: 3 days lost, 2 won, of 18.** One loss is my stricter limit in slow turns (0.21 s in slow turns, called absent), one the coach's second test of the last run, one a run without a comparable value.
- With the two changes asked of the coach (section 10, same code otherwise): edited stem 89, flat inside 56, wedge 56, uneven rhythm 86 %; drawn 61, 83, 11 and 94 %. False cues stay as in the table (edited 0, 3, 3, 0 and 0 %; drawn 0). That is all the analysis finds; what is missing then
  is missing in the measurement.

## 8. The tail that washes out

Both signals stay research. Rerun after the axis repair (`tests/metrics/washout.py`, two gentle healthy runs, then one steep run). Days on which the number rose clearly, before → after:

| Steep run | `extra_turning_deg`, edited | drawn | `slip_growth_deg`, edited | drawn |
|---|---|---|---|---|
| healthy | 0 → 0 of 12 | 0 → 0 of 10 | 0 → 0 | 0 → 0 |
| edge released early | 5 → **8** of 12 | 9 of 9 → 10 of 10 | 4 → 4 | 6 of 9 → 8 of 10 |
| too little edge | 0 → 0 | 0 → 1 of 9 | 1 → 3 | 4 of 10 → 3 of 9 |
| load off the ski | 0 → 0 | 1 of 9 → 6 of 10 | 1 → 2 | 5 of 9 → 6 of 10 |
| late | 0 → 0 | 2 of 9 → 2 of 9 | 2 → 2 | 1 of 9 → 0 of 9 |
| ice patch | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |

The axis error had indeed gone into them. An edge that is let go early is now found on two days in three, with no false alarm on 22 healthy days. The other causes are still mostly missed on real motion. The faults are drawn, so this says nothing about how often a real tail is seen.

## 9. What does not work

- **Recall is below 80 % for the flat inside ski and the wedge**, and for stems in slow drawn turns. Section 7.
- At 25 samples a second (g5) a third to a half of the faults is lost. The band is expected to give 50 or 100.
- **False cues** are few, but the cells are small: 36 days, so 1 day is 3 %. The people are three instructors, and one of them causes nearly all false cues.
- Nothing was tuned or tested on beginners, or on real boots with a known fault. No such recording exists.
- A pair of exchanged sensors is noticed only if the skier has a clear fault.
- The error of a carried hole does not yet widen the limits for a change; it is listed, and on the runs above it did not show.
- Edge travel still reads 4° too high in the middle on edited real motion (8° at the 90 % mark). It is context, never a cue.
- Moguls, ice and powder are not detected.
- A walk is recognised in drawn walks only. Nobody has recorded one in ski boots.

## 10. Interface

New in `RunReport`, all optional, old files still load: `checks` (code `moved`, `slipped`, `left_right`; side, time, one sentence), `descent`, `height`, `speed_change`, `bridged`; in `Turn`: `number`. `report.number_turns()` is the only place that counts turns.
`metrics.against()` can be called again on a report. **Asked of the coach**, board #787 and #810, not in my files: let the present run count from half way to the limit, as `metrics.level` does, and use `speed_change` for "slowing down". Seven lines in `coach/rules.py`; b2-coach had stopped and nobody has decided yet.
Section 7 says what they are worth. It passes the coach's own 57 tests.

```diff
--- a/src/edgehold/coach/rules.py
+++ b/src/edgehold/coach/rules.py
@@ -269,6 +269,10 @@
 
 def _speed_falling(report: RunReport) -> bool:
     """True if turn-by-turn speed falls steadily across this run (active braking / slowing)."""
+    sc = getattr(report, "speed_change", None)  # from phone speed AND position: single-turn speeds wander by 1 m/s and look like braking on steady runs
+    if sc and len(sc) == 2 and _is_finite_num(sc[0]):
+        v = _finite_metric(report, "speed_mps")
+        return sc[0] <= -FALLING_SPEED_ABS_MPS or (v is not None and v.value > 0 and sc[0] <= -FALLING_SPEED_DROP_MPS and -sc[0] / v.value >= FALLING_SPEED_FRAC)
     clean = _clean_turns(report)
     speeds = []
     for t in clean:
@@ -690,7 +694,7 @@
                     focus_runs = len(rhythm_ch.runs)
 
     # (c) Levels seen in 3 comparable runs: boot lag, then inside ski
-    # Require the present run itself to still exceed the level limit so a cured fault never keeps firing.
+    # The present run must lie nearer to the limit than to health (as in metrics.level), so a cured fault never keeps firing.
     if focus_rule is None:
         for rule_id, metric_name, bounds in (
             ("boot_lag", "boot_lag_s", (0.0, 10.0)),
@@ -707,7 +711,7 @@
             ):
                 default_lim, side = M.LEVELS[metric_name]
                 lim = float(lv.limit) if _is_finite_num(lv.limit) else default_lim
-                if side * (float(m.value) - lim) <= 0.0:
+                if side * (float(m.value) - (lim + M.HEALTHY[metric_name]) / 2) <= 0.0:
                     continue
                 if braking_or_unverified:
                     safety_held = True
```

## 11. Run it again

```
pytest tests/metrics tests/turns tests/skid
python -m edgehold.validate.saboteurs.panel                       # b2-scoring's scorer, on the cloud machine
python tests/metrics/bench.py render 36; python tests/metrics/bench.py analyse NAME; python tests/metrics/bench.py table NAME     # the same days, rendered once, with truth and reasons
python tests/turns/holes.py curve | chain;   python tests/metrics/exchange.py motion | signals;   python tests/metrics/washout.py edited 12
```
