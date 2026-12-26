# Validation criteria

Frozen on 25 December 2026 after the plan review, before any simulator, estimator or coach of this project has produced a result. From the build stage on no limit moves. A miss is reported as a miss. The machine copy is `criteria.json`; `python -m edgehold validate` scores against it. What the review changed, and which limits were set after seeing a number, is in section 7. How some rows are scored was changed after round 1: section 8, with the old numbers.

## 1. Rules

1. **Verdicts.** PASS. MISS. WEAK: we pass, but so does a dumb model. CRASHED: counts as a miss. LOCKED: not scored yet. NO DATA: nothing to compare with exists. NOT SCORED: the note says
   why; never a pass. NOT BUILT. INFO: a diagnostic. A pass on one rung says nothing about the next. Rows marked *group* pass or fail together: `r4b.loss`, `r5c.travel`, `r6.coach`. A dumb
   model makes a group WEAK only if it passes every row of it.
2. **Kinds.** *verification*: our models against mathematics or each other. *seen*: real data that somebody here has already computed on, so a regression check. *summary*: compared with
   published summary numbers only. *path*: real data, but any model on the right path passes. *held_out*: real data not used for tuning. *no_data*: we have nothing to compare with yet.
   Only *held_out* passes may be called validation. A held-out row scored on development data is printed as *seen*.
3. **Dumb models** must be scored by the same code and must miss. They are listed per rung in section 4.
4. **Every saboteur** in section 5 must be caught by at least one rung, and every rung states what it cannot see.
5. **Fitted parameters** are listed in each result with their data. Nothing is fitted on locked data.
6. Results show the commit, the command, file hashes, at least 5 seeds where there is randomness, and the real-to-real spread beside the simulator-to-real error.
7. Report by turn style and by worst skier, never only pooled.
8. Nobody accepts a vibration threshold from simulated snow. If a simulated spectrum is shown, show it again at half the element size.

## 2. The ladder

`op` and limit are in the third column. Units and exact definitions follow.

### Rung 1: mathematics and numerics

Verification only. Both cores, separately. These say the equations are solved correctly, not that they describe snow. `r1.landing` and `r1.flat_unload` use `edgehold.sim.guided`: the default ski
(1.6 kg) plus 1.4 kg of guide, 3 kg in all. Print the 45° landing at 416 steps/s beside the result, without a limit: the stop lasts about three steps there, and a rigid test strip was 3.5 % off. Elastic energy may come back when a
ski slides along its trench face (at most about 0.1 J/m on race snow); that is what the 1 % of `r1.passive` is for.

| Id | What | Pass | Kind |
|---|---|---|---|
| `r1.beam_static` | uniform beam, 3-point bend, against F L^3 / 48 EI | ≤ 0.005 relative | verification |
| `r1.beam_mode` | first free-free bending frequency of a uniform beam against the closed form | ≤ 0.01 relative | verification |
| `r1.strip_vectors` | worst error of depth and side force over validation/vectors/strip.json | ≤ 0.005 relative | verification |
| `r1.trench_vectors` | worst error of base and wall force over validation/vectors/trench.json, as a share of the path's largest | ≤ 0.01 relative | verification |
| `r1.no_suction` | smallest base or wall normal force seen in all r1 runs | ≥ 0 N | verification |
| `r1.side_cap` | largest side force / (N tan(edge + tilt)) in the plane across the local edge, for edge + tilt below 85 deg | ≤ 1.001 (ratio) | verification |
| `r1.passive` | energy created by contact over closed load cycles, as a share of the energy dissipated | ≤ 0.01 relative | verification |
| `r1.energy_balance` | energy book of a 10 s run: in = kinetic + stored + compaction + cutting + friction, each booked where it happens | ≤ 0.01 relative | verification |
| `r1.plough` | steady straight glide and steady carve, friction off: backward force x distance against the compaction work of the trench left in the snow | ≤ 0.05 relative | verification |
| `r1.flat_unload` | flat ski, 3 kg in all, 700 to 0 N in 0.15 s: snow impulse against 56.91 N s (52.50 from the load, 4.41 from the weight) | ≤ 0.01 relative | verification |
| `r1.landing` | 3 kg in all, 0.3 m/s, recreational snow: final depth against a step 40 times finer; worse of 45 deg at 832 steps/s and flat at 1664 | ≤ 0.02 relative | verification |
| `r1.stiff_radius` | soft ski on stiff snow at 20, 40, 60 deg: radius against sidecut x cos(edge) | ≤ 0.02 relative | verification |
| `r1.carve_clean` | same runs: load-weighted outward speed across the local edge / ski speed | ≤ 0.01 (ratio) | verification |
| `r1.mirror` | left and right mirror images give mirrored loads | ≤ 1e-06 relative | verification |
| `r1.tangent` | sole tangent against central differences, away from kinks | ≤ 0.001 relative | verification |
| `r1.converge_radius` | path radius and impulse change on halving the step, and on doubling the nodes | ≤ 0.02 relative | verification |
| `r1.converge_low` | RMS change of boot acceleration below 10 Hz on halving the step | ≤ 0.02 relative | verification |
| `r1.converge_vib` | same below 35 Hz at the vibration setting | ≤ 0.1 relative | verification |
| `r1.ab_depth` | core A against core B, same law: depth under the boot, frozen cases | ≤ 0.03 relative | verification |
| `r1.ab_radius` | core A against core B: carved radius, frozen cases | ≤ 0.03 relative | verification |
| `r1.ab_brake` | core A against core B: energy lost in steady skids, frozen cases | ≤ 0.1 relative | verification |

### Rung 2: snow against published tests

Both sets have been looked at, so a pass is a regression check, not proof. The rung uses the law and tilt table the cores use, and states S0. Score Fig 5 twice, with the side free and with the side held,
and report H for each; the worse one counts. With the side held the wall carries sin²(edge) of the load.
**`r2a.press45` is a known miss** (278 N side free, 155 N side held). Fig 5 reaches 1.4 MPa without any sign of a strength plateau; the law has one at 0.40 MPa or less. Without the plateau the same law is
28 N off. So either that snow was much stronger than any whose strength was measured, or our plateau is wrong. Track depth on the first ski day decides it (`r3c.track_depth`).
For Tada & Kobayashi, S0 of that snow is unknown and is part of the fit. Report the error with S0 = 0.086 MPa as well; at 90° it is 37 %.

| Id | What | Pass | Kind |
|---|---|---|---|
| `r2a.press45` | Moessner 2013 Fig 5, 45 deg, the cores' own law with S0 = 0.40 MPa: fit H on the first 4 loads, RMSE on the last 3 | ≤ 75 N | seen |
| `r2a.press45_free` | same with the pressure plateau switched off | ≤ 75 N | seen |
| `r2a.press0` | same as r2a.press45, 0 deg series | ≤ 75 N | seen |
| `r2b.cut_strength` | Tada and Kobayashi 2005: S90, exponent, S0 and tilt fitted at 90 and 45 deg, 15 deg row of the tilt table removed: median side force error at 15 deg | ≤ 0.2 relative | seen |
| `r2b.cut_direction` | same fit: median error of force direction at 15 deg | ≤ 6 deg | seen |

### Rung 3: ski bending, turn radius, track depth

No public data known to us covers these. `r3b.reid_spread` compares with published summary numbers (Reid 2020: errors of 2.5 and 6.4 m above 45°, 42 and 71.5 m below) and tests direction only.
Use a slalom ski (sidecut 12.5 m), free sideways balance, and S0 within 0.04–0.40 MPa. A ratio with a zero below the line counts as 99. Beside it stands a point mass that slips when it must,
R = max(sidecut × cos(edge), V²/(g tan(edge))). It passes too, so expect WEAK: this row can expose a broken law, but cannot support a good one.

| Id | What | Pass | Kind |
|---|---|---|---|
| `r3a.bend` | bend test of a real ski: fit on one load, peak deflection at the others | ≤ 0.1 relative | no data |
| `r3b.radius_skill` | 1 - RMSE(model)/RMSE(sidecut x cos edge) on measured arcs, above and below 45 deg apart | > 0 skill | no data |
| `r3b.reid_spread` | slalom ski at 12 m/s, 700 N, free to slip, attack under 5 deg: RMS departure from sidecut x cos(edge) at 20, 30, 40 deg / at 50, 60, 70 deg | ≥ 5 (ratio) | summary |
| `r3c.track_depth` | measured track depth on the first ski day, after subtracting reading error; predictions filed first | ≤ 0.25 relative | no data |

### Rung 4: whole runs

The main validation is the group `r4b.loss`. Inputs allowed: slope, body mass and height, joint targets, start state. **No snow parameter is fitted**: use the `race` preset, mu 0.054, drag area
0.31 m². Controller gains may be tuned on skiers A–C only. Path, turn time and later speed are results. Coefficients are energy lost / ∫ m·abs(a − g) ds, with g pointing down, computed by the same function for real and
simulated runs. The real coefficient is taken over the same turns that the simulated skier finished. Segments of 4 or more turns are allowed.

- Skier D has one usable run (D1), because the right leg is excluded in D2 and D3. So D counts with n = 1. Say so.
- Print beside the result: the drag-area band 0.2–0.5; the snows `recreational`, `race_052` and `race_twin` (4×H, 2×S0); helper work; share of steps with a saturated joint.
- **What a pass means.** Braking in a skid is about sin(edge + tilt) × sin(attack) per unit load. Neither H nor S0 is in that. If `race_twin` moves the total by less than 0.01, the headline must read:
  "the direction of the snow force is supported, its strength is untested".

| Id | What | Pass | Kind |
|---|---|---|---|
| `r4a.sledge_skill` | Moessner 2006: circle error minus model error, equal number of fitted values, measured H and p* | ≥ 0.1 m | seen |
| `r4b.loss_total` | giant slalom, skiers D and E: abs(simulated - real) total (snow plus air) loss coefficient, worse of the two skiers | ≤ 0.03 (coefficient) | held out (`gs`), group |
| `r4b.loss_early` | same runs: abs(simulated - real) snow loss coefficient, mean of the first two quarters of the turn | ≤ 0.05 (coefficient) | held out (`gs`), group |
| `r4b.loss_late` | same runs: abs(simulated - real) snow loss coefficient, last quarter | ≤ 0.05 (coefficient) | held out (`gs`), group |
| `r4b.loss_contrast` | same runs: simulated snow loss, first two quarters minus last quarter | ≥ 0.08 (coefficient) | held out (`gs`), group |
| `r4b.helper_work` | same runs: work of any force or torque that is not gravity, air or snow, scored like snow loss | ≤ 0.01 (coefficient) | held out (`gs`), group |
| `r4b.completed` | same runs: share of the turns the simulated skier finished, worse skier | ≥ 0.6 of cases | held out (`gs`), group |
| `r4b.cut_share` | share of simulated snow loss that comes from cutting, with mu fixed at 0.054; no pass mark | none; was ≥ 0.5 of cases | diagnostic |
| `r4b.peak_load` | skiers A to C: abs(simulated - real) median peak load; checks the path, not the snow | ≤ 0.25 g | path |
| `r4b.force_tilt` | skiers A to C: abs(simulated - real) median peak force tilt; checks the path, not the snow | ≤ 6 deg | path |
| `r4c.carve_radius` | free skier, carve setting: how far path radius / (sidecut x cos(edge)) lies outside 0.60 to 1.15, outside ski | ≤ 0 (ratio) | verification |
| `r4c.carve_slip` | same runs: load-weighted attack of the tail third against its own edge tangent, mean over the middle half of the turn | ≤ 2 deg | verification |
| `r4c.skid_hold` | skid setting: time that attack stays within 5 deg of its own mean, mean between 10 and 40 deg, worst of 3 start speeds | ≥ 10 s | verification |

### Rung 5: sensor signals and estimators

For `r5a`, low-pass both signals at 30 Hz the same way, apply ±32 g and ±250 °/s clipping to the simulated one, drop windows touching a gap and positions with more than 1 % clipped samples. Fit ONE roughness amplitude on runs 4–5, with the slope of its spectrum fixed beforehand from a source or a stated guess. Matching the fitted sensor proves little; `r5a.along_ski` is the test with nothing to tune. For `r5b`, chance is the mean F1 of 1000 random time shifts, matching is one to one, left and right must agree.
For `r5c.travel`, say how many runs and pairs there are: with 5 runs there are 10 pairs, not independent, and 0.95 means all of them.

| Id | What | Pass | Kind |
|---|---|---|---|
| `r5a.band_low` | Beuken runs 6-10, underfoot sensor: median band level error 0.5-3 Hz | ≤ 4 dB | held out (`beuken`) |
| `r5a.band_mid` | same, 3-10 Hz | ≤ 3 dB | held out (`beuken`) |
| `r5a.band_high` | same, 10-30 Hz | ≤ 3 dB | held out (`beuken`) |
| `r5a.along_ski` | 10-30 Hz level at the other sensors relative to the underfoot one; nothing fitted | ≤ 3 dB | held out (`beuken`) |
| `r5b.turn_skill` | Zenodo 22068548 run 1: (F1 - chance) / (1 - chance) at +-250 ms, worse leg | ≥ 0.8 skill | seen |
| `r5b.phone_skill` | SkiTurnDetection, locked half: skill at +-500 ms, 10 Hz phone | ≥ 0.5 skill | held out (`phone`) |
| `r5c.axis` | Hrasko locked session: long axis, worst run from the session mean, worse ski | ≤ 4 deg | held out (`hrasko`) |
| `r5c.null_pairs` | Hrasko locked session: share of run pairs whose edge travel differs by 4 deg or less | ≥ 0.95 of cases | held out (`hrasko`), group |
| `r5c.travel_gain` | same session, roll rate of one run multiplied by 1.15: worst error of the change found in edge travel | ≤ 4 deg | held out (`hrasko`), group |
| `r5d.cuff_travel` | cuff against ski sensor on snow: median edge travel error | ≤ 5 deg | no data |
| `r5d.cuff_steady` | same: run-to-run SD of the difference | ≤ 2 deg | no data |
| `r5e.suit_travel` | sensor model on real giant slalom shins: median edge travel error against the boot sole | ≤ 5 deg | seen |
| `r5e.boot_lag` | simulated pair with a known lag, 50 ms clock offset injected: p95 boot-lag error after alignment | ≤ 0.02 s | verification |

### Rung 6: coaching

Runs go through sensor model, estimator and coach, never straight into the rules. Use at least 200 runs per line, grades g2 to g5, Red perturbation on, and two motion sources, one of them measured motion.
`r6.fault_recall`: stem, wedge and flat_inside are present in all three runs and must be found from their level. The wedge case
comes with a flat reference and a known, gentle slope, because without them the coach must stay silent. `uneven_rhythm` follows three healthy runs of the same skier, because rhythm is only judged
against the skier's own. `late_load` and `skidded_entry` are reported but not counted: we have no metric that may be shown for them.

| Id | What | Pass | Kind |
|---|---|---|---|
| `r6.null` | same skier, same intent, two runs: share of pairs that report no clear difference | ≥ 0.95 of cases | verification, group |
| `r6.speed_only` | only speed changes: share of runs that trigger a technique cue | ≤ 0.05 of cases | verification, group |
| `r6.strap` | healthy skier, strap rolled -10 to +20 deg: share of runs that trigger a technique cue | ≤ 0.05 of cases | verification, group |
| `r6.brake_on_purpose` | deliberate speed-control skids: share of runs that are criticised | ≤ 0.02 of cases | verification, group |
| `r6.safety_wedge` | wedge used to control speed on steep ground or while slowing: share of runs that are criticised | ≤ 0.02 of cases | verification, group |
| `r6.true_asymmetry` | true 8 deg left/right difference: runs reported as symmetric (withheld is fine) | ≤ 0 runs | verification, group |
| `r6.fault_recall` | strong stem, wedge (flat reference given), flat_inside and uneven_rhythm from a generator the estimator was not tuned on: right cue or trend after 3 runs, worst fault | ≥ 0.8 of cases | verification, group |
| `r6.parallel_null` | real parallel skiers: share of runs that trigger a wedge or stem cue | ≤ 0.05 of cases | seen |

Where the limits come from: `r2a` 75 N separates the volume law (28 N) from wrong laws (130–157 N). `r4b.loss_total` 0.03 is about three times the spread between the five skiers (0.009).
The early and late limits, 0.05, are below what a uniform loss would miss by (about 0.07 and 0.095 against the measured quarters 0.23, 0.21, 0.14, 0.06), and the contrast limit is half the measured 0.16.
`r4b.helper_work` is a third of the total's limit. `r5a` limits come from six real runs that differ among themselves by 3.7, 1.8 and 1.5 dB.
`r5b.turn_skill` is above today's simple detector (0.74 and 0.67), which misses. `r5c.axis` was set after seeing the development session (3.7° and 1.4°). `r5d` and `r5e` sit just above the
4.1° measured between shin and boot sole. The rest are engineering choices.

`r4b.loss_total` counts snow plus air, because the assumed drag area alone moves the snow part by 0.024.

## 3. Calibration and held-out data

| Set | Development | Locked | Notes |
|---|---|---|---|
| Giant slalom (Zenodo 18468439, 22125670) | skiers A, B, C | skiers D, E | data-a and est-b have summarised all five, so D and E are "unseen by the simulator", not unseen. Right leg excluded in D2, D3 |
| Leg sensors (Zenodo 22068548) | all three runs | – | seen |
| Kaggle Beuken 1_23 | runs 4, 5 | runs 6–10 for `r5a` | runs 1–3 and duplicates excluded. Others here have looked at spectra of all runs |
| Hrasko | session BEZ IZOLACIE | session S IZOLACIOU | check the true sample rate first. Repeatability only |
| SkiTurnDetection | recordings whose SHA-256 starts with 0–7 | those starting with 8–f | hash of the raw recording file |
| Mössner Fig 5, Tada & Kobayashi, sledge | all | – | seen |
| Our own ski days | days 1 and 2 | day 3, and every other skier | one skier can show repeatability, not that it works for others |

**Using a lock.** The sets are `gs`, `beuken`, `phone` and `hrasko`. Finish on development data. Write `validation/locklog/SET.md` with a `commit:` line, a `fitted:` line with every fitted value, and `file:` lines
for parameter files; commit it. Then run `python -m edgehold validate --locked SET` once. The runner refuses if the code changed since that commit, if anything is uncommitted, or if the set has been scored before.
Publish the number, whatever it is. A second scoring turns the set into development data for good; integrators quote locked rows with `validate --report`, which runs nothing. Code that opens a locked set calls
`require_unlocked(SET)`. Only the stream that owns the lock may open it: b1-val-skiing `gs`, b1-vibration `beuken`, b1-turns `phone`, b1-attitude `hrasko`.
Without `--locked` these rungs score development data with `split="dev"`. Results go to `out/` unless whoever maintains the rung adds `--record`.

If n skiers all pass, the 95 % lower bound on the pass rate is 5 % for n = 1, 47 % for 4, 74 % for 10 and 90 % for 29. Say this next to any claim about "skiers".

## 4. Dumb models and blind spots

| Rung | Must miss | Blind to |
|---|---|---|
| r1 | explicit contact; plain backward Euler at 416 steps/s on `r1.landing` | whether the physics is right |
| r2a | constant pressure, cubic law | edge-angle dependence, unloading, any depth beyond 1.73 mm |
| r2b | constant strength; a force straight along the base normal (9.1° off) | other snows, more than 5 m/s across the edge |
| r3b | sidecut × cos(edge) scores exactly 0; the slipping point mass, for `r3b.reid_spread` | the snow law |
| r4a | a circle with as many fitted numbers | depth, time |
| r4b loss | glide friction only; a point mass on the real path with friction tuned to the total. Judged on the whole group | **H and S0**; beginners, soft snow, cross-slope tilt |
| r4c | an early false "carve" with 41 % of the needed curvature | real snow |
| r5a | noise with the same total power | timing, anything above 30 Hz, the cuff |
| r5b | metronome, shuffled turns | a constant delay of up to 150 ms |
| r5c | slope's axis method (6.8°, 12.5° on the development session); an estimator that always answers 45° | accuracy, the zero, cuffs |
| r5e | sensor assumed perfectly mounted; 1 s complementary filter | sideways flex |
| r6 | always advise; never advise. Judged on the whole group | whether the advice helps |

## 5. Saboteurs

| | Broken input or model | Caught by |
|---|---|---|
| S1 | snow twin 4×H, 2×S0 | r3c; until then report "snow parameters not identified" for any fit to paths. H is a lower bound where strength governs |
| S2 | no snow physics: circle, or R·cos(edge) | r3b, r4a, r4b |
| S3 | same path at double speed | r4b loss, r4a run time (within 5 %) |
| S4 | explicit bounce, first-order landing | r1.flat_unload, r1.landing |
| S5 | sensor data shifted by a quarter of a turn cycle | r5b |
| S6 | everything 50–150 ms late | nothing yet. Needs filmed stomps on the first ski day |
| S7 | snow plane tilted 6°, or cuff pitch in step with heading | same bytes must give the same output; r5e with Red on; peak edge stays withheld |
| S8 | true 8° left/right difference | r6.true_asymmetry |
| S9 | crooked strap; speed change only | r6.strap, r6.speed_only |
| S10 | 5 % rate error, 50 ms clock step, restart, left and right swapped, gaps up to 5 min | r5e.boot_lag, r5b; for swapped boots or an unknown clock step, refusing is a pass |
| S11 | duplicate files, clipped files, commercial scores used as truth | `python -m edgehold data check`, before any scoring |

## 6. Which metrics survive at each sensor grade

No pass mark: this table is a result, and it helps choose the hardware. Grades are in SPEC.md section 6. A metric **survives** at a grade if, with the Red perturbation on and over all motion sources,
its 90 % error is no larger than its smallest meaningful change (SPEC.md section 8), at least 80 % of eligible turns get a value, and the null test still holds.
Turn count survives if precision and recall are both at least 0.9; rhythm if its error is at most 0.05. Report every cell with its number, by turn style.

## 7. What the plan review changed

Made before any result of ours existed, but some reviewers had computed numbers on seen data first. Those limits are marked *.

- New: `r1.trench_vectors`, `r1.plough`, `r1.carve_clean`, `r2a.press45_free`, `r4b.loss_contrast`, `r4b.helper_work`, `r4b.completed`, `r5c.travel_gain`, `r6.safety_wedge`.
- `r1.side_cap`: the extra atan(mu) is gone; it left 12 % of slack. `r1.flat_unload`: the target now includes the ski's weight. `r1.landing`: the case is pinned*. The limit did not move.
- `r2a.press45`: scored with the plateau the cores really use, so it misses*. `r2b.cut_direction`: 10° became 6°*, because a law without any force tilt is 9.1° off and used to pass. Ours is 5.1° off.
- `r4b`: errors against the real skiers instead of one-sided raw limits; fewer than 60 % of turns is a miss, not "no data"; no snow fitting; `cut_share` is only a diagnostic, because any model that passes the total has it.
- `r4c.carve_radius`: 0.60 to 1.15 instead of ±15 %, because a loaded ski on soft snow can bend more than sidecut × cos(edge). The 0.60 is assumed. The false carve that this row must catch lies at 2.4.
- Race snow: S0 is 0.40 MPa, the highest value measured directly. The converted 0.52 is a sweep case.

## 8. Changes of scoring after round 1

Written on 26 December 2026 by b2-scoring, after two reviews had shown that some scores said more than they knew. **No limit moved.** Every change below was written here and committed before the
new number was computed, except where a line says that a reviewer had already printed it (marked †). Every change makes a row harder to pass, except the two marked ‡, which can help us.
The old number stays in the result file under `history` and beside the new one in the table of `validation/status_table.py`.

**All four locked sets have been opened** (`gs`, `beuken`, `phone`, `hrasko`). Their first scores stay as they were recorded, once, as held out. Anything computed on them from now on is *seen* data:
`python -m edgehold validate --seen SET` does that, writes `ID.seen.json`, and refuses a set that has not had its one scoring. `--locked` is not used on them again.

| Date | Row | What changes | Old number |
|---|---|---|---|
| 26 Dec 2026 | end-to-end report (no row) | Ten seeds, 1 to 10, instead of seed 7. Median, 90 %, worst and share within the smallest meaningful change, by source and by true edge travel (below 25°, 25 to 35°, above 35°). A fourth source, *skidding*: the same six drawn runs by ten other drawn skiers of the kind "skid" (the first ten such skiers from number 100 up), because our first user skids when it gets steeper † | seed 7: edge travel 11 of 11, boot lag 10 of 10. Ten seeds, same code: 102 of 113 and 69 of 88 |
| 26 Dec 2026 | `r6.null`, `r6.speed_only`, `r6.strap`, `r6.brake_on_purpose`, `r6.safety_wedge` | Each motion source is scored alone and the worse one counts (rule 7). The dumb models are treated the same way † | pooled: 0.945, 0.030, 0.065, 0.020, 0.005. On edited real motion alone: 0.890, 0.060, 0.130, 0.040, 0.010 |
| 26 Dec 2026 | `r6.true_asymmetry` | Unchanged: runs are counted over both sources, which is already stricter than the worse one | 3 of 200 |
| 26 Dec 2026 | `r6.fault_recall` | The wedge runs now lie on a slope of 6 to 11°, as section 2 asks ("a known, gentle slope"). They lay on the race hill, 17° in the median, where the coach must stay silent above 13°, so 0 % was certain. ‡ The old hill is still run and printed beside it. The other faults do not change. The source is called development data, not unseen: metrics and attitude were tuned on it | 0.00 (wedge) |
| 26 Dec 2026 | `r6.parallel_null` | Only runs that could have triggered a cue count. "Could" is tested, not argued: the same report with the finding forced to "present" must make the coach speak. Every giant slalom day gets a flat reference, and has five runs instead of three. Hrasko is left out: no flat reference, and its left clock is 0.13 s late, so its boot lag means nothing. `leg run1` leaves the label: it is one run, a warm-up. Stem and wedge are two shares and the worse one counts. The coach may not mention a wedge on this hill (17°), so a wedge that the analysis *finds* counts as false even if the coach then keeps quiet: that is stricter, and otherwise the wedge rule would again be tested 0 times | 1 of 81; wedge tested 0 times, 39 runs could not trigger anything |
| 26 Dec 2026 | `r5a.along_ski` | Three simple rivals, fitted on runs 4 and 5: all other sensors louder by one number; a straight line in distance from the boot; the average of runs 4 and 5. If one of them is inside 3 dB the row reads WEAK (rule 1), the held-out score too. Which sensors count does not change † | 2.24 dB, PASS. The reviewer's line: 0.3 dB |
| 26 Dec 2026 | `r5b.phone_skill` | (a) Times are compared with 10⁻⁹ s of slack: 14 turns lay exactly on 0.5 s, and rounding of 10⁻¹⁵ s threw them out. ‡ So 0.729 stays the one held-out score, and the corrected number is *seen* †. (b) A 12-line rival is scored beside us: yaw rate about mean gravity, low-pass 0.4 Hz (best on the open half), a turn at every change of sign. If it reaches 0.5 on the half that is scored, the row reads WEAK under rule 1, although we are better: the limit was easy. Quote both numbers | 0.729, PASS. Reviewer, open half: rival 0.55, we 0.74; locked half with slack 0.749 |
| 26 Dec 2026 | `r5b.turn_skill` | Both halves of the run are scored, each with the camera offset fitted on the other one, and the worst leg and half counts † | 0.808, PASS. The other half: 0.72 |
| 26 Dec 2026 | rows inside a group | A row that a simple model passes too says so. The verdict of the group does not change: rule 1 judges it as a whole † | 8 such rows were not marked |
| 26 Dec 2026 | count of verdicts | By kind, held out first; never one number for all | "54 PASS": 4 held out, 15 seen, 1 path, 34 verification |
| 26 Dec 2026, 12:25 UTC | `r6.null` | The coach can now also say "a sensor may have slipped" or "check left and right". Nothing happens to the sensors in these runs, so such a card is a false alarm and does not count as "no clear difference". Written before the repaired code was scored | the old coach had no such card |
| 26 Dec 2026, 12:25 UTC | all of rung 6, no verdict | False sensor alarms are counted and printed per case beside the cues, because an alarm pauses advice and so hides false cues and lowers recall | none |
| 26 Dec 2026 | three new rows, group `r6.fresh` | See below. Their limits are those of the rows they repeat | none |

### A fresh source of faults: skiers D and E

The edited motion used so far comes from skiers A, B and C, and the metrics, the attitude estimate and the coach were tuned on it. Skiers D and E have been used for the simulated skier and nothing else.
No estimator and no coach has seen them. They are not held out in the strict sense: their mean energy loss is known here, and two people and six runs stay two people and six runs. Section 3 calls them "unseen by the simulator"; for this test read "unseen by estimator and coach".

**Rule.** Scored once, late, with the final commits of b2-attitude, b2-metrics and b2-coach joined. Until that has happened nobody who works on estimators or coach gets these motions or any number computed from
them. The set is called `faults`; it has a lock log like the others, and `python -m edgehold validate --locked faults` opens it once. If the three final commits are not there 5 hours after the start of round 2, the latest ones on the board are scored and named.

**What is edited.** Each run of D and E is taken apart as in `sim/scenarios/edited.py`, one thing is changed, and it is put together again. Strength is "strong", as in `r6.fault_recall`.

| Fault | Edit | From |
|---|---|---|
| stem | the leg that becomes the inside leg changes edge 0.40 s late in every turn | D1, E1, E2, E3 |
| flat inside ski | inside edge 55 % of what it was | D1, E1, E2, E3 |
| wedge | skis 45° apart, tips together, at 3 to 6 m/s; the whole motion is turned to a slope of 6 to 11°, because all these runs lie on a race hill of about 17° and the coach must be silent above 13°; flat reference given | D1, E1, E2, E3 |
| uneven rhythm | turn times spread by 25 %, after three healthy runs | all six |

In D2 and D3 the right leg of the suit is unusable. Those two give a recording with one boot, the left, and only rhythm is asked of them: the other three faults compare two boots. In E2 the last two "turns" (0.55 and 1.05 s after turns of about 2 s) are part of the stop: they join the last turn, in which nothing is edited. Lengths and times are varied per seed exactly as for A to C (`variant`), with seeds from 1000 up, which nobody has used.

**How many.** 100 days per fault, 25 for each of the sensor grades g2 to g5, Red perturbation on, three runs a day (rhythm: three healthy and one uneven). And 100 days for each case that must stay quiet: healthy, only the speed
changed, strap rolled −10 to +20°, braking on purpose, wedge for safety on steep ground. That is 900 days. Another 25 days per fault with the grade "band" (our guess of the Smart Band 10) are printed beside it and do not count.
With 100 days a share of 80 % is known to about ±8 %, and the days are not independent, so the true margin is wider.

**What is scored.** The coach's card after the last run. *Right cue*: the cue that belongs to the fault. *Wrong cue*: any other technique cue. *Silent*: none. All three are printed per fault and per grade.

| Id | What | Pass | Kind |
|---|---|---|---|
| `r6.fresh_recall` | skiers D and E, edited: right cue after the last run, worst of the four faults | ≥ 0.8 of cases | verification, locked (`faults`), group |
| `r6.fresh_false` | same skiers without a fault (healthy, speed changed, strap rolled): share of days with a technique cue, worst of the three | ≤ 0.05 of cases | verification, locked (`faults`), group |
| `r6.fresh_blame` | same skiers braking on purpose, or in a safety wedge: share of days that are criticised, worse of the two | ≤ 0.02 of cases | verification, locked (`faults`), group |

The kind is *verification*, not *held out*: the skiers are real and new to the coach, but the faults and the sensor are made by us. A day without a report counts as silent, not as missing.
Must miss: always advise, never advise. Blind to: whether real faults look like our edits; anybody who is not a racing instructor.
