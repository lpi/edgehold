# b1-skier-sim: the reduced skier

Code: `src/edgehold/sim/skier/`. Rung: `r4c_skier.py`. Tests: `tests/skier`.

```python
from edgehold.sim.skier import simulate, CASES
m = simulate("stem", strength=0.3, seed=1)   # a Motion on core A
m.turns              # t0, t1, dir, style, fault. Style is measured from the run, not what was asked for
m.meta["fall"]       # None, or the reason and the time. The motion stops just before
m.meta["stopped"]    # True if the skier braked to a stand, which is not a fall
```

`python -m edgehold.sim.skier.plot OUT.png CASE` draws a run. `core="fast"` is a sketch ski for wiring and for tuning; it has no snow physics.

Everything here is our own model checked against itself. **None of it is validation.**
Compared with real skiers it does not ski like a person (STATUS.md): in a free carve its edge peaks at 0.87 of the turn and stays near the peak for 5 % of it. Three real runs peak at 0.50 to 0.62 and stay for about half. Do not tune coaching on it.

## Result

One set of gains, on core A, gives linked carved turns, linked skidded turns, a steady sideslip, and wedges that brake and turn.

| Row | Value | Limit | Verdict |
|---|---|---|---|
| `r4c.carve_radius` | 0 (six turns, 1.01 to 1.12) | inside 0.60 to 1.15 | PASS |
| `r4c.carve_slip` | 1.7° in the worst turn | 2° | PASS |
| `r4c.skid_hold` | 12.5 s, all that a 14 s run can show | 10 s | PASS |

These are the values on the joined code. The gains were tuned while the rows were being scored. Four scorings, all in git:

| Scoring | Radius | Slip | Skid | Changed before the next one |
|---|---|---|---|---|
| 1 | 0.06 MISS | 5.0° MISS | PASS | plan carving with 3° of spare edge, not 6° |
| 2 | 0.05 MISS | 1.3° PASS | PASS | expect the ski to turn at 0.88 of its sidecut radius, not 0.93 |
| 3 | 0 PASS | 3.2° MISS | PASS | 0.90, and a newer core A |
| 4 | 0 PASS | 1.7° PASS | PASS | |

So the pass is partly fitted. Runs that were not used for scoring are better evidence. All were made once on the joined code, on 26 December:

- Ten other start speeds, 7 to 10 m/s: no fall, and 20 of 20 complete turns pass both limits.
- 45 s runs with ordinary turn-to-turn spread, three seeds each: no fall in 9 runs. Carving: 27 of 27 complete turns are carves, mean slip 0.7°. Skidding: 23 of 23 skids. Learner's skids: 20 of 20.
- `steep` (12°), 45 s, three seeds: no fall, but the skier speeds up from 11 to 16 m/s. A 15 m ski cannot carve that fast, and 29 of 29 complete turns are too wide to count as carves.
- It is not perfect: one run at 8 m/s fell while I was trying a value of 0.905 for the expected radius.

**Turn times.** The first scorings used the moment the skier decides to switch. The edges change 0.3 to 1 s later, so those labels were wrong, and the radius looked worse (1.16 to 1.25). Turns now run from edge change to edge change. I made this change after seeing a miss, but before the first recorded scoring.

**Wedge, core A.** From 3.5, 4.5 and 6 m/s:

| Load on the left ski | Heading after 5 to 8 s | Speed |
|---|---|---|
| 50 % | −1° to +5° | falls to 0.8–2.2 m/s |
| 53 % | 14 to 44° to the right | falls to 0.8–2.1 m/s |
| 57 % | 56 to 78° to the right | falls to 0.8–1.1 m/s |

**Core B** runs under the same skier and lands within 4 mm of core A after 0.1 s. It costs hundreds of CPU seconds per simulated second, so the rung does not use it. "Both cores" is therefore shown for the wiring only.

## How it works

Three rigid bodies: trunk (74 kg) and two boots (4 kg each). Two massless legs with limited force and torque join them. Outside forces are gravity, air and snow. All 18 accelerations and both skis are solved together with TR-BDF2.

The controller has five parts:

1. **Feet under the body.** The hips hold the light feet in place.
2. **Trunk upright.** The pressure point moves between the feet and along the skis. What lasts goes to the edges.
3. **Edge.** Carving: the edge whose curve holds the body up. Skidding: the edge at which the ski just gives way.
4. **Heading.** Leg twist and pressure point hold each ski at its angle to the direction of travel.
5. **Lean.** The plan leans the body over and back at a limited rate.

## What I learned

1. **Feet weigh a thirteenth of the body.** An edge error moves the feet, not the skier. Gains worked out for the whole body were about 13 times too strong and shook at 2 Hz.
2. **In a skid nothing holds the trunk straight.** The snow's push runs through the body's centre and cannot turn it. The trunk slowly spun, and the ski angle wandered with it. Pressing the inside ski ahead, the outside one behind, and edging them slightly differently is enough to stop it.
3. **Never edge a ski towards its own slide.** It catches. Keeping it flat until it has swung through removed most falls in the lean change.
4. **Leg length must not depend on where the pressure is.** Otherwise every balance move pumps the legs.
5. **A trench helps.** The same gains slip less on core A than on the sketch ski, which has none.

## Faults

Core A, 14 s runs, four seeds. Strength 0.3 is weak, 0.8 strong.

| Case | What changes | Falls, weak | Falls, strong |
|---|---|---|---|
| `stem` | the new inside leg tips over 155 / 330 ms late, both directions | 1 of 4 | **4 of 4** |
| `stem_one` | the same, left turns only | 1 of 4 | 3 of 4 |
| `flat_inside` | inside edge at 75 % / 57 % | 0 of 4 | 3 of 4 |
| `late_load` | load follows the lean 95 / 170 ms late | 0 of 4 | 0 of 4 |
| `skidded_entry` | 13° / 22° of extra pivot after the change of edges | 1 of 4 | 0 of 4 |
| `uneven_rhythm` | turn size spread by 19 % / 34 % | 0 of 4 | 0 of 4 |
| `wedge` | toe-in 10° / 16° a side | 0 of 4 | 0 of 4 |
| `speed_only` | faster and steeper | 0 of 4 | 0 of 4 |
| `brake_on_purpose` | 26° / 32° of pivot in every turn | 0 of 4 | 0 of 4 |
| `safety_wedge` | wedge on 14° | 0 of 4 | 0 of 4 |
| `wedge_turn` | 6 / 9 points more load on the left ski | 0 of 4 | 1 of 4 |

`speed_only`, `brake_on_purpose`, `safety_wedge` and `wedge_turn` are not faults. A fault changes exactly one named number; a test checks this.
**A strong stem cannot be had from this simulator, and a strong flat inside ski hardly.** Use edited real motion for them.
On carving skis at 7°, a flat inside ski also widens the turns, so most of them count as `mixed`, not `carve`.

`uneven_rhythm` spreads the size of the turns, and turn time follows only partly: the spread of turn time was 0.11 (weak) and 0.25 (strong) against 0.04 in healthy runs. Check the measured times, not the setting.

## Tails washing out on steeper ground

The tail that washes out, on a 12° slope at about 12 m/s, four seeds of 14 s. Each cause changes one number. Values are means over complete turns.

| Cause | Tail slip, 1st → 2nd half | Edge in 2nd half | Falls |
|---|---|---|---|
| healthy | 0.8° → 1.2° | 28° | 0 of 4 |
| only faster and steeper, strong | 1.1° → 2.2° | 29° | 0 of 4 |
| too little edge, weak | 1.0° → 2.9° | 22° | 0 of 4 |
| too little edge, strong | 1.2° → 3.6° | 20° | 0 of 4 |
| edge given up early, weak | 1.3° → 3.3° | 20° | 0 of 4 |
| edge given up early, strong (2 turns) | 0.7° → 5.6° | 34° | 4 of 4 |
| turn held on too long, strong | 0.9° → 1.2° | 31° | 1 of 4 |
| pressure too far ahead, strong | 0.9° → 1.7° | 28° | 0 of 4 |
| weight on the inside ski, weak | 2.0° → 2.0° | 30° | 0 of 4 |
| weight on the inside ski, strong (3 turns) | 1.5° → 4.5° | 39° | 4 of 4 |

What this says, for our model only:

- **"Too little edge" and "edge given up early" look the same from the boots.** Both lose 6 to 8° of edge in the second half and slip about 3°. The two differ by no more than turns of one kind differ among themselves.
- **Speed and slope alone** nearly double the slip in the second half while the edge stays the same.
- **Pressure too far ahead did not wash the tail out.** The skier's balance made up for it. That is no proof that it never does.
- Turning beyond what the edge explains (idea of #428) did not separate slips this small: healthy −14 ± 4°, too little edge −19 ± 5° (weak) and −14 ± 7° (strong).
- **The slides are small.** No complete turn slipped more than 5.9° on average in its second half: beyond that the skier falls. Larger slides, which a real skier may well ride out, are missing here.
- An icy patch is not built: the snow of a core is fixed for the run.

`python -m edgehold.sim.skier.washout OUT.json` repeats this.

## Checks

All in `tests/skier`: 11 fast and 5 slow tests pass on the joined code.

| Check | Result |
|---|---|
| Momentum with the skier in the air | only gravity changes it; the rest shrinks with the square of the step |
| Snow, air and gravity against the motion of the centre of mass | within 2 % of body weight, so no hidden outside force |
| Energy book on core A, wedge and skid, 1.4 s | closes within 3 % |
| Mirror image | within 1 mm after 1.5 s |
| Step 1/416 s against 1/832 s, whole skier, 1 s | 25 mm in 4.3 m (0.6 %) |
| Boots of 0.5, 1.5, 3 and 4 kg at 416 steps/s | every step solved, 1.3 rounds per stage. With 3 kg the very first step, which drops the skis on the snow, was not; it is cut from every run |

## What does not work, or is assumed

- **Load is shared about half and half** through most of a carve. I ask for 70 % on the outside ski and do not get it.
- **Both boots move together.** There is no natural lag or edge difference between them in healthy turns, so do not use these runs to set what a healthy lag looks like.
- **Little spare edge.** In carved turns the edge is about 5° below the tilt of the push. Real instructors show 0 to 8° above it.
- **Slow lean changes, late edge.** Turns take 4 to 5.5 s, and the edge keeps growing until just before the switch.
- **Edges flicker by up to 5° in a loaded wedge.** The ski switches of edge at the end of a carve are abrupt.
- **No cuff flex.** The sensor model has to add it from `boot_moment`.
- Body masses, inertias, joint stiffness and torque limits are assumed. The hip force limit of 400 N, about 300 N m at the trunk, is generous.
- Only smooth planes were tried. Only `recreational` snow was tried.
- Cost: about 8 CPU s per simulated second on the cloud machine.

## Tuning

`tune.py` is a plain evolution search over all gains on the sketch ski: 8 runs of 12 s per candidate, on four ski radii and three slopes. The set in use is candidate 19 of search `tf2`; after that `ref_*`, `bend`, `catch` and `wedge_fb` were set by hand from a few runs on core A.
