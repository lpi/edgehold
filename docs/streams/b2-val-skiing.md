# b2-val-skiing: where does the first quarter of a giant slalom turn lose its energy?

26 December 2026. Skiers A to E, all seen data. Section 1 was written and committed (8a0dfd2) before any number in it was computed.

The stream stopped before its final score. The integration replay below uses the joined code and the frozen skier.

## 1. The puzzle: predictions first

Known beforehand, for skiers A to C only: in the first quarter of the turn the measured snow force has a part along the measured ski of 0.127 to 0.175 (as a loss coefficient) for A and C, where friction explains 0.054.
For B it is 0.055 and 0.077, and the loss sits across the ski. Both skis of A and C start the turn at 0 to 6° of attack, B's at 10 to 16°. Time shifts of 50 ms do not remove it.

Notation: `f` is the measured snow force per weight (track, suit lean, air removed), `x` and `y` the measured ski directions in the snow, `load = |f|`, `lat = |f·y| / load`, `along = −f·x / load`.

**H1, the heading is wrong.** Snow pushes square to the ski plus 0.054 of friction. The suit's boot heading is off by δ while the skis swing. Then `along = 0.054 + lat · tan δ`.
**H2, a real brake along the ski.** The heading is right, and something the law lacks takes 0.07 to 0.12 of the load along the ski.
**H3, processing.** Smoothing, the suit clock or the rebuilt antenna arm move loss from one place to another.
**H4, the two feet differ.** The mean of both headings hides a wedge or stem: one ski is across the travel, the other is not, or both push against each other so that the net side force is small.

| Number | H1 says | H2 says | Separates because |
|---|---|---|---|
| N1. Loss coefficient at the moment of the edge change, when the net side force is zero | about 0.054 plus what smoothing leaks in | 0.054 plus most of the brake | a wrong heading cannot turn a force that has no sideways part into a brake. **No heading enters this number** |
| N2. Line `along = b0 + b1 · lat` over the first quarter, all turns | b0 near 0.054, b1 near tan 15° = 0.27 | b0 of 0.12 to 0.17, b1 near 0 | same reason, away from the exact moment |
| N3. The heading error δ each sensor would need: left foot, right foot, left shank, right shank | differs between sensors of one skier by about its own size (5° or more), and foot against shank twists by about δ inside a rigid boot | the same for all four within about 3° | four sensors do not fail alike, one force acts on all. Weak against an error of the whole suit |
| N4. δ against yaw rate over the whole turn | a late heading gives δ = delay × yaw rate in every quarter | no such line | says which kind of heading error |
| N5. δ in left against right turns, and against compass direction | a magnetic fault follows compass direction, so left and right differ | mirror image | |
| N6. Core A at the measured pose and load, pivoting | brake along the ski stays below 0.02 | 0.07 or more | is there a mechanism at all |
| N7. Made-up runs, one built as H1 and one as H2, both with the real loss by quarter, through the same loader | | | gives the numbers N1 and N2 to expect after smoothing, and shows whether smoothing alone (H3) can make 0.07 |
| N8. The same for D and E (seen data) | | | two more skiers |

**Verdict rule.** N1 and N2 are compared with the two made-up worlds of N7, per skier. H1 or H2 is accepted if both numbers lie nearer to its world by more than two standard errors over turns, on A and C both. H3 is accepted if a made-up run
without wrong heading and without brake shows more than half of the excess. A brake that grows with the side force would look like H1 in N1 and N2; only N3 and N6 can speak against that, and if they do not, the answer is "not decided" with
a list of what would decide it. No heading is changed to fit a loss at any point.

## 2. What came out

Script: `tests/val_skiing/first_quarter.py` (`split`, `phases`, `numbers`, `sensors`, `assumed`, `clocks`, `clocked`, `pivot`). Loss along the measured ski in the first quarter, as a coefficient. Pure gliding is 0.054; a made-up skier without any
fault reads 0.040 to 0.060 after the same smoothing and loader.

| | A | B | C | D | E |
|---|---|---|---|---|---|
| turns | 44 | 28 | 15 | 15 | 45 |
| as in the files (the puzzle) | 0.151 | 0.064 | 0.150 | 0.119 | 0.092 |
| skis and boots added to the mass centre | 0.109 | 0.033 | 0.118 | 0.079 | 0.055 |
| and the suit read by a clock without force in it | 0.115 | 0.072 | 0.101 | 0.084 | 0.080 |
| standard error over turns | 0.007 | 0.004 | 0.031 | 0.011 | 0.005 |
| same made-up skier, no fault | 0.046 | 0.050 | 0.040 | 0.045 | 0.060 |

**Fault 1, ours: the mass centre has no skis and boots in it.** The paper says their mass was added to the feet. The published file does not have it: its mass centre lies 11 to 17 mm from the one computed from bare body segments, and about
0.1 m from where 12 kg at the ankles would put it. At the edge change the body speeds up and slows down against the feet by up to 0.3 g, so the missing mass looks like a brake early in the turn and like a push late.
The simulated skier's mass centre does include its gear, so the scorer compared unlike things. A made-up skier with the same omission shows the same false brake (+0.03). Gear mass by the paper's rule is 11 to 13 kg; the length of the skis, 1.85 m, is assumed.

**Fault 2, ours: the suit's clock is late for B and E.** The loader sets the clock so that the body leans the way the force points. Two other clocks contain no force, speed, loss or foot heading:

- *Smooth snow.* Ankles hung below the antenna must run on a smooth surface. On made-up runs this finds a planted 125 ms within 1 ms.
- *Bobbing* before the first and after the last turn: height of the antenna against height of the head above the feet.

| ms to add to the loader's clock | A1 | A2 | A3 | B1 | B2 | C1 | D1 | E1 | E2 | E3 |
|---|---|---|---|---|---|---|---|---|---|---|
| smooth snow | -19 | -43 | +18 | -77 | -64 | +24 | -7 | -64 | -74 | -55 |
| its standard error | 7 | 8 | 14 | 14 | 11 | 50 | 7 | 14 | 15 | 22 |
| bobbing, less precise | -17 | -6 | +8 | -52 | -44 | +16 | +11 | -33 | -57 | -53 |

They agree over the ten runs, so B and E are off by something between 40 and 80 ms. The smooth-snow clock has a weak spot: ruts at the same place in every turn would bias it. There is a sign of ruts: the head rises and falls over the
smooth surface 10 to 30 % more than the suit says for A, B and D and 30 to 55 % more for E (C, 15 turns: 12 % less). Allowing for that, or for the ankle coming down when the ski is edged, moves the clock by up to 20 ms further the same way. The bobbing clock has no ruts in it.
The loader still uses the lean clock, because the simulated skier was being
tuned on it at the same time. The pitch of the soles was tried as a further clock and says nothing: it hardly changes with the shift.

**The heading (H1) is not the main cause.** N1 is the loss coefficient at the moment when the net side force is zero. "Tuned" means that the planted fault gives the same first-quarter loss as the real skier (gear added, loader's clock).

| | real | made up, heading wrong, tuned | made up, brake, tuned | made up, no fault |
|---|---|---|---|---|
| A: N1 | 0.134 ± 0.015 | 0.051 (11°) | 0.102 (0.085) | 0.035 |
| A: b0 / b1 | 0.153 / -0.117 | 0.051 / +0.132 | 0.105 / +0.012 | 0.034 / +0.025 |
| C: N1 | 0.191 ± 0.067 | 0.029 (10°) | 0.098 (0.101) | 0.000 |
| D: N1 | 0.208 ± 0.045 | 0.075 (6°) | 0.105 (0.051) | 0.048 |

- N3: all four leg sensors of A ask for the same thing (0.103, 0.114, 0.129, 0.134). C's left shank is useless (its foot against shank turns by 25°), the other three agree. In B feet and shanks differ by up to 0.09, in E by 0.05.
- N4: after the first quarter the heading needs at most 3° of change for A and up to 7° here and there for C and D (medians over turns), without a line against yaw rate. For B it needs about 5° less turn-in all along; the smooth-snow clock removes about half of that.
- N5: A, B, C and E are the same in left and right turns within two standard errors. D is not: 0.053 left, 0.107 right, with one leg reading differently from the other. D's leftover should not be trusted.
- N6: core A at A's and C's measured heading, edge and load gives 0.054 to 0.055 along the ski in every part of the turn, on two snows, also at half the step. Pressing 0.1 m further forward gives 0.059.
  So our snow law has no mechanism that brakes a pivoting ski along its length, and pressing the tip is not it.

**What each assumption can move**, first quarter, along the ski: 4 kg of gear 0.011; the whole body pitched by 5° 0.012; arms 10 % longer or shorter 0.012; the clock 0.010 to 0.024 per 25 ms; the antenna 0.1 m higher 0.003; air by the frontal area of the pose 0.003.

**Smoothing (H3) is not it:** with the low-pass at 1.5, 2, 3 and 4 Hz A reads 0.114, 0.109, 0.106, 0.097 (gear added), the made-up skier without a fault 0.051 to 0.043.

## 3. Verdict on the puzzle

- **By the rule of section 1: not decided.** The rule asks for A and C both. A rejects the wrong heading by 5 standard errors, and is nearer to a brake by 3. C has 15 turns and leans the same way by only one.
- **In plain words:** a third to a half of the puzzle was our own bookkeeping, and with both repairs B is no exception any more. A 15° heading error is ruled out as the main cause for A. What is left is 0.02 to 0.07, sits at the edge change, and is clear only for A
  (0.069 ± 0.008). There it is about 60 N at the moment of the edge change.
- **It is not proof of a missing brake in the snow.** For A it would take 5° of body pitch, arms 10 % wrong, 20 ms and 4 kg, all in the same direction, to explain 0.047 of the 0.069. For C, D, B and E such errors are as large as what is left.
- **For r4b:** with gear in the real mass centre the first-half error falls from 0.067 to 0.050. Of what remains for A, at most 0.034 can belong to something our law lacks (half the leftover, because the first half averages two quarters), for the others at most
  0.03 (C), 0.02 (D) and 0.01 (B, E). The error in the last quarter is not touched by the puzzle at all: there the simulated skier cuts more snow than the real one, and that belongs to the skier.

What would decide the rest: (1) pressure insoles or a force plate under one boot together with the track, because then the load does not come from the suit; (2) a sensor on the ski beside the one on the boot, for the heading; (3) a clap or jump at the start and
the end of each run, for the clock; (4) more runs of A, or of any skier with 40 turns or more; (5) skis and boots weighed.

## 4. The score

Astra replay on the merged skier and core A, ten runs, all seen. The worst skier missed by 0.077 early and 0.084 late using the file masses, 0.059 and 0.058 with gear. Both miss the limit of 0.05. We matched 89 of 147 turns. E finished 16 of 45. What we know about the difference is in [STATUS](../../STATUS.md) under giant slalom.

## 5. New skiers

**No new skiers with pose. One new set with a track is locked.** No open data set has the pose of an alpine skier on snow together with a track or a force, except the one we have used up, so `r4b` itself has no held-out test today.
But one project on OSF holds the tracks of racers nobody here has seen.

### The locked set: slalom racers, OSF 6s4g8

"Pumping to increase velocity in slalom", Magelssen, Haugen, Jølstad, Luteberget, Gilgien, Reid; https://osf.io/6s4g8/, public, last changed May 2024. **It has no licence**: local use only, nothing from it goes into git, and the project should ask the authors before anything is published from it.

What is in it, read from the authors' documentation and from the field names and array sizes of one development file: racers of three ski academies (C, D, E), June 2021, before and after a training. In the development file 4 skiers with 18 or 19 runs each,
most of them slalom through gates, some gliding straight. Per run about 8 s: position in 3-D from a local radio system at 10 Hz, and a motion sensor with 15 columns at about 110 Hz. Two sister studies of the group were done on a flat part of the indoor hall SNØ in Oslo, on
snow made icy with water; that it is the same place is likely, not stated. **Not in it, or not found:** pose, boots, body mass, where on the body the tag and the sensor sat.

| Part | Files `LPS_IMU_Processed_From_Gate_8_*_clean.mat` | SHA-256 |
|---|---|---|
| development, academy D | 140621 | `14d3f5a7cd961b581cf23f72fdb58908c1bad72bc72d134e2d887430dd32b3f1` |
| | 210621 (field names and sizes read) | `ea5e881ef68f4ea20dfaa96b2a0536a78a3a04669522e976acb8db3cd34508c4` |
| **locked**, academies C and E | 060621 | `e075abfc4987a23d7d09ebcd77616643de8e2dec5008859c925a43282db8b50f` |
| | 130621 | `6d3a8b506925c6c7c3975514bc59e8971379542cb1782244c4eca76bca97af3f` |
| | 150621 | `475e5c5194518523ceaf82667b09f879f099a34e9fe266314951737f09a35b1a` |
| | 220621 | `361026314a9ad301a1d2c235fa1b9312816f59261c1347807242f440eab1f530` |

The split is by academy, so that no person is on both sides. Bib 49 in the files of academy D belongs to E: leave that skier out of development. The same runs also lie in the project as spreadsheets, a database dump and `lpsdata*.csv`, C and E included: do not open those.
Nobody has looked at a value in the files. One leak: the authors' report on data cleaning names three straight-glide run times of skier C14, and I read them. C14 is therefore left out of the glide test. That report shows more of the same kind; do not read it. The locked files are in `~/ski-coach-data/osf-6s4g8/locked` without read permission.

**Criterion, written on 26 December 2026 before any value was seen.** Limits are those of `r4b` where the quantity is the same. All preparation (which point the tag marks, filter, which column is what) is settled on academy D.

| Test | Number | Pass | Must miss |
|---|---|---|---|
| Glide. Straight runs, our fixed friction 0.054 and drag area 0.31 m², body mass 75 kg assumed, nothing fitted | median over skiers of abs(measured − predicted) loss coefficient, snow plus air | ≤ 0.02 | friction 0.023 and 0.10 with the same air |
| Slalom, simulated skier. The free skier of `sim/skier` through the same gates, its tag at the same place on the body, both sides through the same sums | total, first half, last quarter, contrast | ≤ 0.03, ≤ 0.05, ≤ 0.05, ≥ 0.08, as one group | glide friction only; a point mass tuned on academy D |
| Edge change, from this page. Loss coefficient within 0.05 s of zero side force, less that of a made-up skier without a fault on the same line | median over skiers | no pass mark; above 0.03 supports a real brake, below 0.01 speaks against one | |

The glide limit is what friction may be wrong by before it moves every `r4b` row by 40 % of its limit. The slalom test cannot be run yet: no skier of ours has skied gates 10 m apart. The third row is weak, because a tag on the body moves against the feet.
**What it can never show:** snow strength, edge angles, or anything about intermediates. These are racers on hard snow.

### The search

Searched on 26 December 2026, without logins and without writing to anybody:

| Where | How | Result |
|---|---|---|
| Zenodo | titles with ski, skis, skier, skiing, slalom, snowboard, and descriptions with alpine skiing + sensors, boot, binding, turn; all hits read | the two sets we have, `22068548`/`17186128` and `21777004` (have), commercial scores `23233863` (have). New but no use here: `17231748`, grip force on ski poles, CC BY 4.0, no track or pose; `20393057`, key points in single pictures |
| figshare | 15 searches | summary tables only: `4973708` foot pressure in giant slalom (11 skiers), `3769743` marker errors on a ski track. `32150592`, CC BY 4.0: spine angles and moments for a muscle model, no track (downloaded, only the list of files read) |
| DataCite (Dataverse, Mendeley, Dryad, Kaggle, universities) | titles and descriptions as above | nothing beyond Zenodo and the Kaggle set we have. The search for snowboard data sets failed with a server error |
| OSF | titles with ski, skier, slalom, ski turn, alpine, pumping | **`6s4g8`, the locked set.** `uw986` (CC BY 4.0): run times only. `xqte2`, `9gbrv`, `qcegy`: no measurements of motion |
| Dataverse (NL, Borealis, Stuttgart), Dryad | alpine skiing, ski kinematics, slalom, skier | nothing. Harvard, NO and the French site did not answer a script; an address I guessed for Innsbruck does not exist |
| Europe PMC | 161 open papers on alpine skiing with kinematics or forces since 2014, searched by script for a repository | 160 could be read, 9 name one: our set, the Kaggle set we have, two on cross-country skiing, SkiMon, jump lists, a review plan, a picture tool, strength tests. No new runs of alpine skiers |
| Repositories named in papers | SkiMon (GitHub, GPL-3.0), OSF `54nxe` | satellite track only; lists of jumps only |
| Papers read for their data statement | Cross 2021 (force plates and satellite track, 15 racers), Falda-Buscaiot 2017, Fasel 2017, Petrella 2025, Neuwirth 2020, Snyder 2021, Gao 2024 | no time series to download. Fasel's capsule on Code Ocean (code GPL, data CC0) holds calibration movements as example; the site refuses automatic access, so I did not see it |
| Pictures and video | Ski-Pose PTZ (EPFL): giant slalom, 3-D joints, on request. SkiTB (Udine): boxes in videos, behind a form. SkiTech and SkiTechCoach: indoor ski simulator according to search results, their ACM pages refused access | |

**Whom the project could ask.** Best first:

1. Nan Gao and co-authors, arXiv 2411.08056: two skiers on snow, one advanced and one intermediate, with a 17-sensor suit, satellite track AND pressure insoles. This is exactly the missing test, and one skier is an intermediate, like our first user. The paper does not say that data are shared.
2. Jurij Hladnik, Ljubljana, author of our data set: weight of skis and boots, ski length, whether the mass centre in the file should contain them, how the clocks were set, and further runs or skiers.
3. Matt Cross and co-authors, doi 10.1371/journal.pone.0244698: ski-mounted force plates with satellite track, 15 racers.
4. Jörg Spörri and Helge Rhodin, Ski-Pose PTZ: 3-D joints of racers in giant slalom.
5. Christian Magelssen, Oslo: licence of the locked set, where the tag and the sensor sat, body mass, slope.
6. Cory Snyder and co-authors, doi 10.3390/s21113779: sensors on both boots with satellite track, 19 skiers. Their paper offers the data on request.

**If one of them answers**, decide before opening: hash the files; read only format and licence; keep half of the skiers, chosen by hash, locked; same rows and limits as `r4b.loss`; gear in the mass centre; clock set by a jump or by `gs.snow_clock`, never by the lean of the body.
