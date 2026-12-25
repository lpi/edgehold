# End to end: simulated runs through the whole chain

Our own motions and our own sensor model, scored against their exact truth. This is **verification**, not validation: no real band and no real snow is involved.

Sensor grade `band`, seed 7, commit f1c7226fe9dd. Command: `python -m edgehold endtoend --out out/e2e_final --jobs 4`

## Errors over all runs

| Number | runs with a truth | runs given a number | median error | worst error | smallest change that means anything | within it |
|---|---|---|---|---|---|---|
| turn time, s | 12 | 12 | 0.03 | 0.09 | 0.3 | 12 of 12 |
| rhythm spread | 10 | 9 | 0.00 | 0.06 | 0.1 | 9 of 9 |
| edge travel, deg | 12 | 11 | 1.0 | 1.6 | 4 | 11 of 11 |
| speed, m/s | 12 | 12 | 0.6 | 1.9 | 1 | 9 of 12 |
| boot lag, s | 10 | 10 | 0.021 | 0.047 | 0.06 | 10 of 10 |
| inside ski | 10 | 10 | 0.07 | 0.11 | 0.3 | 10 of 10 |
| wedge, deg | 1 | 1 | 1.0 | 1.0 | 5 | 1 of 1 |
| left/right edge, deg | 2 | 0 | - | - | 8 | 0 of 0 |

Turns: 151 of 154 found, 20 false. A truth is missing where the motion itself cannot give one: too few turns, or no flat reference that day (wedge, left/right).

![True and estimated tilt](traces.png)

## Day: drawn

Each cell: truth / estimate. `-` = no truth or withheld.

| Run | put in | turns true / found / false | switch error, ms | turn time, s | rhythm spread | edge travel, deg | speed, m/s | boot lag, s | inside ski | wedge, deg | left/right edge, deg |
|---|---|---|---|---|---|---|---|---|---|---|---|
| drawn1 | healthy | 16 / 15 / 5 | 51 | 1.96 / 1.97 | 0.06 / 0.07 | 43.7 / 44.4 | 13.1 / 12.6 | 0.004 / -0.011 | 0.96 / 0.98 | -0.4 / 0.6 | -0.3 / - |
| drawn2 | healthy | 16 / 15 / 4 | 63 | 2.31 / 2.32 | 0.06 / 0.06 | 41.7 / 43.2 | 13.6 / 13.2 | 0.013 / -0.014 | 0.99 / 1.02 | - / 1.1 | - / - |
| drawn3 | uneven_rhythm, strength 1 | 16 / 16 / 2 | 54 | 2.25 / 2.25 | 0.25 / 0.25 | 41.5 / 42.4 | 13.7 / 12.5 | 0.022 / 0.015 | 0.97 / 0.98 | - / 0.3 | - / - |
| drawn4 | stem, strength 1 | 16 / 15 / 5 | 60 | 2.30 / 2.23 | 0.06 / 0.11 | 42.4 / 43.6 | 13.0 / 12.5 | 0.320 / 0.333 | 1.11 / 1.01 | - / - | 0.6 / - |
| drawn5 | stem, strength 1 | 16 / 16 / 1 | 48 | 2.02 / 2.02 | 0.06 / 0.05 | 45.1 / 46.8 | 13.0 / 12.8 | 0.499 / 0.546 | 0.83 / 0.72 | - / - | - / - |
| drawn6 | stem, strength 1 | 16 / 16 / 2 | 49 | 2.00 / 1.98 | 0.06 / 0.08 | 42.7 / 44.1 | 12.1 / 12.2 | 0.416 / 0.448 | 0.95 / 0.84 | - / - | - / - |

What the coach said:

- drawn1 (healthy): **Learning your boots on this first run.** (warmup, warmup)
- drawn2 (healthy): **Calm run. Enjoy skiing the next lap freely.** (steady, steady)
- drawn3 (uneven_rhythm, strength 1): **Try linking six easy turns on one calm steady beat.** (focus, rhythm)
- drawn4 (stem, strength 1): **One number moved. Two more similar runs will tell.** (steady, steady)
- drawn5 (stem, strength 1): **Try switching both skis onto their new edges together.** (focus, boot_lag)
- drawn6 (stem, strength 1): **Try tipping both skis onto the new edge together.** (focus, boot_lag)

## Day: physics

Each cell: truth / estimate. `-` = no truth or withheld.

| Run | put in | turns true / found / false | switch error, ms | turn time, s | rhythm spread | edge travel, deg | speed, m/s | boot lag, s | inside ski | wedge, deg | left/right edge, deg |
|---|---|---|---|---|---|---|---|---|---|---|---|
| physics1 | carve | 8 / 8 / 0 | 144 | 4.50 / 4.53 | 0.04 / - | 59.6 / 59.4 | 8.6 / 9.3 | 0.023 / 0.023 | 1.05 / 1.00 | - / - | - / - |
| physics2 | skid | 6 / 6 / 1 | 1056 | 5.11 / 5.20 | - / - | 17.3 / 17.9 | 6.7 / 6.9 | - / - | - / - | - / - | - / - |
| physics3 | brake | 5 / 5 / 0 | 58 | 6.51 / 6.57 | - / - | 11.2 / - | 5.6 / 4.3 | - / - | - / - | - / - | - / - |

What the coach said:

- physics1 (carve): **Learning your boots on this first run.** (warmup, warmup)
- physics2 (skid): **Calm run. Enjoy skiing the next lap freely.** (steady, steady)
- physics3 (brake): **No clear difference to call on this run.** (steady, steady)

## Day: real

Each cell: truth / estimate. `-` = no truth or withheld.

| Run | put in | turns true / found / false | switch error, ms | turn time, s | rhythm spread | edge travel, deg | speed, m/s | boot lag, s | inside ski | wedge, deg | left/right edge, deg |
|---|---|---|---|---|---|---|---|---|---|---|---|
| real1 | giant slalom A1 | 13 / 13 / 0 | 21 | 1.73 / 1.82 | 0.13 / 0.19 | 53.1 / 53.6 | 13.3 / 13.6 | 0.079 / 0.092 | 0.84 / 0.80 | - / - | - / - |
| real2 | giant slalom A2 | 13 / 13 / 0 | 16 | 1.72 / 1.81 | 0.15 / 0.21 | 51.7 / 52.8 | 13.2 / 12.5 | 0.062 / 0.090 | 0.86 / 0.76 | - / - | - / - |
| real3 | giant slalom A3 | 13 / 13 / 0 | 9 | 1.73 / 1.75 | 0.09 / 0.09 | 56.0 / 57.0 | 12.3 / 10.4 | 0.035 / -0.006 | 1.00 / 1.09 | - / - | - / - |

What the coach said:

- real1 (giant slalom A1): **Warm-up run: learning your boots.** (warmup, warmup)
- real2 (giant slalom A2): **Steady run with no clear difference from earlier.** (steady, steady)
- real3 (giant slalom A3): **Calm run. Enjoy skiing the next lap freely.** (steady, steady)
