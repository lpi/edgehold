# b1-skier-tracking: a simulated body that skis like a real one

A body with weight, two legs and limited joints follows the boot attitude that a motion suit measured on real instructors in giant slalom.
Its path, turn shape, speed and falls come out of the physics. So the energy it loses to the snow is a prediction, and rung `r4b` compares it with
what the real skiers lost. This page is about skiers A, B and C, the development skiers. Skiers D and E were never opened here.

## Result

**The rung is a MISS on the development skiers.** The total fits, the split over the turn does not.
Errors are for the worst of the three skiers, over the same turns for real and simulated. Nothing about the snow was fitted.

| | limit | core A | own edge law |
|---|---|---|---|
| total loss, error | 0.03 | 0.011 pass | 0.018 pass |
| first half of the turn, error | 0.05 | **0.071 miss** | **0.080 miss** |
| last quarter, error | 0.05 | **0.057 miss** | **0.067 miss** |
| contrast, first half minus last quarter | at least 0.08 | **0.045 miss** | **0.043 miss** |
| helper work | 0.01 | 0.000 pass | 0.000 pass |
| turns finished, worst skier | 0.60 | 0.75 pass | 0.86 pass |
| peak load, error | 0.25 g | 0.16 g pass | 0.19 g pass |
| force tilt, error | 6° | 2.9° pass | 1.9° pass |
| pieces without a fall | none | 15 of 24 | 20 of 24 |

Snow loss by quarter, core A against real: A .126 .173 .141 .105 against .235 .206 .137 .048; B .170 .170 .138 .109 against .240 .203 .169 .051;
C .160 .170 .122 .100 against .228 .192 .111 .078.

![Loss by quarter](b1-skier-tracking/loss.png)

Core A used the gains found with the own law. Core A and the own law share the force direction, so their agreement is verification, not validation.

**Known fault: the trunk twists too far.** In a skid the snow's push runs through the body's centre, so nothing outside stops the trunk from turning about the leg line. In an
earlier version it spun round several times, which I found only when I checked joint torques; the no-fall figures posted from that version are withdrawn. Now the legs work
against it, but the trunk is still 37° (median) and up to 120° (95 %) away from the suit's attitude, more than hips allow. The loss errors are the same in the 4 pieces
where it stays below 70° (first half -.057, last quarter +.048) as in the 18 where it does not (-.061, +.050). That is a small sample.

A simpler model without a trunk, a point mass on massless legs whose balance is solved with foresight (`plan.py` on its own), does better on the split and a little worse on the total:
total .021, first half .062 (miss), last quarter .038, contrast .079 (just a miss), 98 % of turns matched. It cannot fall and has no joint limits.

![One run followed](b1-skier-tracking/follow_B1.png)

## What the skier is told, and what comes out

| Given | From |
|---|---|
| slope, body mass, height, start position and start velocity | satellite track (the start only) |
| heading and edge of both boots, height of the body over the feet, stance, attitude of the pelvis, knee geometry | motion suit |
| snow `race`, friction 0.054, drag area 0.31 m² | fixed by the criteria, not fitted |

Everything else is a result: path, speed, lean, load, slip, falls. The measured path is not used after the first instant.
Turn timing is **mostly** given, because the boots roll when the suit says so. The skier may play the pose up to 40 % slower or faster when the body is late or early.

Runs are cut into pieces of four turns. Each piece starts about one turn before its first counted turn. A short last piece shares turns with the one before it.

## How it works

1. **Body** (`body.py`, `reduced.py`). One trunk with inertia, two boots, two skis. Legs push, and joints twist and bend, always in equal and opposite pairs. Only
   gravity, air and snow act from outside. Body, legs and both skis are solved together with TR-BDF2 (SPEC 4.5).
2. **Plan** (`plan.py`). The skier works out where to stand. The boots' attitude decides how hard the snow can push sideways. The body has to stand where that push
   passes through it. When the push changes side, the feet run under the body at about 1.4 m/s, which changes the slip of the skis. The plan solves both together and is
   renewed every 0.2 s from the present speed and direction. It uses the suit and a rule of thumb for the snow, never the measured path.
3. **Control** (`_control` in `reduced.py`). Steer the skis under the body, let them slide by flattening the edge a little, shift load between the feet, push harder when leaning too far in.
4. **Snow**. Core A (`sim/core_a`) or `edgelaw.py`, a simple law of our own without a trench, written before core A existed. It is not a second opinion on the snow: it uses the same force direction.

Two things made the difference. A body that only copied the suit's lean fell in most pieces, because that lean is 5 to 7° smaller than the force of the real path needs.
And the plan has to be renewed from the present speed: with a plan made once, the lean no longer fits after a few seconds.

**No helper force.** Helper work is not declared zero, it is measured: mass times acceleration of all parts, minus gravity, air and snow, times the velocity.

## How gains were chosen

By a random search on nine pieces of skiers A to C. It counted falls, boots off the suit, trunk off the suit and joints at their limits. It did not compute the energy loss.
I have seen the loss in later tables. One earlier setting came closer (.048 first half, .050 last quarter, .072 contrast); it was not taken, because it fell more often and its trunk was spinning.
The 29 gains are the defaults of `Params`.

## What the result depends on

Own edge law, skiers A to C, all 24 pieces per row. **This table was made before the trunk was held**, with the earlier gains (base row). It shows how much things move, not the final level.
Errors are for the worst skier.

| Change | total | first half | last quarter | contrast | turns finished |
|---|---|---|---|---|---|
| none | .008 | .061 | .058 | .060 | .98 |
| snow `recreational` / `race_052` / `race_twin` | .013 / .010 / .012 | .064 / .066 / .061 | .057 / .061 / .058 | .061 / .056 / .063 | .91 / .96 / .93 |
| friction only, no force tilt while cutting | .011 | .046 | .038 | .090 | .80 |
| drag area 0.2 / 0.5 m² | .017 / .001 | .072 / .050 | .055 / .067 | .065 / .057 | .96 / .93 |
| half the time step | .011 | .065 | .057 | .056 | .98 |
| whole suit turned +5° / -5° | .015 / .010 | .067 / .061 | .062 / .053 | .053 / .064 | .96 / .82 |
| suit read 50 ms later / earlier | .008 / .012 | .070 / .066 | .063 / .054 | .048 / .063 | .98 / .84 |
| left edge +5°, right -5° / the reverse | .014 / .011 | .066 / .058 | .053 / .071 | .056 / .060 | .93 / .84 |
| both edges +5° / left only | .008 / .011 | .063 / .065 | .078 / .060 | .045 / .060 | .82 / .93 |
| headings +5° and -5° / left only | .011 / .011 | .070 / .071 | .075 / .066 | .043 / .050 | .73 / .93 |
| all edges 10 % smaller / larger | .003 / .020 | .067 / .062 | .096 / .049 | .019 / .061 | .98 / .75 |
| outside ski carries 60 / 80 % | .012 / .011 | .077 / .055 | .051 / .062 | .051 / .065 | .82 / .93 |

With the final gains, `race_twin` moves the total by .001 and half the time step by .001 at most.

- **Snow strength is untested.** Four times the hardness and twice the strength move the total by .005 or less. Only the direction of the snow force is tested.
- **The total is solid, the split over the turn is not.** Errors of 5° or 50 ms in the suit move the total by .013 at most, and single quarters by up to .04.
- **The loss comes too late in the turn**, in the simulation and in a direct check without any simulation: the measured path, force and ski heading, put into the
  force law, lose .12 too little in the first quarter for skier A and .10 for C, and 0.02 too little for B (post #455). b1-val-skiing found the same from the data side (#456).
  Either the suit's boot heading is wrong while the skis swing round, or something brakes along the ski at the start of a turn that our law lacks.
- **Force tilt while cutting.** With friction only, all loss rows come inside their limits, but 11 of 24 pieces fall. This was seen after the fact and is not used.

## Joints

SPEC 4.7 limits the lumped joints of the reduced body: hip 4.0, knee 3.5, ankle 2.5 N·m/kg (assumed values). `segments.py` then works out what a body made of real segments
would need for the same run (hip, knee, ankle; masses of de Leva 1996).

| own edge law | ankle | knee | hip | steps above a limit |
|---|---|---|---|---|
| SPEC limit, N·m/kg | 2.5 | 3.5 | 4.0 | |
| reduced body, share of steps at a limit | | | | 13 % (A), 6 % (B), 9 % (C) |
| segments, usual peak (99 % of a piece, median) A / B / C | 2.8 / 2.6 / 2.6 | 3.3 / 2.8 / 3.4 | 4.7 / 4.1 / 3.6 | |
| segments, share of steps above the limit A / B / C | 9 / 4 / 4 % | 2 / 1 / 3 % | 6 / 2 / 2 % | |

The typical torque of the busier leg is 1.0 to 1.2 at the ankle, 1.2 to 1.3 at the knee and 1.4 to 1.9 at the hip. The worst single pieces reach 6.9 (knee) and 9.1 (hip), which no leg can do.
On core A, 8 % of steps have a lumped joint at its limit.


The segments do not act back on the run. **A full segment model that is simulated forwards was not built.** The segment table was read from an open copy
(github.com/BMClab/BMC, `data/BSPmale_ZdeLeva.txt`). I could not open the paper itself, so the page is not checked.

## Faults found in the suit data

- After the known 90° turn the suit is still 1 to 14° off the track in heading, one constant per run. Two foot sensors (A3 left, C1 right) sit 33 and 43° twisted.
  b1-val-skiing found the same independently, and `edgehold.data.gs` repairs it.
- One foot of C1 is placed 0.23 m further forward than the other. Left and right turns alternate, so I take the average lead out.

## Use

```python
from edgehold.sim.fullbody import pieces, track, Params
pieces("A1", snow="race", core="a")   # list of Motion, for rung r4b
motion, report = track("A1", core="own", params=Params(), window=(8.5, 18.4))
```

`python -m edgehold validate r4b` scores A to C. The locked run is `python -m edgehold validate --locked gs`, once, by b1-val-skiing.

## Limits

- Five good skiers on one race course. Nothing here is about beginners, soft snow or carving with little edge.
- The controller has little margin. On boots drawn by hand it falls after 2 to 3 s, and 9 of 24 real pieces end in a fall on core A.
- The slope is a plane under each piece; the course curves by a few degrees over 30 s.
- The body's height is taken from the suit, smoothed at 2.5 Hz. The outside ski is meant to carry 67 % of the load; nobody measured it.
- In mid-turn the simulated edge is 4° (core A) to 7° (own law) smaller than the suit's.
