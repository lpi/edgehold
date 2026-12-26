# End to end: simulated runs through the whole chain

Our own motions and our own sensor model, scored against their exact truth. This is **verification**, not validation: no real band and no real snow is involved.

Sensor grade `band`, seeds 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, commit 515068f8cd6b. Command: `python -m edgehold endtoend --jobs 5 --out out/e2e`

## Errors by number and by source

### Turn time, s

| Source | runs with a truth | runs given a number | median error | 90 % of errors below | worst | smallest change that means anything | within it |
|---|---|---|---|---|---|---|---|
| drawn | 60 | 60 | 0.03 | 0.09 | 0.23 | 0.3 | 60 of 60 (100 %) |
| skidding | 60 | 60 | 0.06 | 0.21 | 0.77 | 0.3 | 56 of 60 (93 %) |
| physics | 15 | 12 | 0.01 | 0.02 | 0.06 | 0.3 | 12 of 12 (100 %) |
| real | 30 | 30 | 0.02 | 0.02 | 0.18 | 0.3 | 30 of 30 (100 %) |
| **all** | 165 | 162 | 0.03 | 0.12 | 0.77 | 0.3 | 158 of 162 (98 %) |

### Rhythm spread

| Source | runs with a truth | runs given a number | median error | 90 % of errors below | worst | smallest change that means anything | within it |
|---|---|---|---|---|---|---|---|
| drawn | 60 | 60 | 0.01 | 0.05 | 0.22 | 0.1 | 57 of 60 (95 %) |
| skidding | 60 | 60 | 0.03 | 0.06 | 0.09 | 0.1 | 60 of 60 (100 %) |
| physics | 9 | 9 | 0.02 | 0.03 | 0.03 | 0.1 | 9 of 9 (100 %) |
| real | 30 | 30 | 0.01 | 0.01 | 0.03 | 0.1 | 30 of 30 (100 %) |
| **all** | 159 | 159 | 0.02 | 0.05 | 0.22 | 0.1 | 156 of 159 (98 %) |

### Edge travel, deg

| Source | runs with a truth | runs given a number | median error | 90 % of errors below | worst | smallest change that means anything | within it |
|---|---|---|---|---|---|---|---|
| drawn | 60 | 59 | 0.6 | 1.3 | 1.8 | 4 | 59 of 59 (100 %) |
| skidding | 60 | 60 | 1.1 | 2.9 | 3.9 | 4 | 60 of 60 (100 %) |
| physics | 14 | 11 | 0.5 | 1.1 | 1.5 | 4 | 11 of 11 (100 %) |
| real | 30 | 30 | 1.3 | 2.5 | 3.1 | 4 | 30 of 30 (100 %) |
| **all** | 164 | 160 | 0.9 | 2.3 | 3.9 | 4 | 160 of 160 (100 %) |

### Speed, m/s

| Source | runs with a truth | runs given a number | median error | 90 % of errors below | worst | smallest change that means anything | within it |
|---|---|---|---|---|---|---|---|
| drawn | 60 | 60 | 0.3 | 1.0 | 1.9 | 1 | 54 of 60 (90 %) |
| skidding | 60 | 60 | 0.3 | 0.8 | 1.3 | 1 | 57 of 60 (95 %) |
| physics | 15 | 12 | 0.4 | 0.9 | 0.9 | 1 | 12 of 12 (100 %) |
| real | 30 | 30 | 0.6 | 1.5 | 1.9 | 1 | 23 of 30 (77 %) |
| **all** | 165 | 162 | 0.4 | 1.0 | 1.9 | 1 | 146 of 162 (90 %) |

### Boot lag, s

| Source | runs with a truth | runs given a number | median error | 90 % of errors below | worst | smallest change that means anything | within it |
|---|---|---|---|---|---|---|---|
| drawn | 60 | 59 | 0.008 | 0.059 | 0.549 | 0.06 | 53 of 59 (90 %) |
| skidding | 60 | 60 | 0.022 | 0.059 | 0.118 | 0.06 | 55 of 60 (92 %) |
| physics | 9 | 9 | 0.007 | 0.010 | 0.013 | 0.06 | 9 of 9 (100 %) |
| real | 30 | 30 | 0.016 | 0.042 | 0.051 | 0.06 | 30 of 30 (100 %) |
| **all** | 159 | 158 | 0.016 | 0.053 | 0.549 | 0.06 | 147 of 158 (93 %) |

### Inside ski

| Source | runs with a truth | runs given a number | median error | 90 % of errors below | worst | smallest change that means anything | within it |
|---|---|---|---|---|---|---|---|
| drawn | 60 | 59 | 0.02 | 0.12 | 1.80 | 0.3 | 57 of 59 (97 %) |
| skidding | 60 | 60 | 0.03 | 0.12 | 0.21 | 0.3 | 60 of 60 (100 %) |
| physics | 11 | 10 | 0.01 | 0.03 | 0.10 | 0.3 | 10 of 10 (100 %) |
| real | 30 | 30 | 0.04 | 0.16 | 0.20 | 0.3 | 30 of 30 (100 %) |
| **all** | 161 | 159 | 0.03 | 0.13 | 1.80 | 0.3 | 157 of 159 (99 %) |

### Wedge, deg

| Source | runs with a truth | runs given a number | median error | 90 % of errors below | worst | smallest change that means anything | within it |
|---|---|---|---|---|---|---|---|
| drawn | 12 | 10 | 0.7 | 1.6 | 2.1 | 5 | 10 of 10 (100 %) |
| skidding | 12 | 11 | 0.6 | 0.9 | 2.0 | 5 | 11 of 11 (100 %) |
| physics | 0 | 0 | – | – | – | 5 | 0 of 0 |
| real | 0 | 0 | – | – | – | 5 | 0 of 0 |
| **all** | 24 | 21 | 0.7 | 1.6 | 2.1 | 5 | 21 of 21 (100 %) |

### Left/right edge, deg

| Source | runs with a truth | runs given a number | median error | 90 % of errors below | worst | smallest change that means anything | within it |
|---|---|---|---|---|---|---|---|
| drawn | 20 | 0 | – | – | – | 8 | 0 of 0 |
| skidding | 20 | 0 | – | – | – | 8 | 0 of 0 |
| physics | 0 | 0 | – | – | – | 8 | 0 of 0 |
| real | 0 | 0 | – | – | – | 8 | 0 of 0 |
| **all** | 40 | 0 | – | – | – | 8 | 0 of 0 |

All sources together is a mixture that we chose, so read the rows by source first. The measured runs are three runs of one instructor: more seeds there vary the sensor, not the skier.

## Edge travel and boot lag by the edge travel the skis really had

Gentle and skidded turns have little travel.

| True edge travel | runs with a truth | runs given a number | median error | 90 % of errors below | worst | smallest change that means anything | within it |
|---|---|---|---|---|---|---|---|
| 0 to 25°: edge travel, deg | 68 | 67 | 1.0 | 1.8 | 2.8 | 4 | 67 of 67 (100 %) |
| 25 to 35°: edge travel, deg | 39 | 36 | 0.5 | 3.4 | 3.9 | 4 | 36 of 36 (100 %) |
| 35 to 90°: edge travel, deg | 57 | 57 | 0.9 | 2.3 | 3.1 | 4 | 57 of 57 (100 %) |
| 0 to 25°: boot lag, s | 65 | 65 | 0.022 | 0.063 | 0.118 | 0.06 | 57 of 65 (88 %) |
| 25 to 35°: boot lag, s | 37 | 37 | 0.011 | 0.031 | 0.049 | 0.06 | 37 of 37 (100 %) |
| 35 to 90°: boot lag, s | 57 | 56 | 0.012 | 0.044 | 0.549 | 0.06 | 53 of 56 (95 %) |

## Turns

| Source | turns | found | false |
|---|---|---|---|
| drawn | 960 | 941 | 95 |
| skidding | 960 | 937 | 92 |
| physics | 208 | 180 | 2 |
| real | 390 | 383 | 4 |

A truth is missing where the motion itself cannot give one: too few turns, or no flat reference that day (wedge, left/right).
Physics runs that ended in a fall: 20. Runs in which the analysis crashed: 0. Runs without a report: 18.

## Seed by seed

Runs within the limit, all sources.

| Seed | edge travel | worst, deg | boot lag | worst, s |
|---|---|---|---|---|
| 1 | 16 of 16 | 1.9 | 14 of 16 | 0.063 |
| 2 | 16 of 16 | 2.2 | 16 of 16 | 0.052 |
| 3 | 16 of 16 | 3.1 | 13 of 15 | 0.549 |
| 4 | 16 of 16 | 2.9 | 15 of 16 | 0.079 |
| 5 | 17 of 17 | 2.8 | 15 of 16 | 0.074 |
| 6 | 16 of 16 | 1.7 | 15 of 16 | 0.118 |
| 7 | 16 of 16 | 1.4 | 15 of 16 | 0.063 |
| 8 | 17 of 17 | 2.1 | 15 of 16 | 0.075 |
| 9 | 14 of 14 | 3.9 | 15 of 15 | 0.049 |
| 10 | 16 of 16 | 1.8 | 14 of 16 | 0.105 |

Shown before 26 December 2026: seed 7 alone, without the skidding skiers. Edge travel 11 of 11, worst 1.6°; boot lag 10 of 10, worst 0.047 s. The same code with ten seeds: 102 of 113, worst 10.8°, and 69 of 88, worst 0.67 s.

![True and estimated tilt](traces.png)

Seed 1, the first run of each day.

# Every run of seed 1

All others are in `result.json`.

## Day: drawn

Each cell: truth / estimate. `–` = no truth or withheld.

| Run | put in | turns true / found / false | switch error, ms | turn time, s | rhythm spread | edge travel, deg | speed, m/s | boot lag, s | inside ski | wedge, deg | left/right edge, deg |
|---|---|---|---|---|---|---|---|---|---|---|---|
| drawn1 | healthy | 16 / 16 / 1 | 9 | 1.20 / 1.20 | 0.07 / 0.07 | 52.0 / 51.8 | 11.0 / 10.9 | -0.008 / -0.010 | 0.93 / 0.92 | 0.5 / 0.9 | 0.6 / – |
| drawn2 | healthy | 16 / 16 / 1 | 10 | 1.08 / 1.05 | 0.07 / 0.12 | 55.0 / 54.7 | 11.2 / 9.8 | -0.002 / 0.005 | 0.90 / 0.87 | – / -0.5 | – / – |
| drawn3 | uneven_rhythm, strength 1 | 16 / 16 / 1 | 11 | 1.27 / 1.22 | 0.25 / 0.20 | 50.5 / 50.7 | 10.8 / 12.3 | -0.007 / 0.030 | 0.92 / 0.82 | – / -2.1 | – / – |
| drawn4 | stem, strength 1 | 16 / 16 / 2 | 11 | 1.20 / 1.18 | 0.07 / 0.08 | 54.1 / 53.2 | 11.1 / 11.3 | 0.280 / 0.342 | 1.21 / 1.03 | – / – | -0.2 / – |
| drawn5 | stem, strength 1 | 16 / 16 / 1 | 20 | 1.16 / 1.15 | 0.06 / 0.07 | 52.7 / 51.9 | 11.2 / 11.2 | 0.326 / 0.363 | 1.06 / 0.95 | – / – | – / – |
| drawn6 | stem, strength 1 | 16 / 16 / 2 | 10 | 1.21 / 1.19 | 0.08 / 0.09 | 53.1 / 52.4 | 11.1 / 10.8 | 0.358 / 0.360 | 0.97 / 0.96 | – / – | – / – |

What the coach said:

- drawn1 (healthy): **Warm-up run while learning your boots.** (warmup, warmup)
- drawn2 (healthy): **No clear difference from your earlier runs.** (steady, steady)
- drawn3 (uneven_rhythm, strength 1): **Let each turn take the same easy count on snow.** (focus, rhythm)
- drawn4 (stem, strength 1): **Try switching both skis onto their new edges together.** (focus, boot_lag)
- drawn5 (stem, strength 1): **Try tipping both skis onto the new edge together.** (focus, boot_lag)
- drawn6 (stem, strength 1): **Let both skis start rolling into the new turn together.** (focus, boot_lag)

## Day: skidding

Each cell: truth / estimate. `–` = no truth or withheld.

| Run | put in | turns true / found / false | switch error, ms | turn time, s | rhythm spread | edge travel, deg | speed, m/s | boot lag, s | inside ski | wedge, deg | left/right edge, deg |
|---|---|---|---|---|---|---|---|---|---|---|---|
| skidding1 | healthy | 16 / 15 / 1 | 330 | 8.50 / 8.36 | 0.08 / 0.10 | 16.4 / 17.8 | 10.6 / 11.0 | -0.021 / -0.050 | 0.93 / 0.95 | 0.0 / 0.3 | 0.4 / – |
| skidding2 | healthy | 16 / 15 / 3 | 268 | 7.53 / 7.43 | 0.10 / 0.13 | 16.5 / 18.5 | 10.5 / 10.3 | -0.008 / -0.064 | 0.93 / 0.93 | – / 0.2 | – / – |
| skidding3 | uneven_rhythm, strength 1 | 16 / 13 / 1 | 226 | 8.36 / 7.60 | 0.24 / 0.20 | 15.8 / 16.3 | 9.9 / 10.4 | -0.005 / -0.068 | 0.94 / 1.03 | – / 0.7 | – / – |
| skidding4 | stem, strength 1 | 16 / 14 / 2 | 296 | 8.90 / 8.44 | 0.07 / 0.11 | 16.8 / 18.1 | 11.0 / 10.7 | 0.031 / 0.009 | 1.08 / 1.09 | 1.1 / 1.4 | -0.0 / – |
| skidding5 | stem, strength 1 | 16 / 15 / 3 | 227 | 7.73 / 7.67 | 0.08 / 0.13 | 16.7 / 17.5 | 10.2 / 10.2 | 0.038 / 0.004 | 1.09 / 1.05 | – / 1.4 | – / – |
| skidding6 | stem, strength 1 | 16 / 16 / 2 | 218 | 7.05 / 7.02 | 0.08 / 0.12 | 15.4 / 16.6 | 9.8 / 9.8 | 0.069 / 0.065 | 1.07 / 0.99 | – / 0.8 | – / – |

What the coach said:

- skidding1 (healthy): **Warm-up run: learning your boots.** (warmup, warmup)
- skidding2 (healthy): **Steady run with no clear difference from earlier.** (steady, steady)
- skidding3 (uneven_rhythm, strength 1): **No clear difference from your last similar run.** (steady, steady)
- skidding4 (stem, strength 1): **No clear difference from your earlier runs.** (steady, steady)
- skidding5 (stem, strength 1): **Steady run with no clear difference from earlier.** (steady, steady)
- skidding6 (stem, strength 1): **Calm run. Enjoy skiing the next lap freely.** (steady, steady)

## Day: physics

Each cell: truth / estimate. `–` = no truth or withheld.

| Run | put in | turns true / found / false | switch error, ms | turn time, s | rhythm spread | edge travel, deg | speed, m/s | boot lag, s | inside ski | wedge, deg | left/right edge, deg |
|---|---|---|---|---|---|---|---|---|---|---|---|
| physics1 | carve | 19 / 19 / 0 | 32 | 1.97 / 1.97 | 0.10 / 0.07 | 51.8 / 51.5 | 9.6 / 8.8 | 0.001 / -0.006 | 1.04 / 1.03 | – / – | – / – |
| physics2 | skid (fell: tipped over) | 1 / 0 / 0 | – | – / – | – / – | – / – | – / – | – / – | – / – | – / – | – / – |
| physics3 | brake (fell: tipped over) | 3 / 0 / 0 | – | 2.76 / – | – / – | – / – | 6.3 / – | – / – | – / – | – / – | – / – |

What the coach said:

- physics1 (carve): **Warm-up run while learning your boots.** (warmup, warmup)
- physics2 (skid): no report. The analysis found no run of four or more turns.
- physics3 (brake): no report. The analysis found no run of four or more turns.

## Day: real

Each cell: truth / estimate. `–` = no truth or withheld.

| Run | put in | turns true / found / false | switch error, ms | turn time, s | rhythm spread | edge travel, deg | speed, m/s | boot lag, s | inside ski | wedge, deg | left/right edge, deg |
|---|---|---|---|---|---|---|---|---|---|---|---|
| real1 | giant slalom A1 | 13 / 13 / 0 | 19 | 1.73 / 1.74 | 0.13 / 0.12 | 53.1 / 54.3 | 13.3 / 11.9 | 0.079 / 0.092 | 0.84 / 0.80 | – / – | – / – |
| real2 | giant slalom A2 | 13 / 13 / 0 | 13 | 1.72 / 1.73 | 0.15 / 0.14 | 51.7 / 53.4 | 13.2 / 12.0 | 0.062 / 0.073 | 0.86 / 0.82 | – / – | – / – |
| real3 | giant slalom A3 | 13 / 13 / 0 | 14 | 1.73 / 1.75 | 0.09 / 0.09 | 56.0 / 56.5 | 12.3 / 14.2 | 0.035 / 0.003 | 1.00 / 1.19 | – / – | – / – |

What the coach said:

- real1 (giant slalom A1): **Learning your boots on this first run.** (warmup, warmup)
- real2 (giant slalom A2): **No clear difference from your last similar run.** (steady, steady)
- real3 (giant slalom A3): **No clear difference from your earlier runs.** (steady, steady)
