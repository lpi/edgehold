# Coaching design: rules, language, thresholds, and sources

This document explains how `edgehold.coach` turns a `RunReport` and the skier's earlier runs into one calm chairlift `ReviewCard`, why every rule exists, which sources were actually opened, and which thresholds are measured, derived, or guessed.

Code:
- `src/edgehold/coach/rules.py` — decision tree, metric policy enforcement, braking/steepness safety gate, win selection.
- `src/edgehold/coach/words.py` — all skier-facing text templates (at least 3 variants per focus), deterministic day-long rotation, and the build-failing text checker.
- `src/edgehold/coach/cards.py` — `card(report, history) -> ReviewCard`, `cards(reports, history)`, and `python -m edgehold coach`.

---

## 1. Core principles and why each rule exists

### Silence while moving; review on the chairlift
Two boot sensors over Bluetooth plus turn-switch detection have a combined delay of roughly 0.3–0.5 s (`SPEC.md` section 2), and snowplough turn detection is much less reliable than brisk parallel turning (`b1-turns` #490). Giving audio cues mid-run risks distracting a skier in traffic or delivering advice after the next turn has already begun. Version 1 therefore has no live mid-run feedback: the skier taps Review once stopped or seated on the chairlift.

### First run is always a silent warm-up
The first recorded run of a session (`len(history) == 0`) always produces `state="warmup"`, saying plainly that it is learning the boots, with no cue, no drill, and no win. Skiers need a lap to warm up, and the estimator has no earlier run of that skier to compare against.

### Use only valid, non-research `technique` metrics
`rules.py` reads metric policies directly from `edgehold.report.METRICS`:
- **`context` metrics** (`turn_count`, `turn_duration_s`, `edge_travel_deg`, `speed_mps`, `turn_radius_m`) describe the run. They are **never a cue and never a win**. In particular, more edge travel is never praised: in a balanced turn $\tan(\text{edge}) \approx v^2 / (g R)$, so higher edge travel mostly means higher speed (`docs/background.md`, `SPEC.md` section 8). Furthermore, `edge_travel_deg` failed repeatability on the held-out Hrasko session (`docs/streams/b1-metrics.md`: 42% of run pairs within 4°), and reads 8–10° high in skidded turns.
- **`research` metrics** (`edge_build_frac`, `edge_rate_dps`, `skid_class`, `skid_index`, `slip_growth_deg`, `extra_turning_deg`, `vibration_ratio`, `peak_edge_deg`) are computed for development and validation, never shown to a skier, and never used by coaching rules.
- **Withheld / invalid metrics (`Metric.valid == False`)** are never treated as zero, never trigger a focus, and never become praise. Under midpoint zeroing (`reference == "boot"`), both a steady wedge and a true left/right edge difference cancel algebraically (`SPEC.md` section 2, `#257`), so `wedge_deg` and `lr_edge_diff_deg` require `reference == "flat"`.
- **No gyro (`RunReport.gyro == False`)**: real leg-sensor tests (`b1-turns` #490, `b1-metrics` #491) showed that accelerometer-only turn detection invents false turns during slow skidded and snowplough skiing. When `gyro` is `False`, coaching stays on a calm timing summary with no rhythm cue and no win.

### Focus priority order (at most one focus per run)
A skier cannot work on three things at once. When more than one eligible technique trigger fires, `rules.py` picks **at most one**, in this order (`SPEC.md` section 8):

1. **`wedge` (`wedge_deg`)** — *flat reference, easy ground, gentle steady speed, level seen across 3 comparable runs*. A wedge is a safe way to slow down, so it is **never criticised**; on easy ground at steady gentle speed, the card invites the skier to try letting the skis run parallel at the end of easy turns.
2. **`rhythm` (`rhythm_cv`)** — *change against the skier's own earlier comparable runs (`state == "up"`)*. Fixed rhythm limits fail on real skiers (76% of ordinary recordings exceeded 0.22; `docs/background.md`), so rhythm is judged only against the skier's own baseline.
3. **`boot_lag` (`boot_lag_s`)** — *level seen across 3 comparable runs (`state == "present"`)*. Captures one boot tipping consistently later than the other around turn switches, while subtracting constant clock skew and crooked strap roll (`docs/streams/b1-metrics.md`).
4. **`inside_ski` (`inside_ski_slope`)** — *level seen across 3 comparable runs (`state == "present"`)*. Captures the inside ski staying noticeably flatter than the outside ski; held behind 3 comparable runs because single-run repeatability on real skis was too noisy (`docs/background.md`, `SPEC.md` section 2).
5. **`steady`** — calm silence. `"No clear difference"` is a normal, honest result whenever changes are small or comparable history does not yet support a focus.

### Safety gate: never push a braking skier to go faster
A skier who is wedging on steep ground, slowing down across a run, or braking deliberately is controlling speed safely. Any cue that asks them to flatten a wedge or release a braking stance could make them accelerate unexpectedly.
- **Wedge invitation** requires ALL of: `reference == "flat"`, `slope_deg` known and `<= 13°`, `speed_mps` valid and `<= 8.0 m/s`, and speed NOT falling across the run.
- **All non-rhythm technique cues (`wedge`, `boot_lag`, `inside_ski`)** are held back whenever:
  - speed is falling across clean turns (active braking),
  - ground is steep (`slope_deg > 24°`), or
  - slope or speed is unknown (`None` / invalid).
  In all those cases, coaching stays with **rhythm** (counting an even beat never pushes speed) or **steady**.

### Wins: technique improvement over 2+ earlier runs only
A win appears only when an eligible, valid `technique` metric improves beyond both the table's smallest meaningful change and the turn-to-turn spread (`Change.state` in the improving direction), against **two or more** earlier comparable runs (`len(c.runs) >= 2`). Context metrics and missing data never become praise. A metric is never praised on the same run where it is the focus.

### Language rules (enforced automatically by `words.check_card`)
Every visible sentence (headline, observation, win, drill, footer) is checked by `words.check_text()` / `words.check_card()`, and `tests/coach/test_rules_and_words.py` fails the build on any violation:
- **Headline length**: 12 words or fewer; focus headlines contain no digits or telemetry units, describe what the skis do on the snow, and are phrased as something to try.
- **Plain number in observation**: every focus observation includes at least one plain number showing what the sensors saw, with no `NaN`, `Inf`, `-0`, or unexpanded format braces.
- **Easier-ground drill**: every focus drill invites practice on easier/gentle/wide/smooth snow; wedge drills always affirm the wedge as a safe way to slow down and invite letting skis run parallel at the finish.
- **No `"don't"` or negative commands**: blocks `don't`, `do not`, `never`, `stop`, `avoid`, `quit`.
- **No blame**: blocks `bad`, `wrong`, `poor`, `weak`, `lazy`, `sloppy`, `fail`, `mistake`, `fault`, `too slow`, `must`, `worse`, etc.
- **No invisible body parts or unmeasured kinetics**: blocks knees, ankles, hips, shins, shoulders, torso, arms, hands, head, poles, weight, pressure, insoles, force, newtons, fore-aft lean.
- **Nothing pushing speed or risk**: blocks `faster`, `harder`, `steeper`, `push`, `aggressive`, `more edge`, `more speed`, `hurry`, `rush`, etc.
- **No accuracy or unmeasured symmetry claims**: blocks `exact`, `accurate`, `precise`, `guaranteed`, `proven`, `true edge`, `symmetric`, `balanced left and right`, `perfect`, `score`, and competitor names.
- **Non-repetition across a day**: at least 3 distinct variants per focus, rotated deterministically by `(hash(mount_id or session) + len(history)) % n_variants` so the same `(report, history)` always returns the exact same `ReviewCard` while consecutive runs rotate through fresh phrasing.

---

## 2. Thresholds: measured, derived, or guessed

### Thresholds in `src/edgehold/coach/`

| Threshold | Value | Status | Rationale |
|---|---|---|---|
| `MIN_CLEAN_TURNS` | `4` turns | **derived** | Matches `pipeline.MIN_TURNS_RUN = 4` (`src/edgehold/analysis/pipeline.py`): fewest clean turns that count as a descent. |
| `MAX_EXCLUDED_FRAC_FOR_FEW` / `FEW_CLEAN_WHEN_MOSTLY_EXCLUDED` | `0.60` / `6` turns | **guessed** | Pauses coaching when more than 60% of turns were excluded (rough snow, gaps, low confidence) and fewer than 6 clean turns remain. |
| `MIN_RECEIVED_FOR_ANALYSIS` | `0.50` | **guessed** | Below 50% sample coverage with no valid technique metrics -> `not_enough`. |
| `WAITING_RECEIVED_MAX` | `0.85` | **guessed** | Only marks `waiting` when `received < 0.85` AND a syncing note or empty-turn partial report is present (or `waiting=True`), so finished runs with 3–10% radio loss are not mislabelled as syncing. |
| `EASY_SLOPE_MAX_DEG` | `13.0°` | **guessed** | Green/easy trail slopes are typically ~6–12°; adding ~1° margin covers phone GNSS altitude-slope noise on gentle 4–9° runs while staying below `steep_slowing` (14–22°). |
| `GENTLE_SPEED_MAX_MPS` | `8.0 m/s` (~29 km/h) | **guessed** | Covers beginner/gentle cruising speeds (e.g. 5.5 m/s beginner in `docs/background.md`, 3–6 m/s in `gentle` scenarios) with headroom while excluding fast runs. |
| `STEEP_SLOPE_DEG` | `24.0°` | **guessed** | Black-run steepness (~45% grade); allows normal blue/red slopes and GS courses (~14–22°) while holding back non-rhythm cues on steep black pitches. |
| `FALLING_SPEED_DROP_MPS` / `FALLING_SPEED_FRAC` / `FALLING_SPEED_ABS_MPS` | `1.2 m/s` & `15%`, or `2.0 m/s` | **guessed** | Set above phone GNSS speed error (median 0.52 m/s, IQR 0.78 m/s from PMC12349078 as cited in `src/edgehold/sim/render/phone.py`) while reliably catching 30–50% braking deceleration (`safety_wedge`). |
| `MIN_SPEED_TREND_TURNS` | `4` turns | **guessed** | Fewest clean turns with valid speed needed to fit a linear speed trend. |
| `MIN_WIN_RUNS` | `2` earlier runs | **guessed** | Set by `SPEC.md` section 8 so one noisy run never triggers praise. |
| `MAX_HEADLINE_WORDS` | `12` words | **guessed** | Set by `SPEC.md` section 8 for single-glance chairlift readability. |

### Upstream thresholds consumed from `edgehold.analysis.metrics`

| Metric / Rule | Limit | Status | Evidence / Notes |
|---|---|---|---|
| `rhythm_cv` change | `0.10` + spread test | **measured** (spread) / **guessed** (table) | Video-timed real turns (Zenodo 22068548, `docs/streams/b1-metrics.md`): `0.10` alone false-triggered 12–25% of pairs below 30 turns; adding the turn-to-turn spread test brought false triggers to 3–6%. |
| `boot_lag_s` level (3 runs) | `max(0.06 s, 5% of turn time)` capped at `0.15 s` | **guessed** (adjusted on dev runs) | Real two-ski SD was 32–59 ms (`docs/streams/b1-metrics.md`, `docs/background.md`). The 5% turn-duration floor was added in `b1-metrics` after testing on drawn and edited runs. |
| `inside_ski_slope` level (3 runs) | `< 0.70` (change limit `0.30`) | **guessed** | Explicitly called a guess in `SPEC.md` section 8. Real two-ski SD was 0.11–0.163 (`docs/streams/b1-metrics.md`, `docs/background.md`). |
| `wedge_deg` level (3 runs) | `> 5.0°` with flat reference | **derived / guessed** | Flat-reference requirement is derived from geometry (midpoint zeroing cancels symmetric wedge identically, `#257`). The 5° threshold is guessed. |
| `ALIKE` comparability bounds | `2 m/s`, `4°`, `×1.25` dur, `×1.4` rad (`3 m/s`, `6°`, `×1.5`, `×2.0` for levels) | **guessed** | `docs/streams/b1-metrics.md`: no open dataset contains the same skier across several speeds and slopes. |

---

## 3. Sources opened and provenance

Following project honesty rules, we distinguish between files opened directly during this stream and external literature known only through the agents' early notes:

### Opened and checked directly in this stream
- `SPEC.md` (sections 2, 3, 8, 10), `validation/CRITERIA.md` (rung 6, blind spots, saboteurs S7–S9).
- `src/edgehold/report.py`, `src/edgehold/analysis/metrics.py`, `src/edgehold/analysis/pipeline.py`, `src/edgehold/sim/scenarios/{cases,draw_cases,edited}.py`, `src/edgehold/sim/render/phone.py`.
- `web/js/{views,strings,example-day}.js`, `webengine/bridge.py`.
- `docs/streams/b1-metrics.md`, `docs/streams/b1-review-ui.md`, `docs/streams/b1-scenarios.md`.
- The early notes on skill and coaching, which are not published. `docs/background.md` keeps the facts used here.

### External literature cited through the early notes (not re-opened in this build stream)
We did not fetch or re-open their PDFs in this build stream:
- **External focus & motor learning**: Wulf, Höß & Prinz (1998, doi 10.1080/00222899809601334); Wulf & Lewthwaite (2016, doi 10.3758/s13423-015-0999-9); Wegner (1994, doi 10.1037/0033-295X.101.1.34); Sigrist et al. (2013, doi 10.3758/s13423-012-0333-8).
- **Ski skill differences & boot-IMU limits**: arXiv 2411.08056 (1 beginner vs 1 intermediate); doi 10.3390/jfmk11010076 (9 recreational vs 9 racers, commercial insole); Thorwartl et al. (2025, peak edge across styles); PMC8199039 & PMC11703856 (commercial two-boot scores); PMC11644853 (novice lean, insoles); PMID 9756259 (Müller et al. 1998, abstract only); PMID 34429026 (carpet validation, abstract only).
- **Phone GNSS speed accuracy**: PMC12349078 (median 0.52 m/s, IQR 0.78 m/s) — cited via `src/edgehold/sim/render/phone.py` and `SPEC.md` section 8.

### What remains unvalidated
- **No real beginner boot-cuff dataset exists yet** (`docs/streams/b1-metrics.md`, `docs/background.md`). All thresholds for wedge, boot lag, inside-ski slope, and easy/steep slope gating must be treated as provisional until tested on real learners with video-labelled turns on snow.
- **Rung 6 end-to-end (`b1-red-team` `#584`, ~4,000 runs across `g2`–`g5` with Red ON)** passed `r6.null` (0.995), `r6.speed_only` (0.030), and `r6.safety_wedge` (0.005; 0/199 wedge cues), with 0/200 card symmetry claims and 0/199 skid criticisms, while the `r6.coach` group missed overall (`r6.strap` 0.065, `r6.brake_on_purpose` 0.0201, `r6.true_asymmetry` 9 from upstream `RunReport` flat-ref bias under Red, and `r6.fault_recall` 0.000 worst fault: edited `stem` 0.92/0.85 at `g2`/`g3` dropping at `g4`/`g5`, `wedge` 0.00 on 14–16° edited GS slopes, `flat_inside` 0.22 under Red sideways cuff flex, `uneven_rhythm` 0.42 at ~16 turns). Safety thresholds were kept unchanged rather than relaxed to chase recall.
- **Whether the advice helps skiers learn** is explicitly outside rung 6 (`validation/CRITERIA.md` section 4: rung 6 is blind to whether advice helps) and requires on-snow instructor review and retention testing.
