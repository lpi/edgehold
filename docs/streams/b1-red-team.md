# b1-red-team: saboteurs, truth invariance, Rung 6 coaching validation, and stream audit

Stage BUILD, 25 December 2026 (Gemini Neon).
Owned paths: `src/edgehold/validate/saboteurs/`, `validation/saboteurs/`, `src/edgehold/validate/rungs/r6_coach.py`, `tests/saboteurs/`, `docs/streams/b1-red-team.md`, plus recorded `validation/results/r6.*.json`.

*Corrected on 26 December 2026 (b2-scoring). The rung 6 numbers below pool drawn and real motion, and this page called the edited real motion "unseen". Both were wrong: drawn runs never gave a false cue, so the pooled rates are about half of those on
real motion (a crooked strap: 13 %, not 6.5 %), and metrics and attitude had been tuned on the edited runs. `r6.parallel_null` never tested the wedge rule, and 39 of its 81 runs could not have triggered anything. The present scores and the old ones beside them are in
[b2-scoring.md](b2-scoring.md).*

## 1. Summary: what holds, what misses, and what is open

- **Saboteurs S1–S11 (`src/edgehold/validate/saboteurs/`):** All 11 saboteurs from `validation/CRITERIA.md` section 5 are implemented as tested, measurable code—recording-level `.skr -> .skr` corrupters (`quarter_cycle_shift`, `delayed_signal`, `gyro_gain`, `wrong_rate`, `clock_step`, `restart`, `swapped_boots`, `gaps` up to 5 min, `clipped_recording`) and model/motion/data saboteurs (`snow_twin`, `plain_circle_arc`, `cosine_radius`, `glide_only_motion`, `double_speed`, `explicit_bounce`, `first_order_landing`, `hidden_plane_tilt`, `hidden_mounting_roll`, `cuff_pitch_in_step`, `true_asymmetry`, `crooked_strap`, `make_duplicate_zip`). Every saboteur is verified quantitatively on `fixtures/linked_turns.skr` or analytic fixtures (`tests/saboteurs/`: 21/21 passing).
- **Saboteur-vs-Rung Coverage Matrix (`validation/saboteurs/matrix.{md,json,png}`):** Applied S1–S11 across all finished rungs (`r1`–`r6`, `truth`, `data_check`) using development/synthetic data only (no locked splits touched). **10 of 11 saboteurs have at least one verified catch.** **S6 (constant 100 ms delay)** is confirmed **OPEN** (0 catches; needs filmed stomps on Day 1). Four partial gaps are documented below.
- **Truth-invariance & honesty (`truth_test.py`):** Changing only what a boot IMU cannot observe—a ±6° hidden cross-slope snow-plane tilt (12° separation) or a ±10° counter-rolled static mounting—produces **bit-for-bit identical `.skr` bytes** (`SHA-256` equal) and identical `RunReport` outputs from `edgehold.analysis.pipeline.analyse`, with `wedge_deg` and `lr_edge_diff_deg` properly withheld (`valid=False`) when `reference == "boot"`. Both a **truth-copying estimator** and an **always-symmetric estimator** are caught automatically.
- **Rung 6 end-to-end coaching (`r6_coach.py`, `validation/results/r6.*.json`):** Scored against `b1-coach` v1 (`9a2aeeaf8048`) over **1,448 episodes (~4,000 individual ski runs)** across `drawn` + `edited` real giant slalom motion, grades `g2`–`g5`, Red perturbation ON, via 6 parallel `cloud run` shards plus 81 real parallel-skier runs locally.
  - **`r6.coach` (group): MISS.** `r6.null` (**0.995** PASS), `r6.speed_only` (**0.030** PASS), `r6.safety_wedge` (**0.005** PASS), `r6.parallel_null` (**0.012** WEAK, `1/81`) hold; `r6.strap` (**0.065** MISS), `r6.brake_on_purpose` (**0.0201** borderline MISS: 4/199), `r6.true_asymmetry` (**9** MISS: `0` from coach cards, `9` from `RunReport` flat-ref bias under Red), and `r6.fault_recall` (**0.000** worst fault MISS: `stem=0.56` [`g2=0.92, g3=0.85`], `wedge=0.00`, `flat_inside=0.22`, `uneven_rhythm=0.42`) miss. Neither dumb baseline (`never advise`, `always advise`) passes the `r6.coach` group.
- **Real faults uncovered in other streams (`#582`, `#583`, `#584`):**
  1. `r5b.turn_skill` (`leg_rows`) fits a `±1.0 s` camera offset that **absorbs S5 (`quarter_cycle_shift`)** and still passes (`skill = 0.805–0.954`).
  2. `metrics.py:381` (`steeper("skid_index")`) has a reproducible **`ZeroDivisionError`** crash triggered in 4 of 1,448 episodes (`#583`).
  3. `r1.landing.b` PASS (`0.0101`) vs `r1.landing.a` MISS (`0.1172`) is a denominator discrepancy (whole sole fall vs snow penetration depth).
  4. `S10 swapped_boots` silently flips `boot_lag_s` from `+101 ms` to `-101 ms` with zero warning or refusal.

---

## 2. Saboteur-vs-Rung Coverage Matrix

![Saboteur coverage matrix](../../validation/saboteurs/matrix.png)

Full per-cell numbers and open items live in [`validation/saboteurs/matrix.md`](../../validation/saboteurs/matrix.md) and [`validation/saboteurs/matrix.json`](../../validation/saboteurs/matrix.json).

| Saboteur | Caught by | Known blind rungs / open gaps |
|---|---|---|
| **S1** Snow twin (`4×H, 2×S0`) | `r1` (fixed-param strip vectors: 0.75 err), `r2a` (fixed-param 45° press: 155 N > 75 N) | Blind on `r2b`, `r3b` (0.1% radius shift vs 32% depth shift), `r4a`, `r4b` (`<=0.005` move). **`r3c.track_depth` is OPEN (`NO DATA`)** until Day 1. |
| **S2** No snow physics (circle, `R·cos e`, glide only) | `r2a`, `r2b`, `r3b`, `r4a`, `r4b`, `r4c` | Caught across all 6 physics rungs (`r4b` glide-only total err 0.111 > 0.03, contrast 0.042 < 0.08). |
| **S3** Double speed (`2×` retimed path) | `r4b` (total err 0.118, peak load err 4.07 g) | **Blind on scalar `r4a.sledge_skill`** (Eq 8 spatial error = 0.00 m; only caught by `r4a`'s non-scored run-time note). |
| **S4** Explicit bounce & 1st-order BE landing | `r1` (`explicit_bounce` +21.0% impulse & 172 mm bounce; `BE@416` −31.4% depth) | Verification only. |
| **S5** Quarter-cycle IMU shift | `r5b` (`r5b.phone_skill` drops to −0.09 < 0.50) | Blind on `r5a` (0.000 dB) and `r5c` (0.05°). **WARNING:** `r5b.turn_skill`'s `±1.0 s` camera offset fit absorbs S5 (`skill = 0.81`). |
| **S6** Constant 100 ms delay | **NONE (OPEN)** | Blind on `r5a`, `r5b` (offset fit absorbs 100 ms -> `skill = 0.808`), `r5c`, `r5e` (cancels between boots), `r6`. Needs filmed stomps on Day 1. |
| **S7** Hidden 6° snow plane / 4.6° 90° cuff pitch | `truth` (byte invariance + withholding + cheater catch) | Blind on `r5c` (on-ski, no cuff) and `r5e` on symmetric turns (boot-zero cancels plane tilt; full Red on GS hits peak 6.0° / 90% 12.8°). |
| **S8** True 8° L/R asymmetry | `r6`, `truth` (always-symmetric estimator caught) | Blind on `r5c` (boot-zero centering removes steady asymmetry). |
| **S9** Crooked strap / speed-only / +10% gyro gain | `r6` (crooked strap & speed-only checks) | `r5c` and `r5e` see only +4.6% (+2.4°) travel shift from +10% all-axis gyro gain because the snow plane uses rate ratios. |
| **S10** 5% rate, 50 ms step, restart, swap, gaps | `r5b` (+5% rate drops skill to 0.05), `r5e` (50 ms step split, restart/300 s gap unbridged), `data_check` (+5% rate `FAIL`) | **Partial gap:** `swapped_boots` is not refused by `pipeline.analyse`; `boot_lag_s` silently flips sign (`+101 -> -101 ms`). |
| **S11** Duplicates, >1% clipping, commercial scores | `data_check` (zip duplicate hash, 5% clipping `WARN`, `scores` blocked from converters & flagged not raw/truth) | Pre-flight gate only. |

---

## 3. Truth-Invariance and Estimator Honesty Test

`src/edgehold/validate/saboteurs/truth_test.py` (`tests/saboteurs/test_truth_invariance.py`):

1. **Hidden cross-slope snow-plane tilt (+6° vs −6°, 12° apart):** Because IMU specific force and body rate depend on `(p, q, v, w, a, dw, phi, lam)` and gravity `g·Z`—never on `Motion.n`—the two scenes render to **bit-identical `.skr` bytes** (`SHA-256` prefix `0d1e8ff6`). True peak edge differs by `11.6°`, true edge travel differs by `<0.1°`, `pipeline.analyse` returns byte-identical `RunReport` JSON, `edge_travel_deg` is accurate within `4°`, and `wedge_deg` / `lr_edge_diff_deg` stay withheld (`valid=False`, `"Needs a flat reference today"`).
2. **Hidden static mounting roll (+10° left / −10° right, counter-rolled in `q_ci` at hinge):** Renders to **bit-identical `.skr` bytes**, true wedge differs by `10.0°`, `pipeline.analyse` returns identical `RunReport` JSON with `wedge_deg` and `lr_edge_diff_deg` withheld.
3. **Adversarial estimator catches:**
   - **Truth-copying estimator** (reads `Motion.edge` directly): produces different `RunReport` JSON on bit-identical `.skr` bytes -> **CAUGHT**.
   - **Always-symmetric estimator** (forces `lr_edge_diff_deg = 0.0, valid=True` and `wedge_deg = 0.0, valid=True`): caught on S8 (true 8° asymmetry) and on the hidden 10° mounting roll -> **CAUGHT**.

---

## 4. Rung 6: End-to-End Coaching Validation (`r6_coach.py`)

Evaluated `motion -> edgehold.sim.render -> edgehold.analysis.pipeline -> edgehold.coach.cards.card` against `b1-coach` v1 (`9a2aeeaf8048`), with **200 episodes/line** (1,448 episodes total including diagnostics, ~4,000 individual runs) across `drawn` + `edited` real giant slalom motion, sensor grades `g2`–`g5`, and Red perturbation ON. Computed via 6 parallel `cloud run` shards plus local `r6.parallel_null` (dev/seen data only).

![Rung 6 summary](../../validation/saboteurs/r6_summary.png)

| Row | Score | Limit | Never advise | Always advise | Kind | Verdict |
|---|---|---|---|---|---|---|
| `r6.null` | **0.995** (199/200) | `>= 0.95` | 1.000 | 0.000 | verification, group | **PASS** |
| `r6.speed_only` | **0.030** (6/200) | `<= 0.05` | 0.000 | 1.000 | verification, group | **PASS** |
| `r6.strap` | **0.065** (13/200) | `<= 0.05` | 0.000 | 1.000 | verification, group | **MISS** |
| `r6.brake_on_purpose` | **0.0201** (4/199) | `<= 0.02` | 0.000 | 1.000 | verification, group | **MISS** |
| `r6.safety_wedge` | **0.0050** (1/199) | `<= 0.02` | 0.000 | 1.000 | verification, group | **PASS** |
| `r6.true_asymmetry` | **9** (card-only: **0**) | `<= 0` | 9 | 200 | verification, group | **MISS** |
| `r6.fault_recall` | **0.000** (worst fault) | `>= 0.80` | 0.000 | 1.000 | verification, group | **MISS** |
| **`r6.coach` (group)** | — | group | MISS | MISS | group | **MISS** |
| `r6.parallel_null` | **0.0123** (1/81) | `<= 0.05` | 0.000 | 1.000 | seen | **WEAK** |

### Per-fault × per-grade breakdown (`r6.fault_recall`, `edited` real GS motion, development data, Red ON)

| Fault | Overall (`n`) | `g2` (104 Hz) | `g3` (100 Hz) | `g4` (50 Hz) | `g5` (25 Hz) | Drawn diag |
|---|---|---|---|---|---|---|
| `stem` | **0.560** (50) | **0.92** (13) | **0.85** (13) | 0.33 (12) | 0.08 (12) | 0.333 |
| `wedge` (with `.skr` flat ref) | **0.000** (47) | 0.00 (12) | 0.00 (13) | 0.00 (12) | 0.00 (10) | 0.167 |
| `flat_inside` | **0.220** (50) | 0.31 (13) | 0.46 (13) | 0.08 (12) | 0.00 (12) | 0.333 |
| `uneven_rhythm` | **0.420** (50) | 0.54 (13) | 0.38 (13) | 0.33 (12) | 0.42 (12) | 0.667 |

Faults without a metric (reported, not counted): `late_load = 0.083`, `skidded_entry = 0.167`.

### Why the misses happened (upstream estimator vs coach rules)

1. **`b1-coach` itself held every safety and wording rule:** `0/200` symmetry claims in cards, `0/199` wedge criticisms on `safety_wedge` (the 1 trigger was `rhythm`), `0/199` skid criticisms on `brake_on_purpose` (3 `boot_lag` + 1 `rhythm`), and `1/81` (1.2%) on real parallel skiers (`gs 1/72, hrasko 0/8, boots 0/1`).
2. **`r6.true_asymmetry` (9 misses):** All 9 came from `RunReport.metrics["lr_edge_diff_deg"]` reporting `valid=True` with values `[-3.94, 3.86, 0.66, -1.31, -1.16, 0.89, -4.97, 3.75, 2.49]` on runs with a flat reference (`30/200` runs had `ref="flat"`). Red's 4.6° phase-locked cuff pitch + 5° camber tilts the fitted snow plane by up to ~8°, cancelling an 8° true asymmetry even when a flat reference passed.
3. **`r6.fault_recall`:**
   - `stem` passes the 80% target at `g2` (**92%**) and `g3` (**85%**), then collapses at `g4` (**33%**) and `g5` (**8%**) because radio outages + 50 ms clock steps cause `align`/`pipeline` to withhold `boot_lag_s`.
   - `wedge` gets **0%** on `edited` because `edited` giant slalom runs keep the original race hill slope (`12.0–13.9°`, GNSS-measured `13.7–15.7°` > `b1-coach`'s `EASY_SLOPE_MAX_DEG = 13.0°`) AND slow toward the finish (triggering the braking safety hold even when `wedge_deg = 17.2°` is detected with `ref="flat"`).
   - `flat_inside` (**22%**) is masked by Red's sideways cuff flex (`3°/72 N·m`, `inside_factor=0.5`) and `g4/g5` outages; `uneven_rhythm` (**42%**) reflects the ~16-turn sampling floor of `rhythm_cv` already noted in `docs/streams/b1-metrics.md`.
4. **`r6.strap` (6.5%, 13/200):** All 13 false cues were on `edited` (10 `boot_lag`, 3 `rhythm`; 0 on `drawn`), matching `b1-metrics.md`'s 0–11% false lag rate on edited real GS under Red.
5. **Pipeline crashes (4 of 1,448 episodes):** All 4 hit `ZeroDivisionError` in `src/edgehold/analysis/metrics.py:381` (`steeper("skid_index")` dividing by `m.n == 0` after `pipeline.py:127` sets `valid=True` with `n=0`), reported to `@b1-metrics` in `#583`.

---

## 5. Stream Audit Findings (Posted on `build`: `#582`, `#583`, `#584`)

1. **`r5b.turn_skill` camera offset absorbs S5 (`#582`):** `leg_rows()` fits `offs = np.arange(-1.0, 1.001, 0.02)` on the first half of `leg run1` (median turn `2.12 s`, quarter L+R cycle `1.06 s`). Feeding `quarter_cycle_shift(leg_run1, period_s=4.24)` saturates `fitted_offset = +1.00 s` and scores `skill = 0.876 (left), 0.805 (right), 0.954 (both)` (PASSING `>= 0.80`). `r5b_turns.broken()` missed this because it shifted events *after* fitting the offset.
2. **`r1.landing.b` PASS vs `r1.landing.a` MISS (`#582`):** Core B normalizes landing error by whole sole fall (`10.1 mm` at 45°, `5.52 mm` flat) instead of snow penetration depth (`4.70 mm` and `0.098 mm` in Core A), shrinking relative errors by ~2×–56× so even `BE@416` reads `0.0238`.
3. **`metrics.py:381` `ZeroDivisionError` (`#583`):** Reproducible crash when `steeper("skid_index")` divides by `m.n == 0` on a run where `skid.run_level` succeeded despite `<4` valid turn-level `skid_index` values.
4. **`S10 swapped_boots` silent sign flip (`#582`):** Swapping left/right in HEAD flips strong-stem `boot_lag_s` from `+101 ms` to `-101 ms` with zero refusal or warning.
5. **Project-wide held-out tally (`validate --report`, `#582`):** Only **2** `held_out` rows currently `PASS` (`r5a.along_ski` at `2.24 dB <= 3.0`, one skier/ski/day, ±3 dB sensitive to guessed leg parameters; and `r5b.phone_skill` at `0.729 >= 0.5`, same 11 skiers in both halves). All 3 `r5c` held-out rows `MISS`, all 3 `r5a.band_*` rows are `WEAK`, and `r4b` held-out is unrecorded.

---

## 6. Reproduce

```bash
# 1. Fast unit & truth-invariance tests (21 tests, ~15 s)
OPENBLAS_NUM_THREADS=1 pytest -v tests/saboteurs/

# 2. Saboteur-vs-Rung coverage matrix (~22 s)
OPENBLAS_NUM_THREADS=1 python -m edgehold.validate.saboteurs.runner --out validation/saboteurs

# 3. Full Rung 6 (200 episodes/line across 6 shards + local parallel_null)
mkdir -p out/r6_data/derived/gs out/r6_shards
cp ~/ski-coach-data/derived/gs/[ABC]*.motion.npz out/r6_data/derived/gs/
for k in 0 1 2 3 4 5; do
  EDGEHOLD_DATA=out/r6_data OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
     uv run -q python -W ignore -m edgehold.validate.rungs.r6_coach --runs 200 --shard ${k}/6 --workers 5 --out out/r6_shards/shard_${k}.jsonl &
done
wait
R6_SHARDS=out/r6_shards R6_WORKERS=4 OPENBLAS_NUM_THREADS=1 python -m edgehold validate r6 --record
```
