# Newton and Isaac for this project: what they can and cannot do here

25 December 2026, stream b1-newton. Newton 1.9.0 on the shared RTX 3070 laptop GPU (8 GB, about 3 GB free).
**Nothing on this page sets a number in the ski simulator.**

## Short answer

Keep our own contact law in the simulator. Newton runs on this computer and is a sound way to check pieces of our work. It does not predict snow forces better than
our one-line formula, and it is about 6,000 times slower than real time (0.3 s of computing for a step of 0.05 ms, `results/M1_45.json`) on a patch of snow the size of a hand.

| Question | Answer | Evidence |
|---|---|---|
| Does Isaac Sim run here? | **Not supported.** It asks for an RTX 4080 with 16 GB | [NVIDIA's requirements, version 6.3](https://docs.isaacsim.omniverse.nvidia.com/6.3.0/installation/requirements.html). Not tried |
| Would Isaac do snow better than Newton? | **No, it is the same solver.** Isaac Lab and Isaac Sim both call Newton for snow, and Isaac Lab calls that part experimental | [Isaac Lab](https://isaac-sim.github.io/IsaacLab/v3.1.0/source/concepts/using_mpm.html), [Isaac Sim](https://docs.isaacsim.omniverse.nvidia.com/6.3.0/physics/mpm_simulation.html) |
| Can Newton simulate a whole slope of snow? | **No.** We need cells of 1 mm or less. At 1 mm, a strip 4 mm wide, 300 mm long and 30 mm deep is already 288,000 particles | our runs |
| Does Newton get snow cutting forces right? | **No.** Both snow types miss at 45° and 15° | table 1 |
| Does it do better if snow gets stronger with speed? | **No, much worse** | table 2 |
| Does it support our rule for the trench a ski leaves? | **Mostly yes** | table 3 |
| Are our skier's joints and bodies right? | **Yes.** Newton's answer closes in on ours as its step shrinks | table 4 |

## 1. Cutting snow

[Tada and Kobayashi (2005)](https://doi.org/10.14845/jskisciences2003.3.11) pushed steel edges through pressed snow and measured the force. We fitted **one** strength to their 90° edge at 3 m/s
and predicted the others. Our limit, written before the runs, was 20 %.

| Force against travel | Measured | Newton, cohesive snow | Newton's own snow | One-line law, fitted the same way |
|---|---|---|---|---|
| 45° edge | 145 kPa | 109 (−25 %) | 104 (−29 %) | 120 (−18 %) |
| 15° edge, 40 mm cutter as in the paper | 205 kPa | 143 (−30 %) | 47 (−77 %) | 155 (−25 %) |
| 15° edge, 62 mm base like a ski | none | 175, still rising to 201 | 47 | 155 |

![Force against cutting distance](results/force_distance.png)

- **Verdict: miss, for both snows.** The direction of the force is within 9° of the measurement, which passes.
- Newton's own snow, the example that comes with it, breaks the whole bed into blocks under the 15° edge. In the experiment the cut surface was smooth.
- For cohesive snow, the ratio between edge angles comes out within 10 % of the formula in our law. So Newton confirms that piece of theory. It does not explain why real snow pushes back harder still.
- **Worth knowing for skiing:** at 15° the snow slowly jams under the *whole* base after the ski has slid sideways about 100 mm, not only under the strip near the edge. Our law has no such pile-up.
  No measurement here says whether real skis do this.

![Shape of the snow](results/shapes.png)

## 2. Snow that gets stronger with speed

Measured force roughly doubles from 1 to 5 m/s. We gave Newton's snow a strength that grows with the rate of shearing, with the same power (0.47) as in our law.

![Error of six predictions](results/rate_points.png)

Half of the six predictions are more than 46 % off; the one-line law's middle error is 19 %. The slow parts of the snow turn weak, and the whole bed flows like paste (lowest pictures above).
**So the 0.47 describes the whole cut, not the snow at each point.** Keep it as it is in our law, tied to the cutting speed.

## 3. The trench rule

We pressed a 45° edge 4 mm into the snow, lifted it, moved it and pressed again. Our rule says the snow remembers how deep it was pressed and never pulls.

| Check | Our rule | Newton, cohesive snow | Limit | |
|---|---|---|---|---|
| Lowest force | 0 | 0 | no pull | pass |
| Lift needed to let go | a few 0.01 mm | 0.05 mm | 0.5 mm | pass |
| Work of pressing the same place again | 0.1 % | 3 to 4 % | 10 % | pass |
| Force on going deeper than before | same as fresh | 1.00 of fresh | within 20 % | pass |
| Moved clear of the trench | same as fresh | 0.90 to 0.92 | within 20 % | pass |
| Same place: force back at the old depth | 100 % | 99 to 100 % at 4.0 mm, 48 to 59 % averaged from 3.9 mm | 80 %, averaged | **miss** |
| Moved 2 mm: first contact | at 2.0 mm depth | at 1.93 mm | none set | |
| Moved 2 mm: sideways / upward force | 1.0 | 0.40 to 0.43 | above 0.5 | **miss** |

![Trench cycle](results/trench.png)

The first miss is elastic recovery of 0.2 mm, which depends on a stiffness we chose. The second is real: the side of the ski finds support sooner than our rule says.
TRENCHM2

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

- The earlier Newton result (43 N where 492 N was measured) came from Newton's default settings. They fail a simple test with an exact answer: an elastic column comes out at 0.4 to 0.8 of its true stiffness.
  Settings that pass exist (contact carried by particles, strain linear in each cell, 0.05 ms steps): column 0.97 to 0.99, flat punch 1.08 to 1.13.
  **Anyone using Newton's or Isaac's snow for forces should run that test first.** The solver is stable and looks right when it is wrong.
- The earlier finding that force keeps growing as snow piles up at 45° does not hold at those settings.
- I voided 30 or so of my own runs: a start-up shock, a step that failed the gate, and a shortcut that let the snow slide away. They are kept in `results/` and explained in [LIMITS.md](LIMITS.md).

## How far to trust this

- Repeats of the cohesive snow, short runs: another random filling moves the force from 105.7 to 104.0 kPa at 45° and from 104.9 to 105.0 kPa at 15°; half the time step gives 104.0 at 45°. Snow that gets stronger with speed is less steady: 58 and 62 kPa at 45°.
  (`PH_kPa` in `results/M1_45_near`, `_seed2`, `_short`, `M1_15_near`, `_seed2`, `M1R_45_seed2`, `_short`.)
- One snow, one laboratory, forces read by eye from small figures (about ±4 kPa). Tool friction 0.1 is assumed.
- Two of the limits were amended after seeing some 90° fitting runs, and the cutter length after seeing 15° runs. Each change is dated in LIMITS.md. No verdict changed sign because of it.

## Run it again

    cd newton && uv sync && cd ..
    newton/.venv/bin/python -m pytest -q newton/test_smoke.py          # CPU, about a minute
    newton/.venv/bin/python newton/joints.py                           # CPU
    heavy --gpu newton/.venv/bin/python newton/suite.py gate m1 m2 face rate trench vary vary2     # repeat until exit code 0
    newton/.venv/bin/python newton/score.py; newton/.venv/bin/python newton/plot.py
