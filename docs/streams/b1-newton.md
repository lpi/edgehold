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
| `test_smoke.py` | 3 CPU tests, about a minute |

Own environment: `newton/pyproject.toml` and `uv.lock` (Newton 1.9.0, Warp 1.20.1). The main project does not depend on it.

## Findings other streams can use

1. **Tada & Kobayashi, read from the paper** (nobody had): the force is averaged about 150 mm into a 300 mm cut and is level from 20 to 200 mm; the cutters are 40 mm deep along the travel; the snow
   was not sintered; a 14 mm disc met 304 kPa. The cohesive strength fitted at 90 deg is 11 to 19 kPa in shear, rising as the cell shrinks. A disc on such snow would meet very roughly 6 times that,
   70 to 115 kPa. So one strength does not explain both numbers, and "strength" from cutting and from pressing must not be swapped.
2. **Cohesive snow without any speed effect comes close to the measured dependence on edge angle, if the cells are fine.** Force relative to 90 deg:

   | Edge | Measured | Slip-line factor in our law | 1 mm | 0.5 mm | 1/3 mm |
   |---|---|---|---|---|---|
   | 45 deg | 2.16 | 1.79 | 1.61 | 1.91 | 2.05 |
   | 15 deg | 3.06 | 2.31 | 2.19 | 2.81 | 3.19 |

   Not converged (15 deg still moves 13 % in the last step), so not a pass. It hints that our factor 1 + pi/2 - a is too weak at small edge angles, and that plain cohesive snow (tool friction 0.1)
   may be enough to explain it. **Superseded:** #561 and the first public page said Newton confirms our factor. That was a coincidence of the 1 mm cell.
3. **The power 0.47 belongs to the cut, not to the snow at a point.** As a local shear-rate law it gives -44 to -49 % at 45 deg and about -70 % at 15 deg, at both cells.
4. **Pile-up under a flat ski.** At 15 deg and 1 mm cells cohesive snow comes to bear on the whole 62 mm base after about 100 mm of sideways travel; force along the travel rises from 65 to 200 kPa.
   The strip law's wetted length e / sin a (19 mm here) never sees this. One material model, one cell size, no measurement behind it.
5. **Trench rule 4.3**: remembered depth, no pull, instant release, continuation on the fresh curve and onset at 2.0 mm after a 2 mm shift all hold. The wall does not lose contact as cleanly as the
   rule says: side over vertical is 0.4, not 1.0, after moving 2 mm to the base side. In Newton's own snow it is about 0.1, pressing the same place again costs 10 to 13 % of the first press, and the
   snow 12 mm away is weakened by a third, because it cracks. 1 mm cells only.
6. **b1-skier-sim's bodies are right**: Newton converges to them at first order from 5 random starts.
7. **Damped joints in Newton's Featherstone solver are first order.** At 832 steps/s a mode with damping ratio 0.7 is 4 to 9 % off. Do not swap it in for the implicit solve of SPEC 4.5.

## Newton's snow solver: settings that matter

The defaults (`strain_basis P0`, `collider_basis S2`) fail an elastic column whatever the iterations, because the contact gives way in proportion to load. `collider_basis pic` with `strain_basis P1d`,
Gauss-Seidel, 150 iterations, passes at 0.05 ms and fails at 0.1 ms (0.916). So the step is part of the calibration: re-run the gate after any change of cell, step, stiffness or slice width.
`collider_projection_threshold` looks relevant and is not: it only acts in `project_outside()`.

| Gate at the settings used | Column, limit 5 % | Punch, limit 15 % |
|---|---|---|
| 1 mm, 0.05 ms, seeds 1 and 2 | 0.990, 0.989 | 1.12, 1.13 |
| 1 mm, 0.025 ms | 0.979 | 1.12 |
| 0.5 mm, 0.025 ms | 0.974 | 1.08 |
| 1/3 mm, 1/60 ms (punch 8 mm wide, half size) | 0.967 | 1.09 |
| 1 mm, 0.1 ms: rejected | 0.916 | 1.12 |

**Passing the gate is not enough.** The 1 mm cell passed it and still gave cutting forces 21 % (45 deg) and 32 % (15 deg) below the 1/3 mm cell. The punch is 16 cells wide; the depth of cut is only 5.

## Mistakes made here, so that nobody repeats them

- Moving the tool from 20 mm above to the surface in 2 ms struck the column at 10 m/s. All column results before 03:35 are void.
- Switching off snow far ahead of the tool left a free face; the slab slid out and gave a steady, plausible, false 37 kPa.
- Averaging force over 50 mm looked fine until the raw curve was plotted.
- A 15 deg result of 201 kPa against 205 measured looked like a success. It came from a tool 1.5 times too deep.
- I called the cohesive snow a miss, and posted it, before the runs with a halved cell. They turned it round. Vary the cell before giving a verdict.

## Not done

Cells below 1/3 mm (GPU memory). Fine cells for the speed series, the trench and the ski-wide tool. The old penetration test (43 N against 492 N) at good settings. Oblique cuts (attack 15 and 45 deg) need flow along the edge, which a slice cannot have. No sintered snow, no snow with a length scale, so the open question about depth (pressure
against depth, SPEC 4.2) is untouched. Isaac Sim and Isaac Lab were not installed; what is said about them comes from NVIDIA's documentation.
