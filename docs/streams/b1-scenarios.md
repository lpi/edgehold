# b1-scenarios: labelled runs from three sources

*Corrected on 26 December 2026 (b2-scoring): the edited source is no longer unseen. Constants of the metrics and of the attitude estimate were chosen on it, so results on it are development results. Fresh faults come from skiers D and E, once
([CRITERIA.md](../../validation/CRITERIA.md), section 8). Gentle edited runs, wedges among them, now lie on a slope of 6 to 11° instead of the race hill's 17°; files made before that in `derived/runs` are out of date.*

Everybody needs runs whose answer is known. If they all came from one generator, code would learn that generator. So there are three sources, and the split is by source.

| Source | What it is | Use | What it cannot show |
|---|---|---|---|
| `drawn` | Smooth curves with exact derivatives, 80 made-up skiers | **tune** | Anything about real skiing. No snow, no dynamics, no vibration |
| `edited` | Real giant slalom of instructors A, B and C with one thing changed | **test**, in fact development since round 1 | More than three people. The change itself is ours, not a learner's |
| `simulated` | b1-skier-sim's skier on two skis in snow | **test** | No library: the simulator still falls, see the end |

Drawn and edited runs share my definitions of the faults. A detector that finds "my" stem in both has not been shown to find a real one.

## Use

```
python -m edgehold simulate demo                    one skier, six runs, motion to .skr, in out/demo-day
python -m edgehold simulate one stem --seed 3       one motion file
python -m edgehold simulate list | check | repair   what each case changes | hashes, partners, numbers | lost files

from edgehold.sim import scenarios as sc
m = sc.make("drawn", "stem", "strong", seed=3, run=0)        seed = skier, run = repeat of the same intent
for e in sc.select(role="tune", case="stem", strength=1.0):
    m, partner = sc.load(e), sc.load(e["healthy"])
```

The library is in `derived/runs` of the data folder; `manifest.json` lists source, role, case, strength, seed, commit, SHA-256, healthy partner and the measured truth of each run.
A partner shares every random draw, so the pair differs only in the named number. The same seed gives the same bytes; 60 runs picked at random from those made on the cloud machine were made again here, and all matched. If files are lost, `simulate repair` makes them again and checks the hash.

## Cases

Strength 0 (weak) to 1 (strong). A skier keeps one strength per case, so runs 0, 1 and 2 show the same fault three times.

| Case | Number that changes | Weak to strong | Fault? |
|---|---|---|---|
| `stem`, `stem_one_side` | edge of the new inside leg late, in every turn or only to one side | 0.05 to 0.40 s | yes |
| `stem_push` (not in SPEC) | new outside ski pushed open and tipped around the switch | 8 to 28° | yes |
| `wedge` | angle between the skis; gentle, steady speed | 10 to 45° | yes |
| `flat_inside` | inside edge as a share of the outside edge | 0.80 to 0.55 | yes |
| `late_load` | load change late; the boots move exactly as before | 0.10 to 0.20 s | yes, invisible to boot metrics |
| `skidded_entry` | extra pivot in the first third | 8 to 30° | yes |
| `uneven_rhythm` | spread of turn times | 0.15 to 0.25 | yes |
| `washout_edge`, `_early`, `_late`, `_load`, `_ice` (#427) | tail swings out late in the turn, five causes | 4 to 20° | yes |
| `speed_only` | speed, with the lean that physics then asks for | 1.1 to 1.4 times faster or slower | no |
| `brake_on_purpose` | whole turns skidded | 15 to 45° | no |
| `safety_wedge` | the same wedge while speed falls on steep ground | 15 to 45° | no |
| `asymmetry` | right turns edged more than left | 4 to 12° | no |
| `glide`, `traverse`, `stand`, `chairlift`, `surface_lift`, `skating`, `fall`, `descent` | drawn only; no linked turns except in `fall` and `descent` | | no |

Conditions: `normal`; `steep`, the same skier and draws on a hill 6 to 10° steeper and nothing else; `gentle` and `steep_slowing`, other skiers. Comparing `normal` with `steep` shows what slope alone does to a metric.

## Labels

Labels are measured on the finished motion by one rule for all sources (`truth.py`), not copied from what I asked for.

- **carve**: mean |attack| at most 2° over the middle half of the turn, and path radius / (sidecut × cos edge) between 0.60 and 1.15. **wedge**: skis at least 8° apart. **skid**: attack 10° or more. The rest is **mixed**. The last two limits are mine.
- Attack is taken under the boot. SPEC asks for the tail against its own edge, which needs the bend of the ski; drawn and measured motion have none.
- `edited` never has a carve label, because the sidecut of those skis is unknown.
- `lag_s` uses the middle between the two tilts, as SPEC's switch does; `lag_flat_s` uses the moment the ski is flat.
- Segments called `unlabelled` in edited runs hold real turns at start and stop that nobody marked. Do not count hits there as false.

## How edited runs stay plausible

Each measured run is split into path, boot offsets, heading, pitch, roll, cuff flex and body, each a quintic spline. One signal is changed, then all are joined again, so velocities and accelerations are exact.

- With no change the result equals the measured file to 1e-6 m and 0.01 m/s².
- All faults that move no time (tested on stem, wedge, flat inside and skidded entry): skier's path within 0.05 m and mean speed within 1 % of the partner. Peak boot acceleration below 100 m/s².
- Uneven rhythm: speed kept, path stretched with time. No part of a turn is hurried by more than 1.8 times. Mean speed within 6 %. Lean is not adapted, so long turns are leaned a little too much.
- Slower and smaller variants change lean by tan(roll) × length / time², as balance demands. Lean against force direction was checked in the middle of turns.

## Findings

1. **A flat inside ski looks like a stem** if lag is judged by the middle between the two tilts. With no stem at all, the lag is 0.15, 0.25 and 0.37 s (drawn, weak to strong) and 0.08, 0.14 and 0.25 s (edited). It passes the 60 ms limit in 83 to 100 % of runs. b1-metrics now fits both together.
2. **Our `stem` may not look like a stem.** One open recording exists (skipose, one skier, carpet slope). There, each foot tips hard once, when it becomes the outside foot, and stays much flatter in between. It is not one tilt trace running late. Hence `stem_push`. One person on carpet proves little.
3. **Carving skiers cannot simply go faster.** Lean fixes speed for a given sidecut, so `speed_only` makes carving skiers slower instead.

## What this does not settle

- How the causes of a wash-out differ. In these sources I decided how each one looks, so they test whether a wash-out is seen, not which cause it had. Only a simulator in which the tail lets go by itself can answer that.
- Snow force and boot moment are shared between the skis by a rule (up to 80 % outside), in both sources.
- Ranges for drawn skiers are guesses informed by the table in [background.md](../background.md).
- Edited runs are three people and six recordings, mirrored and rescaled. Counting files overstates the evidence.

## Numbers

10,415 runs, 17 GB, commit 0197059. `simulate check`: every hash matches, every faulty run has a partner, none failed. Each cell gives medians over runs, weak / medium / strong, with the healthy partners of the strong runs in brackets.

| Case | Runs drawn / edited | Measured as | Drawn | Edited |
|---|---|---|---|---|
| `healthy` | 975 / 960 | – | – | – |
| `stem` | 240 / 240 | `lag_flat_s` | 0.05 / 0.21 / 0.36 (0.01) | 0.07 / 0.23 / 0.39 (0.03) |
| `stem_one_side` | 240 / 240 | `lag_flat_s` | 0.03 / 0.11 / 0.18 (0.01) | 0.05 / 0.14 / 0.21 (0.03) |
| `stem_push` | 240 / 240 | `opening_deg` | 7.90 / 17.87 / 27.78 (0.59) | 16.98 / 26.75 / 36.59 (11.12) |
| `wedge` | 240 / 240 | `toe_in_deg` | 11.75 / 28.92 / 46.73 (1.73) | 7.50 / 24.99 / 42.48 (-2.52) |
| `flat_inside` | 240 / 240 | `inside_ratio` | 0.80 / 0.67 / 0.55 (0.95) | 0.85 / 0.72 / 0.59 (1.07) |
| `late_load` | 240 / 240 | – | – | – |
| `skidded_entry` | 240 / 240 | – | – | – |
| `uneven_rhythm` | 240 / 240 | `rhythm_cv` | 0.15 / 0.20 / 0.25 (0.08) | 0.15 / 0.20 / 0.25 (0.08) |
| `speed_only` | 240 / 240 | `speed_mps` | 8.65 / 8.85 / 10.57 (8.99) | 8.05 / 8.42 / 7.20 (8.41) |
| `brake_on_purpose` | 240 / 240 | `attack_deg` | 13.38 / 26.35 / 39.32 (9.82) | 18.28 / 31.76 / 45.24 (11.92) |
| `safety_wedge` | 240 / 240 | `toe_in_deg` | 16.03 / 32.03 / 46.51 (1.51) | 12.49 / 27.48 / 42.49 (-2.51) |
| `asymmetry` | 240 / 240 | `lr_edge_diff_deg` | 4.02 / 7.86 / 11.76 (-0.06) | 5.07 / 4.83 / 8.87 (0.08) |
| `washout_edge` | 240 / 240 | `late_swing_deg` | 4.08 / 11.99 / 18.59 (0.21) | 4.06 / 9.49 / 17.41 (2.21) |
| `washout_early` | 240 / 240 | `late_swing_deg` | 3.99 / 11.86 / 17.62 (0.21) | 3.51 / 10.06 / 16.88 (2.21) |
| `washout_late` | 240 / 240 | `late_swing_deg` | 3.93 / 10.94 / 16.41 (0.21) | 3.84 / 10.26 / 18.66 (2.21) |
| `washout_load` | 240 / 240 | `late_swing_deg` | 4.03 / 12.00 / 18.59 (0.21) | 3.99 / 9.49 / 17.42 (2.21) |
| `washout_ice` | 240 / 240 | `late_swing_deg` | 2.13 / 1.10 / 2.15 (0.21) | 2.78 / 4.62 / 5.81 (2.21) |
| `glide` | 40 / – | – | – | – |
| `traverse` | 40 / – | – | – | – |
| `stand` | 40 / – | – | – | – |
| `chairlift` | 40 / – | – | – | – |
| `surface_lift` | 40 / – | – | – | – |
| `skating` | 40 / – | – | – | – |
| `fall` | 40 / – | – | – | – |
| `descent` | 40 / – | – | – | – |

- Icy patches touch only about 40 % of the turns, so the median over a run hides them. Read the turns.
- The weak wedge on edited runs measures 7.5°, because those instructors read 2.5° apart to begin with. That is under the 8° limit, so many of its turns are labelled `skid` or `mixed`, with fault `wedge`.
- About 1 % of the healthy edited turns are labelled `wedge`. That is noise in the suit's foot heading, not a wedge.

## Simulated runs

**There is no simulated library.** The adapter works and is tested (`scenarios.make("simulated", ...)`, ten cases with healthy partners), so one can be built when the simulator is ready.

- b1-skier-sim applied the kill rule after 4 hours (#517): no single set of gains holds both a carve and a 10 s skid. On core A its carved runs fall after 5 to 13 s, and path radius is 1.10 to 1.44 times sidecut × cos(edge), above the limit of 1.15. Edited real motion therefore stays the main source of faults.
- Only the straight wedge is solid, and it has no turns, so I built nothing from it.
- On core A a run costs 10 to 20 CPU seconds per simulated second. A first library would be about 12 runs per case, not 240.
- Wedges and stems made on either core will brake a little too little, at most about 0.02 of the load: the trench law does not charge a tail that swings inward while loaded (#497, #499).
- The simulator's branch has five wash-out causes. Its load cause is split into weight too far ahead and weight on the inside ski, and it has no icy patch. The adapter does not know these yet.

So tests on role `test` mean three instructors in giant slalom, edited, and by now tuned on. No source here contains a real learner.
