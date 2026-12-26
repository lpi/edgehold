# b2-page: repair of the review page

**A file goes through the analysis and shows a report in the page, in Chromium and WebKit on Linux (WebKit at an earlier commit, see Tests). No iPhone and no real band has been involved.**
Faults come from `review/r-app.md` (all but 2 and 3) and `review/r-coach.md` (2, 3, 4, 5, 8). Each is now a test.

## The data loss

With the example on screen, "Delete all" told the app to erase the skier's own recordings. Rerun before the repair, the app got `delete: run1.skr, run2.skr`.
The page now keeps three sets of runs apart: own, saved reports opened from a file, example. A delete acts on the set on screen, and only the own set is ever reported to the app.

- The example: one button, "Clear the example". Nothing is sent.
- Own runs: both buttons ask, for example "Delete 2 recordings from this phone? This cannot be undone." The message to the app names exactly the recordings that were counted.

Two more ways to lose or resurrect a recording turned up while testing, both closed: a saved report opened over the own runs led to the same erasure, and a recording deleted while it was being analysed again came back.

## What else changed

| Fault | Now |
|---|---|
| Advice from half a run | the coach is told `waiting=True`; the page and the stored card carry no observation or footer, and the Day view no numbers. The "100 % synced" bar is gone: `received` describes the part that is here, not what is still to come |
| Report without a card | "This file holds no coaching card." No invented state |
| Day view against card | a level is shown before a change; lag has its direction in words; shares are percent; "About the run" and "Technique" are separate, and only technique is highlighted |
| Example taught a clock error | the day is written by `web/tools/make_example.py`: drawn stem, sensor model, analysis, coach. Lag drawn 171 ms, measured 174, read from the picture 181 (all in ms) |
| Signed peaks, cut-off curves | boot tilt travel, which needs no zero; the scale grows with the run |
| Example as history | HEAD `source: "example"` keeps the banner, is compared with nothing and is in no history |
| Order and identity of files | runs go by start time. If an older one is opened later, the runs after it are compared again, and the cards come out as if opened in order (`webengine/test/test_bridge.py`). Files are known by content |
| Dates, status, focus | local time and a heading per day; progress and errors on every view; a new view starts at its top and the focus stays |
| Turn count | the metric `turn_count` only. The Turns view uses `Turn.number` where a report has it; for older reports whose list and count differ it gives no total |

## Found on the way, in other streams

- A level is the mean of three runs, so a stem that the skier had just fixed was still coached (#732). b2-metrics changed `level()`; the page shows what `Level.state` says and has no rule of its own.
- Run numbers repeat after a deletion or when files are opened out of order. With the new `descent` field two such runs counted as one, and a fault seen in three runs went uncoached. The bridge now names descents again.
- With the old `attitude.py`, "Sensor mounting changed" was said although nothing had moved, on 2 of 24 drawn days, both of one skier. With b2-attitude's code 0 of 24 (#784). My example generator hid this by dropping the learned mounting; it no longer does.
- Of 12 drawn days with a stem in every run, the third run is coached for it on 4 (#784). A question for b2-metrics and b2-scoring.

## Tests

`node webengine/test/page.mjs chromium|webkit` has one case per fault, with a made-up analysis: 26 cases. On the old code 22 of the 24 that existed then failed; the other two describe things that were already right.
`run.mjs` compares the real analysis in the browser with the desk and plays the iPhone app. `web/tests/unit.mjs` also asks the coach's text check about every example card.

| Suite | Chromium 160, this host, at 944a095 | WebKit 27.2, cloud machine, at 4764b51 |
|---|---|---|
| `page.mjs` | 26 of 26 | 25 of 25 (the 26th case is newer) |
| `run.mjs`: recordings compared with the desk | 9 of 9 the same | 9 of 9 the same |
| `run.mjs`: review page and phone's side | 6 of 6 | 6 of 6 |
| `web/tests/unit.mjs`, `browser.mjs` | pass | written for Chromium only |
| `test_bridge.py`, on the desk | 4 of 4 | |

**The final commit has not been run in WebKit.** That run was stopped after two hours on the cloud machine without returning anything; the same suite had finished in minutes twice before, and why it hung is not known.
What is newer than the WebKit run: 15 changed lines in `engine.js` (a renamed run is compared again), `compare()` in `bridge.py`, b2-attitude's estimator and the example day. To repeat: `BROWSERS=webkit bash webengine/test/cloud.sh` through `cloud run`.
Chromium does not start on the cloud machine (SIGTRAP, cause unknown).

## Not shown

- The page in the iPhone app: the Swift side was read, not run.
- The first message on `ready` (#726) said that `run.mjs` passed when two of its checks failed. It was corrected in #729; the checks had expected files in the order of opening.
- `test_bridge.py` lies outside pytest's `testpaths`; it has to be named to run.
- A change in the analysis or the coach's words makes the example day out of date. The unit test then prints a note, and fails only if the day contradicts itself.
