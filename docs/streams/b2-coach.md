# Stream Write-Up: `b2-coach`

**Agent:** `b2-coach` (Gemini Neon)  
**Base commit:** `387f7cb` (`master`, after `fix-lead`)  
**Owned paths:** `src/edgehold/coach/`, `tests/coach/`, `docs/coaching.md`, `docs/streams/b1-coach.md`, `docs/streams/b2-coach.md`

---

## 1. Starting Point & Reproducing Every Fault First

Following `review/fix-lead.md` and `review/r-coach.md` (Findings 1, 7, and 10), every coach-layer fault was reproduced locally with `uv run python review/r-coach/probe_coach.py` on the unmodified base (`387f7cb`) before editing any product code:

- **Finding 1 (probe A):** Two safety-wedge runs on `18.0°` at `10.5 m/s` plus one gentle run (`12.5°`, `7.8 m/s`) emitted `focus / wedge` with *"Your skis held a steady 15° wedge across 3 gentle runs."*
- **Finding 7(1) (probe B1):** `boot_lag_s = -0.025` (-25 ms) printed `(0 ms vs 80 ms)` in a win, and `wedge_deg = -2.5` printed `(wedge 0° vs 10°)`.
- **Finding 7(2) (probe B2):** When `slope_deg=None, speed_mps=None` (`safety_held=True, safety_reason="unknown_context"`), `_pick_win()` still attached a `boot_lag_s` win (*"20 ms vs 160 ms"*).
- **Finding 7(3) (probe C):** `lr_edge_diff_deg` moving and `rhythm_cv` improving on Run 2 both emitted *"Something may have changed. A few similar runs will tell. ... A single run is not enough to give advice on it."* `STEADY_MOVED_HEADLINES` had only 2 variants for `n_variants=3`.
- **Finding 7(4) (probe D):** Under `unknown_context`, the headline fell through to *"No clear difference from your earlier runs."* directly above *"Without slope and speed, advice stays quiet."*
- **Finding 10(4) (probe E):** On a steep `28°` pitch while slowing (`12.0 -> 5.5 m/s`), `focus / rhythm` still fired.
- **Finding 10(5) (probe F):** A slightly negative `turn_duration_s = -0.001` raised `ValueError: Generated card failed coaching text check: ['broken_number:-0.0']`, crashing the whole file.
- **Additional catch from `b2-page` (`#732`):** A stale 3-run mean `Level("present")` kept coaching `boot_lag` / `inside_ski` / `wedge` on Run 4 even after the skier cured the fault on Run 4.

Every case above (plus sensor-integrity flags, single turn count, skidded run with withheld edge travel, and a 200-random-report fuzz test) was turned into a test in `tests/coach/test_b2_fixes.py` that failed before the fixes (16 failed, 1 passed on `387f7cb`) and passed after them.

---

## 2. Changes Made

### `src/edgehold/coach/rules.py`
1. **Per-run wedge safety (`_run_is_gentle_wedge`, `_resolve_gentle_wedge_level`):** Every run behind a `wedge` focus must individually satisfy `reference == "flat"`, valid `wedge_deg`, `0 <= slope_deg <= 13°`, `speed_mps <= 8.0 m/s`, and speed not falling across clean turns (and at least 3 distinct `RunReport.descent` values when populated). If steeper or faster runs polluted `report.levels["wedge_deg"]`, the coach filters `prior` to gentle runs only and recomputes `M.level("wedge_deg", report, gentle_prior)` without mutating the report.
2. **Rhythm safety gate while braking or on steep ground:** Holds `rhythm` back whenever `braking` is True (`_speed_falling(report)` or `slope_deg > STEEP_SLOPE_DEG = 24.0°`). Note on `13°` vs `24°`: blocking `rhythm` above `EASY_SLOPE_MAX_DEG = 13.0°` would wipe out 100% of `edited` giant-slalom `uneven_rhythm` recall (whose slopes lie at `13.5–15.2°`) and silence rhythm cues on normal blue/red groomers (`13–22°`). Keeping `braking` at `_speed_falling` or `> 24°` matches `r-coach.md` Finding 10(4), eliminates the `r6.safety_wedge` rhythm false cue (`1% -> 0%`), and preserves blue/red groomer rhythm coaching; the exact recall/false-cue tradeoff is reported in Section 3.
3. **Cured-level guard (`b2-page` `#732`):** For `wedge_deg`, `boot_lag_s`, and `inside_ski_slope`, the present run's own metric value must still lie on the fault side of the level limit before a level focus can fire. Once cured on Run 4, the stale 3-run mean stops firing and the genuine improvement can be awarded as a win.
4. **Honest wins (`_pick_win`):**
   - No win is awarded when `slope_deg` or `speed_mps` is unknown, or while braking.
   - Rejects meaningfully negative `boot_lag_s` (`< -5 ms`) and `wedge_deg` (`< -0.5°`) instead of clamping them to `0`. Only values within `±5 ms` / `±0.5°` are accepted as `"close to 0 ms"` / `"close to 0°"`.
5. **Actionable `moved` only (`_has_actionable_move`):** `STEADY_MOVED_HEADLINES` fires only when a 3-run level metric (`boot_lag_s > 0.06` moving `"up"`, `inside_ski_slope < 0.70` moving `"down"`, or easy-ground flat-ref `wedge_deg > 5°` moving `"up"`) moved in the fault direction where two more similar runs can really lead to a cue. Never fires for `lr_edge_diff_deg` or for an improvement on Run 2.
6. **Unknown slope or speed (`missing_context`):** Tracks `"both"`, `"slope"`, or `"speed"` explicitly on `Decision`, driving dedicated steady headlines instead of `"No clear difference"`.
7. **Defensive numeric bounds (`_METRIC_BOUNDS`, `_safe_change`, `_safe_level`):** Rejects `NaN`, `Inf`, negative turn durations, and extreme values (`1e308`) cleanly without crashing or overflowing formatters.
8. **Sensor-integrity flags (`_sensor_notice`):** Consumes `b2-metrics` `RunReport.checks` (`code` in `left_right`, `slipped`, `moved`, plus `side`, `t`, `text`), `mount` flags, and plain-text note/reason fallbacks -> returns `state="steady"`, `win=""`, `drill=""`, one calm sentence and no advice.
9. **Single turn count (`display_turn_count`):** Uses `metrics["turn_count"]` consistently across observation and footer (matching `b2-metrics` `#721` and `b2-page` `#725`).
10. **Withheld edge travel (`tilt_withheld`):** On gyro runs where `edge_travel_deg` is withheld (`Metric.valid == False`), flags `tilt_withheld=True` without touching any `policy == "research"` metric.

### `src/edgehold/coach/words.py`
- Rhythm copy uses whole percentages (*"Turn times varied by 29%"*, *"turn times varied by 11% vs 24%"*), removing `"spread 0.29"` everywhere.
- All sensor observations and win templates say **"boot"** (never **"ski"**) for cuff-sensor measurements, while headlines and drills keep external ski-on-snow focus. Units match `b2-page` `#725` (whole ms, whole %, whole °).
- `STEADY_BRAKING_HEADLINES[0]` changed from *"Calm run while keeping speed steady."* to *"Calm run while keeping speed in check."*
- Added 3-variant headline pools for: `STEADY_MOVED_HEADLINES` (3rd variant added), `STEADY_UNKNOWN_{BOTH,SLOPE,SPEED}_HEADLINES`, `STEADY_TILT_WITHHELD_HEADLINES`, and `SENSOR_NOTICE_HEADLINES` (`check_lr`, `slipped`, `mount_changed`).
- `Check.text` from `b2-metrics` is validated through `words.check_text()` before display and falls back cleanly to checked `SENSOR_NOTICE_OBSERVATIONS` if any forbidden word appears.
- `_turn_summary_parts()` requires `0.05 <= turn_duration_s <= 120.0`, eliminating `-0.0` crashes; `not_enough` uses only the single `turn_count` so a card never displays two conflicting turn numbers.
- `render_win()` prints `"close to 0 ms"` / `"close to 0°"` only when `|val| <= 5 ms` / `<= 0.5°`.

### Intermediate whose tails wash out on steeper ground
The coach never claims it sees tails washing out, skidding, slip, fore-aft balance, or pressure. When a gyro run was skidded and `edge_travel_deg` is withheld, a steady card shows:
- **Headline:** *"Boot tilt was withheld on this run. Timing only."* / *"Run logged with turn timing. Boot tilt was withheld."* / *"Boot edge travel was withheld here, so advice stays quiet."*
- **Observation:** *"{N} turns, about {dur} s each. Boot edge travel was withheld on this run, so advice stays quiet."*
- **Footer:** *"{N} turns recorded. Boot tilt withheld for this run."*

---

## 3. Before vs After Measurement (Both Sources, No Threshold Tuning)

### Paired comparison on identical Rung 6 runs (`b1-coach` `387f7cb` vs `b2-coach` `94e614e`)
Run on Google Cloud across all 1,448 Rung 6 episodes (`r6_coach.build_jobs(200)`, `b1-metrics` pipeline, grades `g2`–`g5`, Red ON; 1,446 valid reports, **0 `words.check_card()` violations**):

| Row / Metric | Source | Limit | Before (`b1-coach`) | After (`b2-coach`) | Notes |
|---|---|---:|---:|---:|---|
| `r6.null` (no clear diff) | drawn (n=100) | ≥ 0.95 | `1.000` (0% false) | `1.000` (0% false) | unchanged |
| `r6.null` (no clear diff) | **edited real motion** (n=100) | ≥ 0.95 | **`0.890` (11% false)** | **`0.990` (1% false)** | 10 Run-2 `rhythm_cv` improvements no longer mislabelled as warnings (Req 4) |
| `r6.speed_only` | drawn / **edited** (n=100 each) | ≤ 0.05 | `0.000` / **`0.060`** | `0.000` / **`0.060`** | unchanged (upstream false cues) |
| `r6.strap` | drawn / **edited** (n=100 each) | ≤ 0.05 | `0.000` / **`0.130`** | `0.000` / **`0.100`** | 3 stale cured-level `boot_lag` cues dropped (`#732`); 10% remain upstream |
| `r6.brake_on_purpose` | drawn / **edited** (n=99/100) | ≤ 0.02 | `0.000` / **`0.040`** | `0.000` / **`0.020`** | 2 stale cured-level `boot_lag` cues dropped; 1 `boot_lag` + 1 steady-speed `rhythm` (14.9°, `falling=False`) remain |
| `r6.safety_wedge` | drawn / **edited** (n=100 each) | ≤ 0.02 | `0.000` / **`0.010`** | `0.000` / **`0.000`** | The 1 slowing `focus/rhythm` cue eliminated (Req 2); `0/200` total |
| `r6.true_asymmetry` | pooled (n=200) | ≤ 0 | `3` (0 card) | `3` (0 card) | `0/200` card symmetry claims before and after; 3 upstream `lr_edge_diff_deg < 5°` |
| `r6.fault_recall` — `stem` | edited (n=50) | ≥ 0.80 | `0.560` | `0.560` | unchanged |
| `r6.fault_recall` — `wedge` (old 14–16° hill) | edited (n=49) | ≥ 0.80 | `0.000` | `0.000` | unchanged (safety gate holds > 13°; gentle 6–11° hill measured below) |
| `r6.fault_recall` — `flat_inside` | edited (n=50) | ≥ 0.80 | `0.220` | `0.220` | unchanged |
| `r6.fault_recall` — `uneven_rhythm` | edited (n=50) | ≥ 0.80 | `0.420` | `0.400` | -1/50 episode where GNSS speed trend read `falling=True` (Req 2) |
| `diag_drawn_recall` (`stem`/`wedge`/`flat_inside`/`uneven_rhythm`) | drawn (n=6 each) | diag | `0.333 / 0.333 / 0.333 / 0.667` | `0.333 / 0.333 / 0.333 / 0.500` | -1/6 `uneven_rhythm` episode where speed trend read `falling=True` |

### `b2-scoring` panel scorer (`edgehold.validate.saboteurs.panel`)
Run on Google Cloud against `b2-scoring` commit `3df47e30ec30` (`b2-coach` `94e614e`, `b1-metrics` pipeline, 534 days across `edited` skiers A–C with the new 6–11° wedge hill and `drawn`, grades `g2`–`g5` + `band`, Red ON; **0 days without a report, 0 crashes**):

**Edited real motion (skiers A, B, C) — faults (% of days, 36 days/fault + 8 `band`):**

| Fault | number given | fault found | **right cue** | wrong cue | silent | g2 | g3 | g4 | g5 | band |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `stem` | 94 | 75 | **64** | 6 | 31 | 78 | 78 | 67 | 33 | 100 |
| `flat_inside` | 72 | 28 | **19** | 0 | 81 | 44 | 33 | 0 | 0 | 25 |
| `wedge` (6–11° hill) | 11 | 6 | **6** | 0 | 94 | 0 | 22 | 0 | 0 | 0 |
| `uneven_rhythm` | 97 | 47 | **47** | 6 | 47 | 44 | 33 | 56 | 56 | 25 |

**Edited real motion (skiers A, B, C) — no fault (% of days with a technique cue, 36 days/case):**

| Case | limit | **false cue** | g2 | g3 | g4 | g5 | which rules |
|---|---:|---:|---:|---:|---:|---:|---|
| `healthy` | 5 | **8** | 11 | 0 | 11 | 11 | `boot_lag` 3 |
| `speed_only` | 5 | **3** | 0 | 11 | 0 | 0 | `rhythm` 1 |
| `strap` | 5 | **0** | 0 | 0 | 0 | 0 | — |
| `brake_on_purpose` | 2 | **6** | 0 | 0 | 22 | 0 | `boot_lag` 2 |
| `safety_wedge` | 2 | **0** | 0 | 0 | 0 | 0 | — |

**Drawn motion — faults (18 days/fault + 4 `band`) and no fault (18 days/case):**
- Faults (`right cue` / `fault found`): `stem` **56%** / 61%, `flat_inside` **28%** / 39%, `wedge` **17%** / 28%, `uneven_rhythm` **61%** / 61%.
- No fault (`false cue`): **0%** across all 5 quiet cases (`healthy`, `speed_only`, `strap`, `brake_on_purpose`, `safety_wedge`).
- Takeaway: on the new 6–11° edited wedge hill, **100% of upstream `fault found` wedges (6/6%)** and **100% of upstream `fault found` uneven-rhythm days (47/47% edited, 61/61% drawn)** become `right cue`, while `safety_wedge` is **0%** on both sources and `brake_on_purpose` has **0 rhythm cues** (only 2 upstream `boot_lag` cues). The remaining gap to 80% recall (e.g. `wedge` withheld `Needs a flat reference today` on 35/44 days, `flat_inside` masked by Red sideways cuff flex, `stem`/`brake_on_purpose`/`healthy` `boot_lag`) sits upstream in `b2-attitude`/`b2-metrics`.

---

## 4. Interface & Cross-Stream Coordination

- **`b2-page` (`#714`, `#725`, `#730`, `#732`, `#734`, `#748`):** Aligned units (whole ms, whole %, whole °, `"turn times varied by 29%"`), kept `cards.card(report, history=(), *, waiting=False)` unchanged, sent verified 6-run example-day cards (`#730`), fixed the cured-level bug `b2-page` caught (`#732`), and `b2-page` merged `94e614e` to generate `web/js/example-day.js` directly from real analysis + `b2-coach` (`#748`, all Chromium and WebKit tests passing).
- **`b2-metrics` (`#721`, `#728`):** Wired `RunReport.checks` (`left_right`, `slipped`, `moved`), `RunReport.descent`, and single `metrics["turn_count"]`, with `check_text()` safety fallback on `Check.text`.
- **`b2-scoring` (`#742`):** Merged `3df47e30ec30` (`panel.py`, `CRITERIA.md` section 8, updated `r6_coach.py`) and updated `docs/coaching.md` with per-source real-motion rates instead of pooled numbers.

---

## 5. Verification

- `uv run pytest tests/coach/ tests/test_repo_rules.py tests/test_interface.py tests/saboteurs/ -m "not slow and not data"`: **all pass** (including all 18 tests in `tests/coach/test_b2_fixes.py`, 200-random-report fuzz test, numpy/stdlib import-purity check, and no-truth-import check).
- `tests/coach/test_pipeline_end_to_end.py` (cloud run with GS A–C): **5/5 passed** in 50.2s.
- `uv run python review/r-coach/probe_coach.py`: sections A, B1, B2, C, D, E, F all verified clean (0 crashes, 0 false gentle-wedge pooling, 0 clamped negative wins, 0 unknown-context wins, 0 false `moved` promises, 0 unknown-context `"No clear difference"` headlines, 0 steep/braking rhythm cues).
- `uv run python tests/coach/test_example_cards.py`: all 12 example cards pass `words.check_card()`.
