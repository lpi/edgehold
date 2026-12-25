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

## What works, 25 December 2026

Full account with every row, limit and miss: [STATUS.md](STATUS.md). All limits were written down before the results ([validation/CRITERIA.md](validation/CRITERIA.md)), and none was moved.

**On real recordings that nobody had tuned on:**
- **Finding turns:** 0.73 on a scale where chance is 0 and perfect is 1 (limit 0.5), over 842 hand-labelled turns with a phone on the calf. The same 11 skiers were in both halves, so this says nothing about new people.
- **How vibration spreads along a ski:** 2.2 dB off (limit 3). One skier, one ski, one day.

**On made-up sensors only.** The whole chain runs, from motion to review card. Of 154 turns in 12 runs it found 151, with 20 false ones. The median error was 0.03 s in turn time and 1.0° in edge travel. With the worst
strap, boot and sensor we could think of, one run in ten is more than 6.6° off in edge travel. This shows that our parts fit together, not that they are right on snow.

**Also running:** two independent snow and ski programs, a review page that needs no network, a test tool for the Smart Band 10 that has only met a pretend band, and printable mounts that nobody has printed.

## What does not work

- **The simulated skier does not ski like a person.** In giant slalom its total energy loss is right within 0.013 (limit 0.03), but it loses too little early in the turn and too much late, and it finished only 47 % of one skier's turns (60 % needed). A simple sliding point does as well on the total.
- **The coach misses most faults** put into real motion: found 56 % of stems, 42 % of uneven rhythm, 22 % of flat inside skis and no wedges, where 80 % is needed. When unsure it stays quiet. With a crooked strap it still gives a wrong cue in 6.5 % of cases (limit 5 %).
- **Edge travel is not steady enough to compare two runs.** On one skier, 42 % of run pairs agreed within 4°; 95 % were needed.
- **"The tails wash out"** is the fault we try to find first. At best 5 of 12 were found.
- Of 107 rows on the validation ladder, 54 pass, 31 miss, 12 pass only as well as a model that knows nothing about skiing, and 10 have no verdict.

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
