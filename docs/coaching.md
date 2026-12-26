# Coaching design: rules, language, thresholds, and sources

This document explains how `edgehold.coach` turns a `RunReport` and the skier's earlier runs into one calm chairlift `ReviewCard`, why every rule exists, which sources were actually opened, which thresholds are measured, derived, or guessed, and what real-motion false-cue and recall rates look like.

Code:
- `src/edgehold/coach/rules.py` — decision tree, metric policy enforcement, per-run wedge safety check, braking/steepness & unknown-context gates, sensor-integrity checks, win selection, and defensive numeric bounds.
- `src/edgehold/coach/words.py` — all skier-facing text templates (at least 3 variants per focus and status pool), deterministic day-long rotation, and the build-failing text checker (`check_text`, `check_card`).
- `src/edgehold/coach/cards.py` — `card(report, history, waiting=False) -> ReviewCard`, `cards(reports, history)`, and `python -m edgehold coach`.

---

## 1. Core principles and why each rule exists

### Silence while moving; review on the chairlift
Two boot sensors over Bluetooth plus turn-switch detection have a combined delay of roughly 0.3–0.5 s (`SPEC.md` section 2), and snowplough turn detection is much less reliable than brisk parallel turning (`b1-turns` #490). Giving audio cues mid-run risks distracting a skier in traffic or delivering advice after the next turn has already begun. Version 1 therefore has no live mid-run feedback: the skier taps Review once stopped or seated on the chairlift.

### Sensor-integrity checks come before coaching
When `edgehold.analysis` flags a sensor problem in `RunReport.checks` (or equivalent report notes/reasons) — `left_right` (sensors may be swapped left/right), `slipped` (a boot sensor moved during the run), or `moved` (mounting changed against a carried flat reference) — the coach pauses all advice and wins and returns **one calm sentence** (`state="steady"`, `win=""`, `drill=""`). If the analyzer's own `Check.text` passes `words.check_text()`, it is shown as the observation under a checked 12-word-or-fewer headline; otherwise the coach falls back to its own checked calm wording.

### First run is always a silent warm-up
The first recorded run of a session (`len(history) == 0`, when no sensor-integrity flag fired) always produces `state="warmup"`, saying plainly that it is learning the boots, with no cue, no drill, and no win. Skiers need a lap to warm up, and the estimator has no earlier run of that skier to compare against.

### Use only valid, non-research `technique` metrics
`rules.py` reads metric policies directly from `edgehold.report.METRICS`:
- **`context` metrics** (`turn_count`, `turn_duration_s`, `edge_travel_deg`, `speed_mps`, `turn_radius_m`) describe the run. They are **never a cue and never a win**. In particular, more edge travel is never praised: in a balanced turn $\tan(\text{edge}) \approx v^2 / (g R)$, so higher edge travel mostly means higher speed (`docs/background.md`, `SPEC.md` section 8).
- **`research` metrics** (`edge_build_frac`, `edge_rate_dps`, `skid_class`, `skid_index`, `slip_growth_deg`, `extra_turning_deg`, `vibration_ratio`, `peak_edge_deg`) are computed for development and validation, never shown to a skier, and never read by coaching rules.
- **Withheld / invalid metrics (`Metric.valid == False`)** are never treated as zero, never trigger a focus, and never become praise. Under midpoint zeroing (`reference == "boot"`), both a steady wedge and a true left/right edge difference cancel algebraically (`SPEC.md` section 2, `#257`), so `wedge_deg` and `lr_edge_diff_deg` require `reference == "flat"`.
- **Single turn count**: the card uses `metrics["turn_count"]` consistently in both observation and footer (falling back to clean turns only if `turn_count` is absent/invalid), matching the Turns and Day views so a skier never sees conflicting turn counts on one run.
- **No gyro (`RunReport.gyro == False`)**: real leg-sensor tests (`b1-turns` #490, `b1-metrics` #491) showed that accelerometer-only turn detection invents false turns during slow skidded and snowplough skiing. When `gyro` is `False`, coaching stays on a calm timing summary with no rhythm cue and no win.

### Focus priority order (at most one focus per run)
A skier cannot work on three things at once. When more than one eligible technique trigger fires, `rules.py` picks **at most one**, in this order (`SPEC.md` section 8):

1. **`wedge` (`wedge_deg`)** — *flat reference, level across 3 distinct gentle descents, AND current run itself over the wedge limit*. A wedge is a safe way to slow down, so it is **never criticised**; on easy ground at steady gentle speed, the card invites the skier to try letting the skis run parallel at the end of easy turns. **Every run behind a wedge cue** must individually satisfy easy ground (`<= 13°`), gentle speed (`<= 8.0 m/s`), steady speed (not slowing), and `reference == "flat"`. If steeper/faster safety-wedge runs entered the upstream 3-run window, the coach filters them out and recomputes over gentle runs only.
2. **`rhythm` (`rhythm_cv`)** — *change against the skier's own earlier comparable runs (`state == "up"`)*. Fixed rhythm limits fail on real skiers (76% of ordinary recordings exceeded 0.22; `docs/background.md`), so rhythm is judged only against the skier's own baseline. **Held back while actively braking (speed falling across turns) or on steep ground (`> 24°`)**, because turn timing naturally varies when controlling speed on steep or slowing runs.
3. **`boot_lag` (`boot_lag_s`)** asks whether one boot consistently tips later around the turn switch. The level across three comparable runs must be present. The current lag must also lie beyond the midpoint between healthy and the limit, in the direction of the fault.
4. **`inside_ski` (`inside_ski_slope`)** uses the same three-run and midpoint checks. Smaller values point towards the fault. Both rules use `metrics.level` to limit the influence of any one run. Wedge keeps the stricter single-run check above.
5. **`steady`** — calm silence. `"No clear difference"` is used only when slope and speed are known, boot edge travel is valid, and tracked numbers stayed close to earlier runs.

### Safety gate and unknown slope/speed handling
A skier who is wedging on steep ground, slowing down across a run, or braking deliberately is controlling speed safely. Any cue that asks them to flatten a wedge or change stance while managing speed could make them accelerate unexpectedly.
- **Wedge invitation** requires ALL of: `reference == "flat"`, `slope_deg` known and `0° <= slope <= 13°`, `speed_mps` valid and `<= 8.0 m/s`, speed NOT falling, and **every** contributing run in the 3-run level meeting those exact same conditions.
- The coach first checks the run's speed change from phone speed and position. If that is missing it fits a trend to speeds over clean turns. Both use the same drop limits below.
- **Active braking (`_speed_falling`) or steep ground (`slope_deg > 24°`)** holds back **all** technique cues (`wedge`, `rhythm`, `boot_lag`, `inside_ski`) and wins, showing a calm braking headline (e.g. *"Calm run while keeping speed in check."* — never *"keeping speed steady"* when speed fell).
- **Unknown slope or speed (`slope_deg is None` or `speed_mps` invalid)**:
  - Holds back `wedge`, `boot_lag`, and `inside_ski` cues, and awards **no win** (because comparability on slope/speed could not be verified).
  - When steady, the headline states plainly that slope and/or speed were missing (e.g. *"Run logged. Slope and speed are needed for advice."*), **never** *"No clear difference"*.

### Wins and `"Two more similar runs will tell"`
- **Wins** appear only when an eligible, valid `technique` metric improves beyond both the table's smallest meaningful change and the turn-to-turn spread against **two or more** earlier comparable runs (`len(c.runs) >= 2`), and only when not braking and when slope and speed are both known. Context metrics and missing data never become praise, and a metric is never praised on the same run where it is the focus.
- **No fake zeros on negative values**: meaningfully negative `boot_lag_s` (`< -5 ms`, opposite-sign lag) and `wedge_deg` (`< -0.5°`, tips apart) are rejected as wins rather than clamped to `0`. `"close to 0 ms"` / `"close to 0°"` is printed only when the value is genuinely within `±5 ms` / `±0.5°`.
- **`"Two more similar runs will tell"` (`STEADY_MOVED_HEADLINES`, 3 variants)** appears **only** when a 3-run level metric (`boot_lag_s`, `inside_ski_slope`, or easy-ground flat-ref `wedge_deg`) moved in the **fault direction** where two more similar runs can really lead to a cue. It never fires for `lr_edge_diff_deg` (which has no cue or win rule) and never treats an improvement on Run 2 as a warning.

### What the coach says when tails wash out on steeper ground (skidded run, edge travel withheld)
An intermediate who carves cleanly on gentle slopes and feels their tails wash out on steeper ground is the first user this project was designed for (`BRIEF.md`). Today, however, **the coach may not claim it sees tails washing out**:
- `skid_class`, `skid_index`, `slip_growth_deg`, and `extra_turning_deg` remain `policy == "research"` and are never shown to a skier (`SPEC.md` section 8). Fore-aft balance and pressure are not measured at all (`NOT_MEASURED`).
- On skidded turns where cuff forward bend makes the learned ski axis too uncertain, the analysis withholds `edge_travel_deg` (`Metric.valid == False`).
- When `report.gyro` is `True` and `edge_travel_deg` is withheld on a steady run (with no sensor-integrity flag or missing slope/speed taking priority), the card **does not** claim *"No clear difference"* and **never** claims to detect skidding, slip, or washed-out tails. Instead it states plainly that boot edge travel was withheld and logs turn timing calmly:
  - Headline (rotates across 3 checked variants): *"Boot tilt was withheld on this run. Timing only."* / *"Run logged with turn timing. Boot tilt was withheld."* / *"Boot edge travel was withheld here, so advice stays quiet."*
  - Observation: *"16 turns, about 2.0 s each. Boot edge travel was withheld on this run, so advice stays quiet."*
  - Footer: *"16 turns recorded. Boot tilt withheld for this run."*

### Language rules & crash-safety (enforced by `words.check_card`)
Every visible sentence (headline, observation, win, drill, footer) is checked by `words.check_text()` / `words.check_card()`, and `tests/coach/` fails the build on any violation:
- **Headline length**: 12 words or fewer; focus headlines contain no digits or telemetry units, describe what the skis do on the snow, and are phrased as something to try.
- **Plain, consistent skier units** (matching `web/`):
  - Rhythm: *"turn times varied by 29%"* (whole percent, never dimensionless *"spread 0.29"*).
  - Sensor observations and wins say **"boot"** (never **"ski"**) for what cuff sensors measure (boot lag in whole ms, inside-boot tilt in whole %, boot wedge in whole degrees). Headlines and drills keep external ski-on-snow focus.
- **Plain number in observation**: every focus observation includes at least one plain number showing what the sensors saw, with no `NaN`, `Inf`, `-0`, or unexpanded format braces.
- **Easier-ground drill**: every focus drill invites practice on easier/gentle/wide/smooth snow; wedge drills always affirm the wedge as a safe way to slow down and invite letting skis run parallel at the finish.
- **No `"don't"` or negative commands**, **no blame**, **no invisible body parts or unmeasured kinetics**, **nothing pushing speed or risk**, **no accuracy or unmeasured symmetry claims**, and **no competitor names**.
- **Defensive handling of malformed numbers**: missing, negative (such as `-0.001 s` turn duration), `NaN`, `Inf`, or extreme (`1e308`) metric values are bounded or omitted cleanly so `cards.card()` never raises an exception or loses a file. Verified over 200 randomized malformed reports in `tests/coach/test_b2_fixes.py`.

---

## 2. Thresholds: measured, derived, or guessed

No coaching threshold was tuned to chase Rung 6 scores.

### Thresholds in `src/edgehold/coach/`

| Threshold | Value | Status | Rationale |
|---|---|---|---|
| `MIN_CLEAN_TURNS` | `4` turns | **derived** | Matches `pipeline.MIN_TURNS_RUN = 4` (`src/edgehold/analysis/pipeline.py`): fewest clean turns that count as a descent. |
| `MAX_EXCLUDED_FRAC_FOR_FEW` / `FEW_CLEAN_WHEN_MOSTLY_EXCLUDED` | `0.60` / `6` turns | **guessed** | Pauses coaching when more than 60% of turns were excluded (rough snow, gaps, low confidence) and fewer than 6 clean turns remain. |
| `MIN_RECEIVED_FOR_ANALYSIS` | `0.50` | **guessed** | Below 50% sample coverage with no valid technique metrics -> `not_enough`. |
| `WAITING_RECEIVED_MAX` | `0.85` | **guessed** | Only marks `waiting` when `received < 0.85` AND a syncing note or empty-turn partial report is present (or `waiting=True`), so finished runs with 3–10% radio loss are not mislabelled as syncing. |
| `EASY_SLOPE_MAX_DEG` | `13.0°` | **guessed** | Green/easy trail slopes (~6–12°) plus ~1° GNSS altitude margin; required for every run behind a wedge invitation. |
| `GENTLE_SPEED_MAX_MPS` | `8.0 m/s` (~29 km/h) | **guessed** | Beginner/gentle cruising speed ceiling; required for every run behind a wedge invitation. |
| `STEEP_SLOPE_DEG` | `24.0°` | **guessed** | Black-run steepness (~45% grade); holds back all cues (including rhythm) on steep pitches while allowing blue/red groomers (13–22°). |
| `FALLING_SPEED_DROP_MPS` / `FALLING_SPEED_FRAC` / `FALLING_SPEED_ABS_MPS` | `1.2 m/s` & `15%`, or `2.0 m/s` | **guessed** | Set above phone GNSS speed error (median 0.52 m/s, IQR 0.78 m/s from PMC12349078 as cited in `src/edgehold/sim/render/phone.py`) while catching braking deceleration (`safety_wedge`). |
| `MIN_SPEED_TREND_TURNS` | `4` turns | **guessed** | Fewest clean turns with valid speed needed to fit a linear speed trend. |
| `MIN_WIN_RUNS` | `2` earlier runs | **guessed** | Set by `SPEC.md` section 8 so one noisy run never triggers praise. |
| `WIN_CLOSE_TO_ZERO_LAG_S` / `WIN_CLOSE_TO_ZERO_WEDGE_DEG` | `5 ms` / `0.5°` | **guessed** | Tight noise band around zero where a win prints `"close to 0 ms"` / `"close to 0°"`; more negative values are rejected as wins. |
| `MAX_HEADLINE_WORDS` | `12` words | **guessed** | Set by `SPEC.md` section 8 for single-glance chairlift readability. |

### Upstream thresholds consumed from `edgehold.analysis.metrics`

| Metric / Rule | Limit | Status | Evidence / Notes |
|---|---|---|---|
| `rhythm_cv` change | `0.10` + spread test | **measured** (spread) / **guessed** (table) | Video-timed real turns (Zenodo 22068548, `docs/streams/b1-metrics.md`): `0.10` alone false-triggered 12–25% of pairs below 30 turns; adding the turn-to-turn spread test brought false triggers to 3–6%. |
| `boot_lag_s` level (3 runs) | `max(0.06 s, 5% of turn time)` capped at `0.15 s` | **guessed** (adjusted on dev runs) | Real two-ski SD was 32–59 ms (`docs/streams/b1-metrics.md`, `docs/background.md`). |
| `inside_ski_slope` level (3 runs) | `< 0.70` (change limit `0.30`) | **guessed** | Explicitly called a guess in `SPEC.md` section 8. Real two-ski SD was 0.11–0.163 (`docs/streams/b1-metrics.md`, `docs/background.md`). |
| `wedge_deg` level (3 runs) | `> 5.0°` with flat reference | **derived / guessed** | Flat-reference requirement is derived from geometry (midpoint zeroing cancels symmetric wedge identically, `#257`). The 5° threshold is guessed. |
| `ALIKE` comparability bounds | `2 m/s`, `4°`, `×1.25` dur, `×1.4` rad (`3 m/s`, `6°`, `×1.5`, `×2.0` for levels) | **guessed** | `docs/streams/b1-metrics.md`: no open dataset contains the same skier across several speeds and slopes. |

---

## 3. Sources opened and provenance

### Opened and checked directly in this stream
- `SPEC.md` (sections 2, 3, 8, 10), `validation/CRITERIA.md` (rung 6, section 8 scoring changes, blind spots, saboteurs S7–S9).
- `review/fix-lead.md`, `review/r-coach.md`, `review/r-coach/probe_coach.py`, `review/r-circular.md`, `review/r-est.md`.
- `src/edgehold/report.py`, `src/edgehold/analysis/{metrics,pipeline}.py`, `src/edgehold/sim/scenarios/{cases,draw_cases,edited}.py`, `src/edgehold/validate/rungs/r6_coach.py`, `src/edgehold/validate/saboteurs/panel.py`.
- `web/js/example-day.js`, `webengine/bridge.py`, `docs/streams/b1-{coach,metrics,review-ui,scenarios}.md`.

### External literature cited through the early notes (not re-opened in this build stream)
We did not fetch or re-open their PDFs in this build stream:
- **External focus & motor learning**: Wulf, Höß & Prinz (1998, doi 10.1080/00222899809601334); Wulf & Lewthwaite (2016, doi 10.3758/s13423-015-0999-9); Wegner (1994, doi 10.1037/0033-295X.101.1.34); Sigrist et al. (2013, doi 10.3758/s13423-012-0333-8).
- **Ski skill differences & boot-IMU limits**: arXiv 2411.08056 (1 beginner vs 1 intermediate); doi 10.3390/jfmk11010076 (9 recreational vs 9 racers, commercial insole); Thorwartl et al. (2025, peak edge across styles); PMC8199039 & PMC11703856 (commercial two-boot scores); PMC11644853 (novice lean, insoles); PMID 9756259 (Müller et al. 1998, abstract only); PMID 34429026 (carpet validation, abstract only).
- **Phone GNSS speed accuracy**: PMC12349078 (median 0.52 m/s, IQR 0.78 m/s) — cited via `src/edgehold/sim/render/phone.py` and `SPEC.md` section 8.

### Honest Rung 6 performance & what remains unvalidated
- **No real beginner boot-cuff dataset exists yet** (`docs/streams/b1-metrics.md`, `docs/background.md`). All thresholds for wedge, boot lag, inside-ski slope, and easy/steep slope gating must be treated as provisional until tested on real learners with video-labelled turns on snow.
- **Per-source Rung 6 rates (never only pooled)**: In round 1, pooling drawn runs (which had `0%` false cues) with edited real giant slalom motion halved the reported error rates (e.g. `6.5%` pooled crooked-strap false cues masked **`13%`** on real motion; `5.5%` pooled null changes masked **`11%`** on real motion; `3.0%` pooled speed-only masked **`6%`** on real motion; `2.0%` pooled braking masked **`4%`** on real motion; `review/r-circular.md` finding 7, `validation/CRITERIA.md` section 8).
- **Before vs after (`b1-coach` `387f7cb` vs `b2-coach` `94e614e`) on 1,446 identical Rung 6 episodes (`b1-metrics` pipeline, grades `g2`–`g5`, Red ON, 0 `check_card()` violations)**:
  - **Edited real motion (worse source)**:
    - False change between two like runs (`1 - r6.null`): **11%** -> **1%** (`0.890 -> 0.990`; 10 Run-2 rhythm improvements no longer mislabelled as warnings).
    - Crooked strap (`r6.strap`, limit ≤ 5%): **13%** -> **10%** (3 stale cured-level `boot_lag` cues dropped; remaining 10% are upstream estimator false levels/changes).
    - Speed-only (`r6.speed_only`, limit ≤ 5%): **6%** -> **6%** (unchanged; upstream false cues).
    - Deliberate braking (`r6.brake_on_purpose`, limit ≤ 2%): **4%** -> **2%** (2 stale cured-level `boot_lag` cues dropped; 1 `boot_lag` + 1 steady-speed `rhythm` remain).
    - Safety wedge (`r6.safety_wedge`, limit ≤ 2%): **1%** -> **0%** (the 1 slowing `rhythm` cue eliminated; `0/200` total).
    - Edited fault recall (old 14–16° wedge hill): `stem` `56% -> 56%`, `flat_inside` `22% -> 22%`, `wedge` `0% -> 0%` (safety gate holds above 13°; on `b2-scoring`'s updated 6–11° gentle hill via `panel.py`, 100% of found wedges — 6% of 6% — and 100% of found uneven-rhythm days — 47% of 47% — become right cues, while 35/44 wedge days stay withheld upstream for lack of a flat reference), `uneven_rhythm` `42% -> 40%` (-1/50 episode where GNSS speed trend read falling).
  - **Drawn motion**: `0%` false cues across all 5 quiet cases before and after (`r6.null` `100% -> 100%`); `drawn` diag fault recall unchanged except `uneven_rhythm` `4/6 -> 3/6` (-1 episode where speed trend read falling).
  - **True asymmetry (`r6.true_asymmetry`)**: `0/200` symmetry claims from coach cards before and after (3/200 upstream `lr_edge_diff_deg < 5°` under Red).
- **Whether the advice helps skiers learn** is explicitly outside rung 6 (`validation/CRITERIA.md` section 4: rung 6 is blind to whether advice helps) and requires on-snow instructor review and retention testing.
