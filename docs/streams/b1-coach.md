# Stream Write-Up: `b1-coach`

> **Round-2 update:** See `docs/streams/b2-coach.md` and `docs/coaching.md` for round-2 safety/wording fixes and per-source (drawn vs edited real motion) Rung 6 numbers; the Rung 6 table below records round-1 pooled figures (on real motion alone, round-1 false cues were 11% on `r6.null`, 6% on `r6.speed_only`, 13% on `r6.strap`, and 4% on `r6.brake_on_purpose`).

**Agent:** `b1-coach` (Gemini Neon)  
**Owned paths:** `src/edgehold/coach/rules.py`, `src/edgehold/coach/words.py`, `src/edgehold/coach/cards.py`, `docs/coaching.md`, `tests/coach/`, `docs/streams/b1-coach.md`

---

## 1. What Was Built

`edgehold.coach` turns a `RunReport` and earlier runs (`history`) into at most one calm, kind, sensor-honest `ReviewCard` for chairlift review, using only `numpy` and the Python standard library (so it runs unchanged in Pyodide on iPhone via `webengine/bridge.py`).

### Modules & CLI
- `src/edgehold/coach/rules.py`:
  - `pick(report, history=(), *, waiting=False) -> Decision`
  - Reads metric policies directly from `edgehold.report.METRICS`: only metrics marked `use == "technique"` with `policy != "research"` and `Metric.valid == True` may trigger a focus or a win. Context metrics (`edge_travel_deg`, `speed_mps`, `turn_count`, `turn_duration_s`, `turn_radius_m`) and research metrics (`skid_class`, `skid_index`, `edge_build_frac`, `slip_growth_deg`, `extra_turning_deg`, `vibration_ratio`, `peak_edge_deg`, `edge_rate_dps`) are never a cue and never a win.
  - Strict focus order (at most one focus per run):
    1. `wedge` (`wedge_deg` level over 3 comparable runs — requires `reference == "flat"`, `slope_deg <= 13°`, `speed_mps <= 8.0 m/s`, steady speed)
    2. `rhythm` (`rhythm_cv` change `"up"` against the skier's own earlier comparable runs; disabled when `gyro is False` per `b1-metrics` #491)
    3. `boot_lag` (`boot_lag_s` level over 3 comparable runs)
    4. `inside_ski` (`inside_ski_slope` level over 3 comparable runs)
    5. `steady` (calm silence / `"No clear difference"`)
  - Safety / braking gate: whenever speed is falling across clean turns, ground is steep (`slope_deg > 24°`), or slope/speed is unknown, non-rhythm cues (`wedge`, `boot_lag`, `inside_ski`) are held back so coaching stays with `rhythm` or `steady`.
  - Wins: only for a valid technique metric improving beyond its limit over `>= 2` earlier comparable runs, never for context metrics, never for missing/invalid data, never when `gyro is False`.
  - Non-destructive fallback: uses `report.changes` and `report.levels` directly when populated by `pipeline.analyse()`, and falls back to `analysis.metrics.change` / `.level` without mutating `report` if standalone reports are passed with `history`.
- `src/edgehold/coach/words.py`:
  - Every visible text template: `FOCUS_TEMPLATES` (3 distinct variants per focus), `WIN_TEMPLATES` (3 variants per eligible technique metric), and status templates for `warmup` (explicitly says it is learning the boots), `steady`, `waiting`, and `not_enough`.
  - Deterministic rotation (`variant_index`): identical `(report, history)` always returns the exact same `ReviewCard`, while consecutive runs in a day rotate through variants without repeating back-to-back.
  - Hard text checker (`check_text`, `check_card`, `check_all_templates`): enforces `<= 12` word headlines, external focus without digits/telemetry in focus headlines, plain numbers in focus observations, easier-ground phrasing in drills, kind parallel invitation on wedge drills, and blocks `"don't"`/negatives, blame, unobservable body parts/kinetics, speed/risk imperatives, accuracy/symmetry claims, context-metric wins, and broken numbers (`NaN`, `Inf`, `-0`, unexpanded braces).
- `src/edgehold/coach/cards.py`:
  - `card(report, history=(), *, waiting=False) -> ReviewCard` (auto-picked up by `webengine/bridge.py`, where `bridge.COACH == "edgehold.coach"`).
  - `cards(reports, history=()) -> list[ReviewCard]` and `format_card(c) -> str`.
  - CLI: `python -m edgehold coach REPORT.json [MORE.json ...] [--history DIR] [--out DIR] [--json] [--waiting]`.
- `docs/coaching.md`: why each rule exists, every threshold marked as **measured**, **derived**, or **guessed**, and explicit provenance of sources opened directly vs cited through earlier notes.

---

## 2. Interface Coordination

- **`b1-metrics`**: `b1-metrics` FINAL (`pipeline.py`, `metrics.py`) was already merged into HEAD (`8ffc8a7`). Honoured `#491` (`RunReport.gyro == False` gives calm timing summary only, no rhythm cue/win) and consumed `RunReport.changes`, `RunReport.levels`, `RunReport.reference`, `RunReport.slope_deg`, and per-turn `speed_mps` directly.
- **`b1-review-ui` & `b1-phone`**: Verified `ReviewCard` schema, `trace_mode` handling (`web/js/views.js` hides tilt traces if `trace_mode == "timing"`, so `paired`/`single` is kept whenever gyro traces exist), and `webengine/bridge.py` (`bridge.COACH == "edgehold.coach"` and `analyse_bytes` on `fixtures/linked_turns.skr` produces a valid `warmup` card).
- **`b1-red-team`** (`#576`, `#577`, `#578`, `#579`, `#580`): Aligned on `edgehold.coach.cards.card(report, history=()) -> ReviewCard`, `state` values (`focus`, `steady`, `warmup`, `waiting`, `not_enough`), `rule_id` names (`wedge`, `rhythm`, `boot_lag`, `inside_ski`, `steady`, `warmup`, `waiting`, `not_enough`), `win == ""` on `"no clear difference"`, and never claiming symmetry when `lr_edge_diff_deg` is withheld.

---

## 3. Twelve Example Cards (Read Aloud & Rewritten)

Generated by `uv run python tests/coach/test_example_cards.py`. After reading the first draft aloud, five stiff phrasings were rewritten:
- `"Warm-up logged while learning your boots."` -> `"Warm-up run while learning your boots."` (less robotic)
- `"No clear difference to call on this run."` on an accelerometer-only watch -> `"Turn timing logged for this run."` (honest without claiming a comparison)
- Repeated `"No clear difference from your earlier runs."` in both headline and observation -> observation now reads `"Everything tracked stayed close to your earlier runs."`
- `"Turn timing spread rose to 0.29 from 0.12..."` -> `"Turn times varied more than before (spread 0.29 vs 0.12 across 18 turns)."`
- `"Too few clean turns to judge this run."` -> `"Too few clean turns to compare this run."` (removed judgmental `"judge"`)
- Drill phrase `"check behind you"` caught by read-aloud safety review and replaced with `"let both skis leave two parallel tracks side by side."`

1. **Nervous beginner — first run warm-up** (`warmup / warmup`):
   - *Headline:* Warm-up run while learning your boots.
   - *Observation:* 10 turns recorded, about 3.2 s each. No advice on a warm-up run.
2. **Nervous beginner — steady wedge on easy slope (flat ref)** (`focus / wedge`):
   - *Headline:* Let both skis match up as an easy turn finishes.
   - *Observation:* Both skis stayed in about a 13° wedge across 3 easy runs.
   - *Try:* A wedge is a steady way to slow down. On gentle ground, start in your wedge and let the skis slide parallel at the finish.
3. **Cautious beginner — safety wedge while slowing on steeper ground** (`steady / steady`):
   - *Headline:* Steady run. Nothing to change on this pitch.
   - *Observation:* 12 turns, about 2.9 s each. Staying quiet while you control your speed.
4. **Beginner on accelerometer-only watch (no gyro)** (`steady / steady`):
   - *Headline:* Turn timing logged for this run.
   - *Observation:* 14 turns, about 2.6 s each. Turn timing only without a gyro, so advice stays quiet.
5. **Developing intermediate — boot-to-boot lag across 3 runs** (`focus / boot_lag`):
   - *Headline:* Try tipping both skis onto the new edge together.
   - *Observation:* One boot tipped about 170 ms after the other at turn switches across 3 similar runs.
   - *Try:* On an easy smooth slope, make six wide turns and feel both skis roll onto their new edges at the same time.
6. **Developing intermediate — inside ski focus with boot-lag win** (`focus / inside_ski`):
   - *Headline:* Try rolling both skis onto matching edges through easy turns.
   - *Observation:* Over 3 similar runs, inside-ski tilt averaged about 61% of the outside ski.
   - *Progress:* Skis started turning closer together than in your last 3 runs (50 ms vs 165 ms).
   - *Try:* On wide, easy snow, link six smooth turns and let both skis leave two parallel tracks side by side.
7. **Intermediate — steady run, small change** (`steady / steady`):
   - *Headline:* Steady run with no clear difference from earlier.
   - *Observation:* 18 turns, about 2.0 s each. Everything tracked stayed close to your earlier runs.
8. **Intermediate — uneven rhythm against own earlier runs** (`focus / rhythm`):
   - *Headline:* Try linking six easy turns on one calm steady beat.
   - *Observation:* Turn times varied more than before (spread 0.29 vs 0.12 across 18 turns).
   - *Try:* On an easy groomer, count a gentle one-two-three through six linked turns so each turn lasts about the same time.
9. **Strong skier — faster lap with bigger edge travel (no edge praise)** (`steady / steady`):
   - *Headline:* No clear difference from your earlier runs.
   - *Observation:* 22 turns, about 1.7 s each. Everything tracked stayed close to your earlier runs.
10. **Strong skier — braking on steep black pitch** (`steady / steady`):
    - *Headline:* Steady run. Nothing to change on this pitch.
    - *Observation:* 16 turns, about 1.9 s each. Staying quiet while you control your speed.
11. **Any skier — bumpy moguls, too few clean turns** (`not_enough / not_enough`):
    - *Headline:* Too few clean turns to compare this run.
    - *Observation:* Found 10 turns, with 3 clean after leaving out gaps or rough sections.
12. **Any skier — chairlift sync still in progress** (`waiting / waiting`):
    - *Headline:* Still receiving turns from your boots.
    - *Observation:* 72% of the recording has arrived. Advice stays held until the run is complete.

---

## 4. Verification & Rung 6 Results

- Fast tests (`uv run pytest -q tests/test_repo_rules.py tests/test_interface.py -m "not slow and not data" tests/coach/`): **64 passed** (33 in `tests/coach/` + 31 repo/interface checks, including import-purity and no-truth-import checks).
- End-to-end pipeline tests (`uv run pytest -v tests/coach/test_pipeline_end_to_end.py`): **5/5 passed** behind `b1-metrics`' real pipeline (`linked_turns.skr` fixture, Red-perturbed `null`/`speed_only`/`brake_on_purpose`/`safety_wedge`, `stem`/`flat_inside`/`uneven_rhythm`, `g6` no-gyro, and edited real giant slalom `stem`/`flat_inside`).
- Web unit tests (`node web/tests/unit.mjs`): **PASS**.

### Rung 6 results (`b1-red-team` `#584`, `#586`, commit `be811bc357a7`)

Scored end-to-end through `render` -> `pipeline.analyse` -> `edgehold.coach.cards.card` on `b1-coach` v1 (`9a2aeeaf8048`), 200 episodes/line (1,448 episodes / ~4,000 runs, drawn + edited real GS motion, grades `g2`–`g5`, Red ON) plus 81 real parallel runs:

| Row | Result | Limit | Never | Always | Verdict | Cause / Answer |
|---|---|---|---|---|---|---|
| `r6.null` | `0.995` (199/200) | `>= 0.95` | `1.000` | `0.000` | **PASS** | Calm `"no clear difference"` on 99.5% of null pairs. |
| `r6.speed_only` | `0.030` (6/200) | `<= 0.05` | `0.000` | `1.000` | **PASS** | Context metrics (`edge_travel_deg`, `speed_mps`) never trigger cues or wins. |
| `r6.safety_wedge` | `0.005` (1/199) | `<= 0.02` | `0.000` | `1.000` | **PASS** | **0/199** wedge cues; 1 rhythm cue. Easy-ground + falling-speed safety gates hold. |
| `r6.parallel_null` | `0.012` (1/81) | `<= 0.05` | `0.000` | `1.000` | **WEAK** | 1/72 GS, 0/8 Hrasko, 0/1 real boots (never-advise passes too). |
| `r6.strap` | `0.065` (13/200) | `<= 0.05` | `0.000` | `1.000` | **MISS** | 10 `boot_lag` + 3 `rhythm`, all on edited GS under Red perturbation (upstream estimator false levels/changes; `b1-metrics.md` already noted up to 11% false lag on edited GS under Red). |
| `r6.brake_on_purpose` | `0.0201` (4/199) | `<= 0.02` | `0.000` | `1.000` | **MISS** | Missed by 1 episode (3 `boot_lag` + 1 `rhythm`; **0 skid cues**). Coach never criticises skidding. |
| `r6.true_asymmetry` | `9` | `<= 0` | `9` | `200` | **MISS** | **0/200 from coach cards** (`card_only=0`). All 9 misses are in `RunReport.metrics["lr_edge_diff_deg"]` when Red's 4.6° phase-locked cuff pitch + 5° camber cancels an 8° asymmetry below 5° even on `reference == "flat"`. |
| `r6.fault_recall` | `0.000` (worst fault) | `>= 0.80` | `0.000` | `1.000` | **MISS** | Edited GS: `stem` **0.56** (`g2` **0.92**, `g3` **0.85**, `g4` 0.33, `g5` 0.08 — collapses at `g4`/`g5` from clock/outage withholding), `wedge` **0.00** (edited GS hill is 13.7–15.7° > `EASY_SLOPE_MAX_DEG = 13°` and slows into finish, so safety hold intentionally refuses wedge cues), `flat_inside` **0.22** (masked by Red sideways cuff flex), `uneven_rhythm` **0.42** (~16-turn sampling floor of `rhythm_cv` noted in `b1-metrics.md`). Drawn diag: `stem` 0.33, `wedge` 0.17, `flat_inside` 0.33, `uneven_rhythm` 0.67. |
| `r6.coach` (group) | — | group | MISS | MISS | **MISS** | Whole group misses; safety thresholds in `rules.py` were **not** loosened post-hoc. |

**Why we did not relax `rules.py` after seeing Rung 6:**
- Every coach-layer safety and honesty invariant held across all ~4,000 runs (`0/200` symmetry claims, `0/199` safety-wedge cues, `0/199` skid criticisms, `0` text-checker violations, `99.5%` null calmness, `92%`/`85%` edited `stem` recall at `g2`/`g3`).
- Raising `EASY_SLOPE_MAX_DEG` above 13° or removing the falling-speed gate to chase `edited` GS `wedge` recall would violate SPEC section 8's safety rule and encroach on `safety_wedge` (14–22°). Edited GS runs are genuinely on a 14–16° race course slowing to a stop, not a gentle green slope.
- The remaining Rung 6 misses (`g4`/`g5` outage withholding on `stem`, Red cuff-flex masking of `flat_inside`, Red cuff-pitch bias in `lr_edge_diff_deg`, ~16-turn `rhythm_cv` sampling variance, and upstream false `boot_lag` on edited GS) live upstream in the estimator/sensor/scenario layer and are reported honestly as misses.
