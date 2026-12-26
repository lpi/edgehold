# b2-val-snow: how strong is the snow, and why does the real ski bend twice as much?

Round 2, 26 December 2026. Follows [b1-val-snow.md](b1-val-snow.md). **Every data set here has been looked at before.** A pass is a regression check, never validation. Core A numbers are for 530774d unless a table says otherwise.

## Summary

- **There is a ceiling on the pressure under a ski base, and on a racing piste it is 3.6 times higher than ours:** 1.4 instead of 0.40 MPa at 45°. The preset `race_plate` was filed in commit dcd8455 before it was scored. With one edge angle left out it is 29 % off; ours is 67 % off, a law without a ceiling 85 %.
- **It does not carry over to other snow.** Other pistes need 0.18 to 0.27 of it, a ski hall 0.07. One number per snow has to be measured.
- **It does not repair `r2a.press45`.** The recorded miss stays 278 N. With the filed ceiling it would be 86 N, still over the limit of 75. A law without a ceiling gets 28 N.
- **Hardly anything but groove depth depends on it.** Grooves are half to a third as deep. No radius verdict changes. The sledge changes by up to 0.6 m, for better and worse.
- **The bending gap is not explained.** Of ten causes tried, three survive as parts of an answer and none is enough. With the ski's stiffness taken from its bench test the gap is wider than round 1 thought.
- **The plate test of the first ski day can settle the ceiling on ordinary piste**, not on race snow. Predictions are filed.

## One table: every published snow test, three ceilings

| Test, all seen data | Today's ceiling | Filed ceiling | No ceiling | Limit |
|---|---|---|---|---|
| Federolf's racing piste, one angle left out | 67 % | **29 %** | 85 % | – |
| Federolf's second piste, one factor fitted | 46 % | 44 % | 56 % | – |
| Federolf's slope of 19 runs, one factor | 28 % | 27 % | 28 % | – |
| Federolf's average piste, one factor | 25 % | **16 %** | 35 % | – |
| Federolf's ski hall, one factor | 26 % | **18 %** | 51 % | – |
| Mössner figure 5, 45°, `r2a.press45` | **278 N, the scored miss** | 86 N | 28 N (`r2a.press45_free`) | 75 N |
| Mössner figure 5, flat, `r2a.press0` | 8 N | same, the ceiling is never reached | same | 75 N |
| Tada and Kobayashi, cutting at 15°, no strength refitted | 11 % at 0.086 MPa | 193 % (average piste), 26 % (hall) | 169 % | 20 % |
| Federolf's run, `r3b.radius_skill` | **−0.04** | −0.03 | +0.01 | > 0 |
| Reid's slalom, `r3b.reid_spread` | **5.26** | 5.1 to 5.3 | 5.5 | 5 |
| Sledge, `r4a.sledge_skill` | **0.54 m** | 0.41 m | 0.41 m | 0.1 m |
| Bending of a carving ski (section 3) | 48 % | 58 % | 58 % | – |

Bold in the middle column of a scored row: the value that counts. In Tada's row the strength belongs to another, much weaker snow; `r2b` itself fits it, and passes at 9 %. It shows again that strength is a property of one snow.
No law wins everywhere. The plate tests need a ceiling, figure 5 does not show one, and the paths cannot tell.

**Proposed to b2-law** (board #716): the presets, and the factor 1 + π/2 − edge on the rest strength. b2-law declined the factor for this round, because 29 against 33 % is moderate evidence. I agree. Until then the factor is put into S0 case by case (`plate_snow`).

## Part 1: how much pressure can snow take?

`python -m edgehold.validate.rungs.r2_snow` prints this. All data seen before; each law has its own hardness and level, both fitted on the racing piste only.

| Test | `race_plate`, filed | One ceiling, no angle factor | Today: 0.40 MPa | No ceiling |
|---|---|---|---|---|
| A. Racing piste, fitted | 21 % | 24 % | 67 % | 60 % |
| A. One edge angle left out | **29 %** | 33 % | 67 % | 85 % |
| B. Mössner figure 5, hardness fitted on 4 loads, worse side (limit 75 N) | 86 N, miss | 98 N, miss | 278 N, miss | 28 N |
| B. Same, nothing fitted, side free / held | 114 / 65 N | 99 / 98 N | 190 / 102 N | 243 / 201 N |
| C. Second hard piste, nothing fitted | 410 % | 415 % | 86 % | 914 % |
| C. Same, one factor k | **44 %**, k = 0.18 | 47 % | 46 % | 56 % |
| D. Slope with 19 runs, one factor k | 27 %, k = 0.27 | 28 % | 28 % | 28 % |
| D. Typical average piste, one factor k | **16 %**, k = 0.27 | 20 % | 25 % | 35 % |
| E. Indoor hall, one factor k | **18 %**, k = 0.07 | 26 % | 26 % | 51 % |

- **There is a ceiling, and on a racing piste it is about 1.4 MPa at 45°, not 0.40.** By the rule written beforehand it is supported on A, C, D and E. On figure 5 it is not: with the hardness fitted, a law without a ceiling is better (28 N) and the filed one misses the limit. With nothing fitted the filed one is better.
- **The number does not travel.** Unchanged, it is wrong by a factor of 4 to 15 on every other snow. One strength per snow is needed: about 0.4 MPa at 45° on Federolf's average piste, 0.25 on his second hard piste, 0.10 in the hall. So today's 0.40 for "race" is right for an average piste and 3.6 times too low for his racing piste, and today's 0.086 for "recreational" is close to his ski hall.
- **The angle factor** lowers the error by over a tenth on A, D (typical line) and E and hurts nowhere, which meets the rule. The evidence is moderate: D and E are straight lines Federolf drew himself, and on the racing piste the pressure at 20° is lower than at 30°, against the factor.
- With the factor on the rest strength too, Tada and Kobayashi's cutting test does not suffer: 9.7 % (now 9.4 %) and 5.2° (5.2°).

## Part 2: what changes with the ceiling, and with the repaired core

Scored values keep the snow and strength fixed by CRITERIA and the round 1 protocols. Everything with the filed ceiling or none is printed beside and not scored. Round 1 core: 387f7cb. Repaired: 530774d (yaw, path inside a step, wall memory per depth).

**Sledge** (Mössner 2006), largest deviation from the surveyed track in m, 62 m / 38 m track. Circle with nothing fitted: 1.98 / 2.14.

| | Ceiling = measured shear strength, scored | Filed ceiling, from the measured hardness | No ceiling |
|---|---|---|---|
| Round 1 core | 1.58 / 1.69 | 0.98 / 2.10 | 0.98 / 1.75 |
| Repaired core | **1.36 / 1.61** | 0.78 / 1.73 | 0.86 / 1.73 |
| repaired, 50 kg | 1.20 / 1.26 | 0.70 / 1.46 | |
| repaired, 150 kg | 1.58 / 1.87 | 1.18 / 1.96 | |
| repaired, half the stiffness | 2.93 / 2.15 | 1.35 / 2.50 | |
| repaired, double stiffness | 1.24 / 1.27 | 0.70 / 1.35 | |

- `r4a.sledge_skill`: 0.41 → **0.54 m** with the repaired core (limit 0.1), run time still within 2 %. At 150 kg it now passes (0.27; it was 0.08). Half the stiffness still fails with either ceiling. A circle that may fit its radius beats every case (0.70 / 0.54).
- A higher ceiling halves the error on the long track and makes the short one slightly worse. I had expected less than 0.3 m of change: wrong, it was up to 0.6 m. With the round 1 core the filed ceiling would have been a miss (0.04), with the repaired one it passes (0.41). So this row prefers no ceiling to another.

**The other rows.**

| Row | Round 1 core | Repaired core | Filed ceiling | No ceiling |
|---|---|---|---|---|
| `r3b.radius_skill`, must be > 0 | −0.05 | **−0.04**, miss | −0.03 | +0.01 |
| `r3b.reid_spread`, at least 5 | 5.25 | **5.26**, weak | 5.3 (race_plate), 5.1 (average) | 5.5 |

- **Radius.** No ceiling moves the skill by more than 0.05, on a run whose single arcs are uncertain by 25 %. The +0.01 without a ceiling is noise, not a pass. Core B: −0.05, −0.03, −0.01.
- **Reid.** The slipping point mass still gets 6.7, so the row stays weak. Radii change by 2 % or less with the ceiling.
- **Groove depth is what changes.** The same free ski, 700 N, repaired core, depth under the boot in mm:

| Edge | 20° | 30° | 40° | 50° | 60° | 70° |
|---|---|---|---|---|---|---|
| race, 0.40 MPa | 2.0 | 2.5 | 3.0 | 3.5 | 4.3 | 5.6 |
| race_plate | 1.0 | 1.2 | 1.4 | 1.6 | 1.9 | 2.6 |
| recreational, 0.086 MPa | 4.0 | 5.8 | 7.7 | 10.5 | 12.6 | 18.7 |
| average piste, race_plate × 0.27 | 1.8 | 2.3 | 2.7 | 3.5 | 4.5 | 6.6 |
| recreational hardness, no ceiling | 2.2 | 2.7 | 3.2 | 3.6 | 4.2 | 5.1 |

The filed average piste and a piste without any ceiling leave almost the same groove. So one groove cannot tell those two apart; the plate can.


## Part 3: why does the real ski bend twice as much?

`python -m edgehold.validate.rungs.r3_ski bending`. Error = RMS over six sensors / RMS measured. First number `recreational` snow, second `average`. L3 and L4 are the sensors next to the boot; measured 0.24 and 0.19 per metre.

| Cause, one at a time | Core A, round 1 | Core A repaired | L3 / L4, recreational | Verdict |
|---|---|---|---|---|
| round 1 case, clean carve | 47 % / 56 % | 48 % / 58 % | 0.11 / 0.12 | 47 % is the gap to explain |
| 1. load on 0.05 m of ski, not 0.30 | 49 % / 58 % | 50 % / 60 % | 0.11 / 0.11 | **rejected**, as expected |
| 2. partly skidded, 4° | 47 % / 53 % | 47 % / 53 % | 0.12 / 0.13 | no change |
| 2. partly skidded, 8°, the best of 2 to 15° | 33 % / 53 % | 33 % / 53 % | 0.15 / 0.14 | contributes on soft snow with our stiff ski, **rejected** with the measured one (last rows) |
| 3. edge rising through 56° at 200°/s | 59 % / 62 % | 59 % / 63 % | 0.08 / 0.09 | **rejected** |
| 3. edge falling through 56° at 200°/s | 41 % / 54 % | 45 % / 54 % | 0.12 / 0.10 | **rejected**, although it moves bending to the rear |
| 3. full edge change just before | 59 % / 60 % | 58 % / 62 % | 0.09 / 0.09 | **rejected** |
| 4. measured values × 0.78 | 35 % / 45 % | 36 % / 48 % | 0.11 / 0.12 | **survives as a part**: a fifth of the size at most, and only if the 2023 paper left the factor out |
| 5. softer middle, bench stiffness | 56 % / 60 % | 57 % / 63 % | 0.10 / 0.09 | true, but **rejected** as the cause: the gap grows |
| 6. sensor places of the bench paper | 56 % / 52 % | 56 % / 57 % | 0.11 / 0.09 | probably true, **rejected** as the cause |
| 7. edge 66°, not 56° | 28 % / 37 % | 28 % / 40 % | 0.16 / 0.17 | **survives as a part** in size, wrong in shape: L1 at the tail far too high |
| 9. bumps of 6 mm (added) | 48 % / 53 % | 48 % / 53 % | 0.12 / 0.09 | **rejected** |
| 10. load × 1.5 (added) | 46 % / 61 % | 46 % / 61 % | 0.12 / 0.14 | **rejected** |
| 8. all strengths × 0.5, 8° (added) | 19 % | 19 % | 0.19 / 0.17 | would explain it with our stiff ski, which is not the real one; groove 21 to 37 mm |
| 8. all strengths × 0.25, 8° (added) | 23 % | 23 % | 0.22 / 0.21 | would explain it with our stiff ski, which is not the real one; groove 21 to 37 mm |
| 5 + 6, clean, recreational | 66 % | 66 % | 0.10 / 0.05 | worse than round 1 |
| 5 + 6, 8°, recreational | 64 % | 64 % | 0.11 / 0.07 | worse than round 1 |
| 5 + 6 + 8 × 0.25, 8°, outer | 36 % | 36 % | 0.18 / 0.13 | **survives as a part** |
| 5 + 6 + 8 × 0.25, 8°, inner | 34 % | 34 % | 0.11 / 0.09 | **survives as a part** |
| 5 + 6 + 8 × 0.25, 8°, steered | 52 % | 52 % | 0.11 / 0.07 | over 37 %, so by the rule no explanation |
| same, measured × 0.78, outer | 22 % | 22 % | 0.18 / 0.13 | best case, three things adjusted |
| same, measured × 0.78, inner | 20 % | 20 % | 0.11 / 0.09 | best case, three things adjusted |
| same, measured × 0.78, steered | 40 % | 41 % | 0.11 / 0.07 | over 37 %, so by the rule no explanation |

**What the bench test adds.** The paper that calibrated these sensors shows the whole ski under load. Our stiffness is 11 % high at the two sensors behind the boot, 22 to 33 % low in front and 45 % high in the middle (570 N m² measured, ours 820). Round 1 also had the sensors 9 to 13 cm too close to the boot. Corrected, the gap **grows**: probably because a ski that is soft in the middle can sink there without bending its ends, and our snow lets it.

**What the measured shape says without any snow law.** Moment = measured stiffness × measured curvature. In the skidded turns the two sensors next to the boot at the back read what a ski pressed *evenly* along its rear half would show (0.13 and 0.19 against 0.14 and 0.17 measured); in front the real ski carries less than that. Our snow leaves the ends almost unloaded: load per metre follows depth, and the ends lie shallow.
Seen as depth: with the shape measured in the carve, a ski on a flat surface would have its edge 3 to 4 mm deeper under the boot than at the outer sensors.

**Verdict.** Not explained. No single cause and no combination brings all three measured states under 37 %. What is left, in order of how much it could matter:
1. The snow under a moving ski is much weaker than under a plate, or its force does not grow with depth as ours does. A quarter of the recreational strengths comes closest, but asks for grooves of 40 mm in snow the authors call compact.
2. The sensors. The 2023 paper does not say whether the factor 0.78 was applied. The filter at 0.2 Hz lies near the length of a turn pair, so the zero may be off by about 0.03 per metre.
3. The roll angle comes from a sensor in the insole and may be low. 10° more would do for the size, not for the shape.

**What would decide it:** groove depth and ski bending on the same turn. On the first ski day the depth of one clean groove at a known edge angle separates cause 1 from the rest, 40 mm against 5 to 15 mm.

## Part 4: predictions for the first ski day

[validation/predictions](../../validation/predictions/README.md), dated 2026-12-26, for today's ceiling, the filed one and none. The old set is unchanged.
- **Plate, 12 readings.** Depth at 40 kg over depth at 5 kg does not depend on hardness when there is no ceiling: 2.8 on any snow. On ordinary piste the filed ceiling gives 4.9, today's 7.6. In 2000 made-up tests 12 readings see the filed ceiling 93 % of the time, and today's always.
- **On race snow the filed ceiling shows in only 7 % of made-up tests.** Forty kilograms are not enough.
- **Prints and grooves** test the numbers the plate gives. The grooves of core A are still being computed.

## r3a.bend is no longer without data

The bench test of an Atomic Redster G7 (Thorwartl 2021) was in a paper round 1 already used. Fitted on one load, the largest error at the others is 2 %, limit 10 %. **It reads WEAK and always will: any linear beam passes.** Its use is the stiffness along the ski. At the same length our ski sags 53 mm under 230 N, the real one 58; its middle is 45 % too stiff and its front too soft. I propose the measured curve (`BenchSki`) for a later round; changing the default now would move every simulated skier.

## Expectations that were wrong

- The sledge moves by up to 0.6 m with the ceiling, not by less than 0.3.
- The softer, measured ski was expected to close the gap when skidding. It widens it.
- Bumps were expected to raise L3 by 0.03 to 0.06. They raise it by 0.01.

## Limits and mistakes

- Core B: its marching runs still cost 560 CPU s per simulated second, so Reid and the sledge are not scored for it. It ignores a measured stiffness without a warning (told b2-core-b), so it takes no part in cases 5 and 6. In clean carves of the plain ski it agrees with core A within 4 points.
- My first sledge run with other ceilings handed the snow over as the time step and gave only NaN. The runner had hidden the reason; it prints it now, and a test covers it.
- Causes 8, 9 and 10 were added after the first results. The combined case 8 has three adjusted things for three states. Read them as a hint, not a fit.
- That the 2023 ski has its sensors where the 2021 ski had them is assumed. The middle of the boot is taken as the middle of the binding, uncertain by about 5 cm.
- Core A's later hash 4e5052f repairs rare unsolved steps. All sledge steps here were solved, so I did not rerun.

## Protocols, written before the numbers

### 1. The pressing ceiling (filed before any score)

**Preset** `race_plate` in `validation/predictions/pressing_ceiling.json`: H = 0.96 N/mm³, P = 0.80 MPa, ceiling under the base S(a) = P (1 + π/2 − a), on the sidewall P (1 + a). H and P are fitted on Federolf's racing piste (figure 68, eight runs) and on nothing else.

**Why that angle rule.** Slip-line theory for a smooth face pressed into a plastic body: the pressure is 2c (1 + θ), θ being the angle between the face and the free surface through which the slip lines turn, π/2 − a here. The cutting term of SPEC 4.2 already has this factor. So P means the same thing as S90: the strength at a face standing at 90°, measured at rest.

**Not blind.** b1-val-snow had already seen about 28 to 86 N on Mössner's figure 5 and 43 to 56 % on the second piste. The commit fixes numbers and rules, it does not make the tests blind.

**Scores.**
- A. *Racing piste, one edge angle left out in turn* (20, 30, 40, 45, 55, 60°): relative RMS error of the force.
- B. *Mössner figure 5, 45°.* As the criterion does it: H fitted on the first 4 loads, RMSE on the last 3, side free and side held, the worse counts, beside the limit of 75 N. Also with nothing fitted (H and P from the preset): RMSE over all 7 loads.
- C. *Second hard piste* (figure 40, 30 and 55°). First with nothing fitted. Then with ONE factor k on both H and P, because snows differ in strength; k multiplies the whole force, so what is tested is the angle rule and the shape.
- D. *Average piste.* (i) Federolf's 19 runs on one slope (figure 49): mean pressure at 5 mm, averaged over the runs of each edge angle, because his graphs do not pair A with B. (ii) his typical "average" line, B + A·depth, at 30 and 55° and 3, 5, 10 and 15 mm. One factor k each.
- E. *Indoor hall*, his line, same points, one factor k.
- Rivals through the same code, each with its own H and level fitted on the racing piste: today's 0.40 MPa; one ceiling without angle factor; no ceiling. In C, D and E every rival gets its own k.
- **Reading.** The angle factor "helps" on a snow if it lowers the error by more than a tenth of itself against the ceiling without the factor. It goes into the law only if it helps on at least two of A, C, D, E and hurts on none. The ceiling as such is supported on a snow if it beats both today's 0.40 MPa and no ceiling there.

### 2. Why does the real ski bend twice as much? (filed before any of these runs)

**New facts from reading the papers again, before any run.**
- The bench paper (Thorwartl 2021) plots the shape of this very ski under 100 to 230 N. That gives its stiffness along the length: EI = moment / curvature, from the difference between two loads so that the rest shape drops out. With the binding on, the middle has 570 N m², not our 820. Double integration of the read curvatures gives 0.253 mm/N of deflection, the paper 0.250.
- It also gives the sensor places on a scale: 0.65, 0.53 and 0.41 m behind the middle of the binding, 0.45, 0.57 and 0.69 m in front. Round 1 had read 0.56 to 0.32 from a cartoon. Same ski type and same layout of foils (9 behind, 15 in front); that the 2023 ski has them at the same places is an assumption. The tail is then 0.74 m behind and the tip 1.08 m ahead.
- Two more states can be read from figure 3 of the snow paper: the inner ski while carving, and the outer ski in *skidded* turns. At 42° with 831 N the skidding ski bends 0.17 per metre behind the boot, almost four times tan(edge) / sidecut. So bending follows load, not only the groove.

**Runs.** Core A, 81 nodes, 10 m/s. One change at a time against the round 1 case: 56°, 1340 N, clean carve, ski and sensor places as in round 1. Two snows: `recreational` (0.086 MPa) and `average` (race_plate × 0.27). Number: RMS error over the six sensors / RMS measured; also L3 and L4, the two next to the boot.

| | Cause | Change | What I expect |
|---|---|---|---|
| 1 | shorter load | sole length 0.30 m → 0.05 m | nothing at the sensors (under 0.01): the groove fixes the shape |
| 2 | partly skidded | attack 2, 4, 8, 15° | best of all alone, but not enough with our stiff ski: L3 about 0.12 to 0.15 |
| 3 | second edge change | edge rolled through 56° at 100 and 200°/s, up and down, and a full change from −56 to +56° in 0.6 s | less than 0.03 at L3 |
| 4 | factor 0.78 | measured values × 0.78, in case the 2023 paper left the factor out | removes a fifth, leaves L3 at 0.19 against 0.11. The 2022 paper states the factor as applied and shows curvatures just as large, so it cannot be the main cause |
| 5 | softer middle | EI from the bench test | nothing in a clean carve; much when skidding |
| 6 | sensor places | places and ski ends from the bench paper | L1 gets better, L3 hardly changes in a clean carve |
| 7 | edge read too low | 66° instead of 56° | L3 up to 0.14, evenly along the ski, so the wrong shape |

**Reading.** Error today 47 %. *Explains*: 25 % or less (twice the reading error). *Contributes*: at least a fifth lower, 37 % or less. *Rejected*: anything else. Causes 5 and 6 are measurements, not guesses, so all combinations use them; then attack is the one free number. A combination counts only if the same attack-free settings also bring the inner carving ski and the outer skidding ski below 37 %, because one free number can be tuned to one state.

**Two causes added after the first runs** (none of the seven had closed the gap; with the bench stiffness it grew). Filed before their own runs:

| | Cause | Change | What I expect |
|---|---|---|---|
| 8 | snow far weaker in motion than in a plate test | all strengths (S0 and S90) × 0.5, 0.25, 0.12, clean and at 8° of attack | towards an evenly loaded ski: 0.09, 0.21, 0.30 behind and 0.30, 0.26, 0.20 in front if load per metre is even on each side of the boot. The rear can be met, the front will be too high; needs grooves of 20 mm and more |
| 9 | rough piste | bumps of 3 and 6 mm RMS, 0.15 to 2 m long, mean over 1.5 s | hard snow then loads the ends more often, L3 up by 0.03 to 0.06 |

### 3. The other rows with the new ceiling (filed before their runs)

The scored values keep the snows and strengths that CRITERIA and the round 1 protocols fixed. Beside each stands the same computation with the filed ceiling, and with none:
- **r3b.reid_spread**: `race_plate` and `average` (race_plate × 0.27). Each case has one edge angle, so the angle factor goes into S0.
- **r3b.radius_skill**: race_plate × 0.068, the factor fitted on Federolf's line for that same hall in test E, instead of the 0.065 MPa of round 1.
- **r4a.sledge_skill**: the paper gives hardness H and shear strength p*. The shear strength is not a pressing strength, so the ceiling follows from the measured H alone: k = H / 0.96 N/mm³, P = k × 0.80 MPa, at 35° 1.10 MPa (62 m track) and 0.20 MPa (38 m track). Nothing is fitted. The sweeps of mass and stiffness are repeated with it.
- **Expected**: depths fall by a factor of 2 to 3, radii move by a few percent, the sledge changes by less than 0.3 m, so no verdict changes. r3b.radius_skill stays a miss, because that run is noisier than the difference between the laws.
- All of it is run on core A before and after its repair, so that the effect of the ceiling and of the repair can be told apart.
