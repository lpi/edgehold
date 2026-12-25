# Contributing

Corrections are worth as much as code. If you ski, teach, solder, or know snow, you can help without writing a line.

## What help is wanted most

1. **A real Smart Band 10 on a desk.** Follow [docs/streams/band-desk.md](docs/streams/band-desk.md) (Linux with Bluetooth LE) and open an issue with the answers in words: samples per second, largest value before it clips, gaps, firmware version.
   Our whole sensor model rests on guesses that this replaces.
2. **Somebody with a Mac and Xcode.** `ios/` has never been compiled. Quote the errors, or fix them. See [ios/README.md](ios/README.md).
3. **The simulated skier.** It holds its trunk 44 to 58° away from where real skiers have it, and brakes too little early in the turn. See `src/edgehold/sim/fullbody` and [docs/streams/gs-lock.md](docs/streams/gs-lock.md).
4. **Snow measurements.** How much pressure can a groomed piste take under a ski base? A plate, a scale and a ruler answer it: [docs/first-ski-day.md](docs/first-ski-day.md), snow set. Open tables or papers we missed are welcome too.
5. **Ski instructors.** Read [docs/coaching.md](docs/coaching.md) and tell us which advice is wrong, unkind or unsafe.
6. **Open data with a licence**, above all from the boots of beginners and intermediates. Send a link to the published set, not the files.

**Please do not send recordings, films, band keys or reports of yourself or others.** Consent and privacy are not designed yet. Issues that contain them will be deleted. Type in the few numbers that matter instead.

## Set-up

Linux, [uv](https://docs.astral.sh/uv/), Node 22 or newer, and `g++`. A Mac may work; nobody has tried.

    ./check.sh            # sets up Python 3.12 and runs the fast tests of every part, 5 to 10 minutes
    ./check.sh all        # also slow tests, tests on open data and the page in Chromium, an hour or more
    uv run pytest tests/turns -q          # one part

- Mark tests that take more than about 10 s with `@pytest.mark.slow`, and tests that need an open data set with `@pytest.mark.data`. The data are described in [data/SOURCES.md](data/SOURCES.md).
- A skipped part is always named. If `./check.sh` says SKIPPED, that part was not tested.
- `src/edgehold/analysis` and `coach` run on the phone: numpy and the standard library only. They may not import the simulator or the truth. A test enforces both.
- The two snow programs `core_a` and `core_b` must stay independent. Do not copy from one to the other, and do not tune a difference away: explain it.
- The interface files listed in SPEC.md section 10 change in a pull request of their own.

## How a claim gets accepted

A claim is any sentence that says how well something works. It needs all of these:

1. **The limit comes first.** What counts as a pass is written in `validation/criteria.json` and [CRITERIA.md](validation/CRITERIA.md) in an earlier commit than the result. Limits do not move afterwards. A miss is recorded as a miss.
2. **A command that repeats it**, with the commit, data file and seed.
3. **The right word.** Agreement between two of our own models is *verification*. *Validation* means real measurements that nobody tuned on. If somebody had seen the data before, say *seen*.
4. **A simple rival.** Score a model that knows nothing about skiing in the same way. If it passes too, the row reads WEAK.
5. **A saboteur.** Break the thing on purpose and show that the test notices.
6. **Held-out data are opened once.** Write the lock log first ([validation/locklog/README.md](validation/locklog/README.md)). Afterwards the set counts as seen.
7. **Its limits, in the same place**: how many people, which snow, which sensor, what it cannot show.

Every number is measured (with a source), derived, fitted (say on what) or assumed (say so). Never invent a number, a citation or a data set. If you could not open a source, write that.

## Sources, licences and AI tools

- Contributions are accepted under Apache-2.0, as in section 5 of the [licence](LICENSE).
- Do not add code from projects without a licence, under GPL or AGPL, or from leaked material, also not rewritten line by line. Facts may be used; name where you learned them.
- MIT, BSD and Apache code is welcome with its notice in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Do not add data, points read from a figure, or pictures unless their licence allows passing them on.
- Do not use the names, logos, score names or designs of other products.
- AI tools are fine; most of this was written with them. Say so in the pull request, and check the result yourself: you answer for it.

## Safety in the product

No sound and no prompt while moving. At most one focus per run. Never push anybody to steeper or faster ground. A wedge is a safe way to control speed and is never criticised. What the sensor cannot know is withheld with a reason, never shown as 0.
Changes that touch this need a second pair of eyes.
