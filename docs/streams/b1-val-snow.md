# b1-val-snow: snow and ski model against published measurements

Stage BUILD, 25 December 2026. Code: `validate/rungs/r2_snow.py`, `r3_ski.py`, `r4a_sledge.py`, tests in `tests/val_snow`. Numbers are for core A b44b78a and core B 48a7877; grooves of core A were made with 28ace86. Recorded rows are in `validation/results`.

## Summary: what is and is not supported

**Nothing here is validation in the strict sense.** All data had been published and looked at, one skier or one snow at a time. A pass means "not contradicted".

| Row | Core A | Core B | Limit | Reads |
|---|---|---|---|---|
| `r2a.press45` pressing at 45°, ceiling 0.40 MPa | 278 N | 278 N | 75 | **MISS**, known in advance |
| `r2a.press45_free` same, no ceiling | 28 N | 28 N | 75 | pass |
| `r2a.press0` flat | 8 N | 8 N | 75 | pass |
| `r2b.cut_strength` cutting force | 9 % | 9 % | 20 % | weak: a law without force tilt passes too |
| `r2b.cut_direction` its direction | 5.2° | 5.2° | 6° | pass; without force tilt 9.1° |
| `r3b.radius_skill` radius of a real carved run | −0.05 | −0.05 | > 0 | **MISS** |
| `r3b.reid_spread` edge below and above 45° | 5.3 | not scored, too slow | 5 | weak: a slipping point mass gets 6.7 |
| `r4a.sledge_skill` sledge against a circle | 0.41 m | not scored, too slow | 0.1 m | pass, but see below |
| `r3a.bend`, `r3c.track_depth` | – | – | | no data |

**Supported**
- *How the force on a cutting edge points.* 15° predicted from 45 and 90° within 5.2°.
- *A groove has to be remembered.* Without trench memory core A's sledge runs 15 m off the surveyed track of the tighter turn; with it, 1.7 m.
- *A free ski leaves sidecut × cos(edge) at low edge angles about as real slalom skis do.* On Reid's 13 m course core A is 10 % off the measured medians at 10 to 50°, sidecut × cos(edge) 82 %. On the 10 m course the plain formula is better (17 against 25 %).
  The paper gives no speeds; 12 and 10 m/s are our guesses.
- *There is a ceiling on the pressure under a ski base.*

**Not supported, or contradicted**
- *The height of that ceiling.* Our 0.40 MPa for race snow is 3 to 4 times too low (next section), and 0.086 MPa for a recreational piste probably as well. It changes groove depth and hardly anything else.
- *Bending on snow.* The real ski bends about twice as much next to the boot as either core says.
- *Radius from edge and load.* On the one measured run the cores do no better than sidecut × cos(edge). That run is noisy (±25 % per arc) and partly skidded.
- *Core B in motion.* Its `trial()` took over 800 CPU seconds per simulated second here, so the two rows that need long runs could not be scored for it.
- *Depth above 45° of edge.* The law itself allows two steady states there, so depth under the boot is not one number.

## Which reading of S0 is right?

Federolf (ETH thesis 2005, open) pushed a metal plate into real pistes **along its own normal**, at 20 to 60° and to 19 mm depth. The force is the base force itself, so the question "side free or side held" does not arise.

(The figure shows measured points of the thesis and is not published. With the tables of data/SOURCES.md, `python validation/predictions/plots.py plate` draws it.)

| Law, one snow for all eight runs on the racing piste | Error of the force | Leaving one edge angle out |
|---|---|---|
| min(H z, 0.40 MPa), our cores | 67 % | 67 % |
| H z, no ceiling | 60 % | 85 % |
| min(H z, S): S = 1.3 MPa, H = 1.1 N/mm³ | 24 % | 33 % |
| min(H z, S (1 + π/2 − edge)): S = 0.80 MPa | 21 % | 29 % |
| S + H z, as Federolf wrote it | 28 % | 46 % |

- `r2a.press45` therefore misses because the ceiling is too **low**, not because there is none. With 1.43 MPa (0.80 × the angle factor at 45°) the law gives 86 N (side free) and 28 N (held) on Mössner's figure 5.
- Why too low: 0.04 to 0.40 MPa is the stress at which snow shears off *sideways* from a blade. Pressing into snow meets several times that.
- Where the presets came from: Mössner turned Federolf's lines p = B + A·depth into H and S that are **added**. We put them into a **minimum**.
- Other snows: a second hard piste 0.4 to 0.6 MPa at 30° and 0.1 to 0.3 at 55°; Federolf's "average" piste about 0.3; an indoor hall 0.07. A factor of 20 between snows.
- Limits of this: the second piste is fitted badly by every form (43 to 56 %), repeated runs scatter by a third, and the plate length (0.10 m) is worked out from two figures because it is not printed.
- **Recommendation**, for whoever owns the law after this stage: sweep 0.30 MPa (recreational) and 1.3 MPa (race) as the likely values, and let the plate test of the first ski day decide. No preset and no limit was changed.

## The other comparisons

**Bending on snow.** Thorwartl 2023 measured the ski type our stiffness was fitted to, while carving at 56° with about 1340 N. Curvature per metre, tail to tip, three sensors behind the boot and three in front:

| | L1 | L2 | L3 | L4 | L5 | L6 | RMS error |
|---|---|---|---|---|---|---|---|
| measured, read off a figure, ±0.02 | 0.08 | 0.19 | 0.24 | 0.19 | 0.12 | 0.13 | |
| core A, clean carve, S0 0.086 MPa | 0.10 | 0.10 | 0.11 | 0.12 | 0.09 | 0.06 | 47 % |
| core B, same | 0.10 | 0.09 | 0.11 | 0.12 | 0.09 | 0.06 | 48 % |
| core A, 4° of attack (tried afterwards) | 0.03 | 0.08 | 0.12 | 0.13 | 0.11 | 0.07 | 47 % |
| tan(edge) / sidecut, no snow at all | 0.08 | 0.08 | 0.08 | 0.08 | 0.08 | 0.08 | 59 % |

More load, a higher ceiling, or stiffness halved or doubled do not close the gap. In a clean carve the edge lies in its own groove, and that alone fixes the bending near tan(edge) / sidecut. So the real ski was not lying in its groove along its whole length, or the
sensors read high (they were calibrated on a bench, with a dynamic correction factor of 0.78). Not decided.

**The sledge.** Slope, edge, friction, start and measured snow from the paper, nothing fitted, core A:

| Track | Core A | Circle, nothing fitted | Circle, radius fitted | Their model, snow adjusted | Run time, core A / measured |
|---|---|---|---|---|---|
| 62 m, giant slalom ski | 1.58 m | 1.98 m | 0.70 m | 0.31 m | 9.4 / 9.6 s |
| 38 m, carving ski | 1.70 m | 2.14 m | 0.54 m | 0.17 m | 8.0 / 8.0 s |

The run time is within 5 %, so saboteur S3 (double speed) is caught. The pass is fragile: mass and stiffness are not in the paper, and it fails with half the bending stiffness (2.57 m on the long track) or with 150 kg (2.06 m on the short one). With 50 kg or double stiffness it is
better, 1.3 to 1.4 m. A circle allowed one number beats every case. Roll had to be held (see mistakes below). Supporting evidence at most.

**Reid.** With yaw left to the snow alone, a ski at 50° of edge or less and 12 m/s swings broadside and spins; at 60 and 70° it holds its line. So the rung has a skier who steers once the attack passes 4°. Two of 18 runs still drifted by more than 5 % in radius between the last two quarters. The slipping point mass gets 6.7 on the same row,
which is why a pass can only read WEAK.

**Shape of a loaded ski** (Federolf figure 69, 3000 N, 39 and 53°). With the sidecut fitted at 39°, core A gives the edge at 53° within 1.4 to 2.6 mm; reading error is 3 mm. A plain arc does as well (1.5 mm). No information about the snow.

**Predictions.** `validation/predictions`: standing prints, plate test and grooves on three snows, three readings of the ceiling, both cores. The cores agree up to 40° of edge. Grooves at 50° and more cannot test the snow because of the two steady states.

## What I looked for and did not find

- The 2013 sledge paper (10.1111/sms.12035): abstract only. Federolf 2006 and 2010, Theile 2009, Truong 2023: publisher pages refuse the download; not opened. The ETH repository refuses scripts; the same thesis is open at dora.lib4ri.ch.
- No open data with track depth against load and edge while skiing. No raw data behind Thorwartl 2021 to 2023 ("on request").
- SoothSki is said to hold stiffness of over 4700 skis; I saw that only in search results.

## Mistakes and changes on the way

- My first circle fit read radii a third too low; found because the arcs did not add up to the change of heading. Fixed before any core was scored.
- In `r3b.reid_spread` the steering skier was added, and the radius was taken from the whole path instead of a median, after seeing the first runs of core A.
- The sledge first had a centred mass 0.40 m up and tipped over after 7 s, then 0.28 m and tipped after 7.5 and 5 s. Roll is now held. I did not try other settings.
- An early posting (#529) reported depths of 2.6 to 3.2 mm on race snow. That was step length in core A, since fixed.

## Protocols, written before the numbers

### r3b.radius_skill on Federolf's run (25 December 2026, before any radius was computed)

CRITERIA.md lists this row as "no data". The thesis of P. Federolf (ETH 2005, open) has one run of two carved turns with edge angle, force along the ski normal and position of
both skis. The limit stays as it is: skill > 0, above and below 45° apart.

- **Arcs.** Per ski and turn, windows of 0.40 s one after the other, starting at the first moment when |edge| ≥ 15° and force data exist, as long as the edge keeps its sign and |edge| ≥ 15° in the whole window. No window is dropped afterwards.
- **Measured radius.** Least-squares circle through the 20 positions of the ankle in the window (`federolf2005_run.csv`).
- **Model input.** Mean |edge|, mean force along the ski normal, load position = sum of moment / sum of force, limited to ±0.30 m, mean speed. Ski: sidecut 14.5 m, waist 67 mm, everything else the default `Ski`.
  Snow: S0 = 0.065 MPa, the level measured in that hall above 40°; H = 0.16 N/mm³ (default). Nothing is fitted. Sweeps: H 0.022 to 0.21, S0 off, bending stiffness ×0.5 and ×2, edge ±5° (the author's error).
- **Score.** 1 − RMSE(core's `steady_carve` radius) / RMSE(14.5 m × cos(edge)), over arcs with mean |edge| ≥ 45° and < 45°. The smaller of the two is the value.
- **Beside it.** One constant radius (mean of the other arcs), the slipping point mass, and the same score for the loaded outside ski only.
- **Weak points known in advance.** One skier, one run, one snow. The edge comes from the shank, 5° error. The author says the skis drifted for part of each turn, and `steady_carve` cannot slip.

- **Added before any core ran, after checking the noise of the data.** Radii over 5 m are uncertain by about ±25 % (a smooth 5 cm error in the video track is enough), and the first arc of the right ski, 5.8 m, cannot be right: it would need
  well over the measured force. So the same comparison is also made on something far less noisy: the change of heading over all windows of one ski in one turn, measured from the direction of travel at both ends, against the sum of distance / radius.
  Printed in the note, not scored.
- **Changed before any core ran.** My first circle fit was algebraic and read low: the arcs of the right ski in turn 1 added up to 131° of heading where the ski turned 103°. The true least-squares circle gives 104°.

### r3b.reid_spread

Fixed by CRITERIA.md: slalom ski, sidecut 12.5 m, 12 m/s, 700 N along the snow normal, flat snow, edges 20 to 70°, S0 in 0.04 to 0.40 MPa.

- The ski carries a point mass of 700 N / g at the sole, held at the given edge, speed held at 12 m/s by a pull along the path. Free: height, sideways motion, yaw and pitch, so yaw and pitch moment on the ski are zero and the turn radius
  follows from the side force: R = m V² / side force. Marched through `trial()` until steady, from a straight glide.
- Radius from speed / turn rate over the last quarter of the run. A case counts if the attack under the boot is below 5°; a case that is not steady is reported as such.
- Snow: race hardness with S0 = 0.40 and recreational hardness with S0 = 0.086 and 0.04 MPa. The value is the worst ratio of these three.
- Beside it: R = max(12.5 cos(edge), V² / (g tan(edge))), and 12.5 cos(edge) itself, which scores 99 by the rule for a zero below the line.

- **Changed after the first run of core A.** I had left yaw to the snow alone. From 20 to 50° the ski must slip, and then an unsteered ski swings broadside and spins; that is no test of a radius, and the criterion asks for "attack under 5 deg".
  So the skier now turns the ski back once its attack passes 4°, with 105 N m per further degree. The unsteered result is kept: at 60 and 70° the ski holds its line by itself, at 50° and below it spins.
- **Added before any core ran, not a criterion.** Reid's figure 6 plots the points themselves, so they can be read off below 50° (`reid2020_fig6.csv`). Compared: the median radius per 10° of edge (10 to 50°) on each course with the free ski of this rung,
  sidecut 14 m as in the paper, 700 N, 12 m/s, recreational snow; beside it 14 m × cos(edge) and the slipping point mass. Number: mean absolute error of log radius, as a percentage. Load and speed are not in the paper, so 10 m/s is printed as well.

### r4a.sledge_skill

- A rigid sledge on two parallel skis, both held at 35°, stepped freely on a 13° slope from the start heading and speed of the paper's table. Friction 0.07. Snow hardness and strength as **measured** beside the track (0.67 N/mm³ and
  150 kPa; 0.12 and 57 kPa). Nothing is fitted, so the circle gets nothing to fit either: start point and heading given, radius = nominal ski radius × cos 35°.
- Not in the paper, therefore swept and declared: mass 50, 100, 150 kg, bending stiffness ×0.5, 1, 2. The value uses the middle case. Best and worst case are printed.
- Error: largest distance of a surveyed point from the computed track (their equation 8). Value = circle error − model error, worse of the two tracks. Run time within 5 % is reported (saboteur S3).

### Ski bending on snow, no criterion (written before any core had been run)

Thorwartl et al. 2023 (Sensors 23:3997) measured the bending of an Atomic Redster G7 at six places while carving. SPEC's default stiffness was fitted to a bench test of this ski type, so the snow is new to it.

- Input: edge 56°, 1340 N along the base normal in the middle of the boot, 10 m/s, sidecut 19.6 m, tail −0.85 m, tip +0.97 m, waist 68 mm, default stiffness. Snow "compact": recreational H with the three ceilings 0.086, 0.30 MPa and none.
- Compared: mean bending curvature over each 100 mm sensor. Number: RMS error over the RMS measured. Error of the reading about 0.02 of 0.17 per metre, that is 12 %.
- Beside it: tan(edge) / sidecut, the bending a ski needs to lie with its whole edge in a flat surface (0.076 per metre everywhere).
- Load × 1.2 (insoles read low) and bending stiffness ×0.5 and ×2 are printed.
