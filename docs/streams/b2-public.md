# Stream report: `b2-public` (public text, site, and number ledger)

Date: 26 December 2026. Scope: `README.md`, `site/` (`index.html`, `evidence.html`, `404.html`, `style.css`), `docs/streams/site-voice.md`, and this ledger.

## 1. Corrections made from the round-1 audit

Every claim in `README.md`, `site/index.html`, and `site/evidence.html` was checked against recorded validation files, `STATUS.md`, `validation/CRITERIA.md`, and the reproduction scripts from the round-1 audit (`tally.py`, `r6_by_source.py`, `along_ski_dumb.py`, `phone_simple.py`, `gs_alignment.py`, and the stored ten-seed output `e2e_full_ten_seeds.txt`).

Seven overstatements were fixed immediately:

1. **End-to-end table (one lucky seed -> ten seeds).** `site/evidence.html` and `README.md` previously quoted only seed 7 (`11 of 11` within `4°`, worst `1.6°`; boot lag `10 of 10`, worst `0.047 s`). Over ten seeds (`119` runs), edge travel is within `4°` in `102 of 113` runs (median `1.4°`, 90% `3.9°`, worst `10.8°`) and boot lag within `0.06 s` in `69 of 88` runs (median `0.028 s`, 90% `0.10 s`, worst `0.67 s`). Nearly all misses are on drawn skiers below `25°` true edge travel (`13 of 23` within `4°`, vs `37 of 37` above `25°`), which is what gentle and skidded turns give. Replaced the seed-7 table with the ten-seed table and stated this plainly in both `site/evidence.html` and `README.md`.
2. **False coaching cues on real motion (`13%` and `11%`, not `6.5%` and `5.5%`).** Earlier pooled numbers in `validation/results/r6.*.json` averaged drawn runs (`0%` false cues) with edited real giant slalom motion. Updated `README.md`, `site/index.html`, and `site/evidence.html` to headline the real-motion rates: `13%` wrong cues with a crooked strap (`r6.strap`, limit `5%`), `11%` false changes between two like runs (`r6.null`, `89%` no-change vs limit `95%`), `6%` on speed-only changes (`r6.speed_only`, limit `5%`), `4%` on deliberate braking (`r6.brake_on_purpose`, limit `2%`), and `1%` on a safety wedge (`r6.safety_wedge`, limit `2%`).
3. **Vibration along the ski (`r5a.along_ski`) is no support for the simulator.** Removed from "What works" in `README.md`, changed its badge on `site/evidence.html` from green `Pass` to amber `Pass (no support)`, and stated that a straight line through runs 4–5 of the same skier on the same afternoon is about ten times closer (`0.28 dB` off vs `2.70 dB` for the simulator on run means; white noise at `6.3 dB` was the only baseline scored).
4. **Breakdown of "54 pass" and turn-finding baseline.** Added the exact breakdown by kind (`34` verification, `15` seen data, `1` path only, `4` held out; `34` distinct row IDs; `8` also passed by a dumb model) and noted that only turn finding (`r5b.phone_skill`) stands among the four held-out rows — at `0.729` (`0.73`) where a 12-line detector reaches `0.55` on the open half (against our `0.74`), with the same `11` skiers and the same days (`56 of 56` locked recordings) in both halves.
5. **Giant slalom simulated skier inputs.** Added plainly in `README.md`, `site/index.html`, and `site/evidence.html` that the simulated skier in `r4b.loss` is given the measured direction and edge of both boots throughout (heading correlates `r = 0.96` to `0.99` with the course), so turn timing is mostly given rather than predicted.
6. **Exceptions to "limits fixed before results".** Replaced every unqualified statement across `README.md`, `site/index.html`, `site/evidence.html`, and `docs/streams/site-voice.md` with the exact truth: limits were frozen in `validation/CRITERIA.md` before our software ran and none was moved afterwards, with the exceptions in `validation/CRITERIA.md` section 7 (limits chosen after seeing numbers on seen data: `r5c.axis`, `r4b.loss_total`, `r2b.cut_direction`, `r2a.press45`, `r1.landing`).
7. **Early practical faults.** Placed both known faults up front in `site/index.html` (early-project box and status section), `README.md`, and `site/evidence.html`: walking before a run turns the learned ski axis by `90°` (`9 of 10` boots after 2 min, `10 of 10` after 5 min on real giant slalom motion; `20 of 20` on drawn runs), and swapped left/right boots are not noticed (`+101 ms` flips to `−101 ms`). These sentences will be replaced with measured numbers if `b2-attitude` or `b2-metrics` lands verified repairs.

Also added the standing **made-by-AI-agents** statement to `site/index.html`, `site/evidence.html`, and `site/404.html` (matching `README.md`), while preserving the no-affiliation, not-a-safety-device, and do-not-send-recordings statements.

## 2. Complete number-to-source ledger

Every empirical, limit, count, and test number appearing in `site/index.html`, `site/evidence.html`, `site/404.html`, and `README.md` is listed below with its source file and row or field. (Pure product names such as `Smart Band 10`, licence `Apache-2.0`, section/step ordinals `1`–`5`, and calendar dates are omitted from measurement rows unless they carry a claim.)

### Validation ladder counts & criteria exceptions

| Public number | Appears in | Source file | Row / field |
|---|---|---|---|
| `107` total rows (`54` pass, `31` miss, `12` weak, `5` not scored, `4` no data, `1` info; `10` no verdict = `5+4+1`) | `README.md`, `site/evidence.html` | `STATUS.md` | Section "The ladder, every row", bottom Count line (`validation/results/*.json`) |
| `34` distinct passing rows | `site/evidence.html` | `validation/results/*.json` | Count of distinct `id` where `verdict == "PASS"` (reproduced via `tally.py`) |
| `34` verification, `15` seen data, `1` path only, `4` held out | `README.md`, `site/evidence.html` | `validation/results/*.json` | `kind` counts among `verdict == "PASS"` (`tally.py`) |
| `8` of `54` passes also passed by a dumb model | `site/evidence.html` | `validation/results/*.json` | Rows with `verdict == "PASS"` whose `baselines` pass `criteria.json` (`tally.py`: `r4b.completed` dev, `r4b.helper_work` dev/locked, `r4b.loss_total` dev/locked, `r5c.null_pairs` dev, `r6.safety_wedge`, `r6.speed_only`) |
| CRITERIA section `7` exceptions (`4°` axis, `0.03` GS spread, `6°` cut direction) | `README.md`, `site/index.html`, `site/evidence.html` | `validation/CRITERIA.md` | Section 2 ("Where the limits come from") and Section 7 ("What the plan review changed") |

### Held-out real data checks (round 1, 25 December 2026)

| Public number | Appears in | Source file | Row / field |
|---|---|---|---|
| `0.729` / `0.73` turn-finding skill, limit `>= 0.5`, scale `0` to `1` | `README.md`, `site/index.html`, `site/evidence.html` | `validation/results/r5b.phone_skill.locked.json` | `id: r5b.phone_skill`, `value: 0.7289`, `limit: 0.5` |
| `842` hand-labelled turns, `56` held-out recordings, `11` skiers | `README.md`, `site/index.html`, `site/evidence.html` | `validation/results/r5b.phone_skill.locked.json` | `data`, `spread`, `note` (`all: 842 turns`) |
| `12`-line detector reaches `0.55` on open half vs our `0.74`; `56 of 56` same days | `README.md`, `site/index.html`, `site/evidence.html` | `validation/results/r5b.phone_skill.dev.json` & audit script `phone_simple.py` | `value: 0.741`; simple detector `0.553` at `0.4`–`0.5 Hz`; `56 of 56` locked recordings share phone+day with open half |
| `2.24 dB` / `2.2 dB` vibration along ski, limit `<= 3 dB`, white noise `6.3 dB` | `README.md`, `site/evidence.html` | `validation/results/r5a.along_ski.a.locked.json` | `id: r5a.along_ski`, `value: 2.2414`, `limit: 3.0`, `baselines["white noise..."] = 6.286` |
| Straight line `0.28 dB` off vs simulator `2.70 dB` on runs 6–10 means (~10× closer) | `README.md`, `site/evidence.html` | `validation/results/r5a.along_ski.a.locked.json` & audit script `along_ski_dumb.py` | Run-mean median error over counted sensors: simulator `2.70 dB`, linear fit from runs 4–5 `0.28 dB` |
| Giant slalom `r4b.loss`: early `0.058` (`<= 0.05`), late `0.068` (`<= 0.05`), contrast `0.042` (`>= 0.08`), finished `47%` (`>= 60%`), total `0.013` (`<= 0.03`), point mass `0.013`, helper work `0.000` | `README.md`, `site/evidence.html` | `validation/results/r4b.*.a.locked.json` & `STATUS.md` | `r4b.loss_early` `0.0577`, `r4b.loss_late` `0.0683`, `r4b.loss_contrast` `0.0418`, `r4b.completed` `0.467`, `r4b.loss_total` `0.0133` (`baselines["point mass, tuned friction"] = 0.0127`), `r4b.helper_work` `1.5e-05` |
| Giant slalom boot heading correlation `r = 0.96` to `0.99` with real course | `site/evidence.html` | `src/edgehold/data/gs.py` & audit script `gs_alignment.py` | Skiers A1–C1: `r = 0.957` to `0.991` |
| Edge travel repeatability `42%` within `4°` (limit `95%`), axis `90°` (limit `<= 4°`) | `README.md`, `site/index.html`, `site/evidence.html` | `validation/results/r5c.null_pairs.locked.json`, `r5c.axis.locked.json` | `r5c.null_pairs` `value: 0.418`, `limit: 0.95`; `r5c.axis` `value: 90`, `limit: 4` |

### End-to-end simulated verification (10 seeds & sensor rate study)

| Public number | Appears in | Source file | Row / field |
|---|---|---|---|
| `10` seeds, `119` runs (12-run test), `1,493` of `1,537` turns found, `184` false | `README.md`, `site/evidence.html` | `review/r-circular/e2e_full_ten_seeds.txt` (`python -m edgehold endtoend`, seeds 1–10) | Sum of drawn (`936/960`, `162` false), physics (`174/187`, `18` false), real (`383/390`, `4` false) |
| Turn time: median `0.03 s`, 90% `0.12 s`, worst `0.55 s`, limit `0.3 s`, `116 of 119` | `README.md`, `site/evidence.html` | `review/r-circular/e2e_full_ten_seeds.txt` | `ALL, all seeds turn_duration_s` (`0.03`, `0.115`, `0.548`, `116 of 119`) |
| Rhythm spread: median `0.02`, 90% `0.06`, worst `0.22`, limit `0.10`, `86 of 90` | `site/evidence.html` | `review/r-circular/e2e_full_ten_seeds.txt` | `ALL, all seeds rhythm_cv` (`0.0209`, `0.0601`, `0.215`, `86 of 90`) |
| Edge travel: median `1.4°`, 90% `3.9°`, worst `10.8°`, limit `4°`, `102 of 113` | `README.md`, `site/evidence.html` | `review/r-circular/e2e_full_ten_seeds.txt` | `ALL, all seeds edge_travel_deg` (`1.36`, `3.94`, `10.8`, `102 of 113`) |
| Boot lag: median `0.028 s`, 90% `0.10 s`, worst `0.67 s`, limit `0.06 s`, `69 of 88` | `README.md`, `site/evidence.html` | `review/r-circular/e2e_full_ten_seeds.txt` | `ALL, all seeds boot_lag_s` (`0.0276`, `0.101`, `0.671`, `69 of 88`) |
| Inside ski: median `0.08`, 90% `0.23`, worst `2.8`, limit `0.3`, `81 of 86` | `site/evidence.html` | `review/r-circular/e2e_full_ten_seeds.txt` | `ALL, all seeds inside_ski_slope` (`0.0754`, `0.229`, `2.84`, `81 of 86`) |
| Speed (phone): median `0.4 m/s`, 90% `1.3 m/s`, worst `2.0 m/s`, limit `1 m/s`, `100 of 119` | `site/evidence.html` | `review/r-circular/e2e_full_ten_seeds.txt` | `ALL, all seeds speed_mps` (`0.425`, `1.31`, `2.01`, `100 of 119`) |
| Drawn runs `< 25°` travel: `13 of 23` within `4°` (vs `37 of 37` above `25°`) | `README.md`, `site/evidence.html` | `review/r-circular/e2e_full_ten_seeds.txt` | `0-25 deg: 23 runs ... within 4 deg 13`; `25-35 deg: 19/19`; `35-90 deg: 18/18` |
| Earlier seed `7` values quoted for contrast: `11 of 11` (`1.6°`), `10 of 10` (`0.047 s`) | `README.md`, `site/evidence.html` | `validation/endtoend/report.md` | Section "Errors over all runs" (seed 7) |
| Worst-case boot `6.6°` (90% error) across `27,816` recordings; `50` samples/s (`50 Hz`) | `README.md`, `site/evidence.html` | `validation/grades/table.md`, `validation/grades/choosing-a-sensor.md`, `STATUS.md` | Table "Red on, shaken, sensor does not filter", row `edge travel, deg`, column `band` (`6.6`); `27816` recordings line |

### Software & test-suite verification checks

| Public number | Appears in | Source file | Row / field |
|---|---|---|---|
| Skid braking Core A vs Core B agreement `0.02%` | `site/evidence.html` | `validation/results/r1.ab_brake.json`, `STATUS.md` | `r1.ab_brake` `value: 0.000177` (0.0177%) |
| WebKit `27.2`, `10 of 10` files, `3`-minute run in `5` to `8 s` | `site/evidence.html` | `STATUS.md` | Section "Commands" |
| `./check.sh`: `452` main, `65` mount/firmware, `81` band-tool; `./check.sh all`: `546` main, `3` expected failures | `site/evidence.html` | `STATUS.md` | Section "Commands" table |
| `./check.sh` time `5 to 10 min`, `endtoend --quick` `1 min` / `10 min`, `6` demo recordings | `README.md` | `STATUS.md`, `src/edgehold/cli.py` | Section "Commands" & `simulate demo` |
| Xcode `16`, `90`-minute gentle-slope protocol | `site/index.html` | `ios/README.md`, `docs/first-ski-day.md` | Build prerequisites & ski-day schedule |

### Known failures & gaps

| Public number | Appears in | Source file | Row / field |
|---|---|---|---|
| Walking turns learned ski axis by `90°`: `9 of 10` boots at `2 min`, `10 of 10` at `5 min` (real GS motion); `20 of 20` on drawn runs | `README.md`, `site/index.html`, `site/evidence.html` | Audit report `review/r-est.md` (Finding 1, confirmed in `review/fix-lead.md`) | Table "Real giant slalom motion, 5 runs, 10 boots" & bullet 2 |
| Swapped boots flip stem lag `+101` to `−101 ms`; `100 ms` constant delay unnoticed | `README.md`, `site/evidence.html` | `STATUS.md`, `docs/streams/b1-red-team.md` | Section "What does not work" item 7 |
| Boot lag after alignment `25 ms` worst `5%` (limit `20 ms`) | `site/evidence.html` | `validation/results/r5e.boot_lag.json`, `STATUS.md` | `r5e.boot_lag` `value: 0.0253`, `limit: 0.02` |
| False cues on real motion: crooked strap `13%` (limit `5%`), like runs `11%` (limit `5%`), speed only `6%` (limit `5%`), deliberate braking `4%` (limit `2%`), safety wedge `1%` (limit `2%`); earlier pooled `6.5%`, `5.5%`, `3%`, `2%`, `0.5%`, drawn `0%` | `README.md`, `site/index.html`, `site/evidence.html` | `validation/results/r6.{strap,null,speed_only,brake_on_purpose,safety_wedge}.json` | `spread` (`by source: drawn=..., edited=...`) & `value` |
| Coach fault recall after `3` runs: `56%` stem, `42%` uneven rhythm, `22%` flat inside, `0%` wedge (limit `80%`) | `README.md`, `site/evidence.html` | `validation/results/r6.fault_recall.json`, `STATUS.md` | `note`: `edited by fault: stem=0.560, wedge=0.000, flat_inside=0.220, uneven_rhythm=0.420`; `limit: 0.8` |
| Tail wash-outs: at best `5 of 12` found | `README.md`, `site/index.html`, `site/evidence.html` | `STATUS.md`, `docs/streams/b1-metrics.md` | Section "The short answer" |
| Simulated skier trunk `44°` to `58°` off; free carve edge peak at `0.87` for `5%` of turn vs `0.50`–`0.62` in `3` real runs | `site/index.html`, `site/evidence.html` | `STATUS.md`, `docs/streams/gs-lock.md` | Section "What does not work" item 1 |
| Snow strength: `278 N` off (limit `75 N`); without ceiling `28 N` off | `site/evidence.html` | `validation/results/r2a.press45.a.json`, `r2a.press45_free.a.json`, `STATUS.md` | `r2a.press45` `278` vs `75`; `r2a.press45_free` `28` vs `75` |
| Turn radius skill `−0.05` (must be `> 0`) | `site/evidence.html` | `validation/results/r3b.radius_skill.a.json`, `STATUS.md` | `r3b.radius_skill` `value: -0.0478` (Core A), `-0.0472` (Core B) |
| True `8°` asymmetry shown small in `3 of 200` runs | `site/evidence.html` | `validation/results/r6.true_asymmetry.json`, `STATUS.md` | `r6.true_asymmetry` `value: 3.0`, `spread: n=200` |
| Sample loss at `50 Hz`: stem recall `33%` vs `92%` on good sensor | `site/evidence.html` | `STATUS.md` | Section "For round 2" item 3 |
| Core B: `3 of 18` steady carves, up to `143%` depth diff, `4.9 mm` (`81` nodes) vs `8.3 mm` (`41` nodes) | `site/index.html`, `site/evidence.html` | `STATUS.md`, `docs/streams/b1-core-compare.md`, `validation/results/r1.ab_depth.json` | `r1.ab_depth` `value: 1.43`; `STATUS.md` item 8 |

## 3. Checks run (first usable revision)

- Reproduction scripts (`tally.py`, `r6_by_source.py`, `along_ski_dumb.py`, `phone_simple.py`, `gs_alignment.py`): all matched the round-1 audit numbers.
- Automated link, disclaimer, voice-ban, and claim-regression check (`out/check_public.py`): passed (zero dead links or missing repo paths, all standing disclaimers present on `README.md` and all three `site/*.html` pages, all 7 audit corrections verified).
- Headless Chromium visual review (`out/snap_site.mjs`, screenshots in `out/site-snaps/`, visually inspected): `index.html`, `evidence.html`, and `404.html` at `390 px` and `1280 px`, both light and dark modes — `0 px` horizontal overflow, `navRows=1`, zero runtime errors, legible SVG tracks and responsive tables.
- `uv run python tools/export_public.py --scan site`: passed (`nothing found`).
- `uv run python tools/export_public.py --allow-dirty out/pub-check`: zero findings across all `b2-public`-owned files (`README.md`, `docs/streams/site-voice.md`, `docs/streams/b2-public.md`, and `site/`) after fixing a pre-existing phrasing hit on line 43 of `docs/streams/site-voice.md`. Two pre-existing PNGs outside `b2-public`'s ownership (`newton/results/cells.png` and `validation/results/r4b.loss_by_quarter.png`) are missing from `tools/public_binaries.txt`; flagged on `interface` for `integrate-2`.

## 4. Round-2 updates to merge when ready

Watching `ready` and `build` for final numbers with source rows from:
- `b2-attitude` (walking before a run / axis fix, `r5c` or real-boot results)
- `b2-metrics` (swapped boots, boot lag alignment, short holes, fault recall)
- `b2-scoring` (updated `r5a`, `r5b`, `r6` by source, ten-seed end-to-end with skidding skiers, and skiers D/E fresh coaching test)
- `b2-core-b`, `b2-skier-sim`, `b2-skier-tracking`, `b2-val-snow`, `b2-real-data` (any changed headline numbers with recorded rows)

Where a round-2 number is not yet ready, the dated round-1 number (`25 December 2026`, with `26 December 2026` audit corrections) stays in place.
