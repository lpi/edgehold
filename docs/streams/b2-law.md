# b2-law: the snow law, repaired, and the two cores judged against it

26 December 2026. Everything here is **verification**: equations against arithmetic, and our programs against each other. None of it says that real snow behaves like this.

## What was wrong

| Fault | How it showed | Repair in SPEC 2.3 |
|---|---|---|
| The snow wall was remembered as one point per place | A ski gliding straight on its edge cut part of its trench for nothing: `r1.plough` missed by 58 to 76 % | The furthest inward position of the side is remembered for every depth |
| The force in a step compared the new position with the trench as it was at the start of the step | A ski leaving its trench inward and upward was pushed by snow it had never pressed. 22 J from nothing in 25 ms (r-physics finding 2, rerun: core A −22.4 J, core B −25.1 J at 416 steps/s) | Base and wall remember the path up to now, in every trial |
| Sidewall depth used cos a | 25 to 28 % off on the pitched shovel, nowhere else | n · n_b |
| The cutting part of the side traction stayed on when the ski sank faster than it slid | It pushed along with the sliding, by a tiny amount | It fades out with v_t |

The rule that unloading starts from S0, not S, stays.

**Not adopted:** letting snow press only while the base approaches it. fix-lead showed that a standing ski then sinks for ever. `tests/test_law.py` now holds a strip under 700 N/m to a standstill.

## Two things found on the way

- **The wall needs the path as much as the base does.** With one point per place it did not matter. With a memory per depth, a strip that sinks while it slides outward finds "new" wall at every depth it reaches, although it is already moving away from
  it. Without the path that wall pushes along, up to 224 N per metre too much in the test vectors.
- **"Undisturbed snow under the edge" cannot be decided** when a ski is pressed twice in the same place: the edge stands exactly on the border. The wall was then charged again on every lap. The rule now asks whether anything under the wetted base has been pressed.

## Does the law keep its own books?

With friction off, the work done on the snow along any path must be the strength min(H z, S0) times the cross-section newly swept by base and side. A separate program counts that area cell by cell (`validation/check_law.py`).

| Path, race snow, J per metre | Law | Swept area | Snow marked only at step ends (1 to 4 mm) | One wall point |
|---|---|---|---|---|
| straight down, 45° | 19.99 | 19.99 | 20.04 | 19.99 |
| out of the trench, inward and up | 36.50 | 36.63 | **13.09** | 36.50 |
| sinking while sliding outward | 61.68 | 61.73 | **52.71** | 61.73 |
| sinking inward along the base | 16.04 | 16.04 | 16.09 | 16.04 |
| shallow shovel mark, then a deeper tail | 26.01 | 26.14 | 24.29 | **19.45** |
| rolling up and down in place | 16.36 | 16.43 | 14.96 | 16.36 |

Straight glide of a stiff ski with sidecut, deepest 0.2 m behind the boot, backward pull in N on race snow:

| Edge | Law 2.3 | Left in the snow | Law 2.2 |
|---|---|---|---|
| 5° | 88.6 | 89.0 | 70.0 |
| 10° | 59.3 | 59.5 | 41.3 |
| 23° | 41.3 | 41.4 | 25.3 |
| 45° | 29.0 | 29.1 | 19.5 |
| 60° | 21.9 | 21.9 | 21.3 |

Recreational and spring snow close as well, within 1 %. The retreat case (45°, 12 mm deep, 4 m/s inward, 1.5 m/s up, 25 ms) costs 38.3 J per metre on race and 9.1 on recreational snow for endless small steps; a calculation by hand gives the same within
1 %. With steps of 1/416 s and forces read at the end of each step it is 27.9 and 7.0, never negative in any step.

**The bendable ski**, my independent program (`compare_cores/reference.py`), massless, 10° edge, 700 N, straight: 12.5 N of drag for 11.8 J/m left on recreational snow, 14.3 for 14.0 on race. With the old law 6.3 for 11.5, and 2.6 for 6.4.

**What does not change:** the 144 strip vectors, and with them `r2a` and `r2b` (all digits equal).

## Limits of the law that remain

- Snow lifted by the top of a buried ski costs nothing.
- A ski that comes down partly on an older trench keeps the old wall memory. Some braking can be missing there; energy is never added.
- When a ski slides along a face it made before, up to 0.2 J per metre of elastic energy per lap comes back on race snow (0.3 % of the first lap).

## New files

- `validation/vectors/trench.json`: 22 paths, 6 of them new. In `tail_flatter_than_shovel` the wall answer changed: a tail with less edge than the shovel leaves the upper part of the wall behind.
- `validation/vectors/steps.json`: 10 paths with every step listed, up to 10 mm long, and the work.
- `sim/guided.py: retreat()`: the same case for a whole core. `tests/core_conformance.py`, checks 8 and 9.
- `compare_cores/referee.py` and `arbiter.py`: everything asked of the cores, and the frozen cases on my own program under both laws.

## The two cores

This stream ended before the final comparison. Its last checks are #831 on an interim Core B and #833 on Core A. The state of the steady carve is in [STATUS](../../STATUS.md) under Core B.

## How to run it

```
python validation/check_law.py            the law against arithmetic
python validation/make_vectors.py         the vectors
python -m edgehold validate r1.ab --record
python -m edgehold.validate.compare_cores.referee out/referee.json      then: ... out/referee.json --table out/arbiter.json
python -m edgehold.validate.compare_cores.arbiter out/arbiter.json
```

Sources: SPEC section 4 for the law, with the origins given there. No outside data or code is used here.
