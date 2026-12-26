# b2-skier-sim: a free simulated skier that turns like real ones

## 1. Target, written before any gain was changed

Measured with `edgehold.sim.skier.shape`, the same code for real and simulated motion. A turn runs from one change of edges to the next (mean edge of both boots, low-pass 4 Hz).
Source: skiers A to C, giant slalom, 6 runs, 75 complete turns, 11 to 13 m/s on about 15°. `python -m edgehold.sim.skier.shape` prints it.

| Quantity | 10 % | median | 90 % | Limit for the median over turns |
|---|---|---|---|---|
| where the edge peaks, share of the turn | 0.36 | 0.52 | 0.67 | 0.36 to 0.67 |
| share of the turn with at least 80 % of the peak edge | 0.45 | 0.55 | 0.66 | 0.45 to 0.66 |
| change of edges, half of the old peak to half of the new one, share of the turn | 0.15 | 0.19 | 0.26 | 0.15 to 0.26 |
| the same in seconds | 0.28 | 0.35 | 0.47 | printed only: it grows with turn time |
| lag between the boots at the switch, size | 0.005 s | 0.05 s | 0.14 s | 0.02 to 0.14 s |
| edge beyond the tilt of the push, middle half | 1.1° | 3.6° | 6.5° | 1.1 to 6.5°, carved turns only |
| turn time | 1.57 s | 1.81 s | 2.05 s | 1.5 to 3.0 s |
| share of the load on the outside ski, middle half | not measured | | | 0.60 to 0.75 |

Where a limit is not simply the 10 to 90 % range:

- **Turn time** is what the assignment asks for. On film (`ready/vid-measure`, error of one turn 0.1 to 0.2 s): expert carving 1.1 to 1.7 s, skidding intermediates 1.2 to 2.0 s (10 turns), short turns 0.6 to 1.3 s.
- **Boot lag**: the lower limit is 0.02 s, not 0.005, because the fault was that both boots move exactly together. Either boot may be first: skiers differ in sign, so there is no limit on it.
- **Load share cannot be read from A to C.** Where the push meets the snow, from the suit, gives 0.4 to 1.5: an error of 5 cm is an error of 0.15. The limit is from pressure insoles in giant slalom:
  63 % over the whole turn, 11 skiers (Falda-Buscaiot 2017, doi 10.1371/journal.pone.0176975); 50 % at the switch, up to 75 % late in the turn (Falda-Buscaiot 2015, ISBS);
  65 %, one skier, 22 turns (Kröll 2015, ISBS). In slalom that skier had 56 %. Insoles read too little force, more so in some phases, so this is rough.
- **Difference in edge between the boots** has no limit: the loader removes its mean.

How good is the target? Leave out one skier at a time, take the range from the other two: that skier's median is inside for every quantity, except spare edge (2.1°) and turn time (1.96 s) of skier B. It is three
instructors in one course. For skidded turns nobody has measured these shapes for us; using the same limits there is an assumption.
A drawn sine-like turn with no physics (`motion.linked_turns`) misses two: held 0.41, switch 0.34. It hits the peak position, so that row alone proves nothing.

**Conditions.** Slope and start speed for tuning: 8, 12, 18° × 8, 11, 14 m/s. For the result: 10, 14, 16° × 9, 10.5, 12.5 m/s, never used while choosing a gain. Falls are counted and listed.
Skiers D and E are a check at the end. They are **seen data**: their set has been opened, and others here have summarised them.

## 2. What was wrong, and what I changed

**The old skier, scored on the check conditions with the new measure** (core A before its repair, one run per condition, 24 s, gains as they were):

| Style, check conditions | peak at | held | change | boot lag | spare edge | turn time | outside share | falls |
|---|---|---|---|---|---|---|---|---|
| carve and steep (the same thing then), 20 turns | 0.80 | 0.73 | 0.18 | 0.01 s | −6.0° | 4.6 s | 0.42 | 0 of 9 |
| skid, 11 turns | 0.89 | 0.76 | 0.17 | 0.01 s | – | 5.3 s | 0.50 | 0 of 9 |

Only the change of edges was inside its limit. The older figure of 5 % near the peak came from a run whose edge ended in a short spike; with the smoothing used here the old skier holds its edge too long, not too briefly.

Three causes, all in the controller:

1. **The lean followed the present push at a limited rate.** So it was always late, turns had to be long, and the edge kept growing to the end. Now the skier decides how the *feet* will curve over the next 2.1 s, up to the next two
   turns, and solves for the lean that fits (`ahead.py`: a broom balanced on a moving hand, as a boundary value problem, renewed every 0.03 s). The body starts to come over about 0.2 s before the push changes side, while the edge still holds.
2. **The speed was too high for the ski, and the skier did not know it.** A 15 m ski at 50° of lean can hold a carve up to about 10 m/s. Beyond that the ski wants a tighter curve than the body can stand. The skier now works this out during each
   change of edges, and above that speed turns the skis in a little and slides. That also keeps the speed down. Clean carves above 10 m/s on this ski are not possible in this model.
3. **Load share.** 70 % was asked for, but the edges did not tilt the push enough to let the load go there. More of what the trunk needs now goes to the edges.

Also new:

- **Speed control on steeper ground** (`drift`): skis turned in by 18° down to the fall line, then the edge. This is the style behind `steep`.
- **Edge to spare grows through a holding turn**, as in real instructors (SPEC 4.7).
- **Recovery.** If a ski points more than 6° further into the turn than meant, the skier stops holding the edge, lets the ski slide at the edge where it just gives way, and brings the tail back with the pressure point.
- **Boots differ.** 30 ms of random lag and 1° of random edge between the boots, turn by turn. This is **put in from outside** to match people; the lag row in the tables is therefore no result.
- **Trunk inertia measured** from skiers A to C (segment masses at the places the suit saw): 7.3 kg m² across and 2.6 about its long axis, was 9 and 1.6 by guess.
- **Trunk looks down the hill.** Mine used to spin round, up to 180° against the skis, and no old check looked at it. Real shoulders turn with 0.57 to 0.79 of the skis' heading and stay within about 25° of the skis for 90 % of the time.

The gains were chosen by hand from runs on the tuning conditions, on the sketch ski and on core A. I had prepared an automatic search and cancelled it while it waited in the full cloud queue.

## 3. Result: some shapes hit, some missed

Gains frozen at eb205c5, then each style run once per check condition on core A (law 2.3), 16 s, seed 0. Medians over complete turns.

| | Limit | carve | steep | skid |
|---|---|---|---|---|
| edge peaks at | 0.36 to 0.67 | 0.41 hit | 0.50 hit | 0.44 hit |
| near the peak | 0.45 to 0.66 | 0.56 hit | 0.53 hit | 0.54 hit |
| change of edges | 0.15 to 0.26 | 0.21 hit | 0.24 hit | 0.21 hit |
| turn time | 1.5 to 3.0 s | 2.3 s hit | 2.0 s hit | 2.5 s hit |
| outside share | 0.60 to 0.75 | **0.59 miss** | 0.63 hit | 0.66 hit |
| boot lag | 0.02 to 0.14 s | **0.01 s miss** | **0.01 s miss** | **0.01 s miss** |
| spare edge | 1.1 to 6.5° | **−4.3° miss** | not scored | not scored |
| turns / falls | | 30 / 0 of 9 | 36 / 0 of 9 | 16 / **3 of 9** |

![Edge over a turn](b2-skier-sim/edge_shape.png)

- **The skidding style falls at 10°**, at all three start speeds, after 5 to 10 s. The one I looked at pitched over: the trunk had twisted 80° against the skis, and the pressure point was busy with that and with the skis. It never fell on 14 and 16°, nor in the tuning runs.
- **It does not carve on these slopes.** Only 4 of 30 turns in the carve style count as carves, all on 10°, and their spare edge is −2.5 to +0.3°, also a miss. The rest slide a little, because 9 to 16 m/s is too fast for a 15 m ski (see 2).
  Clean carving works at 7 to 8° and up to about 10 m/s: see the r4c rows.
- **The boots are still too much alike.** The lag I put in is too small to show.
- **The skis rest nearly flat for the last tenth of a turn** (picture). Real ones roll through without a stop. No limit covers this.
- **The carve and steep styles gain speed on steep slopes**: carve 9 → 16 m/s on 16°; steep holds 9 to 10.5 m/s on 10 and 14° and 12 to 13 m/s on 16°.
- One seed per condition, so the counts of falls are rough. No gain was changed after these runs.

**r4c, one scoring with the frozen gains** (core A, 15 complete turns, no fall):

| Row | Old | New | Limit | |
|---|---|---|---|---|
| `r4c.carve_radius` | 0 | **0.0017** | 0 | **MISS** |
| `r4c.carve_slip` | 1.68° | 0.64° | 2° | PASS |
| `r4c.skid_hold` | 12.5 s | 12.5 s | 10 s | PASS |

One turn of 15 has a radius ratio of 1.1517 where 1.15 is allowed; the others lie between 0.97 and 1.02, but for one at 1.13. I did not touch a gain and score again: that is how the old pass came about.
So the goal "all rows pass with one gain set" is **not met**, by one turn.
