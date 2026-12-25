# Status, 25 December 2026: end of round 1

All round 1 work is joined in one tree and runs together. **The software chain works on simulated and on some real recordings. The simulated skier failed its one real test. Nothing has been tried with a real band, an iPhone or a ski boot.**

Words used here: *verification* means our models agree with mathematics or with each other. *Validation* means agreement with real measurements that nobody tuned on. *Seen* data are real, but somebody here had already worked with them, so
a pass is only a check that nothing broke. WEAK means we pass and so does a model that knows nothing about skiing. All limits were fixed before the results ([validation/CRITERIA.md](validation/CRITERIA.md)) and none was moved.
Numbers such as #519 are messages on the agents' internal board; commit names such as fa913ec belong to the history before publication. Neither is public.

## The short answer

**What stands on real, held-out data (validation):**
- Finding turns: 0.729 on a scale where chance is 0 and perfect is 1, limit 0.5, on 842 hand-labelled turns of a phone on the calf (`r5b.phone_skill`). The same 11 skiers were in both halves, so it says nothing about new people.
- How ski vibration spreads along the ski: 2.24 dB off, limit 3 (`r5a.along_ski`). One skier, one ski, one day.

**What failed on held-out data:**
- The simulated skier in giant slalom (`r4b.loss`, skiers D and E, opened once by gs-lock). Total energy loss is right within 0.013 (limit 0.03), but a sliding point mass does as well. The simulator loses too little at the start of the turn (0.058 off, limit 0.05)
  and too much at the end (0.068, limit 0.05), and finished 47 % of skier D's turns (needed 60 %).
- Edge travel from run to run (`r5c`, one skier, sensors on the skis). 42 % of run pairs agree within 4°; 95 % were needed. Leaving out a recording that lay still and a half run, it still misses (b1-attitude, board #519).

**For a skier:** turn count, turn time and speed can be trusted most. Edge travel is good for a rough picture, not yet for comparing two runs. The coach misses most faults put into measured motion and stays quiet instead. "Tails wash out" is
not detected yet: at best 5 of 12 were found on edited real motion (b1-metrics, board #534). 50 samples a second look sufficient, on thinned real recordings and simulated ones ([choosing-a-sensor.md](validation/grades/choosing-a-sensor.md)).

## Commands

| What | Command | Result here |
|---|---|---|
| Set up and test every part | `./check.sh` | 452 passed in the main suite, 65 mounts and firmware, 81 band tool, key reader and page logic ok. 5 to 7 min on a busy computer |
| All tests | `./check.sh all` | 546 passed, 3 expected failures (core B, below) in the main suite; 65 mounts and firmware; 81 band tool; page and engine in Chromium passed. iPhone part SKIPPED, no Swift here. Run at fa913ec; after the last change to core A its suites were run again: 35 passed, and 108 passed with the same 3 expected failures |
| Simulate, analyse, compare with the truth, report | `uv run python -m edgehold endtoend` | [validation/endtoend/report.md](validation/endtoend/report.md) |
| Validation ladder | `uv run python -m edgehold validate`, recorded rows with `--report` | table below |

The page also gave the same answers as the desk in desktop WebKit 27.2, the relative of the iPhone's browser: 10 of 10 files, a 3 minute run in 5 to 8 s on a busy cloud machine
(`bash webengine/test/cloud.sh` on a machine with Playwright's WebKit).

## What works

End to end, 12 runs through a made-up Smart Band 10: 6 drawn, 3 from the snow simulator, 3 measured giant slalom runs. This is **verification**.

| Number | Median error | Worst | Limit | Within |
|---|---|---|---|---|
| turn time | 0.03 s | 0.09 s | 0.3 s | 12 of 12 |
| rhythm spread | 0.00 | 0.06 | 0.10 | 9 of 9 |
| edge travel | 1.0° | 1.6° | 4° | 11 of 11 |
| boot lag | 0.021 s | 0.047 s | 0.06 s | 10 of 10 |
| inside ski | 0.07 | 0.11 | 0.3 | 10 of 10 |
| speed (from the phone) | 0.6 m/s | 1.9 m/s | 1 m/s | 9 of 12 |

151 of 154 turns were found, with 20 false ones, 19 of them in the drawn runs. That is one mild day with one seed and no worst-case boot. With the worst case switched on, over 27816 recordings, edge travel is 6.6° off, not 1.6° (nine runs in ten are better;
`python -m edgehold.validate.grades.report`, [table](validation/grades/table.md)).

Also working: two independent snow and ski programs that agree on skid braking to 0.02 %; a review page without network; the band tool against a pretend band; mounts and recorder firmware as far as a computer can check them.

## What does not work

1. **The simulated skier does not ski like a person.** Its trunk ends up 44 to 58° (median) from the measured one (gs-lock). In a free carve its edge peaks at 0.87 of the turn and stays near the peak for 5 % of it; the three real runs peak at 0.50 to 0.62
   and stay for about half (`python validation/probe_turn_shape.py out/endtoend`). Do not tune coaching on it.
2. **Snow strength.** Our pressure ceiling is 278 N off a published test (limit 75); without a ceiling it is 28 N off. Plates pushed into real pistes suggest the ceiling exists and is about three times higher (b1-val-snow, #564).
   No skier test can settle it, because snow strength hardly changes energy loss. The plate test on the first ski day can.
3. **Turn radius.** On the first real arcs we found, the simulator is no better than the simple formula sidecut × cos(edge): skill −0.05, must be above 0.
4. **The coach misses faults.** Found after three runs, in edited real motion: stem 56 %, uneven rhythm 42 %, flat inside ski 22 %, wedge 0 %. Needed: 80 % for the worst. False cues: 6.5 % with a crooked strap (limit 5), 2.01 % on deliberate braking (limit 2).
5. **Left/right difference and wedge** need a flat reference, which is found in about half of the runs at best. The left/right number is now nearly always withheld; 3 of 200 runs still show a true 8° difference as small.
6. **Two clocks.** Boot lag after alignment is 25 ms off in the worst 5 % (limit 20).
7. **Swapped boots are not noticed.** Left and right exchanged turns a stem's lag from +101 to −101 ms without a warning (b1-red-team). A constant delay of 100 ms in all data is not noticed either.
8. **Core B** stops short in 3 of 18 steady carves, so the two programs differ there by up to 143 % in depth. The number of beam nodes decides which answer it finds: 4.9 mm with 81, 8.3 mm with 41 ([b1-core-compare](docs/streams/b1-core-compare.md)). Its derivatives and landing miss too. It is far too slow for whole runs.
   Three of its slow tests are marked as expected failures, with the limit unchanged; they turn red when the fault is gone.

## What is untested

- Any real Smart Band 10: rate, range, gaps, clock, cold, two at once. The pretend band was written by us.
- The iPhone app. Never compiled. Its parts without Apple code pass their 31 tests on Linux (one is skipped), rerun after the project was renamed; `./check.sh` skips them where Swift is missing.
- The mounts on a boot; the recorder on a board; radio range.
- A sensor on a boot shaft against one on the ski (`r5d`), track depth (`r3c`), bending of a real ski (`r3a`): no data until the first ski day.
- Beginners and intermediates. Real people behind our numbers: instructors, one skier with sensors on the skis, one on the legs, and 11 with a phone on the calf.
- Whether any advice helps anyone.
- The sensor table was not computed again after joining. Two things changed since: a crash that hit 3 of 27816 recordings is gone, and the left/right number is withheld more often. No verdict there depends on either.

## Faults found while joining, and what changed

| Fault | Now |
|---|---|
| The same simulated run gave different results depending on the compiler's cache, and the skier is chaotic enough to turn that into another fall (gs-lock #598, confirmed here) | Strict arithmetic in core A, no slower. Two separate giant slalom runs agree in every digit. Older core A numbers carry a noise of at least 0.004 in total loss and 0.05 in turns finished |
| The coach said "everything stayed close to your earlier runs" when boot lag had jumped by 0.34 s, because it may only advise after 3 runs | It says that one number moved. The coaching row for "no change" now reads the card strictly and **drops from 0.995 (pass) to 0.945 (miss, limit 0.95)** |
| A report was lost when no single turn had a clear skid value (`ZeroDivisionError`) | Fixed, reproduced before and after on the recording that caused it |
| Left/right difference was shown when each boot's zero was known to 4.1°, although the number holds both errors. A healthy simulated skier read −11.5° | Both errors are added. Runs that hide a true asymmetry: 9 → 3 (still a miss) |
| Core B's landing was measured by the whole fall of the ski, not by the track | Same measure as core A: 0.010 pass → **0.029 miss** |
| Core B's derivative row used one easy state; its own slow test failed when nobody was looking | Both states count: 0.0008 pass → **0.0018 miss** |
| The turn-timing row could absorb a shift of a quarter turn in its camera offset | The offset may move 0.14 s. Score unchanged (0.808), sabotage now caught |
| "The cores differ by 8 mm in a landing" (#551) | Core A is not converged at 416 steps/s. At 1664 they agree within 2 mm. Core A's landing row also starts with the ski's ends about 13 mm below first touch; from first touch its 45° case is within 0.9 %, the flat one still 7 % off (`python validation/probe_landing.py`). The recorded miss stands |
| Data paths tied to this computer; no single test command; two gaps in the Newton page | `EDGEHOLD_DATA`; `./check.sh`; filled from the stored results |

## The ladder, every row

Command for a row: `python -m edgehold validate ROW`; for locked rows it was `--locked SET`, once, by the stream that owned the lock. Commit, data and notes of each row are in `validation/results/ROW*.json`. This table:
`python validation/status_table.py fe751ca`. The last column shows the number from before joining where it differed.
A and B are the two snow programs. "No data" under Kind means the criteria expected none; for `r3b.radius_skill` some was found later.

| Row | Core, data | Result | Threshold | Verdict | Kind | Recorded before joining |
|---|---|---|---|---|---|---|
| `r1.beam_static` | A | 1.04e-11 | <= 0.005 | PASS | verification |  |
| `r1.beam_static` | B | 2.08e-09 | <= 0.005 | PASS | verification |  |
| `r1.beam_mode` | A | 1.35e-07 | <= 0.01 | PASS | verification |  |
| `r1.beam_mode` | B | 1.36e-07 | <= 0.01 | PASS | verification |  |
| `r1.strip_vectors` | A | 1.89e-12 | <= 0.005 | PASS | verification |  |
| `r1.strip_vectors` | B | 5.77e-16 | <= 0.005 | PASS | verification |  |
| `r1.trench_vectors` | A | 0.00191 | <= 0.01 | PASS | verification |  |
| `r1.trench_vectors` | B | 0.000582 | <= 0.01 | PASS | verification |  |
| `r1.no_suction` | A | 0 | >= 0 | PASS | verification |  |
| `r1.no_suction` | B | 0 | >= 0 | PASS | verification |  |
| `r1.side_cap` | A | 1 | <= 1.001 | PASS | verification |  |
| `r1.side_cap` | B | 1 | <= 1.001 | PASS | verification |  |
| `r1.passive` | A | 0.00135 | <= 0.01 | PASS | verification |  |
| `r1.passive` | B | 0 | <= 0.01 | PASS | verification |  |
| `r1.energy_balance` | A | 2.18e-05 | <= 0.01 | PASS | verification |  |
| `r1.energy_balance` | B | 0.00288 | <= 0.01 | PASS | verification |  |
| `r1.plough` | A | 0.759 | <= 0.05 | MISS | verification |  |
| `r1.plough` | B | 0.399 | <= 0.05 | MISS | verification |  |
| `r1.flat_unload` | A | 0.000208 | <= 0.01 | PASS | verification |  |
| `r1.flat_unload` | B | 0.0017 | <= 0.01 | PASS | verification |  |
| `r1.landing` | A | 0.117 | <= 0.02 | MISS | verification |  |
| `r1.landing` | B | 0.0293 | <= 0.02 | MISS | verification | 0.0101 PASS at 7f583d7 |
| `r1.stiff_radius` | A | 0.0169 | <= 0.02 | PASS | verification | 0.0199 PASS at b44b78a |
| `r1.stiff_radius` | B | 0.0143 | <= 0.02 | PASS | verification |  |
| `r1.carve_clean` | A | 0.00316 | <= 0.01 | PASS | verification |  |
| `r1.carve_clean` | B | 0.00651 | <= 0.01 | PASS | verification |  |
| `r1.mirror` | A | 7.41e-13 | <= 1e-06 | PASS | verification |  |
| `r1.mirror` | B | 0 | <= 1e-06 | PASS | verification |  |
| `r1.tangent` | A | 0.000137 | <= 0.001 | PASS | verification | 0.000198 PASS at b44b78a |
| `r1.tangent` | B | 0.00178 | <= 0.001 | MISS | verification | 0.000838 PASS at 7f583d7 |
| `r1.converge_radius` | A | 0.0039 | <= 0.02 | PASS | verification |  |
| `r1.converge_radius` | B | 0.00268 | <= 0.02 | PASS | verification |  |
| `r1.converge_low` | A | 0.537 | <= 0.02 | MISS | verification |  |
| `r1.converge_low` | B | 0.0222 | <= 0.02 | MISS | verification |  |
| `r1.converge_vib` | A | 0.145 | <= 0.1 | MISS | verification |  |
| `r1.converge_vib` | B | 0.0122 | <= 0.1 | PASS | verification |  |
| `r1.ab_depth` |  | 1.43 | <= 0.03 | MISS | verification |  |
| `r1.ab_radius` |  | 0.0767 | <= 0.03 | MISS | verification |  |
| `r1.ab_brake` |  | 0.000177 | <= 0.1 | PASS | verification |  |
| `r2a.press45` | A | 278 | <= 75 | MISS | seen data |  |
| `r2a.press45` | B | 278 | <= 75 | MISS | seen data |  |
| `r2a.press45_free` | A | 28 | <= 75 | PASS | seen data |  |
| `r2a.press45_free` | B | 28 | <= 75 | PASS | seen data |  |
| `r2a.press0` | A | 8.44 | <= 75 | PASS | seen data |  |
| `r2a.press0` | B | 8.44 | <= 75 | PASS | seen data |  |
| `r2b.cut_strength` | A | 0.094 | <= 0.2 | WEAK | seen data |  |
| `r2b.cut_strength` | B | 0.094 | <= 0.2 | WEAK | seen data |  |
| `r2b.cut_direction` | A | 5.2 | <= 6 | PASS | seen data |  |
| `r2b.cut_direction` | B | 5.2 | <= 6 | PASS | seen data |  |
| `r3a.bend` |  | – | <= 0.1 | NO DATA | no data |  |
| `r3b.radius_skill` | A | -0.0478 | > 0 | MISS | no data |  |
| `r3b.radius_skill` | B | -0.0472 | > 0 | MISS | no data |  |
| `r3b.reid_spread` | A | 5.25 | >= 5 | WEAK | published summary |  |
| `r3b.reid_spread` | B | – | >= 5 | NOT SCORED | published summary |  |
| `r3c.track_depth` |  | – | <= 0.25 | NO DATA | no data |  |
| `r4a.sledge_skill` | A | 0.406 | >= 0.1 | PASS | seen data |  |
| `r4a.sledge_skill` | B | – | >= 0.1 | NOT SCORED | seen data |  |
| `r4b.loss_total` | A development | 0.0159 | <= 0.03 | PASS | seen data | none |
| `r4b.loss_total` | A LOCKED SET | 0.0133 | <= 0.03 | PASS | **held out** | none |
| `r4b.loss_early` | A development | 0.0668 | <= 0.05 | MISS | seen data | none |
| `r4b.loss_early` | A LOCKED SET | 0.0577 | <= 0.05 | MISS | **held out** | none |
| `r4b.loss_late` | A development | 0.0523 | <= 0.05 | MISS | seen data | none |
| `r4b.loss_late` | A LOCKED SET | 0.0683 | <= 0.05 | MISS | **held out** | none |
| `r4b.loss_contrast` | A development | 0.0497 | >= 0.08 | MISS | seen data | none |
| `r4b.loss_contrast` | A LOCKED SET | 0.0418 | >= 0.08 | MISS | **held out** | none |
| `r4b.helper_work` | A development | 9.41e-06 | <= 0.01 | PASS | seen data | none |
| `r4b.helper_work` | A LOCKED SET | 1.5e-05 | <= 0.01 | PASS | **held out** | none |
| `r4b.completed` | A development | 0.659 | >= 0.6 | PASS | seen data | none |
| `r4b.completed` | A LOCKED SET | 0.467 | >= 0.6 | MISS | **held out** | none |
| `r4b.cut_share` | A | 0.609 | >= 0.5 | INFO | diagnostic | none |
| `r4b.peak_load` | A | 0.0684 | <= 0.25 | WEAK | path only | none |
| `r4b.force_tilt` | A | 3.59 | <= 6 | PASS | path only | none |
| `r4c.carve_radius` | A | 0 | <= 0 | PASS | verification |  |
| `r4c.carve_radius` | B | – | <= 0 | NOT SCORED | verification |  |
| `r4c.carve_slip` | A | 1.68 | <= 2 | PASS | verification |  |
| `r4c.carve_slip` | B | – | <= 2 | NOT SCORED | verification |  |
| `r4c.skid_hold` | A | 12.5 | >= 10 | PASS | verification |  |
| `r4c.skid_hold` | B | – | >= 10 | NOT SCORED | verification |  |
| `r5a.band_low` | A development | 0.889 | <= 4 | WEAK | seen data |  |
| `r5a.band_low` | A LOCKED SET | 0.739 | <= 4 | WEAK | **held out** |  |
| `r5a.band_mid` | A development | 0.703 | <= 3 | WEAK | seen data |  |
| `r5a.band_mid` | A LOCKED SET | 0.771 | <= 3 | WEAK | **held out** |  |
| `r5a.band_high` | A development | 1.35 | <= 3 | WEAK | seen data |  |
| `r5a.band_high` | A LOCKED SET | 1.84 | <= 3 | WEAK | **held out** |  |
| `r5a.along_ski` | A development | 2.38 | <= 3 | PASS | seen data |  |
| `r5a.along_ski` | A LOCKED SET | 2.24 | <= 3 | PASS | **held out** |  |
| `r5b.turn_skill` |  | 0.808 | >= 0.8 | PASS | seen data |  |
| `r5b.phone_skill` | development | 0.741 | >= 0.5 | PASS | seen data |  |
| `r5b.phone_skill` | LOCKED SET | 0.729 | >= 0.5 | PASS | **held out** |  |
| `r5c.axis` | development | 3.48 | <= 4 | PASS | seen data |  |
| `r5c.axis` | LOCKED SET | 90 | <= 4 | MISS | **held out** |  |
| `r5c.null_pairs` | development | 0.972 | >= 0.95 | PASS | seen data |  |
| `r5c.null_pairs` | LOCKED SET | 0.418 | >= 0.95 | MISS | **held out** |  |
| `r5c.travel_gain` | development | 5.74 | <= 4 | MISS | seen data |  |
| `r5c.travel_gain` | LOCKED SET | – | <= 4 | MISS | **held out** |  |
| `r5d.cuff_travel` |  | – | <= 5 | NO DATA | no data |  |
| `r5d.cuff_steady` |  | – | <= 2 | NO DATA | no data |  |
| `r5e.suit_travel` |  | 2.31 | <= 5 | WEAK | seen data |  |
| `r5e.boot_lag` |  | 0.0253 | <= 0.02 | MISS | verification |  |
| `r6.null` |  | 0.945 | >= 0.95 | MISS | verification | 0.995 PASS at 3d762c7 |
| `r6.speed_only` |  | 0.03 | <= 0.05 | PASS | verification |  |
| `r6.strap` |  | 0.065 | <= 0.05 | MISS | verification |  |
| `r6.brake_on_purpose` |  | 0.0201 | <= 0.02 | MISS | verification |  |
| `r6.safety_wedge` |  | 0.005 | <= 0.02 | PASS | verification |  |
| `r6.true_asymmetry` |  | 3 | <= 0 | MISS | verification | 9 MISS at 3d762c7 |
| `r6.fault_recall` |  | 0 | >= 0.8 | MISS | verification |  |
| `r6.parallel_null` |  | 0.0123 | <= 0.05 | WEAK | seen data |  |
| group `r4b.loss` | A dev |  | all rows | MISS |  |  |
| group `r4b.loss` | A locked |  | all rows | MISS |  |  |
| group `r5c.travel` | dev |  | all rows | MISS |  |  |
| group `r5c.travel` | locked |  | all rows | MISS |  |  |
| group `r6.coach` |  |  | all rows | MISS |  |  |

Not in the table: nothing.
Count: 54 PASS, 31 MISS, 12 WEAK, 5 NOT SCORED, 4 NO DATA, 1 INFO.

## For round 2, in this order

1. A real band on this computer: `bandtool` and [band-desk.md](docs/streams/band-desk.md). It replaces our largest guesses.
2. The skier model: trunk held like a person's, more braking early in the turn. D and E are used up; a new held-out test needs new skiers.
3. Coaching: why a stem is lost at 50 Hz with lost samples (33 % found, against 92 % on a good sensor, #584). b1-grades showed that drawing straight lines through holes up to 0.3 s would raise turns with a boot lag from 14 to 65 % at 5 % loss. SPEC section 5
   forbids it today; I did not change that, because it needs its own test for false cues.
4. The snow ceiling, with the plate data already found, as a new preset that is written down before it is scored.
5. Refuse or flag swapped boots.
