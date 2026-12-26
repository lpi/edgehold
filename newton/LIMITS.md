# Limits for the Newton checks, written before any run of this stream

25 December 2026, b1-newton. Newton 1.9.0, Warp 1.20.1. Nothing here sets a parameter of the ski simulator.
The Tada & Kobayashi numbers and the results of our first trials (docs/background.md) were known to me, so nothing below is blind.
Every run is listed in `results/`, failures too. Limits do not move after this commit. Later additions go under "Addenda", dated.

## A. Gate: closed forms at the settings of the snow run

"Same settings" means same cell, step, particles per cell and jitter, solver chain, iterations, tolerance, elastic modulus, damping, bed height and slice width.
Only the tool, the bed length, the walls and the strength differ.

| Check | Limit |
|---|---|
| A1 elastic column, smooth walls: slope of force on strain x M x area | within 5 % of 1 |
| A2 flat smooth punch 16 mm wide on cohesive snow, mean of the last quarter of 2 mm depth, against (2 + pi) k | within 15 % |
| A3 only if a rate law is used: punch force at 10 times the speed / force at 1 times, against 10^n | within 10 % |

I may search over steps, iterations, solver chain, jitter and basis until A1 and A2 pass together. That search is finished and written down before the first cutting run.
If nothing passes both, every snow result is labelled "unverified". The finer-cell and shorter-step variations need their own A1 and A2.

## B. Newton's own snow material (M2) and cohesive snow (M1) on the cutting tests

Data: `data/digitised/tada2005.csv`, square cuts only (gamma 90). Cut depth 5 mm (paper: 3 to 6 mm), density 554 kg/m3, tool friction 0.1 (assumed).
M2 is the snow-ball example's snow: friction 0.5, tensile ratio 0.2, hardening 5, dilatancy 1, start at Jp 0.975. One strength (yield pressure) is fitted, at 90 deg and
3 m/s, to 67 +- 2 kPa. M1 has no friction, no volume change and one strength, fitted the same way.

- Primary value: mean over 35 to 45 mm of travel, the window newton-a used. The force is reported against travel to at least 100 mm.
- B1: horizontal pressure at 45 deg (145) and 15 deg (205) each within 20 %.
- B2: force direction within 10 deg of measured at both.
- B3: smaller error than the one-line law fitted at the same single point, `P = S90 (1 + pi/2 - a) v^0.47`, at both angles (its errors: 17 % and 25 %).
- B4: halving the cell, halving the step and changing the seed each move the 45 and 15 deg values by 15 % or less.
- B5 robustness: the ratio of each angle to 90 deg is worked out in 10 mm windows centred on 20, 40, 60, 80 and 100 mm. If the B1 verdict is not the same in all five, the result is
  "depends on cutting length", which is not a pass.

## C. Rate-dependent strength (M1R: M1 with k = k1 (slip speed)^0.47)

Slip speed is the particle's shear rate times 1 mm. The exponent 0.47 is the strip law's, which was fitted to this same data, so it is not a prediction. One amplitude is fitted, at 90 deg and
3 m/s. Predicted without refitting: 90 deg at 5 m/s, 45 deg at 1, 3 and 5, 15 deg at 3 and 5 (six points).

- C1: median error over the six 20 % or less.  C2: both 15 deg points within 20 %.
- C3, worth its cost: median error at least 5 percentage points below the one-line law fitted at the same single point, and no worse at the two 15 deg points.
- C4: B4 and B5 apply. Halving the cell is also run with the 1 mm length replaced by the cell size.
- What I expect, before running: the speed effect comes out right by construction, because force on a rate-power-law solid scales as speed^n whatever its shape.
  The 15 deg points should stay too low, because a common speed factor cancels out of the ratio between angles.

## D. Trench rule of SPEC 4.3, qualitative

Square edge at 45 deg, frictionless, plane strain, pressed straight down at 0.2 m/s to e = 4 mm, lifted clear, moved sideways, pressed again. M1 and M2, both with their strength from B.
"Fresh" is a single press on undisturbed snow. Force is vertical unless stated. The rule's own answer is in brackets.

- D1 never pulls: force at least -2 % of the peak.
- D2 lets go at once: force below 10 % of the peak after lifting 0.5 mm (rule: a few hundredths of a mm).
- D3 same place again: below 10 % of the peak until 75 % of the old depth, then at the old depth at least 80 % of the peak (rule: 0, then 100 %).
- D4 same place, work of pressing again to the old depth at most 10 % of the first press (rule: 0.1 %).
- D5 going 2 mm deeper than before: within 20 % of a fresh press to the same depth.
- D6 moved 2 mm to the base side: |side| / vertical above 0.5 while a fresh press has below 0.15 (rule: 1.0, because the wall has lost contact), and vertical 35 to 75 % of
  fresh (rule: 50 %).
- D7 moved 12 mm to the base side, clear of the old trench: within 20 % of fresh.

Each on two seeds, and once each with half the cell and half the step. A verdict that changes among these is "not settled".

## E. Joints: Newton's Featherstone solver on the CPU at 832 steps/s

- E1 small swings of a single, a double and a five-link pendulum: every natural frequency within 1 % of the closed form or of the exact linear eigenvalues.
- E2 boot-cuff-shank chain (docs/background.md), dampers off: all joint frequencies within 1 %, shell clamped and shell free.
- E3 same chain with dampers on: decay rate and damped frequency within 1 % of the exact linear eigenvalues, for modes with a damping ratio below 0.9.
- E4 one large swing (90 deg) of a single pendulum: period within 1 % of the elliptic integral.
- E5 against b1-skier-sim's multibody part, snow removed, same masses, joints and start: joint angles within 1 % of their range over 1 s, or an explained difference.
- Each also at 416 and 1664 steps/s, to show the trend. Verification only.

## Addenda

**1. 25 December 2026, before any cutting run and before the gate search had returned a result.** I opened the paper itself
([J-STAGE](https://doi.org/10.14845/jskisciences2003.3.11), pages 12 to 19). Until now nobody here knew the cutting length. It says:

- The specimen is 300 mm long; the part that is cut stands 50 mm wide and 30 mm high. One pass is cut. The value used is the mean of 5 to 10 samples near the middle of the specimen, so after
  about **150 mm** of cutting. In its Fig. 12 (45 deg edge, 45 deg attack, 3 m/s, 5 mm) the force is level from about 20 mm to 200 mm.
- Snow crushed to under 1 mm, pressed to 554 kg/m3, cut within 30 min, so not sintered; -4.2 C; a 14 mm disc pushed in met 304 kPa. Cut snow was seen flying off at 3 and 5 m/s.

So the 35 to 45 mm window is not what was measured. Added, with the same 20 %, 10 deg and 15 % limits:

- **The verdicts of B and C are taken in the window 125 to 175 mm**, with a bed 30 mm high. The 35 to 45 mm values are reported beside them, with their own verdicts.
- B6 steady: the 45 deg force in the window centred on 200 mm is within 15 % of that centred on 75 mm, as in Fig. 12.
- B5's windows become 45, 75, 100, 150 and 200 mm.
- The gate (A) is run with 30 mm of snow too, since the bed height is one of the shared settings.
- No free fit to the 304 kPa. It is reported against the strengths fitted at 90 deg, as an independent look at whether the strength makes sense.

**2. 25 December 2026, search for settings finished, still before any cutting run.** All tries are in `results/gate_search.jsonl`, `gate_search_void.jsonl` (my start-up shock, void) and
`diag_column_*.jsonl`. What came out:

- Newton's defaults (strain constant in each cell `P0`, contact on grid nodes `S2`) fail the column at 0.30 to 0.83 of the right stiffness, whatever the iterations. One lattice run gave 1.02, but
  another lattice gave 0.74, so that was luck, not a pass.
- Contact carried by the particles (`pic`) and strain linear in each cell (`P1d`) pass both checks: column 0.955 and 0.978, punch 1.12 and 1.14, at 0.05 ms and 500 iterations. On a 2 mm slice, 150
  iterations and 0.1 ms gave the same numbers (0.93 for the column, which is why the slice stays 4 mm).
- Settings for the snow runs: `results/settings.json`. The gate is run again at exactly those, two seeds, and at the fine cell and the short step.
- New, for speed: snow more than 70 mm ahead of the edge or 40 mm behind it is switched off. Checked by one run without that.
- The fine cell costs 8 times as much, so it is run over 47 mm of cutting only, and compared in the 35 to 45 mm window. This weakens B4 for the 150 mm window, and is reported as such.
- D's half-cell variation is dropped for cost. D is then only checked for seed and step.

**3. 25 December 2026, 07:35. The gate rejected the 0.1 ms step** (column 0.916 on both seeds, 0.911 at the fine cell; `results/rejected/`). No cutting run had finished. The base step is now
0.05 ms, where the column gives 0.990 and the punch 1.123; "short" is 0.025 ms, and the fine cell runs at 0.025 ms.

**4. 25 December 2026, 08:15, after five fitting runs of M2 at 90 deg and before any 45 or 15 deg run had finished.** Newton's snow breaks off in chunks: the force swings between 20 and
100 kPa every 30 to 40 mm. At five strengths from 1.47 to 1.97 MPa the 125 to 175 mm window gave 54, 55, 60, 94 and 57 kPa in no order, while the mean over 25 to 175 mm gave 48, 47, 50, 53
and 51. So the 50 mm window measures single chips. The paper's force is level from 20 to 200 mm, so the two windows stand for the same measured number. Therefore, for all materials:

- Strengths are fitted on the mean over **25 to 175 mm** ("long"). Same target, 67 +- 2 kPa.
- Verdicts are given for both windows. For 125 to 175 mm the force is first scaled so that the 90 deg run gives 67 in that window. Different verdicts mean "depends on the window", not a pass.
- C's seven points use the long mean.

**5. 25 December 2026, 08:40. The moving window of addendum 2 is withdrawn, and the seven M2 fits made with it are void** (`results/rejected/window_*`; no 45 or 15 deg run had finished). With the
snow beyond 70 mm switched off, a slab slid out through the missing front: a flat 37 kPa whatever the strength, then a jump near the end of the bed. The same case with the whole bed gave 10 to
400 kPa in bursts (`look_M2_90_whole.json`). From now on the whole bed is computed and held as in the paper: 300 mm long, base fixed, both ends free. Addendum 4 stays: the bursts are real for
this material, so the long mean is still the better measure. The fine-cell runs use a 120 mm bed.

**6. 25 December 2026, 10:45, after M1 and M1R at 15 deg, before any M2 run at 45 or 15 deg.** Pictures of the snow showed that at 15 deg it jams under the whole sloping face of my tool, which is
62 mm long, like a ski. The paper's cutters are 40 mm deep along the travel (its Fig. 7), so their face is 41 mm long at 15 deg. The 15 deg cases, and M1 at 45 deg, are run again with the
paper's face length (`*_face40`). Both are reported. The paper's cutter is the fair comparison with the measurement; the 62 mm tool is what a ski would do.

**7. 25 December 2026, 10:50. Correction to addenda 4 and 5.** With the base held, Newton's snow cuts steadily at its own strength: 106, 106, 107, 107, 106 kPa in five blocks of 30 mm at 1.5 MPa. The
bursts came from the badly held bed, not from the material. The long mean stays as the measure, since it now makes no difference at 90 deg.

**8. 26 December 2026, 04:45, after the 47 mm fine-cell runs of M1.** Halving the cell lowers the force by 23 % at 90 deg, 14 % at 45 and 5 % at 15 deg. The variation limit (15 %) was set for
45 and 15 deg and is met, but the ratio to 90 deg, on which the prediction rests, moves by up to a quarter. So the B1 verdict of M1 could be a product of the cell. Added before running: M1 with
0.5 mm cells and its **own** strength fitted at 90 deg, the paper's cutter, 100 mm of cutting on a 200 mm bed (what fits the GPU), mean over 75 to 100 mm, and the 1 mm cell on the same bed beside
it. Same limit, 20 % at both angles. If the two cells give different verdicts, the verdict of M1 is **"not settled: depends on the cell"**, not miss and not pass.

**9. 26 December 2026, 05:40. Result of addendum 8: the verdict of M1 depends on the cell.** Errors at 45 and 15 deg: -26 % and -28 % with 1 mm, -8 % and -6 % with 0.5 mm. So M1 is "not settled", and
every verdict in B and C that was reached with 1 mm cells is open. Added before running:

- **Third cell, 1/3 mm** (15 cells in the depth of cut), M1, paper's cutter. It only fits on a smaller block, so all three cells are run on the same one: 150 x 20 mm, 75 mm of cutting, mean over 50 to
  75 mm. Errors after scaling the 90 deg run to 67. Verdict: **pass** only if 0.5 and 1/3 mm are both within 20 % at both angles and their predictions differ by 10 % or less. If they are within 20 %
  but differ by more, "within 20 % at the cells tried, not converged". Otherwise "not settled".
- The 1/3 mm cell passes gate A first (step 1/60 ms), or its result is reported as unverified.
- **M2 and M1R with 0.5 mm cells**, own strength, same bed as addendum 8, all three angles. Their misses stand only if they also miss there.
