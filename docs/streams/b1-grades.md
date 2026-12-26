# b1-grades: which numbers survive on which sensor

The page to read first is [What to look for when choosing a sensor](../../validation/grades/choosing-a-sensor.md). This file says how it was made and what else came out.

**Version.** Pipeline and sensor model as merged in master 8ffc8a7 (attitude v3, turns a3c3aef, skid 70ca74f, metrics 18cbb51, sensor model 3e4ca53). No stand-ins. Nothing in the pipeline was changed or tuned here.

## Result

Red on, sensor does not filter, half of the ski's vibration at the cuff:

- **Turn count** holds on all eight sensors with a gyro, on none without.
- **Turn time** holds on seven of those eight. At g5 (25 Hz, 5 % lost) only 78 % of the turns get one; with a filter in the sensor it holds there too.
- **Nothing else holds reliably on any sensor**, not even the ideal one. "Where edge builds" (research, never shown) sits on its limit and flips from grade to grade. Speed holds only at g0, which also has a perfect phone.
- So the choice between 50 and 100 Hz changes no verdict in the simulation. On real ski vibration it does for rhythm, if the sensor does not filter. A gyro, and how data get lost, matter more.

| Whose fault? 90 % error | limit | perfect sensor, rigid boot | ideal chip, worst boot and slope | band with worst chip faults, rigid boot | band, all of Red |
|---|---|---|---|---|---|
| edge travel | 4° | 1.1 | 5.5 | 3.9 | 6.6 |
| boot lag | 0.06 s | 0.04 | 0.08 | 0.06 | 0.08 |
| rhythm | 0.05 | 0.07 | 0.06 | 0.08 | 0.07 |
| left/right edge | 8° | 1.6 | 15.9 | 3.5 | 16.2 |

**Property that matters most.** Time stamps first: a random error of one sample removes everything. After that lost samples, for every number except wedge and left/right difference, where the accelerometer's zero decides because it blocks
the flat reference. For edge travel, gyro gain comes next. "Matters" means the cost of one believable bad value, listed in `report.py` as `BAD`; those values are my choice.

**Worst person.** Edge travel error on motion of skier A, B, C with the Band 10: 5.3, **10.4**, 6.6°. Rhythm: 0.06, **0.31**, 0.08.

**The plain baseline** (one filtered axis, summed up) finds 83 % of the turns at 100 Hz and gives turn time within 0.22 s. Its edge travel is 44° off at the 90 % mark. Without a gyro 84 % of its turns are false.

## Real recordings

**Corrected on 26 December 2026 (b2-real-data).** None of these recordings holds anything above 50 Hz, so the lines "not filtered" show only what folding 25 to 50 Hz does. A real ski at 714 Hz is in
[is-50-hz-enough.md](../../validation/grades/is-50-hz-enough.md). The boot lag of the two skis is taken out: their clocks are not tied.

| Made worse | Skis, 9 runs: edge travel (90 % of changes) | Legs, F1 at 250 ms: gyro / no gyro / no gyro |
|---|---|---|
| as recorded, about 100 Hz | 0 | 0.95 / 0.92 / 0.98 |
| 50 Hz, filtered first | 0.01° | 0.95 / 0.92 / 0.98 |
| 50 Hz, not filtered | 1.0° | 0.96 / 0.89 / 0.98 |
| 25 Hz, filtered first | 0.03° | 0.95 / 0.92 / 0.98 |
| 25 Hz, not filtered | 2.6° | 0.91 / 0.72 / 0.85 |
| 3 % lost | 2.1°, given in 3 of 8 runs | 0.95 / 0.84 / 0.89 |
| 10 % lost | 2.3° in 4 of 9 runs | 0.91 / 0.68 / 0.72 |

The leg run that has a gyro scores 0.78 when the gyro is taken away. These are seen data, one skier each. For the skis there is no truth, only the full-rate answer. My filter is offline, sharp and without delay, so better than a
chip's. Range was cut after sampling, so a chip that saturates is only in the simulated part.

## What others should act on

1. **Short holes are our weakness more than the sensor's.** The analysis never bridges a hole. As an experiment I drew straight lines through holes of up to 0.3 s. At 5 % lost, turns with a boot lag go from 14 to 65 %, turns with edge travel
   from 59 to 90 %, and no error grows beyond its noise. On the real skis at 3 % lost, clean turns go from 84 to 96 % and boot lag from 3 to 7 of 8 runs. SPEC section 5 forbids filling, so this needs a decision. It would help more than any
   better sensor. (`estimators.bridge`; tables marked "filled".)
2. **Stamps that jitter destroy a recording.** `read_skr` takes a step more than 3 periods off for a gap, even when the sample index runs on. Half a period is safe, 0.8 cuts a 48 s recording into 30 pieces.
3. **The pipeline crashed on 3 of 27816 recordings**, all from one drawn wedge skier: `metrics._err` divides by `n`, and `skid_index` can be valid with `n = 0`. The skier would lose the whole report.
4. A band should rather send longer blocks less often than many small ones it may lose: at the same share lost, fewer holes do less harm.

## How it works

`src/edgehold/validate/grades`: motion > sensor model > estimator > score. Limits come from `report.METRICS` and CRITERIA section 6.

- **Motion.** Real giant slalom of instructors A to C (`gs`), the same with one thing changed (`edited`), 18 runs of the physics skier on core A made for this (`sim`; no falls in 60 s each), and drawn curves. Each source counts the same.
  98 days of up to three runs with one mounting.
- **Error** is the run value against the same number from true motion. **Coverage** is the share of whole inner turns that count towards a run value that is given. Edge travel, lag and inside ski are not asked in wedge turns, where the
  pipeline withholds them on purpose. **Null test**: repeat runs whose true values differ by less than the limit must not be called changed.
- **Sweeps** change one property of the assumed Band 10, Red off, on 34 of the days. The rate sweep has no loss and no jitter, because both count in samples.

**Faults found in my own work, by looking at the plots and at odd cells.** (a) The first table said rhythm was 0.25 off. The truth was wrong: I used the source's labels, while SPEC puts the switch in the middle between the two tilts, which Red's
asymmetry moves. (b) The first rate sweep showed high rates failing. That was jitter and lost blocks, both counted in samples. Both batches were run again; nothing from the first ones is quoted.

**Repeat it**

```
python -m edgehold.validate.grades.sim_runs out/sim                 # on the cloud machine
python -m edgehold.validate.grades.run grades out/rows/grades.jsonl # resumable; --shard 0/3
python -m edgehold.validate.grades.run sweeps out/rows/sweeps.jsonl
python -m edgehold.validate.grades.real out/real.json               # local: two of the sets have no licence
python -m edgehold.validate.grades.report out/rows/*.jsonl
pytest tests/grades
```
Raw rows and the 18 physics runs are in `derived/grades` of the data folder (37 MB, not in git).

## What simulation cannot settle

- Sideways bend of the cuff (25 N·m per degree) and the share of ski vibration that reaches it are assumed. The first is the largest error of edge travel; the second decides how much an unfiltered 25 Hz sensor loses.
- `gs` and `edited` are the same three people. The null test on `gs` rests on 11 pairs of runs with the band, and on 3 for boot lag and inside ski. Those 3 are one real run (A3 against A1 and A2) with
  different sensors, so their failing (0.33 and 0) is one event, not three.
- The 90 % error of rhythm jumps between about 0.06 and 0.13 from cell to cell, because a few runs with one badly cut turn decide it. Do not read single steps in its curves. 95 % ranges are in `cells.csv`.
- Wedge and left/right numbers rest on drawn curves only.
- Real loss patterns, stamps, range and cold behaviour of the Band 10.

Data: Hladnik et al., Zenodo 18468439 and 22125670, CC BY 4.0. Procházka and Charvátová, Zenodo 22068548, CC BY 4.0. Hrasko and the boot recordings have no licence: used here only, and only our own scores appear.
