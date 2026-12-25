# gs-lock: the one test on skiers D and E

**The simulated skier missed.** Frozen code 7de5097, scored once on 25 December 2026 on two giant slalom skiers it was never tuned on. Four of six rows miss, and the rows count as a group.
The lock is used up: D and E are development data from now on. Lock log, written before opening: `validation/locklog/gs.md`.

## Result

Core A on race snow, worse of the two skiers, same turns for real and simulated. No snow number was fitted.

| Row | limit | simulated skier | verdict | glide friction only | point mass, friction tuned on A to C | A to C before |
|---|---|---|---|---|---|---|
| total loss, error | <= 0.03 | .013 | pass | .101 | .013 | .011 |
| first half of the turn, error | <= 0.05 | .058 | **miss** | .161 | .060 | .071 |
| last quarter, error | <= 0.05 | .068 | **miss** | .012 | .114 | .057 |
| contrast, first half minus last quarter | >= 0.08 | .042 | **miss** | .000 | -.001 | .045 |
| helper work | <= 0.01 | .000 | pass | .000 | .000 | .000 |
| turns finished | >= 0.6 | .47 | **miss** | 1.00 | 1.00 | .75 |
| **group** | all | | **MISS** | miss | miss | miss |

The dumb models slide along the real path, so they finish every turn by construction.

| Snow loss by quarter | turns | total | 1st | 2nd | 3rd | 4th |
|---|---|---|---|---|---|---|
| D real | 7 of 15 | .153 | .221 | .161 | .116 | .023 |
| D simulated | | .146 | .118 | .148 | .116 | .091 |
| E real | 39 of 45 | .201 | .168 | .264 | .197 | .056 |
| E simulated | | .188 | .122 | .211 | .161 | .108 |

Same run, other snows and the simple edge law (errors for the worse skier; the headline was fixed beforehand and stays core A on race snow):

| | total | first half | last quarter | contrast | finished |
|---|---|---|---|---|---|
| `recreational`, core A | .014 | .047 | .068 | .054 | .64 |
| `race_052`, core A | .011 | .055 | .081 | .046 | .40 |
| `race_twin` (4 x hardness, 2 x strength), core A | .012 | .051 | .053 | .037 | .53 |
| `race`, simple edge law | .014 | .068 | .071 | .039 | .78 |

Every one of these misses as a group too. Run by run and with the drag-area band 0.2 to 0.5: `validation/results/r4b.detail.locked.md`.

## What it shows

- The fault seen on A to C is there on new skiers with the same sign and about the same size: the simulated skier loses too little at the start of the turn and too much at the end.
- It gets the split over the turn partly right. Its last quarter and contrast are better than the point mass, its first half is no better (.058 against .060).
- At most the direction of the snow force is supported. Its strength is untested: `race_twin` moves the total by .007.

## What it does not show

- **The total is not a success for the skier model.** A point mass with one friction number from A to C does equally well. The row passes; the group, which is what counts, does not.
- **Skier D is barely tested.** One run (n = 1), and all four of its pieces fall, so its numbers rest on 7 of 15 turns. A joint is at its limit in up to 35 % of the steps, against 9 to 11 % for E.
- **The body does not move like a human yet.** The trunk is twisted 44 to 58° (median) and 124 to 147° (95 %) away from the suit; boot edge is off by 11 to 24° RMS. 8 of 16 pieces fall on core A, 6 of 16 on the simple law.
- Nothing about beginners, soft snow, gentle carving or tails washing out. Two skiers prove little about skiers in general even when they pass.

## Core A numbers change with numba's cache

My first A to C run at the frozen commit did not give the published table. The own law was identical to the last bit, core A was not.

- Cause: core A is compiled with fast maths, so its last digits depend on whether numba compiled it in memory, loaded it from disk, or mixed both. The same piece fell at 2.404, 2.296 or 2.438 s.
  The skier amplifies a difference of 1e-13 to 10 cm within 1 to 8 s.
- With core A compiled once before the workers fork, all 48 race pieces of A to C are bit-identical to the published ones. The locked run used the same launch, decided and posted (#598) before opening.
- Size on A to C: total .011 or .015, contrast .045 or .054, turns finished .75 or .70, falls 9 or 13 of 24. That is two samples, so it is the least noise to assume, not an error bar.
  No verdict on a loss row changed. On D and E, no miss is close enough to its limit for noise of that size to undo the group miss.
- integrate-1 found the same independently and removes the fast maths for later rounds (#599).
- The scorer can leave helper work "not scored" when a turn ends within a few hundredths of a second of its piece: the check for undeclared force then sees the edge of its own filter (C1, 0.38 g). It did not happen here.

## Reproduce

The command is in the lock log. Do not run it as a test: a second scoring proves nothing new. `python -m edgehold validate --report` prints the recorded rows.
Runs for this page: two of A to C, one of D and E, and one short probe, all on the cloud machine.
