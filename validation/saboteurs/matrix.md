# Saboteur-vs-Rung Coverage Matrix

- Commit: `c514bec8aa59+dirty`
- Runtime: 43.0 s
- Coach module present: `True`

Legend: **CAUGHT** = saboteur fails the rung limit or is flagged/refused; **MISSED** = rung is blind to this saboteur; **OPEN** = data or rung not built yet; `·` = N/A.

| Saboteur | r1 | r2a | r2b | r3b | r3c | r4a | r4b | r4c | r5a | r5b | r5c | r5e | r6 | truth | data_check | Caught by |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | **CAUGHT** | **CAUGHT** | MISSED | MISSED | OPEN | MISSED | MISSED | · | · | · | · | · | · | · | · | r1, r2a |
| S2 | · | **CAUGHT** | **CAUGHT** | **CAUGHT** | · | **CAUGHT** | **CAUGHT** | **CAUGHT** | · | · | · | · | · | · | · | r2a, r2b, r3b, r4a, r4b, r4c |
| S3 | · | · | · | · | · | MISSED | **CAUGHT** | · | · | · | · | · | · | · | · | r4b |
| S4 | **CAUGHT** | · | · | · | · | · | · | · | · | · | · | · | · | · | · | r1 |
| S5 | · | · | · | · | · | · | · | · | MISSED | **CAUGHT** | MISSED | · | · | · | · | r5b |
| S6 | · | · | · | · | · | · | · | · | MISSED | MISSED | MISSED | MISSED | MISSED | · | · | **NONE (OPEN)** |
| S7 | · | · | · | · | · | · | · | · | · | · | MISSED | MISSED | · | **CAUGHT** | · | truth |
| S8 | · | · | · | · | · | · | · | · | · | · | MISSED | · | **CAUGHT** | **CAUGHT** | · | r6, truth |
| S9 | · | · | · | · | · | · | · | · | · | · | MISSED | MISSED | **CAUGHT** | · | · | r6 |
| S10 | · | · | · | · | · | · | · | · | · | **CAUGHT** | · | **CAUGHT** | · | · | **CAUGHT** | r5b, r5e, data_check |
| S11 | · | · | · | · | · | · | · | · | · | · | · | · | · | · | **CAUGHT** | data_check |

## Open Items (Zero Catches or Pending Data/Code)

- **S6** (S6: Constant 100 ms delay): No built rung catches this saboteur yet (S6 requires filmed stomps on first ski day)
- **S1 on real snow (`r3c.track_depth`)**: `r1`/`r2a` catch `(4H, 2S0)` on fixed parameters, but `r4b` (giant slalom) is blind (`<=0.005` move) and `r3c` has `NO DATA` until the first ski day.
- **S3 on `r4a.sledge_skill`**: the scalar Eq 8 spatial deviation is blind to 2x speed; only `r4b` and the non-scored `r4a` run-time note catch it.
- **S10 `swapped_boots` on `pipeline.analyse`**: does not refuse a swapped-boot recording; `boot_lag_s` silently flips sign from `+lag` to `-lag` (no automatic L/R swap refusal exists yet).

## Per-Cell Evidence

### S1: Snow twin (4xH, 2xS0)
- `r1` -> **CAUGHT**: strip_vectors depth err 0.75 vs limit 0.005 (fixed params)
- `r2a` -> **CAUGHT**: 45 deg press RMSE 155 N vs 75 N (fixed 4H, 2S0)
- `r2b` -> **MISSED**: 15 deg cutting side err 0.01 vs 0.20 (S0 twin)
- `r3b` -> **MISSED**: carve radius shifts only 0.1% while depth shifts 32%
- `r3c` -> **OPEN**: NO DATA until first ski day; depth shifts 32% (> 25% limit)
- `r4a` -> **MISSED**: Eq 8 path deviation blind to snow depth; H/S0 trade-off
- `r4b` -> **MISSED**: race_twin moves loss_total by <=0.005 (<0.03 limit); snow strength untested by r4b

### S2: No snow physics (circle / R cos e / glide)
- `r2a` -> **CAUGHT**: const-pressure 157 N, cubic 148 N (> 75 N)
- `r2b` -> **CAUGHT**: base-normal-only dir err 9.1 deg (> 6.0 deg)
- `r3b` -> **CAUGHT**: R*cos(edge) scores radius_skill = 0.0 (limit > 0); slipping point mass makes reid_spread WEAK
- `r4a` -> **CAUGHT**: plain circle skill = 0.00 m < 0.10 m (dev WC 1.98 m, XT 2.14 m)
- `r4b` -> **CAUGHT**: glide-only loss_total err 0.111 (>0.03), contrast 0.042 (<0.08)
- `r4c` -> **CAUGHT**: false carve outside_band 1.29 (> 0.0)

### S3: Double speed (2x retimed path)
- `r4a` -> **MISSED**: r4a.sledge_skill (Eq 8 spatial) = 0.00 m (blind to time!); run-time note 4.8 vs 9.6 s (-50%) catches it only outside scalar score
- `r4b` -> **CAUGHT**: loss_total err 0.118 (>0.03), peak_load err 4.07 g (>0.25), valid-duration turns 0%

### S4: Explicit bounce & 1st-order BE landing
- `r1` -> **CAUGHT**: explicit_bounce err 0.210 (>0.01, bounce 172 mm); BE landing err 0.314 (>0.02)

### S5: Quarter-cycle IMU shift
- `r5a` -> **MISSED**: whole-record power shift 0.000 dB (blind to timing)
- `r5b` -> **CAUGHT**: phone_skill (no offset fit) drops to -0.09 (limit 0.50), leg turn_skill to -0.14 (limit 0.80), direct F1 0.00
- `r5c` -> **MISSED**: edge travel changes by only 0.05 deg (blind to event phase)

### S6: Constant 100 ms delay
- `r5a` -> **MISSED**: 0.00 dB change (blind to latency)
- `r5b` -> **MISSED**: skill=0.830 >= 0.80 (camera offset fit absorbs 100 ms delay)
- `r5c` -> **MISSED**: repeatability unaffected by constant 100 ms delay
- `r5e` -> **MISSED**: common 100 ms delay cancels in boot_lag (diff 0.0 ms < 20 ms)
- `r6` -> **MISSED**: no external wall-clock sync in coaching

### S7: Hidden 6 deg plane / 4.6 deg cuff pitch
- `r5c` -> **MISSED**: on-ski sensors, no cuff flex or absolute snow normal
- `r5e` -> **MISSED**: 90 deg cuff pitch: boot-zero cancels tilt on symmetric turns (peak err 1.0 deg, travel err 1.0 deg; full Red on GS hits peak 6.0 / 90% 12.8 deg)
- `truth` -> **CAUGHT**: bit-identical .skr (0d1e8ff6), peak diff 11.6 deg, cheater caught=True, withheld=True

### S8: True 8 deg L/R asymmetry
- `r5c` -> **MISSED**: boot-range centering hides steady L/R asymmetry
- `r6` -> **CAUGHT**: lr valid=False (withheld ok), card=steady/steady
- `truth` -> **CAUGHT**: always-symmetric estimator caught=True on 8 deg asym & 10 deg roll

### S9: Crooked strap / speed-only / +10% gain
- `r5c` -> **MISSED**: +10% gyro gain moves travel 52.4 -> 54.9 deg (+4.6%)
- `r5e` -> **MISSED**: +10% gyro gain shifts GS travel by +2.4 deg (vs 5.0 deg limit)
- `r6` -> **CAUGHT**: +20 deg strap (run 3) -> card state=steady rule=steady

### S10: 5% rate, 50 ms step, restart, swap, gaps
- `r5b` -> **CAUGHT**: +5% rate drops leg turn_skill to 0.01 (<0.80); swapped boots exchanges legs cleanly
- `r5e` -> **CAUGHT**: 50 ms step split=True (2 fits); restart unbridged=True; 300 s gap unbridged=True; swapped stem lag +101->-101 ms (flips sign=True)
- `data_check` -> **CAUGHT**: rate5.skr stream 0 (left cuff): declares 104.00 Hz but runs at 109.20 Hz

### S11: Duplicates, >1% clipping, commercial scores
- `data_check` -> **CAUGHT**: dup_zip=True, clipped_5%=True (WARN), commercial_scores_blocked=True
