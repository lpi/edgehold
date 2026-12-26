# Newton and Isaac for this project: what they can and cannot do here

25 and 26 December 2026, stream b1-newton. Newton 1.9.0 on the shared RTX 3070 laptop GPU (8 GB, about 4 GB free).
**Nothing on this page sets a number in the ski simulator.**

> **Correction, 26 December.** The first public version said that Newton misses the snow cutting forces and only confirms our formula. That came from cells of 1 mm, which are too coarse.
> With finer cells the simplest snow lands within 10 % of the measurements. It has not settled yet, so this is neither a pass nor a miss. Table 1 has the details.

## Short answer

Keep our own contact law in the simulator. Newton runs on this computer and is a sound way to check pieces of our work. It is 6,000 to 46,000 times slower than real time for a strip of snow a few
millimetres wide, its answer still changes with the cell size at the finest cell that fits this GPU, and the one snow that comes close has no speed effect, which real snow has.

| Question | Answer | Evidence |
|---|---|---|
| Does Isaac Sim run here? | **Not supported.** It asks for an RTX 4080 with 16 GB | [NVIDIA's requirements, version 6.3](https://docs.isaacsim.omniverse.nvidia.com/6.3.0/installation/requirements.html). Not tried |
| Would Isaac do snow better than Newton? | **No, it is the same solver.** Isaac Lab and Isaac Sim both call Newton for snow, and Isaac Lab calls that part experimental | [Isaac Lab](https://isaac-sim.github.io/IsaacLab/v3.1.0/source/concepts/using_mpm.html), [Isaac Sim](https://docs.isaacsim.omniverse.nvidia.com/6.3.0/physics/mpm_simulation.html) |
| Can Newton simulate a whole slope of snow? | **No.** Even 1 mm cells are too coarse, and at 1 mm a strip 4 mm wide, 300 mm long and 30 mm deep is already 288,000 particles | our runs |
| Does it get snow cutting forces right? | **Not settled for simple cohesive snow** (within 10 % at fine cells, still changing). **No for the snow that comes with Newton** | table 1 |
| Does it explain why faster cutting needs more force? | **No.** Snow that is stronger wherever it shears faster gives about half the force or less | table 2 |
| Does it support our rule for the trench a ski leaves? | **Memory and release yes, sideways force after a shift no** | table 3 |
| Are our skier's joints and bodies right? | **Yes.** Newton's answer closes in on ours as its step shrinks | table 4 |

## 1. Cutting snow

[Tada and Kobayashi (2005)](https://doi.org/10.14845/jskisciences2003.3.11) pushed steel edges through pressed snow and measured the force. For each snow and each cell size we fitted **one** strength
to their 90° edge at 3 m/s and predicted the others, with the paper's 40 mm deep cutter. Our limit, written before the runs, was 20 %.

| Force against travel | Measured | One-line law | Cohesive snow, 1 mm cells | 0.5 mm | 1/3 mm |
|---|---|---|---|---|---|
| 45° edge | 145 kPa | 120 (−18 %) | 108 (−25 %) | 128 (−12 %) | 137 (−5 %) |
| 15° edge | 205 kPa | 155 (−25 %) | 146 (−29 %) | 188 (−8 %) | 214 (+4 %) |
| Strength needed at 90° | | | 11.4 kPa | 16.3 | 19 |

![Predicted force against cell size](results/cells.png)

- **Verdict: within 20 % at the two finer cells, not converged.** From 0.5 to 1/3 mm the 15° force still grew by 13 %; our rule allowed 10 %. The curve has just crossed the measured value and is still
  rising, so finer cells could overshoot. They do not fit on this GPU.
- The table is for one small block (150 × 20 mm). A larger block (200 × 30 mm) gives −8 % and −6 % with 0.5 mm cells.
- **The snow that comes with Newton misses.** Under the 15° edge the whole bed breaks into blocks and the force falls to 20 to 60 kPa, with both 1 and 0.5 mm cells. In the experiment the cut surface was
  smooth. At 45° it gives 104 kPa with 1 mm cells and 186 with 0.5 mm, so that value means nothing yet.
- The direction of the force is within 10° of the measurement in every run, which passes, but the one-line law gets most of that from geometry alone.
- With 1 mm cells and a base 62 mm wide like a ski, snow slowly jams under the *whole* base at 15° after about 100 mm of sliding sideways, not only under the strip near the edge. Our law has no such
  pile-up. No measurement here says whether real skis do this.

![Force against cutting distance, 1 mm cells](results/force_distance.png)

Above: force against distance, 1 mm cells. Below: the snow at the end of those cuts.

![Shape of the snow](results/shapes.png)

## 2. Snow that gets stronger with speed

Measured force roughly doubles from 1 to 5 m/s. We gave Newton's snow a strength that grows with the rate of shearing, with the same power (0.47) as in our law.

![Error of six predictions, 1 mm cells](results/rate_points.png)

**Verdict: miss, and finer cells do not help.** The middle error of the six predictions is 48 %, against 19 % for the one-line law. At 3 m/s, 0.5 mm cells give −49 % at 45° and −72 % at 15°, against
−44 % and −70 % with 1 mm. The slow parts of the snow turn weak, and the whole bed flows like paste (lowest pictures above).
**So the 0.47 describes the whole cut, not the snow at each point.** Keep it as it is in our law, tied to the cutting speed.

## 3. The trench rule

We pressed a 45° edge 4 mm into the snow, lifted it, moved it and pressed again. Our rule says the snow remembers how deep it was pressed and never pulls.

| Check | Our rule | Limit | Newton, cohesive snow | Newton's own snow |
|---|---|---|---|---|
| Lowest force | 0 | no pull | 0, pass | 0, pass |
| Lift needed to let go | a few 0.01 mm | 0.5 mm | 0.05 mm, pass | 0.09 mm, pass |
| Work of pressing the same place again | 0.1 % | 10 % | 3 to 4 %, pass | 10 to 13 %, **miss** |
| Force on going deeper than before | same as fresh | within 20 % | 1.00 of fresh, pass | 0.99 to 1.05, pass |
| Moved clear of the trench, 12 mm | same as fresh | within 20 % | 0.90 to 0.92, pass | 0.67 to 0.69, **miss** |
| Same place: force back at the old depth, average from 3.9 mm | 100 % | 80 % | 48 to 59 %, **miss** (99 % at 4.0 mm) | 77 to 85 %, not settled |
| Moved 2 mm: sideways / upward force | 1.0 | above 0.5 | 0.40 to 0.43, **miss** | 0.06 to 0.12, **miss** |
| Moved 2 mm: depth of first contact | 2.0 mm | none set | 1.93 mm | 1.86 to 1.90 mm |

![Trench cycle](results/trench.png)

- **What holds in both snows:** the trench is remembered, nothing pulls, the edge lets go at once, and going deeper continues where fresh snow would be.
- **What does not:** after a 2 mm shift the side of the ski finds support sooner than our rule says, so the push is less sideways. Newton's own snow also cracks beyond the trench, which weakens
  the snow 12 mm away; our rule treats that snow as fresh.
- The first miss of the cohesive snow is elastic recovery of 0.2 mm, which depends on a stiffness we chose.

## 4. Joints and bodies

| Check at 832 steps/s | Result | Limit 1 % |
|---|---|---|
| Pendulums with 1, 2 and 5 links, and one 90° swing | frequencies within 0.12 % | pass |
| Boot, cuff and shank chain, dampers off | within 0.05 % | pass |
| Same chain, dampers on | light damping 0.1 to 2 %, heavy damping 4 to 9 % off; halves with every halving of the step | **miss** |
| Our skier (trunk, two boots, legs) in the air, 5 starts, against b1-skier-sim | 0.5 to 5.4 % apart at 832, 0.03 to 0.6 % at 13,312 steps/s | **miss** at 832 in 4 of 5 |

Newton treats dampers with a simple first-order step. Our own solver at 832 steps/s is within 0.6 % of its own fine answer, so **ours is the better one to use**, and Newton has confirmed its equations.
This checks the mechanics, not whether the legs behave like a skier's.

## What went wrong before, and here

- The earlier Newton result (43 N where 492 N was measured) cannot be used either way. It started from snow with zero strength, and it used Newton's default settings, which fail a simple test with an
  exact answer: an elastic column comes out at 0.4 to 0.8 of its true stiffness in most set-ups. We did not repeat that test here.
  Settings that pass exist (contact carried by particles, strain linear in each cell, 0.05 ms steps): column 0.97 to 0.99, flat punch 1.08 to 1.13 of the exact value.
  **Anyone using Newton's or Isaac's snow for forces should run that test first.** The solver is stable and looks right when it is wrong.
- The earlier finding that force keeps growing as snow piles up at 45° does not hold at those settings.
- **Our own first verdict was wrong**, because the runs that test the cell size were cut off before the page was published. A test with the cell halved belongs before the verdict, not after.
- I voided 22 of my own runs: a start-up shock (8), a time step that failed the test above (6), and a shortcut that let the snow slide away (8). They are kept in `results/` and explained in
  [LIMITS.md](LIMITS.md).

## How far to trust this

- Another random filling or half the time step moves the cohesive forces by less than 2 %, and those of the speed-dependent snow by up to 11 %. Twice the stiffness: 3 %. No friction on the tool: −11 %.
  **The cell size matters far more than all of these.** For Newton's own snow, a second random filling and half the time step both stay within about 1 % at 45°, and with the second filling the bed collapses the same way at 15°.
- The trench test (table 3) was run with 1 mm cells only. Treat its passes as support for the idea, not as numbers.
- One snow, one laboratory, forces read by eye from small figures (about ±4 kPa). Tool friction 0.1 is assumed. We knew the measurements beforehand, so nothing here is a blind test.
- Limits were amended while the work ran, each time dated and with the reason, in LIMITS.md. The fine-cell tests and their rules were written before those runs.

## Run it again

    cd newton && uv sync && cd ..
    newton/.venv/bin/python -m pytest -q newton/test_smoke.py          # CPU, about a minute
    newton/.venv/bin/python newton/joints.py                           # CPU
    heavy --gpu newton/.venv/bin/python newton/suite.py gate m1 m2 face rate trench vary cell third others vary2     # repeat until exit code 0
    newton/.venv/bin/python newton/score.py; newton/.venv/bin/python newton/plot.py
