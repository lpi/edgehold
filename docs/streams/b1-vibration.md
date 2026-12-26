# Ski vibration: simulated against ten real sensors (rung r5a)

Stream b1-vibration, 25 December 2026. Code: `src/edgehold/sim/roughness/`, rung `validate/rungs/r5a_vibration.py`, tests `tests/vibration/`.

## Result

One number (snow roughness, 7.8 mm) was fitted on runs 4 and 5 under the boot. Then runs 6 to 10 were scored once.

| Row | Held out, runs 6–10 | Limit | White noise of the same strength | Runs 4–5 (seen) | Verdict |
|---|---|---|---|---|---|
| `r5a.band_low`, 0.5–3 Hz underfoot | 0.7 dB | 4 | 0.3 | 0.9 | WEAK |
| `r5a.band_mid`, 3–10 Hz | 0.8 dB | 3 | 1.6 | 0.7 | WEAK |
| `r5a.band_high`, 10–30 Hz | 1.8 dB | 3 | 1.3 | 1.4 | WEAK |
| `r5a.along_ski`, 10–30 Hz along the ski, nothing fitted | **2.2 dB** | 3 | 6.3 | 2.4 | **PASS** |

**What that supports:** the model knows how a real ski flexes and rings on snow. The level rises along the ski as measured, within 3.6 dB at every counted sensor, and on runs 4 and 5 the tip and tail ring at the measured frequencies.

*Corrected on 26 December 2026 (b2-scoring): `r5a.along_ski` is now WEAK. Three guesses that know no snow and no ski, only the levels of runs 4 and 5, come closer on runs 6 to 10 than the simulator's 2.24 dB: a straight line in distance from the
boot 0.25 dB, the average of the two runs 0.17, one number for all sensors 1.11. The simulator is not fitted to those levels and they are; but the row cannot be quoted as support for it.*

**What it does not support:** the underfoot rows prove nothing. Noise passes them too, and beats the model on two of three. And the model is **wrong about skidding**: it says a skid shakes the ski far more than a carve, the real runs hardly show it (section 7).
The pass along the ski is not a wide one: guessed leg values move it by as much as the limit.

This is one ski, one skier, one slope, one day. Runs 6 to 10 are the same skier on the same slope on the same afternoon, so this is held-out data but not a new situation.


## 1. The real side

Beuken et al. 2024 (Sensors 24:1805, data on Kaggle, Apache 2.0): ten motion sensors along the right ski, a Blizzard Bonafide 180, one skier, one warm day, one easy blue slope.
Runs 4 and 5 are open. Runs 6 to 10 were locked until the one scoring.

What the files really hold, where the paper is silent or differs:

- **Order and position.** File columns 1 to 5 run from the binding to the tip, the reverse of the paper's figures. 6 is under the boot, 7 to 10 run to the tail. Positions come from the recordings: when the
  ski is swung by hand, the difference between two accelerometers gives their distance (R² 0.91 to 1.00). They agree within about 2 cm with the paper's photo scaled to 180 cm. The photo's "10 cm" bar does not: spacing is 12.4 cm.
- **Rate** 714.3 Hz, steady, with 34 and 50 gaps, the longest 0.37 s. Windows that touch a gap are dropped.
- **Range.** ±32 g and ±250 °/s, not the ±16 g and ±2000 °/s in the paper. The gyro clips up to 5 % of the time near the tip. By the 1 % rule the two tip-most sensors and the tail sensor drop out. Accelerometers clip under 0.1 %.

Levels in dB re 1 g², after a 30 Hz low pass, over moving windows of 4 s (44 in run 4, 37 in run 5):

| Position, m | −0.70 | −0.57 | −0.45 | −0.32 | 0 | 0.39 | 0.51 | 0.63 | 0.76 | 0.88 |
|---|---|---|---|---|---|---|---|---|---|---|
| \|a\| 0.5–3 Hz, run 4 | −3.5 | −7.1 | −10.7 | −11.9 | **−14.3** | −11.9 | −10.5 | −6.9 | −2.9 | 1.3 |
| \|a\| 3–10 Hz, run 4 | −3.3 | −6.7 | −8.2 | −8.6 | **−9.4** | −9.2 | −8.6 | −6.8 | −4.1 | −0.5 |
| \|a\| 10–30 Hz, run 4 | −1.8 | −3.4 | −4.6 | −5.3 | **−7.4** | −4.9 | −3.5 | −1.4 | 0.9 | 3.0 |
| square to the ski, 10–30 Hz, minus underfoot, run 4 | 12.4 | 8.8 | 5.3 | 3.3 | 0 | 4.6 | 6.5 | 9.5 | 13.1 | 16.9 |
| same, run 5 | 12.4 | 9.1 | 6.2 | 4.0 | 0 | 5.7 | 7.7 | 10.6 | 14.0 | 17.5 |

Underfoot in run 5: −13.5, −8.0, −7.0. In run 4, windows full of turning are 5 to 7 dB above gliding ones in every band (14 windows against 6). Speed is not controlled there, so this is not a skid effect.

**How this skier skied.** From the underfoot sensor alone: the direction of travel (integrated sideways acceleration) follows the direction of the ski 0.40 to 0.45 s later, the two differ by 15 to 17° (SD), and edge follows path curvature with r = 0.97.
These are pivoted, skidded turns at roughly 7 m/s, not carved ones. Speed is not measured. It comes from assuming that ski and path swing equally wide, so it is good to about ±2 m/s.

## 2. Snow surface

`Roughness(amplitude, seed)` is a frozen random height field, usable as `Terrain.bump`. Along any line its spectrum falls as k^−w. **w = 2 was fixed before any comparison**, from the only measurement of groomed snow we found:
[Fassnacht et al. 2026](https://doi.org/10.3390/glacies3010004) give fractal dimensions equal to w = 1.92 (roughness board, 32–300 mm) and 2.38 (scan, 48–440 mm). Beyond 0.44 m, where most of the scored band lies, it is an extrapolation.
`amplitude` is the rms height of waves between 0.3 and 3 m long, and is the only fitted number.

## 3. The simulated ski

Core A (7e18d21; it still misses its own ploughing check `r1.plough`), 81 nodes, 1664 steps per second, recreational snow preset, no snow number changed. The ski is led along the slow motion (below 1 Hz) of runs 4 and 5. A boot rides on it, free to shake in three directions and to pitch, with a leg spring and damper
up to the body. Everything above 1 Hz has to come out of ski, snow and leg.

| Quantity | Value | Where from |
|---|---|---|
| length, boot position | 1.80 m; 0.78 m from the tail | paper; photo and rigid-body fit |
| waist, sidecut radius | 98 mm, 18 m | retailers' and reviewers' sheets, through a search |
| ski mass | 2.13 kg + 0.41 kg electronics | reviewer's scale (quoted by a search engine; the page would not open); paper |
| **bending stiffness** | 780 N·m² in the middle, 35 at the ends | **fitted to a real test of this ski**: the ring-down in the paper's Fig 7 (`stiffness.py`), 11.05 Hz and the shape at five sensors within 0.025 |
| damping | 1 % | same test: 1.1 % at large, 0.5 % at small swings |
| camber 4 mm, tip 0.20 m long and 50 mm high, GJ = 0.36 EI | | guesses |
| boot + binding + foot | 4.2 kg | binding from the paper's weights, the rest guessed |
| leg spring 13 kN/m, damping 0.35; ankle 600 N·m/rad, 0.3; pitch inertia 0.15 kg·m² | | guesses, set before any comparison and not changed after |
| skier | 72 + 8 kg, 65 % on the outside ski | paper (75 and 69 kg); guess |

That stiffness is almost the project's default (820 and 60), which was fitted to another ski.

## 4. Does it look like the real ski?

![spectra](b1-vibration/spectra.png)
![levels](b1-vibration/levels.png)

The figures show the 7 mm runs, next to the fitted 7.8 mm; the dashed line covers five of the 22 pieces.

- **The resonances are in the right place, and nothing was tuned to them.** Tip: 15 Hz simulated, 16 Hz real. Tail: 29 to 31 Hz simulated, 31 Hz real. This follows from the stiffness measured in the lab test plus the snow law.
- The simulated peaks are too tall and narrow. A real ski on snow loses more energy than 1 % damping gives.
- Along the ski the model rises too steeply from the boot, most of all towards the tail (1 dB too much towards the tip, 3 to 4 dB towards the tail).
- Above about 50 Hz the real underfoot sensor feels much more than the model. Boot, binding and the sensor's own mounting are not modelled. Do not use the model there.
- **The fitted amplitude is believable.** 7.8 mm in 0.3 to 3 m waves means, for a k^−2 surface, about 3.4 mm rms on a 0.6 m board. Fassnacht measured 3.5 mm on groomer tracks, 0.8 mm between them and 5 mm on natural snow (read off their Fig 7). The first includes the groomer's teeth,
  which our surface leaves out.

## 5. Are the peaks numerical?

Element size and step halved together (161 nodes, 3328 steps/s, five pieces, 7 mm): every |a| level changes by 0.3 dB or less, the levels along the ski by 0.2 dB or less. No peak moves by a whole hertz. From 100 to 350 Hz the change is under 1 dB. So the peaks belong to the model, not to its grid.
(An earlier version of core A changed by several dB above 150 Hz when refined. The final one does not.)

## 6. What the answer hangs on

One change at a time, five pieces, underfoot levels in the three bands and the 10–30 Hz level along the ski relative to underfoot (mean over nine sensors), in dB. Rows down to the snow presets ran at 5 mm on an earlier core A, the rows below at 7 mm on a later one.

| Change | 0.5–3 Hz | 3–10 Hz | 10–30 Hz | along the ski |
|---|---|---|---|---|
| foot, boot and binding 3.2 / 6.0 kg | −0.2 / +0.1 | −0.1 / +0.3 | −0.3 / +0.2 | +0.4 / −0.4 |
| leg spring 6 / 30 kN/m | +1.5 / −2.2 | +0.1 / −0.4 | +1.3 / −1.8 | −1.7 / +2.4 |
| leg damping 0.15 / 0.7 | +4.0 / −3.0 | +0.5 / +0.4 | +2.1 / −2.0 | −2.6 / +2.7 |
| ankle 200 / 2000 N·m/rad | −0.3 / −0.3 | −0.2 / −0.1 | +0.2 / −0.1 | +0.5 / −0.3 |
| speed 6 / 9 m/s | −1.4 / +1.9 | −1.6 / +2.3 | −1.7 / +1.9 | +1.1 / −0.3 |
| outside ski carries 80 % | −0.9 | +0.3 | −0.4 | +0.4 |
| snow preset spring / race | −0.1 / +6.5 | −0.2 / +2.2 | −0.1 / +2.6 | −0.0 / −1.3 |
| no strength plateau | +5.8 | +1.7 | +2.3 | −2.4 |
| surface slope w 1.6 / 2.4 | +0.2 / +0.7 | +0.0 / −0.0 | +0.9 / −1.1 | −0.3 / +0.5 |
| ski damping 0.5 / 3 % | +0.1 / −0.2 | −0.0 / −0.0 | +0.0 / −0.2 | +0.0 / −0.7 |
| bending stiffness × 0.7 | +0.8 | +0.8 | +0.3 | −0.7 |
| shorter, flatter tip | +0.1 | +0.0 | +0.0 | −0.5 |
| ski 2.13 kg | +0.0 | −0.1 | −0.1 | +0.1 |
| ski never skids (attack 0) | −2.6 | −3.0 | −6.1 | +1.3 |

The guessed leg spring and damper matter most: within their plausible range the along-ski numbers move by up to ±3 dB, as much as the limit of the row. So r5a.along_ski cannot tell a slightly wrong ski from a slightly wrong leg.

## 7. Skidding against carving, 8.5 to 35 Hz

**In the model a skidding ski shakes far more. In the real data it hardly does. Do not build a skid measure on simulated vibration.**

Steady turns in the model (25° edge, 16 m radius, 8 m/s, 5 mm roughness, four surfaces each):

| Ski turned in beyond its path | 0° | 5° | 10° | 20° | 30° |
|---|---|---|---|---|---|
| level underfoot, dB re 1 g² | −14.8 | −9.4 | −6.2 | −1.2 | +1.9 |

The same regression on real and simulated runs 4 and 5 (0.6 s windows, level against attack and edge together; block bootstrap, 95 %):

| | per 10° of attack | per 10° of edge |
|---|---|---|
| real, run 4 | +0.7 (0.2 to 2.1) | +3.1 (1.5 to 4.1) |
| real, run 5 | +0.4 (−0.3 to 1.7) | +2.2 (0.4 to 2.6) |
| simulated, run 4 script | +4.4 (4.0 to 4.8) | −0.7 (−1.3 to −0.1) |
| simulated, run 5 script | +4.5 (4.1 to 5.0) | −0.8 (−1.1 to −0.3) |

So the model gets the overall level right for partly the wrong reason: too quiet when it carves, too loud when it skids, and it misses that the real ski shakes more on edge. Caveat: attack in the real runs is our own estimate from one sensor. Its errors flatten the real slope,
but a sixfold difference would need errors much larger than the signal. One possible cause, not tested: in the model the tail runs in a perfectly smooth groove, while real snow breaks and leaves crumbs.

## 8. What this means for 25, 50 and 104 Hz sensors

From the **real** underfoot signal. A boot cuff will be softer by an unknown amount.

| Rate | Share of the 8.5–35 Hz band it can see | Error folded into the 0–5 Hz signal, g rms per axis: no low pass / low pass at half the rate / at a quarter |
|---|---|---|
| 25 Hz | 30 % | 0.40–0.45 / 0.06 / 0.02 |
| 50 Hz | 79 % | 0.26–0.30 / 0.04 / 0.01 |
| 104 Hz | all | 0.16–0.19 / 0.03 / 0.007 |

**For a cheap watch, "does it filter before it thins out the samples" matters more than its rate.** Two thirds of the acceleration power above 0.5 Hz lies above 35 Hz. The tip and tail resonances (16 and 31 Hz) are out of reach at 25 Hz, and the tail one at 50 Hz.
No threshold for any product feature is taken from simulated snow.

## 9. What these rungs cannot show

- White noise of the same strength passes the three underfoot rows, because the real |a| spectrum there is nearly flat from 0.5 to 30 Hz. Those rows are WEAK at best. Only `r5a.along_ski` makes noise fail.
- `band_low` mostly tests that runs 6 to 10 were skied like 4 and 5, whose slow motion leads the simulated ski.
- One ski, one skier, one slope, one day. Nothing here is about a cuff.
- Core B gives the same interface, but reads the surface point by point through Python and is about 50 times too slow for this (#554). So r5a has been scored on core A only.

## 10. Use it

```python
from edgehold.sim.roughness import Roughness
bump = Roughness(0.0078, seed=1)            # fitted on Beuken runs 4 and 5
core = make_core("a", terrain=Terrain(slope=0.2, bump=bump), nodes=81)
```

`python -m edgehold.sim.roughness.predict sweep OUT.npz --amp 0.007 --seeds 0 --jobs 5` simulates (about 4 CPU minutes per 13.6 s piece), `... fit` and `... freeze` make `prediction.json`, `python -m edgehold validate r5a` scores the open runs,
`python -m edgehold.sim.roughness.plots SWEEP.npz` draws the figures, `... .skid SWEEP.npz` runs the regression, `... .stiffness` refits the ski.

