# Status on 26 December 2026 after joining repair round 2

**Use turn times as a starting point. The coach misses most of the edited faults, and we have no reliable detector of a tail washing out.** No real Smart Band 10, iPhone, boot mount or recorder board has been tested here. See the [first day plan](docs/first-ski-day.md) for what to measure.

Every held-out set has been opened. All replays below use seen data. Verification compares software against mathematics or simulated truth. WEAK means a simple baseline also met the limit. The [criteria](validation/CRITERIA.md) are unchanged.

## What the joined code does

- **Giant slalom.** On ten runs of five skiers with core A, 89 of 147 turns matched (run twice, same digits). A finished 36/44, B 18/28, C 9/15, D 10/15, E 16/45. The required minimum is 60% for each skier. Worst total loss error was 0.023 against 0.03. The early and late errors were 0.077 and 0.084 against 0.05. Even including equipment mass in the recorded motion leaves 0.059 and 0.058. The cause we can point to is steering. In our snow, energy loss rises by 0.011 per degree that a ski is turned across its travel. Real turns rise by 0.010 per degree. The simulated skier turns its skis by 7° in the second quarter of the turn, real ones by 13°. At the measured angles our snow would give about the measured early loss and still 0.04 too much in the last quarter. These are seen data, and the rise was looked for after the misses were known.
- **Coach.** The paired replay on edited D and E motion used 100 days per case with simulated sensors. Correct cues rose from 42 to 46 for stem, 31 to 35 for flat inside ski, 33 to 36 for wedge and 46 to 48 for rhythm. Each needs 80. There was one wrong cue in 400 fault days. False cues per 100 days were 1 healthy, 1 speed only, 0 strap, 1 deliberate braking and 0 safety wedge. These are repeats of the scored days. The first score remains in the ladder.
- **Mounting experiment.** Supplying the true sensor axis only to the skid classifier raised correct stem and inside cues to 78 and 83 per 100 days (run twice). An axis wrong by a fixed 3° per boot did as well, 79 and 83. At 6°, on half the days, there was still no loss. Twist of the cuff against the boot is not in this test. Wedge stayed at 36, safety wedge stayed quiet. A separate simulated repeat raised the initial flat reference success from 62 to 77 per 100 wedge days. Neither experiment changes the app.
- **Tails.** Round 1 found at best 5 of 12 on edited real motion. The [new simulation tables](docs/streams/astra-wash.md) cannot score detection. All 166 complete steep turns slid more at the start. On gentle ground 39 of 98 crossed a late-slip screen, including 18 of 34 speed controls. Film the ski and groove, and ask separately about intent.
- **Free skier.** With the [frozen gains](docs/streams/b2-skier-sim.md), core A missed the radius rule by 0.0017 in one of 15 turns. Slip was 0.64° and skid hold 12.5 s. The older recorded radius pass predates that run. **The skidding style falls over on its own default slope of 10°.** In the end-to-end check all 20 skidding and braking runs ended in a fall. Before this round none did.
- **Core B.** Its steady carve is worse than before this round in one way and not converged in another. Counting loads per metre of edge, as SPEC 4.4 asks, made it stall in 4 of 12 ordinary 45° carves that it solved before, so on the joined tree every Core B row of rung 1 crashes. Those rows read CRASHED below, with their older values kept in `validation/results`. Depth agrees to 1.7% between beams of 41, 61 and 81 nodes, but only at one snow spacing. With finer snow it moves towards Core A: at 50° on race snow 2.42 mm at 4 mm spacing, 3.41 at 2 mm, 3.78 at 1 mm, Core A 3.90. At 65° it is still far off at 1 mm.
- **Core A.** The new snow law closed most of the gap between work put in and snow packed (`r1.plough` 0.76 to 0.057, limit 0.05). Two checks at 60° of edge that passed before now miss: `r1.stiff_radius` 0.074 against 0.02 and `r1.carve_clean` 0.012 against 0.01.
- **Real measurements.** Phone turn skill 0.729, along-ski vibration error 2.24 dB and bench bending error 0.0214 are all WEAK. Turn timing skill on the other recordings fell to 0.721 against 0.8. Only 61% of development run pairs agree within 4° on edge travel, against 95%. The [metrics stream](docs/streams/b2-metrics.md) reports 19.9 ms boot lag error against 20 ms, with coverage of only 30% of switches at 50 Hz. Read the [50 Hz comparison](validation/grades/is-50-hz-enough.md) before choosing hardware.

## Checks and coverage

- `./check.sh` passed on this computer with nothing skipped. Main suite 637 passed, 150 deselected. Mounts and firmware 85, band tool 123, key reader and review page passed. No full `./check.sh all` run.
- The slow tests of both snow cores gave 36 passes, 3 expected failures in Core B (landing, plough, derivatives) and **one failure in Core A**: the depth of a light carve on race snow changes by 9.6% with the step, limit 5%.

The [end-to-end report](validation/endtoend/report.md) was run again on the joined code, ten seeds. Among runs given a number, turn time met the limit in 158/162, rhythm 156/159, edge travel 160/160, speed 146/162, boot lag 147/158, inside ski 157/159 and wedge 21/21, of 24 with a true wedge. The report before the repairs had edge travel 148/172 and boot lag 115/145. The snow simulator now adds only ten carving runs to it, because its skidding runs fall. These are simulated sensor results on runs the repairs were made with.

We still need real measurements of band timing, gaps and filtering, ski versus cuff, groove depth and the pressure ceiling on snow. We have no evidence yet that advice helps. The [band notes](docs/streams/b2-band.md) cover the pretend band and host tests.

## Round 1 integration history

These findings refer to the round 1 code. The replay above supersedes them where the same check was repeated.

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

## Recorded ladder

Generated with `uv run python validation/status_table.py 3bb3039`. Each result belongs to the commit in `validation/results`. The last column compares with the start of the integration. Entries marked “held out” refer to the original opening only. “No data” in the kind column describes the initial plan, even where a later stream found data. Use `uv run python -m edgehold validate --report` to inspect the records.

| Row | Core, data | Result | Threshold | Verdict | Kind | Recorded before |
|---|---|---|---|---|---|---|
| `r1.beam_static` | A | 1.04e-11 | <= 0.005 | PASS | verification |  |
| `r1.beam_static` | B | – | <= 0.005 | CRASHED | verification | 2.08e-09 PASS at f1c7226 |
| `r1.beam_mode` | A | 1.35e-07 | <= 0.01 | PASS | verification |  |
| `r1.beam_mode` | B | – | <= 0.01 | CRASHED | verification | 1.36e-07 PASS at f1c7226 |
| `r1.strip_vectors` | A | 1.89e-12 | <= 0.005 | PASS | verification |  |
| `r1.strip_vectors` | B | – | <= 0.005 | CRASHED | verification | 5.77e-16 PASS at f1c7226 |
| `r1.trench_vectors` | A | 2.04e-05 | <= 0.01 | PASS | verification | 0.00191 PASS at f1c7226 |
| `r1.trench_vectors` | B | – | <= 0.01 | CRASHED | verification | 0.000582 PASS at f1c7226 |
| `r1.no_suction` | A | 0 | >= 0 | PASS | verification |  |
| `r1.no_suction` | B | – | >= 0 | CRASHED | verification | 0 PASS at f1c7226 |
| `r1.side_cap` | A | 1 | <= 1.001 | PASS | verification |  |
| `r1.side_cap` | B | – | <= 1.001 | CRASHED | verification | 1 PASS at f1c7226 |
| `r1.passive` | A | 0.0022 | <= 0.01 | PASS | verification | 0.00135 PASS at f1c7226 |
| `r1.passive` | B | – | <= 0.01 | CRASHED | verification | 0 PASS at f1c7226 |
| `r1.energy_balance` | A | 2.57e-05 | <= 0.01 | PASS | verification | 2.18e-05 PASS at f1c7226 |
| `r1.energy_balance` | B | – | <= 0.01 | CRASHED | verification | 0.00288 PASS at f1c7226 |
| `r1.plough` | A | 0.0573 | <= 0.05 | MISS | verification | 0.759 MISS at f1c7226 |
| `r1.plough` | B | – | <= 0.05 | CRASHED | verification | 0.399 MISS at f1c7226 |
| `r1.flat_unload` | A | 0.00158 | <= 0.01 | PASS | verification | 0.000208 PASS at f1c7226 |
| `r1.flat_unload` | B | – | <= 0.01 | CRASHED | verification | 0.0017 PASS at f1c7226 |
| `r1.landing` | A | 0.119 | <= 0.02 | MISS | verification | 0.117 MISS at f1c7226 |
| `r1.landing` | B | – | <= 0.02 | CRASHED | verification | 0.0293 MISS at f1c7226 |
| `r1.stiff_radius` | A | 0.0738 | <= 0.02 | MISS | verification | 0.0169 PASS at f1c7226 |
| `r1.stiff_radius` | B | – | <= 0.02 | CRASHED | verification | 0.0143 PASS at f1c7226 |
| `r1.carve_clean` | A | 0.0121 | <= 0.01 | MISS | verification | 0.00316 PASS at f1c7226 |
| `r1.carve_clean` | B | – | <= 0.01 | CRASHED | verification | 0.00651 PASS at f1c7226 |
| `r1.mirror` | A | 1.33e-12 | <= 1e-06 | PASS | verification | 7.41e-13 PASS at f1c7226 |
| `r1.mirror` | B | – | <= 1e-06 | CRASHED | verification | 0 PASS at f1c7226 |
| `r1.tangent` | A | 0.000503 | <= 0.001 | PASS | verification | 0.000137 PASS at f1c7226 |
| `r1.tangent` | B | – | <= 0.001 | CRASHED | verification | 0.00178 MISS at f1c7226 |
| `r1.converge_radius` | A | 0.00979 | <= 0.02 | PASS | verification | 0.0039 PASS at f1c7226 |
| `r1.converge_radius` | B | – | <= 0.02 | CRASHED | verification | 0.00268 PASS at f1c7226 |
| `r1.converge_low` | A | 0.882 | <= 0.02 | MISS | verification | 0.537 MISS at f1c7226 |
| `r1.converge_low` | B | – | <= 0.02 | CRASHED | verification | 0.0222 MISS at f1c7226 |
| `r1.converge_vib` | A | 0.121 | <= 0.1 | MISS | verification | 0.145 MISS at f1c7226 |
| `r1.converge_vib` | B | – | <= 0.1 | CRASHED | verification | 0.0122 PASS at f1c7226 |
| `r1.ab_depth` |  | 2.1 | <= 0.03 | MISS | verification | 1.43 MISS at f1c7226 |
| `r1.ab_radius` |  | 0.132 | <= 0.03 | MISS | verification | 0.0767 MISS at f1c7226 |
| `r1.ab_brake` |  | 0.0111 | <= 0.1 | PASS | verification | 0.000177 PASS at f1c7226 |
| `r2a.press45` | A | 278 | <= 75 | MISS | seen data |  |
| `r2a.press45` | B | 278 | <= 75 | MISS | seen data |  |
| `r2a.press45_free` | A | 28 | <= 75 | PASS | seen data |  |
| `r2a.press45_free` | B | 28 | <= 75 | PASS | seen data |  |
| `r2a.press0` | A | 8.44 | <= 75 | PASS | seen data |  |
| `r2a.press0` | B | 8.44 | <= 75 | PASS | seen data |  |
| `r2b.cut_strength` | A | 0.094 | <= 0.2 | WEAK (so does: force along the base normal) | seen data |  |
| `r2b.cut_strength` | B | 0.094 | <= 0.2 | WEAK (so does: force along the base normal) | seen data |  |
| `r2b.cut_direction` | A | 5.2 | <= 6 | PASS | seen data |  |
| `r2b.cut_direction` | B | 5.2 | <= 6 | PASS | seen data |  |
| `r3a.bend` |  | 0.0214 | <= 0.1 | WEAK (so does: deflection in proportion to the load, no ski in it) | no data | – NO DATA at f1c7226 |
| `r3b.radius_skill` | A | -0.041 | > 0 | MISS | no data | -0.0478 MISS at f1c7226 |
| `r3b.radius_skill` | B | -0.0472 | > 0 | MISS | no data |  |
| `r3b.reid_spread` | A | 5.26 | >= 5 | WEAK (so does: slipping point mass, sidecut x cos(edge)) | published summary |  |
| `r3b.reid_spread` | B | – | >= 5 | NOT SCORED | published summary |  |
| `r3c.track_depth` |  | – | <= 0.25 | NO DATA | no data |  |
| `r4a.sledge_skill` | A | 0.537 | >= 0.1 | PASS | seen data | 0.406 PASS at f1c7226 |
| `r4a.sledge_skill` | B | – | >= 0.1 | NOT SCORED | seen data |  |
| `r4b.loss_total` | A development | 0.0159 | <= 0.03 | PASS (so does: point mass, tuned friction) | seen data |  |
| `r4b.loss_total` | A LOCKED SET, scored once | 0.0133 | <= 0.03 | PASS (so does: point mass, tuned friction) | **held out** |  |
| `r4b.loss_early` | A development | 0.0668 | <= 0.05 | MISS | seen data |  |
| `r4b.loss_early` | A LOCKED SET, scored once | 0.0577 | <= 0.05 | MISS | **held out** |  |
| `r4b.loss_late` | A development | 0.0523 | <= 0.05 | MISS | seen data |  |
| `r4b.loss_late` | A LOCKED SET, scored once | 0.0683 | <= 0.05 | MISS | **held out** |  |
| `r4b.loss_contrast` | A development | 0.0497 | >= 0.08 | MISS | seen data |  |
| `r4b.loss_contrast` | A LOCKED SET, scored once | 0.0418 | >= 0.08 | MISS | **held out** |  |
| `r4b.helper_work` | A development | 9.41e-06 | <= 0.01 | PASS (so does: glide friction only, point mass, tuned friction) | seen data |  |
| `r4b.helper_work` | A LOCKED SET, scored once | 1.5e-05 | <= 0.01 | PASS (so does: glide friction only, point mass, tuned friction) | **held out** |  |
| `r4b.completed` | A development | 0.659 | >= 0.6 | PASS (so does: glide friction only, point mass, tuned friction) | seen data |  |
| `r4b.completed` | A LOCKED SET, scored once | 0.467 | >= 0.6 | MISS | **held out** |  |
| `r4b.cut_share` | A | 0.609 | >= 0.5 | INFO | diagnostic |  |
| `r4b.peak_load` | A | 0.0684 | <= 0.25 | WEAK (so does: point mass, tuned friction) | path only |  |
| `r4b.force_tilt` | A | 3.59 | <= 6 | PASS | path only |  |
| `r4c.carve_radius` | A | 0 | <= 0 | PASS | verification |  |
| `r4c.carve_radius` | B | – | <= 0 | NOT SCORED | verification |  |
| `r4c.carve_slip` | A | 1.68 | <= 2 | PASS | verification |  |
| `r4c.carve_slip` | B | – | <= 2 | NOT SCORED | verification |  |
| `r4c.skid_hold` | A | 12.5 | >= 10 | PASS | verification |  |
| `r4c.skid_hold` | B | – | >= 10 | NOT SCORED | verification |  |
| `r5a.band_low` | A development | 0.889 | <= 4 | WEAK (so does: white noise, same underfoot power) | seen data |  |
| `r5a.band_low` | A LOCKED SET, scored once | 0.739 | <= 4 | WEAK (so does: white noise, same underfoot power) | **held out** |  |
| `r5a.band_mid` | A development | 0.703 | <= 3 | WEAK (so does: white noise, same underfoot power) | seen data |  |
| `r5a.band_mid` | A LOCKED SET, scored once | 0.771 | <= 3 | WEAK (so does: white noise, same underfoot power) | **held out** |  |
| `r5a.band_high` | A development | 1.35 | <= 3 | WEAK (so does: white noise, same underfoot power) | seen data |  |
| `r5a.band_high` | A LOCKED SET, scored once | 1.84 | <= 3 | WEAK (so does: white noise, same underfoot power) | **held out** |  |
| `r5a.along_ski` | A development | 2.38 | <= 3 | WEAK (so does: one number from runs 4-5, straight line in distance, from runs 4-5, average of runs 4-5) | seen data | 2.38 PASS at f1c7226 |
| `r5a.along_ski` | A LOCKED SET, scored once | 2.24 | <= 3 | WEAK (so does: one number from runs 4-5, straight line in distance, from runs 4-5, average of runs 4-5) | **held out** | 2.24 PASS at ce53cb3 |
| `r5b.turn_skill` |  | 0.721 | >= 0.8 | MISS | seen data | 0.808 PASS at c514bec |
| `r5b.phone_skill` | development | 0.749 | >= 0.5 | WEAK (so does: yaw rate changes sign (12 lines)) | seen data | 0.741 PASS at c514bec |
| `r5b.phone_skill` | LOCKED SET, scored once | 0.729 | >= 0.5 | WEAK (so does: yaw rate changes sign (12 lines)) | **held out** | 0.729 PASS at c98cf9c |
| `r5b.phone_skill` | locked set, opened again | 0.75 | >= 0.5 | WEAK (so does: yaw rate changes sign (12 lines)) | seen data |  |
| `r5c.axis` | development | 8.6 | <= 4 | MISS | seen data | 3.48 PASS at c514bec |
| `r5c.axis` | LOCKED SET, scored once | 90 | <= 4 | MISS | **held out** |  |
| `r5c.null_pairs` | development | 0.611 | >= 0.95 | MISS | seen data | 0.972 PASS at c514bec |
| `r5c.null_pairs` | LOCKED SET, scored once | 0.418 | >= 0.95 | MISS | **held out** |  |
| `r5c.travel_gain` | development | 6.02 | <= 4 | MISS | seen data | 5.74 MISS at c514bec |
| `r5c.travel_gain` | LOCKED SET, scored once | – | <= 4 | MISS | **held out** |  |
| `r5d.cuff_travel` |  | – | <= 5 | NO DATA | no data |  |
| `r5d.cuff_steady` |  | – | <= 2 | NO DATA | no data |  |
| `r5e.suit_travel` |  | 1.86 | <= 5 | WEAK (so does: 1 s complementary filter, slope) | seen data | 2.31 WEAK at 4a28595 |
| `r5e.boot_lag` |  | 0.0253 | <= 0.02 | MISS | verification |  |
| `r6.null` |  | 0.89 | >= 0.95 | MISS | verification | 0.945 MISS at 5249bf0 |
| `r6.speed_only` |  | 0.06 | <= 0.05 | MISS | verification | 0.03 PASS at 5249bf0 |
| `r6.strap` |  | 0.13 | <= 0.05 | MISS | verification | 0.065 MISS at 5249bf0 |
| `r6.brake_on_purpose` |  | 0.04 | <= 0.02 | MISS | verification | 0.0201 MISS at 5249bf0 |
| `r6.safety_wedge` |  | 0.01 | <= 0.02 | PASS (so does: never advise) | verification | 0.005 PASS at 5249bf0 |
| `r6.true_asymmetry` |  | 3 | <= 0 | MISS | verification |  |
| `r6.fault_recall` |  | 0.0408 | >= 0.8 | MISS | verification | 0 MISS at 5249bf0 |
| `r6.parallel_null` |  | 0.0417 | <= 0.05 | WEAK (so does: never advise) | seen data | 0.0123 WEAK at 5249bf0 |
| `r6.fresh_recall` | LOCKED SET, scored once | 0.31 | >= 0.8 | MISS | verification |  |
| `r6.fresh_false` | LOCKED SET, scored once | 0.01 | <= 0.05 | PASS (so does: never advise) | verification |  |
| `r6.fresh_blame` | LOCKED SET, scored once | 0.01 | <= 0.02 | PASS (so does: never advise) | verification |  |
| group `r4b.loss` | A dev |  | all rows | MISS |  |  |
| group `r4b.loss` | A locked |  | all rows | MISS |  |  |
| group `r5c.travel` | dev |  | all rows | MISS |  |  |
| group `r5c.travel` | locked |  | all rows | MISS |  |  |
| group `r6.coach` |  |  | all rows | MISS |  |  |
| group `r6.fresh` | locked |  | all rows | MISS |  |  |

Not in the table: nothing.

| Kind | PASS | WEAK | MISS | CRASHED | NOT SCORED | NO DATA | INFO | passes that a simple model gets too |
|---|---|---|---|---|---|---|---|---|
| **held out** | 2 | 5 | 7 |  |  |  |  | 2 |
| seen data | 10 | 10 | 9 |  | 1 |  |  | 3 |
| path only | 1 | 1 |  |  |  |  |  |  |
| published summary |  | 1 |  |  | 1 |  |  |  |
| verification | 19 |  | 16 | 18 | 3 |  |  | 3 |
| no data |  | 1 | 2 |  |  | 3 |  |  |
| diagnostic |  |  |  |  |  |  | 1 |  |
