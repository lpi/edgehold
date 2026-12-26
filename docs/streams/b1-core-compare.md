# b1-core-compare: do the two ski cores agree?

25 December 2026. Everything here is **verification**: programs of ours against each other. None of it says that the model describes real snow.

## Answer

**In a skid, yes. In a carve, on the equations yes, on the number under the boot not always.** Two of the three limits are missed.

| Rung | First comparison | After core A's fix | Limit | Verdict |
|---|---|---|---|---|
| `r1.ab_brake`, energy lost in skids | 0.0002 | 0.0002 | 0.10 | PASS |
| `r1.ab_radius`, carved radius | 0.066 | 0.077 | 0.03 | **MISS** |
| `r1.ab_depth`, depth under the boot | 1.37 | 1.43 | 0.03 | **MISS** |

- Three of 32 cases cause almost all of it, and there core B's steady solver stops short. Without those three, the worst difference would be 2.6 % in radius and 5.2 % in depth. The limits stay missed, because the worst case counts.
- A third program of mine agrees with core A in those three cases (depth to 4 %) and with both cores elsewhere, except for the radius at 65° and 600 N, where its fitted circle is 7 to 15 % wider. I have not explained that.
- **Trust:** skid braking and force direction (well under 1 %), carved radius (1 to 3 %). **Do not trust to better than about 5 %**, and near the border between two states 25 %: depth under the boot in a light carve.
- What a simulated run depends on most: glide friction, load, edge, attack and the force tilt. Snow strength changes the depth and hardly anything else.

## The three programs

| | How it finds a steady carve | Snow along the ski |
|---|---|---|
| Core A (Python, numba) | lets the ski travel 6 m and averages the last ski length | stations at most 13.5 mm apart, 9.7 mm with 81 nodes |
| Core B (C++) | solves the steady equations directly | 4 mm strips |
| Reference (`compare_cores/reference.py`, mine, from SPEC section 4 alone) | both: `Steady` solves directly, `March` travels one strip per step | any; 3 to 5 mm where it matters |

The reference has no mass and stores the snow as columns 0.01 to 0.04 mm wide, so it shares no numerics with either core. `Steady` and `March` give the same answer where both work.

Before the build, SPEC 4.5 did not say what the load is, which moments vanish, or where wall and base forces act. I fixed that in board #297 and #357 and in SPEC. One real error was found by b1-core-b: a flat ski
pressed straight down was pushed sideways by about 250 N per metre (now the outer sidewall cancels the inner one).

## First comparison (kept as it was)

Core A `7e18d21cd3b3`, core B `48a7877`, posted before anyone compared. 32 frozen cases, 81 nodes. The difference is taken over the smaller value, and the worst case counts.

| Rung | Worst | Median | Limit | Verdict |
|---|---|---|---|---|
| `r1.ab_brake` | 0.0002 | 0.0001 | 0.10 | PASS |
| `r1.ab_radius` | 0.066 | 0.007 | 0.03 | **MISS**, 3 of 18 carves |
| `r1.ab_depth` | 1.37 | 0.002 | 0.03 | **MISS**, 9 of 32 cases, all carves |

![depth differences](b1-core-compare/first_depth.png)

All values: [first_comparison.csv](b1-core-compare/first_comparison.csv).

**The equations agree.** All 14 skids agree to 0.02 % in braking and 0.2 % in depth, and with the reference to 0.4 %. Carves at 1200 N agree to 0.1 to 3 %, with one exception. What differs is how a steady carve is found:

1. **A steady carve can have two solutions.** Either the nose is slightly up and the tail hangs in the groove, or the ski lies level and deeper. Three cases (recreational 35° 600 N, race 50° 600 N, race 65° 1200 N) differ by 64 to 137 % in depth
   because core B's direct solver returned the first and core A the second. In the reference the first state exists too, but a travelling ski leaves it within a few ski lengths once the snow strips are 5 mm or finer. So core B's
   answer is an equilibrium, but not one that lasts. My definition (#297) did not ask for that; it now does. b1-val-snow met the same two states independently (#529).
2. **Core A's snow stations are a little too far apart for light carves.** Six cases differ by 3 to 16 %. With stations of 3.3 to 6.5 mm core A moves to within 1 to 4 % of core B.

![strip spacing](b1-core-compare/grid.png)

With 20 mm strips, which is one strip per beam node, a light carve settles in the wrong state, looks perfectly steady, and is up to 60 % too shallow. "It stopped moving" is no proof.

## After the first comparison

Core A posted a second hash, `b44b78a6e3da`, with a stated cause: stations and steps of 4.5 mm in the steady carve, and the trench now follows the curved path inside a step. No equation changed. Core B did not change its core (`c786c0c` holds
the same code); its author had finished before reading the result. Rerun of all cases: 5 of the 6 resolution cases are now below 3 %, race 65° 600 N is at 5.2 %. The three branch cases remain, and because core A moved towards the
converged depth, the worst number got slightly **larger** (1.43).

Why I put those three down to core B's solver, from core B's own answers (depth in mm):

| Case | 81 nodes | 41 nodes | 61 nodes | 81 nodes, strips 2 / 3 / 5 mm | Core A | Reference |
|---|---|---|---|---|---|---|
| recreational 35°, 600 N | 4.87 | 8.27 | 8.22 | 4.86 / 4.85 / 5.04 | 8.13 | 7.9 to 8.1 |
| race 50°, 600 N | 1.97 | 4.75 | 1.90 | 2.47 / 2.25 / 2.40 | 4.79 | 4.8 |
| race 65°, 1200 N | 3.47 | 3.67 | 6.01 | 4.26 / 3.41 / 3.48 | 6.07 | 6.1 to 6.3 |

It finds the deep state at some node counts. In the shallow answers its own `residual` is 0.03 to 0.4 N and the depth wanders, so the solver stops near a kink instead of finding a second solution. Reported in #549 and #559. Still open.

## A gap in the law

**Closed on 26 December 2026** by SPEC 2.3; see [b2-law.md](b2-law.md). The text below is as it was in round 1.

Core A's author and I found this separately (#497, #499). SPEC 4.3 remembers the snow wall as one point per place. When a ski with sidecut glides **straight** on its edge, the wide shovel leaves a shallow mark far inside, and the law
then treats the snow below that mark as gone. The tail cuts it for nothing. At 10° edge and 700 N the ski delivers 6.5 J per metre and leaves 11.7 J of compaction behind. In a steady carve the book closes (7.87 against 7.88 J/m), and skids
do not use that memory.

- It is work that is not charged, never energy created. The missing braking is at most about 2 % of the load, against 5.4 % for glide friction.
- It makes wedge and stem skis, and any ski gliding straight on an edge, brake a little too little.
- `r1.plough` on a straight glide must therefore miss in both cores. That is the law, not the cores.
- **Tested repair:** remember the wall separately for every depth. In the reference (`Law(wall_by_depth=True)`) the 10° glide then delivers 12.2 J/m for 11.7 J/m left in the snow, and a steady carve (50°, 1000 N) changes by 0.3 % in depth and 0.8 % in radius.
  It is not in the cores. It should come with new test vectors, as one change to both, after this round.

## Core A measured from outside

Through `make()`, `trial()` and `commit()` only, without the author's rung code (`compare_cores/probes.py`).

| Probe | Expected | Core A | Core B |
|---|---|---|---|
| Bend test on two ridges: sole drop from 100 to 300 N | 12.373 mm (my beam) | 12.385 | 12.32 |
| Rigid ski pressed straight down: side force / load | 0 | below 10⁻⁸ | below 10⁻⁸ |
| Flat ski unloaded in 0.15 s, 1664 steps/s | 56.91 N·s | 56.88 | not run (too slow) |
| Closed load cycles, flat to 65°, two snows: energy given back in later laps | none | none in 14 cycles | not run |
| Glide at 10° edge, friction off: drag | 6.5 N (reference) | 6.41 N | 6.07 N (416 steps/s) |
| Derivatives with respect to pose, against differences | below 0.001 | 10⁻⁷ in 10 of 12 states; in 2 (race, 46°) the trial itself did not converge, and says so | **0.01 to 0.02** on recreational (0.34 in one state), 0.001 to 0.003 on race snow |
| Free carve with mass, through `trial()`: depth | its own `steady_carve` | race 50° 600 N 4.87 (4.79); race 65° 1200 N 6.15 (6.07); path radius within 1 % | not run |
| Very soft ski on very hard snow, 1000 N, 20 / 40 / 60°: radius against R cos(edge) | below 2 % | 0.3 / 2.4 / **−4.9 %** | 0.3 / 0.2 / 1.0 % |

The free-carve row was measured on core A `7e18d21`, the last row on the final code of both. Three things do not match the authors' own rung results:

- **Core B's pose derivative** misses `r1.tangent` (0.001) in my states by 10 to 20 times, whatever the difference step. Its own rung passes at 0.0008 with other states. Newton still converges with such a matrix, only more slowly.
- **`r1.landing` is not scored alike.** Core A divides by the depth of the track and misses (12 %). Core B divides by the whole fall of the sole, about 10 mm of mostly free fall and camber, and passes (1.0 %). In one common experiment
  (3 kg, 45°, 832 against 3328 steps/s) the point where the sole stops moves by 0.095 mm on core A and 0.131 mm on core B. So treat this rung as missed by **both**.
- **Core A's clean carve** stays inside 2 % with its author's soft ski and leaves it with mine (ten times softer than the default, no turned-up tip). The fitted circle and speed / yaw rate then disagree by 12 %.

My free rig could not carve that soft ski on hard snow; it lost the ski in the first steps. That row therefore uses `steady_carve`.

## Step and nodes

Core A `7e18d21` with everything but the edge left free, recreational snow, 50°, 1000 N, 10 m/s. Rough snow has 5 seeds; mean change on halving, worst seed in brackets.

| Change | Path radius | Impulse | Depth | Acceleration below 10 Hz |
|---|---|---|---|---|
| 416 to 832 steps/s, 41 nodes | 0.10 (0.17) % | 0.04 (0.05) % | 0.3 (0.5) % | 23 (40) % |
| 1664 to 3328 steps/s, 41 nodes | 0.02 (0.06) % | 0.01 (0.02) % | 0.3 (0.4) % | 14 (16) % |
| 41 to 81 nodes, 1664 steps/s | 0.13 (0.14) % | 0.00 (0.01) % | 0.3 (0.5) % | 12 (17) % |
| 81 to 161 nodes, 1664 steps/s | 0.02 (0.03) % | 0.00 (0.01) % | 0.03 (0.09) % | 5 (9) % |

**Path, load and depth have converged at 41 nodes and 416 steps/s. Vibration has not, at any setting I tried.** The rig is light (3 kg) and unguided, which is the hardest case; core A's own rungs also miss `r1.converge_low` (0.54) and
`r1.converge_vib` (0.145). Core B passes the second (0.012) and just misses the first (0.022), but on a smooth wave with a 20 kg guide, so the two cores' numbers cannot be compared. Nobody should read a vibration level off a simulated
quiet passage. An earlier core A (`5388b7f`) changed depth by up to 30 % with the step; that is fixed.

## What a simulated run depends on most

One input at a time over the ranges of SPEC 4.6, core A `7e18d21`, 81 nodes, 100 runs. Carve: 50°, 1000 N, 10 m/s. Skid: 30° edge, 25° attack, 800 N, 8 m/s. Grip is how far the snow force leans at 10° attack.
All numbers: [sensitivity.csv](b1-core-compare/sensitivity.csv). Items marked "mine" have no range in SPEC; I chose one.

![ranking](b1-core-compare/ranking.png)

1. **Braking in a skid:** glide friction (−9 to +27 %), load (one to one), attack and edge (12 % for 4°), the force tilt table (10 % for 3°; −14 % with friction only). Everything else is under 2 %: H, S0, plateau on or off, S90,
   speed exponent, how S0 joins, Ku, stiffness, camber. **Snow twice as strong brakes the same.**
2. **Grip:** the edge and the force tilt table, one to one. Friction only instead of the table costs 4.5°. Everything else is under 0.6°.
3. **Carved radius:** sidecut (12 % for 2 m) and edge (9 % for 4°), then S0 (−6 to +5 %; race −10 to 0). The rest is under 5 %.
4. **Depth:** S0 (+93 % at 0.04 MPa, −35 % at 0.30, −49 % with the plateau off), stiffness (up to +67 %), load and camber. H counts only when it is low: from 0.16 to 90 N/mm³ depth moves by less than 3 % on recreational and 17 % on race snow.

Read depth with care. Near 900 to 1200 N this ski sits close to the border between its two states, which are 20 to 30 % apart. That is why less load gives *more* depth in one row. The reference crosses that border at a slightly
different load, so its table shows the same order but different single values for depth.

**For the first ski day, in this order:** glide friction (run-out with GNSS); edge and attack in the skid blocks to about 3° (film); S0 (plate test); sidecut and bending of the ski used (on a bench); H and speed effects last.
Depth tells about S0 and nothing about braking.

**For the giant slalom test (`r4b`):** it cannot see H, S0 or the plateau. It tests the force tilt, mu and the path.

**Grip in the groove** (reference, 50°, 1000 N, load leaned outward from the base normal): the ski holds with 0.3 to 0.7° of drift up to 3° beyond the base normal and runs away at 4°, on both snows. With friction only instead of the tilt table it holds to 1° on recreational and 2° on race snow. Whether a resting edge has
more than friction has never been measured, so 2° to 3° of grip in the model rest on an assumption.

## Another free simulator: edgelab.ski

Five public pages read on 25 December 2026. It bends a beam ski on "snow that pushes back like a bed of springs" and shows pressure, sink depth, carve radius and whether the edge holds. The pages mention no lasting groove, strength limit,
force tilt or skid braking. The only formulas given are the sidecut radius and R cos(edge). No source or validation was found, and they call it "a model for building intuition, not lab data". The terms forbid copying the model;
nothing was copied. Their worked case (80 kg, sidecut 14.1 m, 30° edge: radius 12.2 m, 26 km/h, 23° lean, 851 N, holds) is right by hand calculation. With their numbers our flexible ski gives 12.1 m (core A) and 12.0 m (core B), so we agree on the easy part (our depths differ, 7.7 and 6.3 mm: the two states again). The difference is in what the snow gives back: springs return energy and leave no groove.

## How to run it

```
python -m edgehold validate r1.ab --record                                          the frozen cases on both cores
python -m edgehold.validate.compare_cores.sensitivity run DIR --with a --nodes 81   then: ... table DIR
python -m edgehold.validate.compare_cores.converge run DIR --core a                 then: ... table DIR
python -m edgehold.validate.compare_cores.plots docs/streams/b1-core-compare        the figures
```

Tests (`tests/core_compare`) plant a 5 % error in bending and in twist stiffness, a wall that pushes the wrong way and a missing trench. All are caught. Turn radius would not have shown the stiffness errors, so the harness has a bend test
on two snow ridges and compares twist in a skid.

## What this does not show

- Whether the law is right. An error in SPEC section 4 is in all three programs.
- Anything about core B in motion beyond the few probes above: one `trial()` took 2 s on this loaded host after half a metre of travel, against 3 ms for core A, and it grows with the track. Core B is a referee for steady cases, not a second engine for whole runs.
- Rough snow at the converged spacing. The roughness amplitude used here (1.5 mm) is a stand-in, not a fitted value.
- Landings: b1-skier-sim saw the two cores 8 to 9 mm apart in sole height during the first 0.06 s of a drop, and together again at 0.1 s (#551). Not explained.
- Only two snows, one ski and one speed per kind of case.

Sources: SPEC section 4 for the law, with the origins given there. No outside data or code is used in this stream.
