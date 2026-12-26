# b1-turns: clocks and turns

*Changed since by [b2-metrics](b2-metrics.md): holes of up to 0.32 s are carried, clock steps are read from the stamps, single lags are matched over the whole swing (`r5e.boot_lag` 20 ms), walks and climbing chairs are recognised, and `find_descents` keeps waits inside a descent.*

Code: `src/edgehold/analysis/align.py`, `src/edgehold/analysis/turns.py`. Rungs: `r5b.turn_skill`, `r5b.phone_skill`, `r5e.boot_lag`. Tests: `tests/turns`.

```python
clocks = align(recording)                       # [ClockFit], one per boot, restart and clock step
turns = find_turns(recording, clocks, attitude) # [TurnSeg]; attitude may be left out
runs = find_descents(recording, clocks, turns)  # [(t0, t1)]
```

Use turns with `excluded == ""` for metrics. `entry`, `exit`, `gap`, `slow` and `rough` are real turns that should not feed a metric. `low_confidence` is mostly not a turn.

## Results

| What | Result | Kind |
|---|---|---|
| Phone on the calf, locked half: 842 hand-labelled turns, 500 ms | skill **0.729**, limit 0.5. F1 0.79, chance 0.21, metronome 0.02 | held out, opened once |
| Same, open half: 834 turns | skill 0.741 | development |
| Leg sensors, video-timed turns, 250 ms, worse leg | skill **0.808**, limit 0.8. F1 0.83; both legs together 0.86, and 1.00 at 500 ms | seen |
| Lag between the boots, known lag, 50 ms clock step | p95 error **25 ms, MISS**, limit 20. By grade: g2 18, g3 24, g4 38; g5 is refused | verification |
| Lifts, queues and stops of a real ski day, 42 min | 0.12 false turns a minute, 0.6 with those marked entry or exit | seen |

The locked pass does not say the finder works for other people: the same 11 skiers are in both halves. The leg pass is narrow, and moved between 0.73 and 0.84 as faults were fixed and the clock fit changed. Read it as "about 0.8".

By style, locked half:

| Style | Turns | Found | Recall | Skill |
|---|---|---|---|---|
| skidded | 496 | 519 | 0.85 | 0.79 |
| carving | 271 | 276 | 0.73 | 0.63 |
| snowplough | 54 | 62 | 0.70 | 0.61 |
| quick | 21 | 19 | 0.90 | 0.91 |

Counts are better than times: a snowplough turn lasts about 9 s, and half a second is a strict window for it. The worst skier (F1 0.51) is a beginner in the snowplough. The assignment quoted a published snowplough recall of 0.452. We did
not open that paper, and its data and matching rule differ, so the two numbers cannot be compared.

Broken input, locked half, F1 at 500 ms: intact 0.79; a quarter cycle late 0.08; left and right swapped 0.01; rate 5 % wrong 0.34; 1 % wrong 0.78, because these recordings are short; 150 ms late 0.84. So **a constant delay is not caught**.

## How it works

**Clocks.** A message can be late but never early. The host clock therefore runs along the lower edge of the arrival times, and Bluetooth backlogs drop out. If the lower edge jumps for good, the sensor lost samples without saying so, or its
clock was stepped: a likelihood test splits the fit there. On made-up radio delays with backlogs, `err_s` held for 95 % or more of samples in every setting, except single short recordings (30 s). The shortest delay itself cannot be seen;
8 ms is allowed for it. A clock with no arrivals gets `err_s = inf` and no turn uses it.

This found a real fault: the public leg recordings lose 0.1 to 0.5 s at once, every 154 s, and the chip's own counter hides it. That put the legs up to 0.4 s apart.

**Turns.** Up is the mean force. The long axis is the direction that stays in the snow while the boot swings, with a prior from braking (assumed: snow and air hold back a skier with 0.05 to 0.25 of the load). Its sign follows from the fact that a boot
tipped right turns right. A turn is a swing of the heading by 14° or more, or 8° if the boot also tips by 15°. The switch is the middle between the two tilt extremes, per boot, then the mean of both. Nothing is bridged: if both boots are silent,
the turn is marked `gap`.

**Trap.** Taking the mean off a gyro removes its bias, but also a real pitch rate: a tipped boot that turns pitches the same way in left and right turns. Leaving that out bent our long axis by 30 to 45°. Putting it back cut the switch error on real giant
slalom motion from about 120 to 30 ms.

**Without a gyro.** The load drops at the switch, so turns are counted from dip to dip.

| Accelerometer only | Result |
|---|---|
| Video-timed runs 1, 2, 3 (462 turns), 250 ms, best offset, direction ignored | F1 0.87, 0.92, 0.98; chance 0.32 to 0.36 |
| Real lifts and stops | 0.12 false a minute, all marked `entry` |
| Snowplough on a real calf | 119 found for 53 labelled: **wrong** |
| Skidded on a real calf | 416 for 422, but mostly not the same turns |

Nothing tells the good case from the bad one, so use it for brisk linked turns only. Left and right cannot be known; `dir` just alternates.

## A turn has two switches

`yaw0` is when the boot starts to swing the other way. `t0` is when it passes the middle of its tilt. In carved turns they lie within about 0.2 s. In short skidded turns `t0` comes about 0.6 s later, in long skidded turns about 1 s: a slow skidder
stands on the old uphill edge until near the fall line. The phone labels mark `yaw0`, the leg labels mark `t0`. Each rung is scored on that moment. This was chosen on development data and written in the lock log before opening.

On two runs from real ski boots (25 Hz, no labels) all clear turns are found, and the new outside boot tips over first by about 50 ms. Three giant slalom skiers show 17 to 29 ms (b1-metrics).

## By sensor grade

Recall / precision; switch error median and 90 %; 90 % error of the rhythm spread. Only stretches that at least one boot recorded are counted. Truth is the tilt switch of the true edge. "Drawn" turns are not skiing.

| | g2 | g3 | g4 | g5 | g6, no gyro | g7, no gyro |
|---|---|---|---|---|---|---|
| real giant slalom, A to C | 1.00 / 1.00; +35, 65 ms; 0.08 | 1.00 / 1.00; +34, 60 ms; 0.08 | 1.00 / 1.00; +36, 65 ms; 0.08 | 1.00 / 1.00; +46, 75 ms; 0.21 | 0.97 / 0.99; +63, 190 ms; 0.17 | 0.94 / 1.00; +46, 211 ms; 0.19 |
| drawn healthy | 1.00 / 1.00; +42, 191 ms; 0.06 | 1.00 / 1.00; +42, 161 ms; 0.06 | 1.00 / 1.00; +55, 187 ms; 0.05 | 0.99 / 1.00; +60, 162 ms; 0.04 | 0.94 / 1.00; +261, 917 ms; 0.02 | 0.90 / 1.00; +96, 878 ms; 0.04 |
| drawn skidded entry | 1.00 / 1.00; +38, 170 ms; 0.06 | 1.00 / 1.00; +37, 141 ms; 0.06 | 1.00 / 1.00; +47, 160 ms; 0.05 | 0.99 / 1.00; +57, 145 ms; 0.04 | 0.91 / 1.00; +472, 952 ms; 0.02 | 0.85 / 1.00; +244, 923 ms; 0.03 |
| drawn brake on purpose | 1.00 / 1.00; +164, 314 ms; 0.04 | 1.00 / 1.00; +164, 316 ms; 0.08 | 0.98 / 0.98; +174, 296 ms; 0.10 | 1.00 / 0.97; +200, 316 ms; 0.04 | 0.58 / 1.00; +227, 1020 ms; 0.03 | 0.54 / 0.97; +223, 861 ms; 0.03 |
| drawn wedge | 0.96 / 1.00; +217, 539 ms; 0.05 | 0.96 / 1.00; +224, 542 ms; 0.06 | 0.95 / 0.98; +205, 593 ms; 0.02 | 0.95 / 1.00; +230, 586 ms; 0.01 | none found | none found |
| real giant slalom, A to C, Red on | 1.00 / 1.00; +36, 82 ms; 0.17 | 1.00 / 1.00; +33, 78 ms; 0.19 | 1.00 / 1.00; +35, 85 ms; 0.07 | 1.00 / 1.00; +43, 94 ms; 0.24 | 0.96 / 0.97; +53, 197 ms; 0.20 | 0.96 / 0.99; +49, 193 ms; 0.22 |
| drawn healthy, Red on | 1.00 / 1.00; +48, 273 ms; 0.04 | 1.00 / 1.00; +45, 283 ms; 0.03 | 1.00 / 1.00; +54, 314 ms; 0.03 | 0.99 / 1.00; +68, 293 ms; 0.03 | 0.94 / 1.00; +67, 915 ms; 0.03 | 0.87 / 1.00; +59, 891 ms; 0.05 |
| drawn skidded entry, Red on | 1.00 / 1.00; +42, 268 ms; 0.03 | 1.00 / 1.00; +40, 273 ms; 0.03 | 1.00 / 1.00; +50, 299 ms; 0.03 | 0.99 / 1.00; +71, 286 ms; 0.03 | 0.91 / 1.00; +374, 1028 ms; 0.04 | 0.85 / 1.00; +198, 1044 ms; 0.06 |
| drawn brake on purpose, Red on | 1.00 / 1.00; +183, 374 ms; 0.03 | 1.00 / 1.00; +199, 376 ms; 0.02 | 1.00 / 0.98; +198, 382 ms; 0.03 | 1.00 / 0.98; +206, 387 ms; 0.05 | 0.61 / 1.00; +293, 988 ms; 0.05 | 0.54 / 1.00; +240, 824 ms; 0.04 |
| drawn wedge, Red on | 0.94 / 1.00; +201, 657 ms; 0.05 | 0.94 / 1.00; +184, 774 ms; 0.04 | 0.94 / 1.00; +173, 722 ms; 0.03 | 0.92 / 0.98; +214, 868 ms; 0.03 | none found | none found |

g0 and g1 are like g2. Drawn glides, standing, chairlifts, surface lifts and skating gave no false turns at any grade.

- **Turn count** holds at every grade with a gyro, for linked turns in every style, down to 25 Hz (recall and precision 0.92 or better).
- **Without a gyro** it holds for the giant slalom runs and nearly for brisk drawn turns, fails when braking, and finds no wedge turns. On a real calf it invented them, see above.
- **Rhythm** is within 0.05 on drawn turns, apart from some cells. On the giant slalom runs it misses by 0.07 to 0.24. They have 14 turns, so one badly cut turn is enough.
- **Lag between the boots** needs good clocks: given for 67 % of switches at g2, 62 % at g3, 24 % at g4 and none at g5, on one-minute recordings. It is withheld elsewhere.

## What does not work

- **Switch times in gentle turns.** If the boot tips little, or the cuff bends in step with heading, heading leaks into tilt and `t0` can be 0.3 to 0.5 s off. Passing `attitude` helps in a wedge: on drawn wedges, errors of 0.1 to 0.3 s became 0.02 to 0.08 s. The table above was made without it.
- **Boot lag** misses its limit. A 50 ms clock step in a one-minute recording is not always found when messages arrive late by varying amounts (g3, g4). The first version scored 34 ms. Before the last run we also began to withhold the lag when both
  clocks together are less sure than 40 ms, instead of 60; that moved the score from 28 to 25 ms.
- **Skating with one boot.** With two boots it is rejected because the boots swing in turn. One boot alone has not been tested.
- **Descents without turns.** A straight run is not reported by `find_descents`.
- **A long traverse** counts as part of the turn before it.
- **Lateness** of the whole signal is untested. It needs the filmed stomps of the first ski day.
- No labelled turns from beginners' boots exist; the snowplough evidence is a phone on two people's calves at 10 Hz.

## Sources

Leg sensors: Procházka and Charvátová, Zenodo 22068548, CC BY 4.0. Giant slalom motion: Zenodo 18468439 and 22125670, CC BY 4.0. Phone set, Hrasko and boot recordings have no licence; they are used locally and only our own scores appear here.
