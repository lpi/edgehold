# b1-metrics: from tilt and turns to numbers a skier can trust

*Changed since by [b2-metrics](b2-metrics.md): short holes are carried by the analysis, rhythm is judged by ratio, waits do not split a run, a level needs the present run too, limits of the boot lag in slow turns, and all numbers on faults found.*

Owns `analysis/metrics.py`, `analysis/pipeline.py`, `tests/metrics`, and during the build stage the shared data interface (branch `iface-data`).

## Use

```
python -m edgehold analyse FILE.skr [MORE.skr] --out DIR [--history DIR]
```
```python
from edgehold.analysis import pipeline
reports = pipeline.analyse(recording, history=earlier_reports)       # list of RunReport, one per descent, oldest first
reports, message = pipeline.analyse_bytes(data, history)             # never raises on a broken, empty or tiny file
```

Order: align, attitude, turns, skid, metrics, comparison. numpy only. Every number is a `Metric(value, valid, reason, n, sd)`. A withheld number has no value and
a reason a skier can read.

## What each number is

| Name | Definition | Withheld when |
|---|---|---|
| turn_count | turns found, except unclear ones | |
| turn_duration_s | switch to switch, mean of clean turns | under 3 clean turns |
| rhythm_cv | SD / mean of the turn times | under 8 |
| edge_travel_deg | half the change from one peak to the opposite one, per boot, both boots and both neighbours averaged | no gyro, under 4 linked turns, wedge turns |
| speed_mps, turn_radius_m | phone speed divided by cos(slope), because a phone gives speed over the map; speed × time / change of heading | no phone, straight turns |
| boot_lag_s | how much later the new inside boot tips than the new outside boot | one boot, clocks worse than 0.15 s, under 6 |
| inside_ski_slope | degrees the inside ski tips per degree of the outside ski | same, under 5 |
| wedge_deg | half of left minus right tilt that is always there | no flat reference, or a boot lag above 0.1 s |
| lr_edge_diff_deg | outside-ski peak in right turns minus that in left turns | no flat reference |

| slip_growth_deg, extra_turning_deg | research, never shown: a tail that washes out, seen in two ways (b1-skid #504) | under 6 turns; the second also needs a gyro and one kind of zero |

**Lag, inside ski and wedge come from one fit** over all linked turns, with `m` the mean tilt of both boots and `d` left minus right:

```
d = c + a |m| + g m + e m' + Σ lag_k · cos²(…) · |m'|      (one bump around each switch k, placed where both boots together pass the middle)
```

A crooked strap and a wedge land in `c`, an inside ski that stays flat in `a`, unequal gyros in `g`, a clock error in `e`, a late inside boot in the bumps. The first version took the lag from the
time each boot passes the middle of its range. A flat inside ski alone moves that middle by 0.1 to 0.5 s and looked like a stem.

Run-in and run-out turns that tip less than 60 % of the usual, or last more than 1.7 times or less than half of it, are left out as `entry` or `exit`. Turns inside a run are never judged by size.

## Comparison between runs

- **Alike**: speed within 2 m/s, slope within 4°, turn time within a factor 1.25, turn size within 1.4 (for a level: 3 m/s, 6°, 1.5 and 2, because a fault seen at different speeds is there all the more); for tilt numbers also the same mounting and the same kind of zero. A quantity never counts against itself. If speed or slope is unknown, that line cannot be checked. These limits are my choice.
- **changed** needs both: more than the table's smallest meaningful change, and more than the turn-to-turn spread allows (95 %, Student's t, run-to-run share included). Base: the mean of the last 5 alike runs.
- **levels** (always there, so never a change): mean of 3 alike runs. Lag above 60 ms *and* above 5 % of the turn time (at most 150 ms; the same movement done twice as slowly has twice the lag), inside ski below 0.70, wedge above 5°.
- **steeper**: against the skier's own runs on ground 4 to 15° less steep. If speed, turn time or turn size changed too, the reason says that slope may not be the cause. For review, never a cue.
- A flat reference is kept in `RunReport.mount` and holds until the sensor is clipped on again.

## Evidence

Kinds as in CRITERIA.md. Nothing here is validation on a boot with a reference: no such data exist.

**Real recordings (seen data).**

| Data | Result |
|---|---|
| Leg sensors, 3 runs, video-timed | 145 / 155 / 152 turns (run-in and run-out left out) against 146 / 160 / 156 labels. Turn time 2.15 / 1.79 / 1.96 s against 2.14 / 1.78 / 1.99. Rhythm 0.24 / 0.16 / 0.19 against 0.26 / 0.18 / 0.21. Runs 2 and 3 have no gyro |
| Two runs with a sensor on each real ski boot, 25 Hz | both analysed, 21 and 17 clean turns, travel 33° and 31°. In run 2 one boot's tilt is refused, so lag and inside ski are withheld. No reference |
| Hrasko development session, 9 runs, sensors on the skis | travel 38.1°, run-to-run SD 1.7°; lag 24 ms, SD 32 ms; inside ski 1.00, SD 0.11 with 7 to 8 clean turns per run. No false change or level in 9 runs. 31 of 36 pairs differ by 4° or less, the largest by 5.8°, with only 6 to 8 clean turns per run |

**Smallest meaningful changes** (`tests/metrics/spread_real.py`, all pairs of runs by the same skier).

| | limit alone | limit and spread |
|---|---|---|
| Edge travel, 10 skiers × 9 runs, commercial scores, 10 / 15 / 20 / 30 turns | 10 / 7 / 5 / 3 % called changed | 2.5 / 5.6 / 3.6 / 2.3 % |
| Rhythm, video-timed blocks of one recording, 15 / 20 / 30 turns | **25 / 21 / 12 %** | 6 / 3 / 4 % |

- 4° for edge travel holds from about 15 turns on. A true rise of 6° is found in 77 % of pairs at 20 turns, 8° in 93 %. The worst skier has 19 % false changes.
- **0.10 for rhythm is too small on its own below about 30 turns.** That is sampling error of a spread. The table is unchanged; the spread test does the work. The price: for a skier whose turns already vary by 20 %, moving every switch by a further 25 % of a turn (SD) is found in about half of 20-turn runs.
- **Held out, scored by b1-attitude: edge travel does NOT repeat within 4° on Hrasko's locked session** (42 % of run pairs, 64 % without two broken runs; limit 95 %). One skier's ordinary runs there range from 35 to 45° on one ski. So a change of edge travel is a description of the run, never proof of better or worse technique.
- Pooling the mounting over the day was tried on nine real runs cut into single files: run-to-run SD of travel 1.71° alone, 1.65° pooled. Not worth a second pass, so only a flat reference is carried over.
- Between-run variance of edge travel is about 20 % of the turn-to-turn variance, not 3 to 9 % (that was for single peaks).

**Known faults, true tilt.** Tuned on drawn runs; edited real giant slalom (instructors A to C) is the test source (`tests/metrics/library.py`).

| Fault as set | Drawn, reads | Edited real, reads |
|---|---|---|
| none | lag 0.00 s, inside ski 0.95, wedge 0.0° | 0.04 s, 0.99 |
| stem 0.05 / 0.2 / 0.4 s | 0.04 / 0.18 / 0.33 s | 0.09 / 0.23 / 0.17 s |
| inside ski 0.80 / 0.67 / 0.55 | 0.80 / 0.67 / 0.55, no false lag | 0.79 / 0.65 / 0.52, no false lag |
| wedge | 3.5 / 9.6 / 15.8° | found from 5° on |
| stem_push (one ski pushed out and tipped, as seen on a real skier) | – | **not seen**: lag 0.06 s |

| Level called after 3 runs | Drawn, 12 skiers | Edited real, 3 skiers × 3 runs |
|---|---|---|
| stem medium / strong | 67 / 75 % | 3 of 3 / 3 of 3 |
| flat inside medium / strong | 100 / 100 % | 3 of 3 / 3 of 3 |
| healthy, speed only, braking on purpose, late load, skidded entry | 0 | 0 |

Strong stems are missed in slow turns (over about 4 s), where 0.15 s is needed. How the bump is placed was chosen on both sources: my first repair looked perfect on drawn runs and called a stem on 2 of 3
healthy real skiers. So the edited set is no longer an untouched test for the lag. A tail that lets go early in the turn reads as a small wedge (about 5°) and a negative lag.

**The whole chain** (`tests/metrics/through_sensor.py`): known motion, Band 10 model at 100 Hz with real ski vibration and no low-pass in the chip, with and without Red, three runs with one mounting per day.
540 runs, 540 reports. The decisions below were taken again from these saved reports with the final rules. Error against the same number from true motion, median and 90 % of absolute errors, Red included:

| | Drawn, 270 runs | Edited real, 270 runs | Smallest change |
|---|---|---|---|
| turn time | −0.01 / 0.11 s | +0.02 / 0.19 s | 0.3 |
| rhythm | +0.04 / 0.09 | +0.02 / 0.08 | 0.10 |
| edge travel | +1.8 / 4.0° | +5.8 / **13°** | 4 |
| boot lag | −0.01 / 0.12 s | +0.03 / 0.20 s | 0.06 |
| inside ski | −0.01 / 0.19 | −0.13 / 0.56 | 0.3 |
| speed | −0.04 / 1.1 m/s | −0.3 / 1.2 m/s | 1 |

- Turn count reads 2 to 3 too many against the labels; at least in the edited runs, real unlabelled turns at start and stop are part of that.
- **Edge travel reads 8 to 10° too high in skidded and wedge turns** (edited motion), 2.5° in the others. So it is withheld when the run looks like wedge turns, and a skidded run is never compared with one that is not.
  This matters for anyone who struggles on steeper slopes: more edge travel on steeper ground, where the turns skid, would be false.
- Before that rule, 44 % of safety wedges were called a stem. Now lag, inside ski and travel are withheld when b1-skid's class for the run is `wedge`. It only silences; nobody is told that they skied a wedge.

| Level called after 3 runs, 18 days per case | Drawn | Edited real |
|---|---|---|
| stem medium / strong | 39 / 61 % | 89 / 94 % |
| flat inside strong | 67 % | 61 % |
| wedge medium, flat reference | 28 % (a flat reference is found in a third of runs) | none taken |
| lag called on: healthy, speed only, braking, asymmetry, uneven rhythm / safety wedge | 0 to 6 % / 0 | 0 to 11 % / 0 |

Two healthy runs of one skier, any technique change called: 0 % of 108 pairs drawn, 5.6 % of 108 edited, 2.8 % of 144 plain giant slalom. The run-level error used for this (lag 0.036 s, inside ski 0.093) was measured
on these same runs, and these rules were adjusted on them, so they are development numbers. b1-red-team's rung 6 is the test.

**The tail that washes out** (`tests/metrics/washout.py`): two gentle healthy runs, then one steep run, through the band. Share of days on which the number rose clearly on the steep run, drawn (9 to 10 days) / edited (12 days):

| Steep run | slip_growth_deg | extra_turning_deg |
|---|---|---|
| healthy | 0 / 0 | 0 / 0 |
| edge released early | 6 of 9 / 4 of 12 | 9 of 9 / 5 of 12 |
| too little edge | 4 of 10 / 1 of 12 | 0 / 0 (it falls instead: 5 of 10 / 6 of 12) |
| load off the ski | 5 of 9 / 1 of 12 | 1 of 9 / 0 |
| late | 1 of 9 / 2 of 12 | 2 of 9 / 0 |
| ice patch | 0 / 0 | 0 / 0 |

No false alarm, but on edited real motion most wash-outs are missed. One run against two gentle ones is not enough to show a skier this fault; the first ski day must decide with labelled turns.

**A run of the physics skier** (b1-skier-sim v0) goes through sensor and pipeline without error, but that skier still falls after about four turns, so the answer is "No linked turns were found in this recording".

**Speed.** Three minutes of two boots at 104 Hz: 3.5 s of CPU here, the skid module and attitude about equal.

## What it cannot do

- A sensor on the cuff reads what the cuff does. Sideways cuff bend and gyro gain go straight into edge travel.
- A real stem may not be "the same tilt, some milliseconds later". b1-scenarios saw one skier on a carpet push one ski out and tip it while the other stayed flat. It should show as a positive bump at the switch, but that is untested.
- One boot that is always late, whichever way the skier turns, cannot be told from a clock error. It is not reported.
- Without a gyro, turns are found well only when they are brisk. In snowplough and slow skidded turns the count is wrong, not just low (b1-turns, real calves). The report says so in its notes.
- Whether the ALIKE limits are right for real skiers is unknown. No open data has the same skier at several speeds and slopes.
- No beginner has been measured.

## Interface changes made

All additive, on `iface-data`: `RunReport.changes`, `.levels`, `.steeper`, `.mount`; `METRICS` slip_growth_deg and extra_turning_deg; `ClockFit.t_from`, `.t_to`; `TurnSeg.yaw0`; `grades.BAND10`, `grades.DEFAULT`.
