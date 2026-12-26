# Edgehold

An open source ski coach. One motion sensor on each boot records your turns; software finds them and gives you **one** thing to try on the next run, read on the chairlift.
With it comes a simulator of snow, ski and skier that is tested against real measurements, misses included.

**This is research, not a finished product. You cannot ski with it yet.** No real sensor has been connected, the iPhone app has never been compiled, and nobody has skied with it.

> **Not a safety device.** Edgehold does not know the slope, the snow, the people around you or your limits. It cannot prevent a fall or an injury. It is silent while you ski, on purpose. Never look at a screen while moving.
>
> **Independent project.** Not affiliated with, endorsed by or connected to Carv (Motion Metrics) or Xiaomi. Their names are used only to say what we compare with and which device we read.
>
> **AI agents wrote most of the code and most of the text here**, directed by Li Pi. Read it with the same care as the work of a stranger. Every claim should have a test or a source; tell us where one does not.

Website: [edgehold.org](https://edgehold.org)

## What works, 26 December 2026

Full account with every row, limit and miss: [STATUS.md](STATUS.md). Limits were frozen before our software ran ([validation/CRITERIA.md](validation/CRITERIA.md)) and none was moved afterwards, with the exceptions in CRITERIA section 7 (several limits were chosen after looking at seen data, including the ski axis limit and the five-skier giant slalom spread).

**On real recordings that nobody had tuned on, nothing yet beats a simple model.**
- **Finding turns** comes closest: 0.73 (`0.729`) on a scale where 0 is no better than chance and 1 is perfect (limit 0.5), over 842 hand-labelled turns with a phone on the calf. A 12-line detector gets 0.59 on the same turns, so it passes too. The same 11 skiers and the same days appear in the data we tuned on, so this says nothing about new people or new days.

**On made-up sensors only.** The whole chain runs, from motion to review card. Over ten seeds (162 runs that got a report, from drawn, skidding, simulated and measured motion) it found 2,441 of 2,518 turns with 193 false ones. Turn time was within 0.3 s in 158 of 162 runs (median 0.03 s, worst 0.77 s), edge travel within 4° in 160 of 160 (median 0.9°, worst 3.9°), and boot lag within 0.06 s in 147 of 158 (median 0.016 s, worst 0.55 s). The software was repaired on runs like these, so this shows that our parts fit together, not that they are right on snow.

**Also running:** two independent snow and ski programs, a review page that needs no network, a test tool for the Smart Band 10 that has only met a pretend band, and printable mounts that nobody has printed.

## What does not work

- **Walking before a run** used to turn the learned ski axis by 90°. That is repaired on drawn walks (worst 9.4° off in 144 boots). Nobody has a recording of a real walk in ski boots, so it is not proven.
- **Swapped boots are noticed only sometimes:** in 78 to 91 % of made-up days with a strong stem, about half of those with a flat inside ski, and almost never when nothing is wrong with the skiing.
- **The simulated skier does not ski like a person.** It is given the measured direction and edge of both boots throughout the run, so turn timing is mostly given, not predicted. Even so it finished only 89 of 147 real giant slalom turns, and 16 of 45 for one skier (60 % needed). It loses too little energy early in the turn and too much late, because its skis are turned across the travel too little early (7° where real skiers show 13°) and too much late. A second, free skier carves but falls over in every skidding and braking run of our end-to-end test (20 of 20).
- **The coach misses most faults.** With faults put into the real motion of two instructors, it named 46 % of stems, 48 % of uneven rhythm, 35 % of flat inside skis and 36 % of wedges after three runs; 80 % is needed. It gave a wrong cue on 1 of 400 days with a fault and on 3 of 500 without one. Staying silent scores just as well on that second count.
- **Ski vibration along the ski is no support for the simulator.** It scored 2.2 dB off (limit 3) on one skier on one afternoon, but a straight line through two earlier runs of that same skier on that same afternoon is about ten times closer (0.28 dB off against 2.70 dB on run means).
- **Edge travel is not steady enough to compare two runs.** On one skier, 42 % of run pairs agreed within 4°; 95 % were needed.
- **"The tails wash out"** is the fault we try to find first. At best 5 of 12 were found.
- **Of 111 rows on the validation ladder**, 32 pass, 34 miss, 18 pass only as well as a simple model, 18 crash and 9 have no verdict. The 18 crashes are one fault: the second snow program stalls on a carve it used to solve. Of the 32 passes, 19 are mathematics, 10 are on data already seen here, 1 checks only the path, and 2 are on held-out real data. Simple models pass those 2 as well.

## What is untested

Any real Smart Band 10. The iPhone app. The mounts on a boot. The self-built recorder on a board. Beginners and intermediate skiers: the people behind our numbers are instructors, one skier with sensors on the skis, one with sensors on the legs, and 11 with a phone on the calf.
And whether any advice helps anyone.

## Try it

You need Linux, [uv](https://docs.astral.sh/uv/), Node and a C++ compiler (`g++`). No hardware. A Mac may work; nobody has tried.

| What | Command | Time |
|---|---|---|
| Set up, and run the tests of every part | `./check.sh` | 5 to 10 min |
| Simulate runs, analyse them, compare with the truth, write a report with pictures to `out/endtoend` | `uv run python -m edgehold endtoend --quick` | 1 min; without `--quick` 10 min, with snow physics |
| The validation table, from recorded results | `uv run python -m edgehold validate --report` | seconds |

One step at a time:

    uv run python -m edgehold                                        # list the commands
    uv run python -m edgehold simulate demo                          # a made-up ski day: 6 recordings and their truth, in out/demo-day
    uv run python -m edgehold analyse out/demo-day/run*.skr          # recordings to run reports, in out/reports
    uv run python -m edgehold coach out/reports/*.json               # run reports to review cards

The page alone: `python3 -m http.server -d web`, then open the address it prints. It shows a made-up day.

Open data sets are not included. [data/SOURCES.md](data/SOURCES.md) lists them with licence, checksum and traps. Tests and rows that need them say so and are skipped without them. A few tables of points read from papers are left out as well, because we found no licence that lets us pass them on.

## Where things are

| Folder | What | State |
|---|---|---|
| `src/edgehold/sim` | snow and ski (two independent programs), skier, sensor model, library of runs | runs |
| `src/edgehold/analysis`, `coach` | recording to numbers to one piece of advice. The same files run on the phone | runs |
| `src/edgehold/validate`, `validation/` | the ladder: limits, results, saboteurs that must be caught | runs |
| `web/`, `webengine/` | review page, and Python inside the page | runs in desktop Chromium and WebKit |
| `bandtool/` | desk test of a Smart Band 10 from Linux: [guide](docs/streams/band-desk.md) | met a pretend band only |
| `ios/` | iPhone app | **never compiled** |
| `hardware/`, `firmware/` | boot mounts, reference recorder: [build guide](docs/build-guide.md) | checked by scripts; never printed, never run on a board |
| `newton/` | cross-check with the Newton physics engine, needs a GPU | own environment |
| `docs/` | [first ski day](docs/first-ski-day.md), [coaching rules](docs/coaching.md), [where choices come from](docs/background.md), and in `docs/streams` one report per piece of work | |

[SPEC.md](SPEC.md) has the equations, signs and file formats. Numbers such as #197 in documents and comments are messages on the agents' internal board, which is not public.

## Please do not send recordings

Motion recordings of a person are personal data. We have not worked out consent, storage or deletion yet, so please do not upload or attach recordings, films, keys of your band or reports made from them. What does help is in [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Code and text: [Apache-2.0](LICENSE). Data sets keep their own licences. Credits and notices: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Project by Li Pi.
