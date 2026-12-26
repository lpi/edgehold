# b1-val-skiing: does a simulated skier lose energy like real ones?

**Short answer: not yet.** On two skiers it had never seen, the simulated skier lost about the right amount of energy in total, but too late in the turn, and it finished too few turns. The test is a miss.
Data: Hladnik et al., Zenodo 18468439 and 22125670 (CC BY 4.0), paper doi 10.1371/journal.pone.0347192. Five ski instructors,
12 giant slalom runs, body suit at 240 Hz and a satellite track. Skiers A to C are for development. D and E were locked until their one scoring on 25 December 2026.

## The real numbers

"Loss coefficient" is energy lost divided by force times distance, the same idea as a friction coefficient. Clean gliding costs about 0.054.

| Skier | turns | snow + air | snow | 1st quarter of the turn | 2nd | 3rd | 4th |
|---|---|---|---|---|---|---|---|
| A | 44 | 0.182 | 0.150 | 0.235 | 0.196 | 0.133 | 0.057 |
| B | 28 | 0.182 | 0.163 | 0.247 | 0.210 | 0.170 | 0.051 |
| C | 15 | 0.176 | 0.153 | 0.236 | 0.199 | 0.114 | 0.074 |

Skiers brake early in the turn and nearly glide at the end. The picture is `validation/results/r4b.loss_by_quarter.png`.

- Standard error over turns: 0.007 to 0.010 on the totals, 0.009 to 0.014 on the first half, 0.006 to 0.015 on the last quarter.
- Between single runs: total 0.176 to 0.184, first half 0.202 to 0.234, last quarter 0.036 to 0.074.
- Drag area is assumed (0.31 m²). With 0.2 or 0.5, first-half loss moves by up to +0.013 or -0.025 and the last quarter by up to +0.012 or -0.021. Snow plus air does not move.
- Moving the suit clock by 50 ms changes the total by 0.001 at most, the first half by up to 0.009 and the last quarter by up to 0.010.
- A 10 % error in the suit's body lean or in the arm from helmet to feet moves the first quarter by 0.010 and the others by 0.005 at most.
- With the sync and north of the files, unrepaired, the first half moves by 0.007 at most and the last quarter by 0.004, pooled per skier. **Single quarters of single runs move far more**: the first quarter of A1 by 0.11.
- The listed body mass is probably without gear. About 12 kg more raises the first half by 0.003 to 0.005 and the last quarter by 0.002 to 0.005.
- Whole-run snow loss is 0.155, 0.154 and 0.158 for A, B and C. data-a published 0.155, 0.154 and 0.159.

## Faults found in the raw files

The files need more than the known 90° turn. `src/edgehold/data/gs.py` repairs these and writes the size of each repair into the file's `meta`.
**These repairs are fits**: they use the whole satellite track of each run, on the locked skiers too. I first called that leak too small to matter and did not list it as fitted. That was wrong (r-circular, r-data).

1. **Suit clock.** Suit and satellite track were synchronised by hand. The error is -191, -5, +49, +16, +37 and +71 ms for A1, A2, A3, B1, B2 and C1. I find it by lining up the lean of the
   body with the lean of the force. The antenna was on the helmet and the authors hung the ankles and the centre of mass below it, so a clock error also shifts those tracks. I rebuild them.
   Evidence that the repair is right: the first-quarter loss of A1 was 0.125, far from every other run. After the repair it is 0.220, in line with the rest.
2. **Suit north.** The whole suit is turned by a further 1 to 12° per run. Evidence: after turning it back, the long axis of each boot sole stays in the snow plane within 2.4°
   (standard deviation). Before, it swung by up to 10° between left and right turns. b1-skier-tracking found nearly the same angles on its own, partly without using the feet.
3. **Two crooked feet.** The left foot in A3 and the right foot in C1 sit about 32° and 42° twisted in the suit. A constant rotation per foot repairs most of it.

**Not truth, whatever you do:** absolute edge angle, attack, wedge, left/right difference and the mean ratio of inside to outside edge. The repair sets them by symmetry.
The snow is assumed level across the direction of travel. Fitting a surface to each track gives 0 to 1.2° of cross-slope (statistical error 0.3 to 0.4°, and the answer depends on how
flexible the surface is), so that assumption looks acceptable.

The paper adds the mass of skis, boots, poles, suit and clothes to the body mass. It does not say which skis were used or how hard the snow was.

## An open puzzle in the first quarter

b1-skier-tracking put the measured path, force and ski heading into our snow law, without any simulation. The total fits, but for A and C the law finds too little loss in the first quarter.
I split the measured force along and across the measured ski direction (`along` should be about 0.054, from friction):

| Loss coefficient, 1st quarter | A1 | A2 | A3 | B1 | B2 | C1 |
|---|---|---|---|---|---|---|
| along the ski | 0.141 | 0.151 | 0.175 | 0.055 | 0.077 | 0.127 |
| across the ski | 0.071 | 0.069 | 0.066 | 0.176 | 0.161 | 0.074 |

The loss itself is well measured, so either the suit's foot heading is about 15° off for A and C while they swing the skis, or something real brakes along the ski when the turn starts.
The data cannot say which. The heading must not be adjusted to fit the loss, because that would feed the answer into the simulator.

## The test

`score` in `src/edgehold/validate/rungs/r4b_skiing.py` treats real runs, simulated runs and dumb models alike. A simulated turn counts as finished if it goes to the same side and starts and ends within half a
turn time of the real one. Real numbers are taken over the turns the simulated skier finished.

Checked on made-up runs with known friction: total within 0.001, single quarters within 0.006. A run cut into pieces of four turns moves the total by at most 0.002 and the first half by at most 0.011.
Double speed, a skier half a cycle late, a different line and an undeclared push from outside are all caught.

| Dumb model | total (limit 0.03) | first half (0.05) | last quarter (0.05) | contrast (at least 0.08) |
|---|---|---|---|---|
| Glide friction only, 0.054 | 0.102 miss | 0.174 miss | 0.020 pass | 0.000 miss |
| Point mass on the real path, friction tuned to 0.156 | 0.007 pass | 0.073 miss | 0.105 miss | 0.000 miss |

Both fail as a group, so the group can tell a skier from friction. It cannot tell strong snow from weak snow.

## Use

```
from edgehold.data import gs
m = gs.load_run("A1")                 # Motion, 240 Hz
p = gs.pose("A1")                     # 23 body segments, same clock; foot_to_com comes from the suit alone
terrain, origin = gs.terrain("A1", t0, t1)
python -m edgehold.data.gs                                   # rebuild derived/gs
python -m edgehold.validate.rungs.r4b_skiing targets | plot
```

## The one test on skiers D and E

My session ended at its time limit before I could open the lock. The coordinator gave it to `gs-lock`, which first reproduced the A to C table, wrote the lock log, and scored D and E once with the frozen simulator of
b1-skier-tracking (7de5097). I did not score them. Full account: `docs/streams/gs-lock.md`.

| Row, worse skier | limit | simulated skier | glide friction only | point mass, tuned on A to C |
|---|---|---|---|---|
| total loss, error | 0.03 | 0.013 pass | 0.101 | 0.013 |
| first half, error | 0.05 | 0.058 **miss** | 0.161 | 0.060 |
| last quarter, error | 0.05 | 0.068 **miss** | 0.012 | 0.114 |
| contrast | at least 0.08 | 0.042 **miss** | 0.000 | -0.001 |
| helper work | 0.01 | 0.000 pass | 0.000 | 0.000 |
| turns finished | at least 0.6 | 0.47 **miss** | 1.00 | 1.00 |

- **The pass on the total is no evidence for the simulator**: a sliding point mass scores the same.
- Skier D counts with one run, and only 7 of its 15 turns were finished.
- The simulated trunk is twisted 44 to 58° from the real one, so the body is not yet a human body.
- The skier is given the real boots' attitude, so the timing of the turns is mostly given.
- Snow strength is untested. Four times the hardness and twice the strength move the total by 0.007 on these two skiers.

D and E are development data now. The next held-out test needs new skiers.

## Skiers A to C, development data

Rerun on 26 December 2026 with the corrected scorer and today's core A. It gives the same scores as the integration run. Core A before that had rounding noise, so older tables differ a little.

| Row, worst skier | limit | simulated skier | |
|---|---|---|---|
| total loss, error | 0.03 | 0.016 | pass |
| first half, error | 0.05 | 0.067 | **miss** |
| last quarter, error | 0.05 | 0.052 | **miss** |
| contrast | at least 0.08 | 0.050 | **miss** |
| helper work | 0.01 | 0.000 | pass |
| turns finished | at least 0.6 | 0.66 | pass |

- 11 of 24 pieces end without a fall. The trunk is 29 to 57° (median) away from the suit.
- The fault is the same on all three skiers: too little loss at the start of the turn, too much at the end. In the picture, the simulated skier covers only the turns it finished and the real skier all turns.
- Here `race_twin` moves the total by 0.017, against 0.007 on D and E, partly because other pieces fall. So snow strength is neither supported nor clearly irrelevant.

## Changed after the reviews, 26 December 2026

- Every result now lists the suit repairs of each run as fitted values. The detail page no longer says "nothing fitted".
- The detail page shows the real numbers over all turns, with the files' own sync, with gear mass and with other drag areas.
- The check for undeclared outside force skips 0.3 s at the ends of a piece. A filter edge there once read as 0.38 g.
- `r4b.detail.locked.md` and the lock log carry a dated correction. Their numbers are untouched.

## What would help next

1. A trunk that stays with the suit, and fewer falls. Until then the misses cannot be blamed on the snow law alone.
2. Find what brakes along the ski at the start of a turn (the puzzle above).
3. New skiers for the next held-out test, with a synchronising movement at the start and at the end of each run.
