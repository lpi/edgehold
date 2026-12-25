# b1-newton: Newton as an outside check

The page to read first is [newton/README.md](../../newton/README.md). Limits, and every change to them with its date: [newton/LIMITS.md](../../newton/LIMITS.md). Every run: `newton/results/`.
All of this is verification or a mechanism check, except the comparison with Tada & Kobayashi, which is seen data. Nothing sets a parameter of tiers 1 to 3.

## What is in `newton/`

| File | Does |
|---|---|
| `mpm.py` | one block of snow, one rigid tool: `column`, `punch`, `cut`, `trench`. `run(**settings)` |
| `suite.py` | the cases of LIMITS.md, in turns of about 12 minutes on the shared GPU; continues from what is on disk |
| `score.py`, `plot.py` | verdicts into `results/summary.json`, figures |
| `joints.py` | Featherstone solver against exact linear eigenvalues, CPU |
| `skier_ref.py`, `skier_newton.py` | b1-skier-sim's bodies without snow (commit 198351f), and the same in Newton |
| `gate_search.py`, `diag_column.py` | the search for settings that pass the closed forms |
| `test_smoke.py` | 3 CPU tests, 43 s |

Own environment: `newton/pyproject.toml` and `uv.lock` (Newton 1.9.0, Warp 1.20.1). The main project does not depend on it.

## Findings other streams can use

1. **Tada & Kobayashi, read from the paper** (nobody had): the force is averaged about 150 mm into a 300 mm cut and is level from 20 to 200 mm; the cutters are 40 mm deep along the travel; the snow
   was not sintered; a 14 mm disc met 304 kPa. The cohesive strength fitted at 90 deg is 11.4 kPa in shear. A disc on such snow would meet very roughly 6 times that, 70 kPa. So one strength does not
   explain both numbers, and "strength" from cutting and from pressing must not be swapped.
2. **The slip-line factor 1 + pi/2 - a is confirmed** by the full simulation of cohesive snow: 1.62 and 2.13 times the 90 deg force at 45 and 15 deg (paper's cutter), against 1.79 and 2.31. Real snow gives 2.16 and 3.06.
   The missing third is not in the formula and not in Newton.
3. **The power 0.47 belongs to the cut, not to the snow at a point.** Used as a local shear-rate law it gives -44 % at 45 deg and -70 % at 15 deg.
4. **Pile-up under a flat ski.** At 15 deg cohesive snow comes to bear on the whole 62 mm base after about 100 mm of sideways travel; force along the travel rises from 65 to 200 kPa. The strip law's
   wetted length e / sin a (19 mm here) never sees this. It is a prediction of one material model with no measurement behind it.
5. **Trench rule 4.3**: remembered depth, no pull, instant release, continuation on the fresh curve and onset at 2.0 mm after a 2 mm shift all hold. The wall does not lose contact as cleanly as the
   rule says: side over vertical is 0.4, not 1.0, after moving 2 mm to the base side.
6. **b1-skier-sim's bodies are right**: Newton converges to them at first order from 5 random starts.
7. **Damped joints in Newton's Featherstone solver are first order.** At 832 steps/s a mode with damping ratio 0.7 is 4 to 9 % off. Do not swap it in for the implicit solve of SPEC 4.5.

## Newton's snow solver: settings that matter

The defaults (`strain_basis P0`, `collider_basis S2`) fail an elastic column whatever the iterations, because the contact gives way in proportion to load. `collider_basis pic` with `strain_basis P1d`,
Gauss-Seidel, 150 iterations, passes at 0.05 ms and fails at 0.1 ms (0.916). So the step is part of the calibration: re-run the gate after any change of cell, step, stiffness or slice width.
`collider_projection_threshold` looks relevant and is not: it only acts in `project_outside()`.

GATE

## Mistakes made here, so that nobody repeats them

- Moving the tool from 20 mm above to the surface in 2 ms struck the column at 10 m/s. All column results before 03:35 are void.
- Switching off snow far ahead of the tool left a free face; the slab slid out and gave a steady, plausible, false 37 kPa.
- Averaging force over 50 mm looked fine until the raw curve was plotted.
- A 15 deg result of 201 kPa against 205 measured looked like a success. It came from a tool 1.5 times too deep.

## Not done

Oblique cuts (attack 15 and 45 deg) need flow along the edge, which a slice cannot have. No half-cell run of the trench. No sintered snow, no snow with a length scale, so the open question about depth (pressure
against depth, SPEC 4.2) is untouched. Isaac Sim and Isaac Lab were not installed; what is said about them comes from NVIDIA's documentation.
