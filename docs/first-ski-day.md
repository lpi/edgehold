# The first ski day

For one skier, one helper with a phone, and cheap tools. Part 1 takes 90 minutes and is worth doing alone. The one-page card to print is [first-ski-day-card.md](first-ski-day-card.md).
Nothing here has been tried on snow. Numbers marked *assumed* are guesses that this day replaces.

## Why bother

No open data exist for any of these. Each decides something in this project:

| Question | What decides it | Part |
|---|---|---|
| How much more, or less, does the boot cuff tip than the ski? | sensors on both, same leg | 1 |
| How does snow push back as the ski sinks in? | a plate, ski prints and one groove | 1 |
| Are our turn times late? | stomps and turns on film | 1 |
| Does the software say "no difference" when there is none? | two runs meant to be the same | 1 |
| How far off is the sensor after taking it off and on? | five re-clips | 1 |
| What does the boot do differently when the **tail washes out** on steeper ground? | filmed turns that held and turns that did not | 2 |
| Can boot sensors tell a clean turn from a skid or a wedge? | labelled turns on one gentle slope | 2 |
| Is our turn radius better than a one-line formula? | arcs measured with a cord | 2 |

## Safety comes first

1. Pick an **easy, quiet, groomed slope** that people above can see from far away. Go early on a weekday. Ask the ski patrol first where you may kneel and press things into the snow.
2. Stand, stomp and measure only **at the edge** of the slope, never below a bump, a bend or a lift exit. **Nobody stops or measures where skiers pass.**
3. **Nobody stands below a skier.** The helper films from the edge, beside or above the skier, and skis down to them afterwards.
4. While one person kneels, the other **watches uphill**. Plant crossed skis above you.
5. **No screens while moving**, for both of you. The phone is started and stopped standing still at the edge.
6. The ski sensor must not touch the boot, the binding or the brake. After mounting it, step out and in again twice and check that the brake moves freely.
7. Ski well inside your ability. Stop for cold hands, fog, crowds or ice. An unfinished sheet is fine. Fill holes and pick up tape and cord before you leave.

## What you need

- **Sensors.** Any kind that saves time-stamped motion data at **100 or more samples a second**. A stomp lasts perhaps 15 ms (*assumed*). At 50 samples a second it can fall between two of them: 16 of 20 made-up days lost a stomp, none did at 75 or 104.
  - Two are enough: **ski** and **cuff** of the same leg. The leg does not matter. This text says right.
  - A third goes on the other cuff. It adds a check of the left and right labels.
  - The file must become `.skr`. Do that conversion at home with a test recording, **before** the day.
- **Phone 1**, in the skier's inside pocket: collects data, records GNSS speed. **Phone 2**, the helper's: films at 120 or 240 pictures a second.
- **Snow kit:** caliper with depth rod, 300 mm steel ruler, a stiff square-edged block or plate **100 mm long**, at least 50 mm wide and 10 mm thick, a bathroom scale you can press on, 10 m cord with a mark every metre, phone level or angle gauge.
- **Marks:** bright tape on ski tip, tail and cuff; a strip of tape across the edge of the cuff sensor onto the boot, then cut along that edge. If the cut no longer lines up, the sensor slipped.
- The printed card, a pencil, spare batteries, a warm pocket.

Where to buy: [buying.md](buying.md). How to build and mount: [build-guide.md](build-guide.md).

**A trap with our own recorder:** with no phone receiving, it holds about 23 minutes at 104 samples a second and 6 minutes at 416. Collect the data on every lift.

## At home, the evening before (1 hour)

| Do | Why | Sheet |
|---|---|---|
| Lay the ski, base down, on two supports 1.2 m apart. Read the height in the middle. Hang 5, 10, 15 and 20 kg there (1 litre of water is 1 kg) and read the sag. Do all of it twice | tests our ski model: fitted on one load, it must predict the others within 10 % (`r3a.bend`) | `bend.csv` |
| Copy sidecut radius and length from the ski. Measure waist width, contact length (between the points where the unloaded, flat-pressed base leaves the table), sole length, and height of the cuff hinge above the base | the model needs your ski, not ours | `day.csv` |
| Weigh the skier with boots, skis and clothes | load on the snow | `day.csv` |
| Lay each sensor on its six sides, 10 s each | finds scale and zero errors | build guide |
| Practise the routine below once in the living room, without skis | it must be automatic in the cold | |
| Record it, make the `.skr`, run the checker | finds the problems while you are warm | |

Optional: clamp the ski, buckle the empty boot in it, both sensors on. Pull the cuff sideways with a luggage scale, 0 to 230 N, 0.3 m above the hinge. This gives the sideways stiffness we now only assume (25 N·m per degree). An empty boot is softer than a full one.

`python -m edgehold.data.skiday new DAY` makes the empty sheets.

## The routine

Do it at the start and end of **every** run: at the edge, standing on both skis, skis across the slope so that they do not slide. It takes 40 seconds.

> **STILL** 10 seconds, hands quiet.
> **LEFT** foot: lift the ski a hand high and stomp it flat. Three times, one second apart.
> Count to **three**.
> **RIGHT** foot: the same.
> Count to **three**.
> **BEND** the knees slowly, forward and back. Three times, skis flat and quiet.

- The helper films it from 3 to 5 m, both skis and sensors in the picture, camera held still.
- Stomps put film and sensors on one clock. Left first tells us which sensor is on which foot. Knee bends show which way the sensor sits on the boot, so a slipped strap shows.
- Hold on to your poles. If a stomp fails, start again from STILL. The checker uses the good set.

## Part 1: 90 minutes

Snow: ordinary groomed piste, not ice and not slush.

| Minutes | Do | Goal |
|---|---|---|
| 0–10 | Mount the sensors, tape, photograph them from both sides with the foot visible. Start recording. Then **flat turn-around**: on flat ground stand still 10 s, turn round on the same spot, still 10 s | mounting, zero of the ski sensor |
| 10–20 | Lift | |
| 20–35 | **Run A.** Routine. 15 to 20 linked turns, relaxed, about 2 s each. Routine | cuff against ski |
| 35–45 | Lift. Collect the data and look at the checker if you can | |
| 45–60 | **Run B.** The same line, speed and turns as run A. Routine at both ends | cuff against ski, null test |
| 60–80 | **Snow set**, at the edge beside run B | how snow pushes back |
| 80–90 | **Five re-clips**, on flat ground | mounting error |

Then sit in the warm and run the checker. If time runs short, do the plate and leave out the prints and the groove.

### Runs A and B

Both on the gentle slope where you carve well. They are also **your own reference** for Part 2.

- **Filming.** The helper films the start routine, keeps the camera running and films the skier's turns from the edge. Then the phone goes into the pocket **still recording**, and the helper skis down and films the end routine. One unbroken clip ties both ends to one clock. If that fails, two clips are fine.
- **Speed** comes from phone GNSS, inside pocket, screen off.
- **The null test is honest only if nobody knows the answer.** Decide that both runs are meant to be the same, write it on the sheet, and do not discuss how they felt until the software has spoken. It should say "no clear difference".
- Two runs give **one** pair. That can catch bad software. It cannot prove good software; the table at the end says how many it takes.
- *What can go wrong:* no stomp on film, camera in slow-motion mode with the wrong frame rate noted, strap slipped, other skiers in the way (stop, start again), run B faster because the slope emptied (write it down).

### Snow set (20 minutes)

The project assumes that snow pressure under a ski levels off. How high decides how deep a ski sinks: 8 mm or 3 mm for the same turn. One depth cannot settle this, because the snow's hardness is unknown too. **How depth grows with load** can.

**1. Plate, 12 readings, 10 minutes. The most important one.**
- Smooth fresh spot, 10 cm between presses. Hold the block so that its 100 mm edge bites and its wide face makes **45°** with the snow.
- Put the scale behind it and push **square to the wide face**, without sliding. Reach 5, 10, 20 and 40 kg on the scale, hold 3 s. Three times each.
- Read the depth of the corner below the untouched surface: ruler across the hole, caliper rod down. Load in newtons is 10 × kilograms.

**2. Ski prints, 6 presses, 7 minutes.**
- Stand across the slope on fresh groomed snow. Put weight on slowly, stand 3 s, lift the ski **straight up**. On two feet, then on one, at three tilts: ski held level, tipped a little into the hill, tipped as far as you can hold with poles and the helper's shoulder.
- Edge angle = slope + tilt of the ski into the hill. The phone level on the ski reads the tilt. A ski held level on a 12° slope already has 12° of edge.
- Read depth and width **under the boot** and note the length of the print. Leave `load_n` empty and write `one` or `two` feet; the checker works out the force.

**3. One clean groove, 3 minutes.**
- From the last turns of run B, where the groove is narrow with sharp sides. Read depth and width at five places, 20 cm apart. The skier says roughly which turn it was.
- Load is worked out later from speed and radius, so it is known only to about 25 % (*assumed*). That is why the plate comes first.

Read at least five spots **twice**, without looking at the first number. That tells us the reading error, which the test has to subtract.
Take one photo per spot with the ruler in the snow and the spot number in view.
*What can go wrong:* pressing where a groomer ridge stands, the plate sliding, warm hands or sun changing the snow, reading the pushed-up rim instead of the old surface. On hard race snow or slush the answer will be "undecided". Write it down and repeat on another day.

### Five re-clips (8 minutes)

One new recording. Skis on, flat ground. Take the cuff sensor off, put it on again as you would on any morning, without looking at the tape marks. Still 10 s, three knee bends. Five times. The ski sensor stays on. Do not adjust anything because it "looks wrong".

## Part 2: another day, or two half days

**The question.** Many skiers carve cleanly on gentle slopes, and on steeper ones their tails wash out. What does the boot do differently in a turn that washes out, and can the software see it?
Part 2 collects turns with known labels, first on gentle ground, then a little steeper. You are compared with yourself, nobody else.

A run with lift, routine and notes takes about 25 minutes (*assumed*), so this is two half days. Each pays by itself.

| Part 2A, gentle, 3½ hours | Do |
|---|---|
| 0–20 | Mount, photos, flat turn-around. **Straight glide** on nearly flat ground: 10 s with skis parallel, then 10 s in the opposite direction |
| 20–195 | **Always the same gentle slope: seven runs of two blocks.** A block is 8 to 12 linked turns in one style. Cards decide the order. Measure track bands after each run |
| 195–210 | Five more re-clips, straight glide again |

| Part 2B, a little steeper, 2¼ hours | Do |
|---|---|
| 0–100 | **Four runs of about 20 turns, skied the way you normally ski.** No card, no task |
| 100–105 | Straight glide, both directions |
| 105–130 | Snow set on the **second snow**, at the edge of the steeper slope. Plate, prints, one groove |

**Only one half day?** Two gentle runs with cards A, B, C and D, then the four steeper runs. That answers your question best.
If there is time: **arcs** (below), and clean runs with short and with long turns.

**Gentle runs: 14 cards**

| Card | Style | Blocks |
|---|---|---|
| A | carved, slow | 3 |
| B | carved, brisk but comfortable | 3 |
| C | skidded, slow: tails brush sideways on purpose, in control | 3 |
| D | skidded, brisk: shorter braking turns | 3 |
| E | wedge, gentle speed | 2 |

- Shuffle all 14, take two per run. Three seconds of straight gliding between the two blocks. The helper writes down both letters **before** the run.
- Slow and brisk are in every style on purpose. If all skidded turns were slow, the software would learn speed instead of skidding.
- Short of time? Leave out E first, then D and B. Never leave out A.
- One round gives 3 blocks each. **Six each**, so a second round on another day, settles the details.

**Track bands: how much did the ski really slip?** The most valuable new number of Part 2.
- A ski that slips sideways brushes a band. Its width is about the contact length of the ski times the sine of the slip angle. With 1.4 m contact, 5° leaves 12 cm, 12° leaves 29 cm, 25° leaves 59 cm.
- Ski along the edge of the slope, early, on fresh groomed ridges. After the run, measure the band of the **outside** ski in the **middle** of the turn, square to the direction of travel: three or four turns per block in cards A to D, 40 in all. Only turns you can reach from the edge. Photo with a pole in view.
- Write `band_mm` and which turn it was. A clean groove counts too: write its width.

**Steeper runs**
- Choose a slope **where you already ski comfortably**. Never steeper or faster for the sake of data, and never let the tails go on purpose. No ice. If it does not feel right, go back to the gentle slope: a day without this part is still a good day.
- Do not try to ski better or worse. We need your normal turns.
- The best comparison is **inside these runs**: turns that washed out against turns that held, same slope, same snow, nearly the same speed. Comparing gentle with steeper runs mixes technique with slope and speed, and one skier cannot fully separate them.

**Film** every run from the start, at the edge, from **above and behind**, zoomed in on the skis. That is where a tail sliding away shows best, and nobody stands below the skier. Turns too far away to judge are *unsure*. If that is more than a third, use shorter runs.

Keep the camera still and include the snow behind each ski. If the ends are hard to see, use contrasting tape on the top of each tip and tail. Look for the tail leaving the line the shovel just cut while the ski is still turning. A whole ski brushing sideways from the start or lifting clear at the finish looks different. If another ski or spray hides the change, mark it *unsure*.

After stopping, record separately whether you meant to skid and which turns you remember. Keep this note away from the person labelling the film. The same movement can be intentional or a surprise.

**Tracks.** After each steeper run, look at the last few turns from the edge. A clean groove is narrow with sharp sides. A tail that washed out leaves a groove that opens into a brushed fan. Photograph three turns and write down which they were, counted from the end.

**Labels** come from film and tracks, **not from the card and not from what you meant to do**. Someone who has not seen any sensor data fills in one row per turn:
- `frame`: the skis lie flat between two turns. `dir`: direction of the new turn.
- `block`: 1 or 2 within the run. `label`: *clean*, *partly*, *skidded*, *wedge* or *unsure*, for the turn as a whole.
- `washout`: did a tail let go in a turn that started clean? *none*, *left*, *right*, *both* or *unsure*, naming the ski. `washout_frame`: the first frame in which that tail slides.
- A second person labels 20 turns again, so that we know how well two people agree.

**Swap the two sensors after four gentle runs:** the ski unit goes to the cuff and the other way round. Change the labels too, and raise `mount` by one. One public pair of sensors had a gyro that read 3° per second wrong while skiing and right at rest. Swapping shows whether a difference belongs to the boot or to the sensor.

**With only two sensors,** a choice: on ski and cuff they go on testing the cuff; one on each cuff they show wedges and both boots together. For Part 2 take **both cuffs**, skip the swap, and leave the ski for another day. With three sensors do both.

**Arcs.** For a clean groove, lay the cord straight between two points of it about 5 m apart. In the middle, measure across from cord to groove, twice. Radius = cord² / (8 × distance) + distance / 2. An error of 1 cm in 26 cm is 4 %. Note depth and width there: they give the edge angle of the groove. Four arcs on each of two edge angles.

*What can go wrong:* the helper loses the order of the cards, a groove is brushed out by the next skier (look at once), fewer than 20 turns fit on the slope (one block per run, and write it down), no turn washes out (good for you: say so, and it is still a reference), every turn does (then the slope is too steep).
The cuff test needs turns of different sizes. If every run has the same edge travel, a program that always answers the same number passes too.

A stronger skier or an instructor wearing the sensors for a few runs is a helpful extra, not a requirement.

## Optional: ski-section press

A 200 mm piece of an old ski, pressed at 60° and at 45° with 10 to 400 N, once with its side **free** and once with its side **held** against a block. Measure the sideways force with the luggage scale.
It shows how much load the ski's side wall takes, which is the open question about the published snow tests. One hour. Skip it unless Part 1 is done.

## Days 1, 2 and 3

- **Days 1 and 2 are for tuning.** Look at everything.
- **Day 3 is locked.** Same as Part 1 plus the gentle and the steeper runs. You may run the checker, which shows no edge angles from skiing. Nobody looks further until the software is finished and its version is written in `validation/locklog/skiday.md`. Then it is scored once.
- Every other skier is locked too. One skier can show that the numbers repeat, **not** that they are right for others.

## On the hill: check the files

Put recordings and sheets in one folder, then `python -m edgehold.data.skiday check DAY`. It takes seconds and sorts its findings:

| Word | Meaning |
|---|---|
| REDO | repeat it before you leave: data missing, stomp missing, strap slipped, wrong range |
| FIX | the data are good, a label or a sheet is not: swapped sides, wrong clock rate, wrong frame rate, impossible depth |
| NOTE | good to know |

Film frames can wait until the evening. Copy the **original** clips by cable, because messaging apps change the frame rate. To read frame numbers, use a player that steps one frame at a time and shows the number.

## Sheets

One row per item. Commas or semicolons both work. Leave a cell empty rather than guess.

| File | Columns | Example |
|---|---|---|
| `day.csv` | key, value | `slope_deg,12` |
| `runs.csv` | run, file, from_s, to_s, mount, intent, style, turns, notes | `1,run1.skr,,,1,same,clean,16,` |
| `video.csv` | clip, run, set, foot, fps, frame1, frame2, frame3 | `IMG_01.mov,1,start,left,240,1210,1452,1700` |
| `clips.csv` | file, side, reclips, where, notes | `clips1.skr,right,5,lift station,` |
| `tracks.csv` | spot, kind, foot, load_n, length_mm, edge_deg, along_cm, depth_mm, depth_again_mm, width_mm, run, notes | `4,plate,,200,100,45,,4.5,4.0,9,,` |
| `labels.csv` | clip, run, block, turn, frame, dir, label, washout, washout_frame, labeller, saw_data | `IMG_12.mov,9,1,7,5210,left,clean,right,5398,Kim,no` |
| `bands.csv` | run, turn, ski, band_mm, band_again_mm, notes | `3,8,left,290,280,` |
| `arcs.csv` | arc, run, edge_deg, chord_m, sagitta_m, sagitta_again_m, notes | `1,8,35,5.0,0.26,0.27,` |
| `bend.csv` | ski, support_mm, at_mm, load_kg, sag_mm, sag_again_mm, notes | `right,1200,600,10,21,21.5,` |

- `mount` goes up by one each time a sensor was taken off, swapped or found slipped. `from_s` and `to_s` are only needed if one file holds several runs.
- `set` is `start` or `end`. A frame is the first in which the ski touches the snow.
- `kind` is `plate`, `print` or `groove`. `width_mm` is the whole width at the surface.

## How much is enough

From `python -m edgehold.data.skiday power`. It uses spreads already measured on other people's data, and assumptions where none exist.

| Question | Part 1 alone | After Part 2 | Settled |
|---|---|---|---|
| Does snow pressure level off, on ordinary piste? | 12 plate readings see a ceiling of 86 or 300 kPa in 95 to 100 % of tries. Six prints alone would miss the second one. | + second snow | one good snow set per snow |
| Cuff against ski, typical error | known to ±2.3° | 13 runs, with three sensors: ±0.9° | one boot only; another may differ by 4° |
| Is that error steady from run to run? | **not scored.** With 2 runs, a boot that wanders by 4° would pass 38 times in 100 | 13 runs, with three sensors: under 1 in 100 | at least 5 runs |
| Null test: 95 % of pairs within 4° | 1 pair, a smoke test | equal blocks give a few more pairs | about 20 equal runs, so days 1 to 3 together |
| Constant delay of turn times | ±45 ms | ±20 ms | 120 filmed turns |
| Carved against skidded: difference in slip angle | – | 6 blocks each, slow and brisk together: ±6° | 6 blocks each at each speed, so two rounds |
| Scale of our slip angle against the track | – | 40 bands: known to ±0.36 around 1 | 40 bands |
| Tail wash-outs found, if 1 turn in 5 washes out | – | 80 steeper turns, about 16 wash-outs: ±20 points around 80 % found | 160 turns: ±14 points |
| One boot later than the other by 60 ms | no | no | 4 to 16 runs each way |
| Radius better than sidecut × cos(edge) | no | borderline | 11 arcs if radius and edge are good to 5 % |
| Error of one re-clip | true value 0.6 to 2.9 × the measured | 0.7 to 1.8 × | 10 re-clips |

Assumed there: depth readings good to 0.5 mm, snow varying by 15 % from spot to spot, one film label good to 0.1 s. The day itself measures all three. For slip angle, b1-skid found about 5° of scatter from block to block and 10° from turn to turn in public data, and carved and skidded turns 14° apart; see `docs/streams/b1-skid.md`.

## Every open row of the validation list

Each row of `validation/CRITERIA.md` without data, and what this day does about it.

| Row | Measured by | Or why not |
|---|---|---|
| `r3a.bend` ski bending | water-bottle test at home | |
| `r3b.radius_skill` carved radius | arcs with cord, edge from groove shape and ski sensor. Part 2 | edges above 45° may not happen on an easy slope. Then only the low half is scored |
| `r3c.track_depth` track depth | plate, prints, groove. The plate gives the day's snow, prints and groove are the test. Predictions are filed in `validation/predictions` first | groove load is only an estimate |
| `r5d.cuff_travel` cuff against ski | both sensors, runs A and B, then Part 2 | |
| `r5d.cuff_steady` same, run to run | needs 5 runs, so Part 2 | not from Part 1 |
| Saboteur S6, everything 50 to 150 ms late | filmed stomps tie the clocks, filmed turns show the delay | Part 1 sees 100 ms, not 50 |
| Saboteur S1, harder snow in disguise | plate and prints on two snows | on race snow the ceiling is out of reach by hand |
| Pressure plateau in rung 2 | plate, 50 to 400 N | |
| Labelled skids and wedges (skid class, vibration) | Part 2, gentle runs, with the track band as the measured slip | one skier who skids on purpose is not a beginner |
| Tail wash-out on steeper ground | Part 2, steeper runs, washed turns against held turns of the same run | the boots show **that** the ski turned faster than its edge explains, not **why**. Too much weight forward or inside cannot be told from boot motion |

**Not measured, and why.** Load on each ski, fore-aft balance: needs force plates. Slip angle at every instant: the track gives one value per turn, and phone GNSS lags too much for more. Ice, powder, more than 5 m/s across the edge: unsafe or out of scope for a first day. Real beginners: need other people, later. Whether the advice helps anyone: needs weeks, not a day.

## Sources

Spreads: cuff and shin, Zenodo [22125670](https://zenodo.org/records/22125670); run-to-run edge travel and boot lag, one skier's on-ski sensors (local only, no licence); phone speed, [PMC12349078](https://pmc.ncbi.nlm.nih.gov/articles/PMC12349078). Snow pressure, 0.07 to 1.6 MPa on different pistes: Federolf's thesis (ETH, 2005), read by b1-val-snow: see `docs/streams/b1-val-snow.md`. Gyro that drifts only while skiing: b1-attitude, `docs/streams/b1-attitude.md`.
The plate test follows b1-val-snow's proposal. Stomps, cuff against ski, re-clips and null test come from our own early notes.
