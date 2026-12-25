# Validation criteria

Frozen on 25 December 2026 after the plan review, before any simulator, estimator or coach of this project has produced a result. From the build stage on no limit moves. A miss is reported as a miss. The machine copy is `criteria.json`; `python -m edgehold validate` scores against it. What the review changed, and which limits were set after seeing a number, is in section 7.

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
