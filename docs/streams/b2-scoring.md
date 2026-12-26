# b2-scoring: scores that mean what they say

26 December 2026. Rules and dates: [CRITERIA.md, section 8](../../validation/CRITERIA.md). No limit moved. Every change of scoring was committed there (182715e) before its new number was computed, and every result file keeps its old numbers under `history`.

## What changed, old beside new

Same estimators and same coach in both columns, so the difference is the scoring alone.

| Row | Limit | Was | Is | Why |
|---|---|---|---|---|
| `r6.null`, like runs that report no difference | ≥ 0.95 | 0.945 MISS | **0.89 MISS** | drawn runs, which never give a false cue, were pooled with real motion |
| `r6.speed_only`, false cues | ≤ 0.05 | 0.030 PASS | **0.06 MISS** | same |
| `r6.strap`, false cues | ≤ 0.05 | 0.065 MISS | **0.13 MISS** | same |
| `r6.brake_on_purpose`, criticised | ≤ 0.02 | 0.020 MISS | **0.04 MISS** | same |
| `r6.safety_wedge`, criticised | ≤ 0.02 | 0.005 PASS | 0.01 PASS | same. A coach that never speaks passes too |
| `r6.fault_recall`, worst fault | ≥ 0.8 | 0.00 MISS | 0.04 MISS | wedge days moved from a race hill (17°) to 6 to 11°, where the coach may speak. It hardly helps, so the test was only a small part of the miss |
| `r6.parallel_null` | ≤ 0.05 | 1 of 81, 0.012 WEAK | **0.042 WEAK** | only runs that could have triggered something count, and the wedge is really tested: a stem cue in 3 of 89 runs, a wedge found in 1 of 24 |
| `r5a.along_ski`, held out | ≤ 3 dB | 2.24 PASS | 2.24 **WEAK** | a line through two earlier runs of the same afternoon is 0.25 dB off, their average 0.17, one number 1.11 |
| `r5b.phone_skill`, held out | ≥ 0.5 | 0.729 PASS | 0.729 **WEAK** | a 12-line detector gets 0.59 on the same turns |
| `r5b.phone_skill`, seen | ≥ 0.5 | – | 0.749 WEAK | 14 turns that lie exactly on the 0.5 s limit are no longer decided by rounding |
| `r5b.turn_skill` | ≥ 0.8 | 0.808 PASS | **0.721 MISS** | the other half of the run counts too |

The two WEAK rows differ. Along the ski the guesses beat the simulator by about ten times, so the row supports nothing. For turns, ours is clearly better than the simple detector (0.73 against 0.59); what is weak is the limit, which was too easy.

Recall by fault on edited real motion, 50 days each: stem 56 %, uneven rhythm 42 %, flat inside ski 22 %, wedge 4 %.

**Rows inside a group** now say when a simple model passes them too. `python validation/status_table.py` prints this, the old numbers, and a count by kind. There is no total any more:

| Kind | pass | weak | miss | passes that a simple model gets too |
|---|---|---|---|---|
| held out | 2 | 5 | 7 | 2 |
| seen data | 12 | 10 | 7 | 4 |
| path only | 1 | 1 | – | – |
| verification | 33 | – | 17 | 1 |

The two held-out passes are the total energy loss of the giant slalom skier, which a point mass with tuned friction gets as well, and the work of outside helpers, which is zero by construction.

## Why some of these numbers were wrong

- `r6.parallel_null`: 39 of the 81 runs could not speak, because a finding needs three comparable runs (the second run of 36 giant slalom days, two of Hrasko, one of the boots). Now each run is asked: if the finding were plainly there, would the coach say so? Only those runs count.
  The coach may not mention a wedge on this hill, so a wedge that the analysis finds counts as false even when the coach keeps quiet.
- Of 144 parallel runs with a flat reference offered, only 24 got a verdict on the wedge. The analysis refuses the reference on one or both boots, or withholds the number. That is honest, but it means that a skier will rarely hear about a wedge.
- The edited real motion was called unseen. Constants of metrics and attitude had been chosen on it. The texts now say development data.

## The panel: one command for estimator and coach streams

```
python -W ignore -m edgehold.validate.saboteurs.panel                     drawn and edited runs, 534 days
python -W ignore -m edgehold.validate.saboteurs.panel --source edited --days 8 --band 0 --only stem      a quick look
```

It prints, per motion source and sensor grade, how often the right cue, a wrong cue or none came for four faults, and how often a cue came in five cases that must stay quiet. Beside it stands how far each fault got: number given, fault found, cue said, and why numbers were withheld.

534 days take 7 minutes on five cores of the cloud machine, once the job has a slot. During round 2 the queue took up to four hours.

## End to end over ten seeds

Estimators and coach as they were at the end of round 1, grade `band` (our guess of the Smart Band 10), commit 3a7d6fe. Full report: [validation/endtoend/report.md](../../validation/endtoend/report.md). Verification only.

| Edge travel, limit 4° | median error | 90 % below | worst | within |
|---|---|---|---|---|
| drawn | 1.9° | 5.5° | 10.8° | 50 of 60 |
| skidding, new | 2.8° | 5.2° | 6.8° | 46 of 59 |
| physics | 0.7° | 2.5° | 5.4° | 22 of 23 |
| measured, one instructor | 1.2° | 2.0° | 3.5° | 30 of 30 |
| true travel below 25° | 2.2° | 5.6° | 10.8° | **57 of 78** |
| 25 to 35° | 2.2° | 3.7° | 6.8° | 35 of 37 |
| above 35° | 1.1° | 2.5° | 5.4° | 56 of 57 |

| Boot lag, limit 0.06 s | median error | 90 % below | worst | within |
|---|---|---|---|---|
| drawn | 0.039 | 0.115 | 0.671 | 36 of 55 |
| skidding, new | 0.035 | 0.084 | 0.124 | 46 of 57 |
| physics | 0.004 | 0.006 | 0.006 | 3 of 3 |
| measured, one instructor | 0.023 | 0.041 | 0.057 | 30 of 30 |

Published before: seed 7 alone, 11 of 11 and 10 of 10. The drawn, physics and measured rows are the reviewer's ten seeds to the last run (102 of 113, 69 of 88 together), so nothing else changed.
For a skier who skids, about one edge travel in five is off by more than 4°, and one boot lag in five by more than 0.06 s. Turn time stays good: 174 of 179 within 0.3 s.

## A fresh source of faults: skiers D and E

Scored once, on 26 December 2026 at 15:31 UTC, with the final commits of b2-attitude (9f82d05), b2-metrics (8daf708) and b2-coach (eabeb2d) joined at bc54634. Protocol: CRITERIA.md section 8. Expectations, written before: [locklog/faults.md](../../validation/locklog/faults.md).
100 days per line, three runs a day, sensor grades g2 to g5, Red perturbation on. No crash.

| Fault edited into real runs of D and E | right cue | wrong cue | silent | number given | analysis found it | right with the band grade (25 days, not counted) |
|---|---|---|---|---|---|---|
| uneven rhythm | 46 % | 0 | 54 | 97 | 48 | 36 |
| stem | 42 % | 0 | 58 | 60 | 46 | 40 |
| wedge, gentle slope, flat reference | 33 % | 1 | 66 | 49 | 39 | 28 |
| flat inside ski | 31 % | 0 | 69 | 46 | 35 | 28 |

| No fault | false cue | limit | false sensor alarm |
|---|---|---|---|
| healthy | 0 of 100 | 5 % | 2 |
| only speed changed | 1 | 5 % | 3 |
| strap rolled −10 to +20° | 0 | 5 % | 6 |
| braking on purpose | 1 | 2 % | 6 |
| safety wedge | 0 | 2 % | 25 |

`r6.fresh_recall` 0.31, **MISS** (0.8). `r6.fresh_false` 0.01 and `r6.fresh_blame` 0.01, PASS, but a coach that never speaks passes both too. With 0 or 1 cue in 100 days the true rate can still be about 3 to 5 %.

**Where the faults are lost.** For a stem and a flat inside ski mostly before the coach: the number is withheld on 40 and 54 of 100 days, nearly always with "Not measured well in this kind of turn". The flat reference was refused on 42 of 100 wedge days; on the other 58 the wedge was named 57 % of the time.
Rhythm: 43 of 76 days with two boots, 3 of 24 with only one (runs D2 and D3, whose right leg the suit lost).

**A new weakness.** On 72 of 900 days the card or the report says that a sensor slipped, moved or sits on the wrong boot, though nothing of the kind happened: a quarter of the safety-wedge days. An alarm pauses advice, so it also hides cues.

D and E are seen data for everybody now. They cannot test the next version.

## Changes to shared scoring code

- `validate --seen SET` scores a set that has had its one opening again, as seen data, in `ID.seen.json`. It refuses a set that has not been opened.
- `api.reopened(SET)` does the same in code. `api.add_rivals()` adds simple models to a recorded row; its value stays and its verdict can only get worse.
- `endtoend` runs seeds 1 to 10 with a fourth source of skidding skiers; files are in one folder per seed.

## What this does not show

- Everything in rung 6 is our own sensor model. The faults are our edits on racing instructors, not faults of learners.
- Days made from the same six runs are not independent. 50 days per fault look like more evidence than they are.
- D and E are two people. Whatever they show, it says little about "skiers".
