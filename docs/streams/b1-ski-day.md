# b1-ski-day: the first ski day

**Nothing here has met snow, a sensor or a camera.** The protocol is a plan. The checker and the rung were tested on made-up days that we drew ourselves, which tests code and not skiing.

## What exists

| File | What it is |
|---|---|
| `docs/first-ski-day.md` | protocol: 90 minutes that stand alone, then a half day of labelled turns |
| `docs/first-ski-day-card.md` | the page to print. Rendered once to A4: it fits on one page |
| `src/edgehold/data/skiday.py` | `python -m edgehold.data.skiday new / check / power`. numpy and standard library only |
| `src/edgehold/validate/rungs/r5d_cuff.py` | scores cuff against ski. Says NO DATA today |
| `tests/skiday/` | a generator of made-up days with planted faults, and the tests |

## What the checker catches

One made-up run per fault, found and named rightly in the tests:

| Fault | It says |
|---|---|
| left and right labels swapped, on two sensors or on all | FIX, and names the sensors |
| ski and cuff labels swapped | FIX |
| sensor clock 5 % slow | FIX, with the true rate |
| one stomp missing | REDO, which foot, which end |
| strap turned 15° | REDO, with the angle |
| 4 s hole, no closing routine, unreadable file | REDO |
| one sensor 50 ms late | FIX, with the delay |
| accelerometer scale 6 % off | FIX |
| film noted at 30 pictures a second instead of 240 | FIX, with the likely rate |
| depth in centimetres, width that does not fit the edge, one load only, labels by someone who saw the data | FIX or REDO |

- 40 made-up good days gave no false alarm at 100, 104 and 416 samples a second.
- Film and sensors were tied together within the stated bound on 40 of 40 days. The bound was 11 to 20 ms, the error at most 8 ms.
- A failed first set, steps on the spot and a lift ride in the same file are passed over.

**What it misses**
- A strap that turned by 5° or less. The limit of 8° is assumed. The re-clips will replace it.
- With sensors on one leg only, it cannot check left against right. The photo has to.
- At 50 samples a second, 16 of 20 made-up days lost a stomp. That depends on how long a real stomp lasts (assumed 14 ms) and how the chip smooths. So sensors for this day need 100 a second or more.
- All stomp sizes are guesses. If real stomps on soft snow stay below 0.7 g on the cuff, `HIT` must be lowered.

## The rung

`r5d.cuff_travel` and `r5d.cuff_steady`, both limits as frozen. My own rules, set before any data exist, are at the top of the file. The main ones: at least 5 runs before steadiness is scored; both sensors go through the same estimator (b1-attitude,
commit f99d9de, v2), and a run whose edge travel the estimator withholds is left out and counted; day 3 and other skiers stay closed.

Check on a made-up day with a cuff that bends 10 % further than the ski: the rung found 1.11 on six runs, typical error 3.7°, run-to-run SD 1.3°. A boot that bends 25 % further misses, as it should. "Always 45°" misses too, as long as the runs differ in size.
With every run alike it would pass, and the verdict would be WEAK.

### What the rung should read on the first day (written before any ski day, 25 December 2026)

`tests/skiday/predict_r5d.py`: real giant slalom motion of three instructors (Zenodo 18468439 and 22125670, CC BY 4.0; 6 runs, 12 legs, 163 turn pairs), our sensor model on ski and cuff, b1-attitude's estimator v2.

| Sideways bend of the cuff | Median error | Cuff minus ski, mean | Run-to-run SD of one leg |
|---|---|---|---|
| as the suit measured shin against sole | 3.0° | +3.1° | 0.2 to 1.2° |
| boot stiffness 10 N·m per degree | 3.9° | +4.1° | 0.1 to 1.1° |
| 25 N·m per degree (assumed in SPEC.md) | 2.7° | +2.8° | 0.0 to 1.2° |
| 60 N·m per degree | 2.2° | +2.3° | 0.1 to 1.2° |

So we expect the cuff to read **2 to 4° more** travel than the ski, and both rows to pass (limits 5° and 2°). If the day gives less than 1° or more than 5°, our picture of the boot is wrong. The run-to-run SD rests on two or three runs per leg, so it is weak.
These are racing-like turns by experts with a perfect strap. Even the stiffest boot leaves 2.2°: part of that comes from the forward bend and from the estimator, not from sideways bend.

## What the power table changed in the plan

1. **Ski prints alone do not settle the pressure plateau.** They miss a ceiling of 300 kPa in 98 of 100 tries. A 100 mm plate pushed along its own normal with 50 to 400 N finds it in 95. The plate is b1-val-snow's idea and is now the first snow test.
2. **The two runs of Part 1 cannot show steadiness.** A boot that wanders by 4° would pass 38 times in 100.
3. **An honest null test needs about 20 equal runs**, not 2. Two runs are a smoke test.
4. **A 50 ms delay needs Part 2.** 30 filmed turns see about 60 ms including the film's own error, 150 turns about 35.
5. On hard race snow hands cannot reach the ceiling. "None needed, above X" is then the honest answer, and the code words it that way.

Assumed in the table: 0.5 mm reading error, 15 % snow scatter, 0.1 s label scatter, 0.1 likeness of turns within a run.

## Tail wash-out

Part 2 is built round one common problem: clean carves on gentle ground, tails that wash out on steeper ground.

- Blocks of 8 to 12 turns, not single turns, are the unit; styles are shuffled and each is skied slow and brisk (design by b1-skid).
- On steeper ground the skier skis normally and is never asked for clean carves, for speed, or to let a tail go.
- Labels say which ski's tail let go and in which frame. The checker refuses a wash-out without a frame or outside its turn.
- Recommended comparison: washed turns against held turns of the same run. Gentle against steeper mixes technique, slope and speed.
- What boots cannot tell is written in the protocol: they may show that the ski turned faster than its edge explains, not why.

## Open

- b1-core-compare's first answer: for depth nothing ranks above the ceiling S0, and skid braking hardly notices the snow at all. So the snow set measures depth, and edge and slip have to come from sensors, film and track bands. The full ranking was not out yet.
- Track bands (width = contact length × sin of the slip angle) are b1-skid's idea and untested. A curving track and the ridges of the groomer both widen a band.
- Nobody knows how often a tail washes out. 1 turn in 5 is a guess; the number of steeper runs follows from it.
- Recordings from ready-made sensors need a converter to `.skr` (docs/buying.md says so too).
- Arcs and the bend test have sheets but no scorer. Rungs r3a, r3b and r3c belong to b1-val-snow.
