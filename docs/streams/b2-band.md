# b2-band: a true answer on the first evening

**No real Smart Band has been connected, and the app has never been built or run on an iPhone.** Everything below was tried with pretend bands, on Linux.
The page for someone with a band is [band-desk.md](band-desk.md). This one says what was wrong, what changed, and what is still weak.

## What was wrong, and what happens now

| Fault (review `r-fw`, `r-app`, `r-coach`) | Before | Now |
|---|---|---|
| Time stamps that come early or late were counted as lost samples | 300 s, nothing lost, 2 ms of jitter: 1188 "lost", 1041 pieces. At 4 ms no run is found | 0 lost, 1 piece, up to 5 ms. The analysis finds all 9 turns |
| The band starts the session over | app silent for 26 s, then a new connection | logged in again and streaming in under 1.5 s; after four greetings it connects anew |
| App spread samples at a fixed 100 a second | at 120 Hz 10 % thrown away without a word | period measured; nothing thrown away at 50 to 200 Hz |
| Holes inside a message | not counted | counted, and a jump of the index in the file |
| Two programs, two files | | the same bytes from the same radio pieces |
| The drawn example became the skier's first run | on at first start, unmarked | off; marked `source: example`; ends when a real sensor is added; never in one file with real data |
| Words | a menu that does not exist, a repository file named on the phone, raw Swift errors | the real menu, five steps on the screen, plain words; the raw error goes to Sensors, Test |

## How samples are counted

Written twice, line by line the same: [timeline.py](../../bandtool/bandtool/timeline.py) and [Timeline.swift](../../ios/EdgeholdCore/Sources/EdgeholdCore/Timeline.swift).

A late stamp says nothing by itself. A lost sample moves **all** later stamps by one period, and they stay there. So the program looks for the numbering that fits all stamps best, where each loss costs something and numbers
never go back. A false loss would be paid for by every later sample. Missing frame numbers and messages shorter than usual make a loss cheaper, but the stamps decide. A message is settled when twelve more have arrived.

What follows from that:

- The first samples are written after 1000 have arrived (10 s), later ones after about 1.2 s. Review, Stop and a long silence write what is waiting. The raw `.csv` is written at once.
- The `.skr` holds **fitted** times. The band's own stamps are in the raw files, and the report prints how much they scatter.
- `rate_hz` in the header is the nearest usual rate, so that it does not change with every start. Each block holds the measured period.
- The file's range is 32 g and 4000 °/s in both programs. That is not the band's range.
- A lost connection is a hole on the same clock. A new epoch means only that the band's clock began again.

## How well it counts

SWEEP_TABLE

## The chain

`uv run python ios/rehearse.py`: 60 s of drawn turns, felt by two pretend bands (99.4 and 100.7 Hz, clocks 70 ppm apart), 4 ms of jitter, sent through login and encryption, written by both programs, then analysed.

CHAIN_TABLE

## Does the band smooth before it thins out?

A new bench step, 25 drops onto a newspaper. Method and limits are from b2-real-data; the code is copied, not tuned. The pretend band drops too, smoothing and not, at 50 and 100 Hz, with 4 ms of jitter and 1 % of messages lost: the
verdict was right in all four. The drops win over the older noise and knock checks, which call a plain average "not smoothed" although it protects as well.

## Weak spots

- All sizes of jitter are guesses. Nobody has measured the band's.
- **Whole messages stamped late together** (4 ms, one standard deviation) are harder than single late stamps, as the table shows.
- **One stamp per message, plus samples missing inside messages, plus jitter:** each message then gives a single hint, and the count is often wrong.
- A band that drops samples quietly and still fills its messages: if the loss is even and hidden by jitter, it shows as a lower rate and not as loss.
- Which of a few neighbouring samples was lost cannot be told. Those few are then one period off in time.
- The SwiftUI screens and the Keychain part were only checked for syntax. The rest of the app was type-checked against empty shells of Apple's classes.

## Tests

| What | Where |
|---|---|
| Review cases, all rates and kinds of loss, drops, band to drawn turns | `bandtool/tests/test_loss.py`, `test_measure.py` (122 tests in all) |
| Same file from the same stream | `bandtool/vectors/same_file.json`; `test_loss.py` and `SameFileTests.swift` |
| Session that starts over, Review in the middle, example, holes, rates | `SameFileTests.swift` (38 Swift tests in all, one only for the rehearsal) |
| Menus and words | `ios/test_band_key.py` |
