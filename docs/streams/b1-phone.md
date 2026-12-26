# b1-phone: the iPhone side

> **Added by [b2-page](b2-page.md):** the library is kept in the order of skiing, example recordings stay out of every history, a deletion names its recordings, and half a recording goes to the coach as waiting. The page side also has faster tests in `webengine/test/page.mjs`.

**No real Smart Band has been connected, and the iPhone app has never been compiled.** What follows was tested on Linux.
Start here: [ios/README.md](../../ios/README.md) for the Mac and the first band test, [webengine/README.md](../../webengine/README.md) for the analysis in a browser.

## Where the chain stands

| Link | State | Evidence |
|---|---|---|
| 1. A band streams accelerometer and gyro | code ready, **unproven** | Swift client passes 12 tests against a made-up band. Messages equal those built from the published definitions with independent encryption |
| 2. The same on the iPhone, saved and exported | written, **UNCOMPILED** | type-checked against empty shells of Apple's classes; screens checked for syntax only |
| 3. The file becomes a report on the phone | works in desktop WebKit, as the app will load it | page, Python and analysis come through `edgehold://app/`; no network |
| 4. Two bands at once | code ready, **unproven** | rehearsal below |

**Rehearsal** (`ios/rehearse.py`): measured motion of a real skier (giant slalom run A1) → sensor model → two made-up bands with different clocks → login, encryption and recorder in Swift → analysis.
Same 17 turns as from the file written directly; edge travel 55.01° against 54.99°. This shows that our parts fit together, not that a real band behaves like ours.

A side result: with the phone's GNSS in the file the same run reads 53.1° instead of 55.0°. The analysis uses speed, so allow location even for tests.

## Python in the web view: go

Pyodide 0.27.8 has the same Python as the desk (3.12) and numpy 2.0.2. The files in `src/edgehold` run unchanged. The C99 port is not needed.

Measured with WebKit 27.2 from Playwright, the closest thing to an iPhone here. Clock times are from a quiet 5-core cloud machine; this host ran at load 60 to 120, so for it only processor time is given.

| | Clock, quiet machine, earlier analysis (b1-attitude v1) | Processor time, busy host, final analysis |
|---|---|---|
| Start until Python is ready | 2.2 s (3 starts, all 2.18 s) | 10.4 s over several cores |
| First 3 min run after the start, two boots at 100 Hz | 4.9 s (104 Hz) | 10.0 s |
| The same file later | 4.7 s | 7.3 s |
| Real leg recording, 5 min | 13.3 s | 5.5 s |
| Peak memory of the page's process | 556 to 577 MB (empty page: 210 MB) | 514 MB |
| Python's own memory | 50 to 104 MB | 60 MB after the first run |

The clock times were not repeated with the final analysis: the cloud queue was full. The app shows its own times on the engine test page, and those are the ones that count.

- **Same answers.** Seven readable files: a real leg recording, real skier motion through two made-up bands, two 3 minute runs with sensor noise, two damaged ones and the fixture. On the six realistic ones WebKit and Chromium differ from the desk by at most 0.00000003 s or degrees, on the fixture by 0.0001.
- **Damaged files** (empty, foreign, header only, cut in a chunk, 3000 bytes wiped) give a sentence or use what is left.
- **Memory.** Developers on Apple's forum report a limit of about 1.5 GB for a web page's process on an iPhone, less on older ones (seen in search excerpts only; the pages did not open). We stay well below, but an iPhone counts differently.

Two findings that would have cost a day on the phone:

1. Through a custom address scheme, files need a real `Content-Type` header. Without it WebAssembly refuses to stream and Python never starts, without any error on the page. The app therefore answers with `HTTPURLResponse`.
2. The noise-free drawn fixture is bad test material. Its attitude fit has several equal answers up to 0.06° apart, and on the desk the type of processor decides between them. On realistic recordings the desk agrees with itself to 0.000001°.

I moved one limit after seeing results. "Same" first meant 1e-9 relative, with my own stand-in analysis. With the real analysis it means 0.0001 s or degrees, and 0.1 for the noise-free fixture alone, for the reason above.

## What is in Swift

| Part | Tests |
|---|---|
| `.skr` reader and writer | the fixture, a real recording and every chunk type come out with the same bytes as from Python |
| Band 10: SHA-256, HMAC, HKDF, AES-CTR, AES-CCM, frames, login, stream | equal to Python's `cryptography` package; a 6 s session from band-desk's Python client gives the same 670 + 670 samples, and mine passes theirs |
| Band 10: behaviour | drops, band restart, repeated messages, one stamp per message, silence, wrong and old keys, "accept on the band", 3000 pieces of rubbish |
| Recorder and session files | app killed with a torn write, full disk, late data into the right file, second boot joining, cutting long recordings |
| Self-built recorder (b1-firmware's protocol) | 18 hostile random sessions: nothing missing without being counted, nothing acknowledged before it was in a file. A planted early acknowledgement was caught |

Only the fixed messages for login, battery and the workout are ever sent to a band. Nothing writes settings, firmware or health data.

## Choices that a real band may overturn

- The unit of the time stamps (ns or µs) is disputed. The app compares two seconds of stamps with arrival times and then decides.
- The gyro is taken as rad/s. The test report prints the largest value, so a band that speaks degrees shows at once.
- The file range is 32 g and 4000 °/s, chosen wide. The band's own range is unknown; the raw CSV keeps every value as sent.
- An accelerometer sample without a gyro sample within 5 ms is left out, not completed.
- The band keeps nothing. Every radio gap is a real loss.

## Not done, not known

- Everything that needs a Mac, an iPhone or a band. Expect compile errors in the first build.
- Whether a free Apple Account may use background location: Apple's table could not be read as text.
- Whether iOS keeps the app alive for a ski day, and what that costs in battery.
- After iOS removes the app from memory, Bluetooth will not bring it back (from iOS 26 only with AccessorySetupKit). Opening the app resumes the recording.
- Advice: the card says "Advice is not part of this build" until `edgehold.coach.cards` exists. It is picked up by itself.
- A run that is cut by the 30 minute limit counts as two.

## For the integrator

- `ios/check.sh` (needs Swift 6.4 on the PATH) and `node webengine/test/run.mjs webkit` are the two checks. Neither is part of `./check.sh`: both need downloads.
- After any change to `src/edgehold/analysis` or `web/`, the phone gets it with `ios/prepare.sh`. Nothing else has to change, as long as `pipeline.analyse_bytes(data, history)` and `window.edgehold.show(reports, cards)` stay.
- Merged here: b1-metrics c0eaf06, b1-turns 5afc5c7, b1-attitude f99d9de, b1-skid, b1-review-ui b1a8b6a, b1-firmware 4166d69, band-desk eb393fc.
- `ios/Edgehold.xcodeproj` is generated from `ios/project.yml` with XcodeGen 1acdcef, built on Linux. Change the `.yml`, not the project.
