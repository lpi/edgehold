# Core A: one flexible ski on groomed snow

Stream b1-core-a, 25 December 2026. Code: `src/edgehold/sim/core_a` (Python, numba). Equations: SPEC.md 4.2 to 4.5.
Everything on this page is **verification**: it says the equations are solved, not that they describe snow.

## What it does

`make_core("a", ski, snow, terrain, nodes)` gives a ski that you press, tip, turn and push along through `trial()` and `commit()`. It answers with the load on the
boot at the end of the step and three 6x6 matrices saying how that load changes with position, velocity and acceleration. Nothing tells the ski whether to
carve or to skid. It grips while the load leans less than the ski is edged, and slides when it leans more.

| 45° edge, free to drift and turn, 700 N, recreational snow | Outward speed of the tail third, share of speed |
|---|---|
| load leans 15° to 2° less than the edge | 0.02 to 0.05 % |
| as much as the edge | 0.09 % |
| 3° more | 0.4 % |
| 5° more | 7 % |
| 8° more | runs away |

The law adds 6° of force tilt at 45°, so running away between 5° and 8° is where it should be.

## How it works

- **Snow remembers, the ski does not.** Thin planes across the track, 13 mm apart, stand still in the snow. Each keeps the deepest profile the base has pressed there, as
  a polyline, and the two wall points. The ski's bent and twisted shape is read where it crosses each plane. Every pressure integral is exact; there is no grid across the ski.
- **Ski.** Hermite beam elements for bending, linear twist, mass included. Three multipliers hold sole height, sole pitch and twist under the boot.
- **Time.** BDF2 with variable steps inside the core, which suits the two uneven stages of TR-BDF2 outside. Newton's method with a line search. If the touching places are not
  found in 20 rounds (flat ski, 90 N/mm³), the snow is made 100 times softer and then hardened again step by step.
- **Inside a step.** At 12 m/s and 416 steps/s a place in the snow moves 12 to 17 mm along the ski in one stage. Its deepest moment, behind the shovel or under the boot, can
  fall between two stages. So the ski's shape in between, along the curved path, is pressed into the trench as well.

The last point mattered most. Before it, a carve on race snow at 600 N and 50° settled at 2.2 mm depth instead of 4.7 mm, and looked perfectly steady.

## Using it

```python
from edgehold.sim.api import make_core
core = make_core("a", nodes=41)           # options: memory=True, spacing=None (m between snow planes)
r = core.trial(p, q, v, w, a, dw, dt)     # changes nothing
core.commit()                             # accepts it
```

- `r.info["rounds"]` is negative if that trial did not converge. Count these.
- After `commit()`: `core.d`, `core.dd`, `core.d2` hold height, slope and twist of every node and their two rates. `core.strips()` gives load, slip and depth per plane;
  `core.left` the work found in the snow behind the ski.
- `steady_carve()` also returns `yaw_radius`, `drift`, `drag`, `slip`, `work`, `left` and the arrays `x, w, tau, e, p`. It takes about 50 s of CPU on the loaded host; pass `spacing=0.0135, step=0.013` for a quick look. `steady_skid()` takes a few seconds.
- The surface height of a bump is read under the loaded edge, and moves to the centre line below 3° of edge.

## Results on rung 1

Recorded in `validation/results/r1.*.a.json` on commit b44b78a6e3da: 14 pass, 4 miss. Rerun with `python -m edgehold validate r1 --record`.

| Rung | Result | Limit | |
|---|---|---|---|
| beam_static, beam_mode | 1e-11, 1e-7 | 0.005, 0.01 | pass |
| strip_vectors, trench_vectors | 2e-12, 0.0019 | 0.005, 0.01 | pass |
| no_suction, side_cap | 0 N, 1.000 | ≥ 0, 1.001 | pass, over 121,890 steps; 53 of them did not reach the solver's tolerance |
| passive | 0.14 % | 1 % | pass |
| energy_balance | 2e-5 | 0.01 | pass, 6918 J in 10 s |
| **plough** | **0.76** | 0.05 | **miss**, see below |
| flat_unload | 0.02 % | 1 % | pass; an explicit rigid ski is 25 % off |
| **landing** | **11.7 %** | 2 % | **miss** |
| stiff_radius | 1.99 % | 2 % | pass, only just (60°) |
| carve_clean | 0.32 % | 1 % | pass |
| mirror, tangent | 2e-12, 2e-4 | 1e-6, 1e-3 | pass |
| converge_radius | 0.4 % | 2 % | pass |
| **converge_low** | **0.54** | 0.02 | **miss** |
| **converge_vib** | **0.145** | 0.1 | **miss** |

**Plough.** Friction off, work put in by the boot against work found in the snow behind the ski, J per metre:

| | memory on: in / left | memory off: in / left |
|---|---|---|
| flat glide, recreational | 0.27 / 0.28 (−5 %) | 0.01 / 0.15 |
| flat glide, race | 0.22 / 0.22 (+2 %) | 0.01 / 0.12 |
| 45° carve, recreational | 7.17 / 7.59 (−6 %) | −0.28 / 12.94 |
| 45° carve, race | 5.31 / 5.56 (−4 %) | 0.54 / 2.54 |
| straight glide on a 10° edge, recreational | 3.84 / 9.23 (−58 %) | 1.39 / 2.68 |
| straight glide on a 10° edge, race | 3.37 / 14.02 (−76 %) | 1.25 / 2.16 |

- The large miss is a hole in the law, not in the solver. When a ski is forced straight on its edge, its tail swings inward while still sinking. SPEC 4.3 keeps one wall
  point per place, where the shovel first touched, so the tail cuts fresh snow and nobody is charged (board #497; ruling in #499: build it as written).
- The recreational carve alone, at 6 %, would also miss the 5 % limit. That part is ours.
- Without memory the ski does almost no work while the snow is deeply cut: the tail pushes the ski forward again. Memory is needed.

**Landing.** At 45° and 832 steps/s the track is 11.7 % too shallow; flat at 1664 steps/s, 7.2 %; 45° at 416 steps/s, 27 %. A ski 1000 times stiffer is within 1.2 % at 832,
so the error comes from the ski's own vibration after the impact, which these steps cannot follow. Smaller steps inside the core did not help (6 to 23 % remained), because the
boot must answer the vibration too. Do not trust the depth of a hard landing at 416 steps/s.

**Low and vibration convergence.** The case is the carve over bumps from board #186. Halving the step changes boot acceleration below 10 Hz by about 0.09 m/s², which is 0.4 N on a
4.6 kg boot and ski under 1000 N. But the signal is itself only 0.17 m/s². So the relative miss is large and the force error small. Do not read boot acceleration
below about 0.1 m/s² from this core at 416 steps/s.

## Resolution

Steady carve, 81 nodes, 600 N, depth under the boot in mm. The default is 4.5 mm between snow planes and per step.

| | 4.5 mm planes, 9 mm steps | 4.5, 4.5 | 3.3, 4.5 |
|---|---|---|---|
| recreational 20° | 4.52 | 4.84 | 4.84 |
| recreational 50° | 11.08 | 11.08 | 11.11 |
| race 20° | 2.22 | 2.30 | 2.30 |
| race 50° | 4.71 | 4.79 | 4.79 |
| race 65° | 4.24 | 4.24 | 4.26 |

Radius moves by under 0.1 %. Radius is a firm result; depth is soft, a few per cent. The first comparison with core B (board #549) used coarser planes and was 3 to 16 % off in depth in
six carves for that reason.

## Speed: the target is missed

The aim was under 0.5 s of CPU per simulated second at 41 nodes and 416 steps/s. The host had a load of 60 or more on 16 threads throughout, so a clean number does not exist yet.

| Setting | Measured here | If every call ran like the fastest tenth |
|---|---|---|
| 41 nodes, 416 steps/s, planes 13 mm | 7.6 s | 2.3 s |
| the same, planes 39 mm (`spacing=0.039`; force noise about 12 N instead of 1 N on 700 N at 20°) | 4.0 s | 1.2 s |
| 81 nodes, 1664 steps/s | 23.5 s | 8.0 s |

About three trials per stage and three rounds per trial. The compiler does not vectorise the derivative loop, which is the largest single cost; writing results for the trench between
steps costs about as much per commit as one trial. Those are the two places to start.

## Limits to know about

- A place keeps at most 40 profile points; beyond that, detail away from the ski is dropped first.
- Two smoothings that SPEC does not have, both to avoid steps without a solution: the switch between "old trench" and "fresh snow" for the wall takes 0.2 mm, and unloading starts from
  the current strength, which differs from the resting strength only within a few micrometres. The test vectors do not notice either.
- With `memory=False` the wall acts only while the strip moves inward (ruling #357). For comparison only.
- A flat ski on 90 N/mm³ snow works with planes 6.5 mm apart, chosen automatically.
- Snow physics is not tested here at all.

## Open

1. A repair of the wall rule for straight glide on edge, wedges and stems. b1-core-compare will propose one.
2. A second look at the 6 % in the plough ledger of the carve.
3. Speed.
