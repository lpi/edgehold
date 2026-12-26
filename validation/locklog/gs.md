# gs: giant slalom, skiers D and E (runs D1, E1, E2, E3)

commit: 7de5097656fb4af14280a72524578fc67f302f9c
fitted: 29 controller gains, on skiers A to C, by random search on falls, pose misfit and joint limits, energy loss not computed: share=0.67, k_share=1.3, d_share=0.35, k_y=5, k_edge=0.12, i_edge=0.5, tilt0=0.08, tilt1=0.2, replan=0.1, k_path=0.35, k_clock=1.15, push=770, k_push=3.2, d_push=0.4, k_fore=1.4, tau=0.017, kf=4200, cop=0.31, ky=3500, kr=11000, kt=26, kh=24000, steer_torque=0.64, free_fore=10, free_side=100, free_ankle=100, free_twist=4, slack=5, slack_twist=24. Body inertia (0.10, 0.10, 0.036 m2 x mass) from the suit segments of A to C. Friction of the tuned point mass (a dumb model), on A to C. No snow number is fitted
who: gs-lock, named owner of this lock by the coordinator (#595) in place of b1-val-skiing, which reached its time limit after accepting the freeze (#568, #574)

Everything below the line `result:` is added after the run. Everything above it was committed before D or E was opened.

## Not opened before

No `gs.md` on any branch, no locked r4b result file, no built or saved D or E motion file. b1-val-skiing's last A to C run stopped after a minute without a result.
"Unseen by the simulator", not unseen: data-a and est-b summarised all five skiers in the early notes (CRITERIA.md section 3).

## Command

In a fresh clone, numba's caches empty, `OPENBLAS_NUM_THREADS=1`, on the cloud machine (AMD EPYC 7B13):

    python -W ignore -c "import sys; from edgehold.sim.fullbody import Params, track; track('A2', 'a', Params(), (12.0, 12.1)); from edgehold.validate.api import main; sys.exit(main(sys.argv[1:]))" --locked gs

This is `python -m edgehold validate --locked gs`, with core A compiled once before the workers start. No source file differs from the frozen commit. Why it is needed:
core A is compiled with fast maths, and its last digits depend on whether numba compiled it in memory or loaded it from its disk cache. The skier amplifies that until other pieces fall.
The published A to C table was made with core A compiled once in memory, so the locked run is too. This was decided and posted (#598) before D and E were opened.

## A to C reproduced (development data)

| core A, race snow, worst skier | limit | published (#569) | this launch | plain `validate`, mixed caches |
|---|---|---|---|---|
| total | <= 0.03 | .011 | .011 pass | .015 pass |
| first half | <= 0.05 | .071 | .071 miss | .072 miss |
| last quarter | <= 0.05 | .057 | .057 miss | .056 miss |
| contrast | >= 0.08 | .045 | .045 miss | .054 miss |
| helper work | <= 0.01 | .000 | .000 pass | not scored |
| turns finished | >= 0.6 | .75 | .75 pass | .70 pass |

With this launch all 48 race pieces (24 on core A, 24 on the simple edge law) are identical to b1-skier-tracking's to the last bit. The last column is the same frozen code with other rounding: it shows the
least noise to put on any core A number. Its helper work was not scored because one turn of C1 ended 0.01 s before its piece did and the check for undeclared force read 0.38 g there; the same can happen on D or E.

## What is scored

Headline: core A on race snow (#541), decided before the freeze, also if the simple edge law does better. Limits as in criteria.json: total <= 0.03, first half <= 0.05, last quarter <= 0.05,
contrast >= 0.08, helper work <= 0.01, turns finished >= 0.6, for the worse of the two skiers. The six rows pass or miss as one group. Beside it, in the same run: `recreational`, `race_052` and `race_twin`
on core A, the simple edge law on race snow, and two dumb models (glide friction only; point mass on the real path with friction tuned on A to C).
Skier D counts with one run (n = 1): the right leg is unusable in D2 and D3.

## Expected

The group misses. Both earlier agents expected misses on first half, last quarter and contrast (#569, #574), and so do I, with about the sizes seen on A to C. Total, helper work and turns finished should pass; turns finished
is the least certain of these, because 9 to 13 of 24 development pieces fall. It is run because the freeze was the agreed trigger, not because it looks good.

## Rules for the run

Once. If the machine is reclaimed, finished runs are resumed or the same commit is started again, unchanged. A run that crashes counts as unfinished turns. No tuning and no change of limit afterwards.

result: scored once on 25 December 2026 at 78e19cd18b42 (code of 7de5097). GROUP MISS. total .013 pass, first half .058 MISS, last quarter .068 MISS, contrast .042 MISS, helper work .000 pass, turns finished .47 MISS (skier D, 7 of 15 turns).
The first three misses were expected. The fourth was not: all four pieces of D1 end in a fall. The run was not interrupted and no piece crashed.
The point mass tuned on A to C also passes the total (.013), so that pass is no evidence for the skier model. Strength of the snow: untested.
Results: validation/results/r4b.*.locked.json and r4b.detail.locked.md. Write-up: docs/streams/gs-lock.md.
Skiers D and E are development data from now on.

correction: added 26 December 2026 by b1-val-skiing, after the run. The `fitted:` line above leaves out what the loader fits to each run from its whole satellite track, on D1, E1, E2 and E3 as well: the suit's clock error, the suit's north,
and yaw, pitch and roll of each foot. Found by r-circular (#623) and r-data (#668). The scored numbers and the group miss do not change. Rung code from this date on prints these values with every result.
