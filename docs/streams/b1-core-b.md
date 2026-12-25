# Stream `b1-core-b`: Independent C++17 Ski–Snow Core (Core B)

## 1. Purpose and Independence

Core B (`src/edgehold/sim/core_b`) is a standalone C++17 implementation of one flexible ski on groomed snow, called from Python through `ctypes` and compiled automatically on first import into `src/edgehold/sim/core_b/build/` using `g++ -std=c++17 -shared -fPIC -Wall -Wextra -Wpedantic -Werror -O2`.

Its job is to provide an independent second implementation against which Core A can be cross-checked (`r1.ab_depth`, `r1.ab_radius`, `r1.ab_brake`). It was built strictly from `SPEC.md` sections 3–4, `src/edgehold/sim/api.py`, `src/edgehold/sim/guided.py`, `validation/vectors/strip.json` and `trench.json`, one early note on snow, and rulings posted on the board. Core A, its tests, and the early notes of its author were never read, and commit `48a7877` (passing full `core_conformance.check("b")`, `./check.sh`, and ASan+UBSan) was posted on channel `cores` (`#545`) before viewing any comparison with Core A.

## 2. Independent Numerical Architecture

| Component | Implementation in Core B |
|---|---|
| **Beam & twist** (`cpp/beam.hpp`) | Interleaved `[w_i, w'_i, tau_i]` cubic Hermite Euler–Bernoulli bending + linear Saint-Venant torsion FE beam (`41` default nodes, `81` for vibration). Pivoted banded LU (`half-bandwidth = 5`). Exact boot-sole least-squares constraints (`G q = 0`, `tau(0) = 0`) enforced via a 3×3 bordered Schur complement. Shifted inverse iteration computes the ski's first free–free bending frequency `omega_1` and stiffness-proportional Rayleigh damping `beta = 2 zeta / omega_1`. |
| **Contact law** (`cpp/contact.hpp`) | Exact cancellation-free analytic integrals for base and sidewall pressure (`min(H z, S)` loading, `max(0, min(H z_max, S0) - K (z_max - z))` unloading with `K = max(Ku, 10 H)`), net dual-sidewall force `max(0, Fw(e) - Fw(max(0, e - W sin a)))`, and `v_c = 0` below `1e-4 rad`. Untruncated piecewise-linear `ExactTrench1D` is used for `strip_path()` and steady-state sweeps; stack-allocated `TrenchProfile1D` is used per world-grid node. |
| **World-grid trench** (`cpp/trench.hpp`) | 2-D world-space bilinear spatial-hash grid (`cell_size = 6 mm`) indexed along the undeformed ski axis `r_axis = p + x x_K`. Each node stores a global cross-track profile `z_max(u)` (`u = x_S e_x + y_S e_y`) plus separate left/right wall memory `(wx, wy, e)`. Queries bilinearly interpolate the trench depth profile `z_max(r)` and signed wall gap across the four surrounding world nodes *before* integrating the nonlinear unloading cliff, cancelling the `O(h_c)` grid-phase error identically on linear ramps. |
| **Time stepping** (`cpp/solver.hpp`) | Alexander (1977) 2-stage L-stable SDIRK2 (`gamma = 1 - 1/sqrt(2)`) with ~6 mm midpoint snow sub-strips (`n_sp = round(he / 0.006)` = 6 per element at 41 nodes, 3 at 81 nodes), cubic Hermite pose interpolation across sub-steps (`max_sub_travel = 8 mm`), Levenberg–Marquardt damped Newton with Jacobian reuse, and Implicit Function Theorem (IFT) computation of `J_pose`, `J_vel`, and `J_acc`. Perturbed intermediate SDIRK2 stamps are propagated into a scratch overlay for `J_pose` and `J_vel`, while `J_acc` skips snow evaluation completely (affecting only last-stage body inertia). |
| **Steady solvers** (`cpp/steady.hpp`) | Monolithic direct-Newton solvers for `steady_carve()` and `steady_skid()` over an exact infinite-travel 1-D swept `ExactTrench1D` with ~4 mm snow strips independent of beam nodes, `K_unload` homotopy continuation (`min(K, 3 H) -> min(K, 15 H) -> K`) to navigate the 26 µm unloading cliff without stalling, and Kasa + Gauss–Newton circle fitting on the boot-to-tail edge points. |
| **Public interface extensions** | Exposes `#364`/`#369` nodal arrays (`x, w, tau, e, p`) in `steady_carve()` and `steady_skid()`, and `#394` public nodal state arrays (`core.d, core.dd, core.d2`, shape `(nodes, 3)`) on `CoreB` after `commit()`. |

## 3. SPEC and Conformance Issues Caught Independently

1. **Flat-ski sidewall asymmetry (`#321` -> `#357`)**: Deriving SPEC 4.2 from scratch showed that a single-sidewall integral produced ~250 N/m sideways force on a flat ski pressed straight down. Resolved on `interface` as one net sidewall force subtracting the buried outer sidewall (`e2 = max(0, e - W sin a)`).
2. **Apparent normal mass in `J_acc` (`#370` -> `#378`/`#380`)**: Over a short step (`1/416 s`) with fixed end pose and velocity, the flexible tip and tail lag behind the boot along `z_K`, so the apparent normal mass in `-J_acc` is `0.5–0.8 kg` (`rho * sole < m_z < ski.mass`), not the full rigid `1.6 kg`. Confirmed and updated in `tests/core_conformance.py`.
3. **Straight-glide sidecut-tail ploughing hole (`#499`)**: In SPEC 4.2/4.4, `(t × c0)_x ≡ 0` identically for any `b'(x)`. Consequently, when a sidecut ski glides straight (`attack = 0`), its widening tail compacts fresh snow without generating backward base pull, leaving delivered work below trench compaction work (`16.24 N` vs `23.37 J/m` on the default ski, whereas a zero-sidecut straight ski closes within `3.62%`). Per ruling `#499`, SPEC 4.3/4.4 is implemented literally and `r1.plough` is scored and reported as it falls.

## 4. Strip-Spacing Convergence Check (`#466`)

`steady_carve()` uses a 1-D polar cross-section sweep (`ExactTrench1D`) that is already the infinite-travel-distance steady-state limit (so doubling travel distance changes nothing by construction). Halving the snow strip spacing independent of the 41 beam nodes on recreational snow (`50°` edge, `14 m/s`, `0°` slope) gives:

| Load | `4 mm` strips `R` (m) | `2 mm` strips `R` (m) | `ΔR` | `4 mm` strips `d` (mm) | `2 mm` strips `d` (mm) | `Δd` |
|---:|---:|---:|---:|---:|---:|---:|
| **600 N** | 9.5123 | 9.5041 | −0.09 % | 10.493 | 10.446 | −0.45 % |
| **1000 N** | 9.1636 | 9.1832 | +0.21 % | 9.097 | 9.108 | +0.12 % |
| **1200 N** | 8.9989 | 9.0377 | +0.43 % | 11.515 | 11.541 | +0.23 % |

All changes are well below 0.5 % (an order of magnitude inside `r1.ab_depth` and `r1.ab_radius`'s 3 % threshold).

## 5. Compiler Warnings, Sanitizers, and Numerical Bugs Caught

- **Strict warnings**: Every C++17 translation unit builds cleanly with `-Wall -Wextra -Wpedantic -Werror` (zero warnings).
- **ASan + UBSan**: Running `tests/core_b/test_core_b.py` with `EDGEHOLD_CORE_B_SANITIZE=1` (`-O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined`) caught a genuine C++17 undefined behavior in `pack_node_key(int32_t ix, int32_t iy)` (`trench.hpp`): left-shifting negative `ix` as signed `int64_t`. Fixed by casting through `uint32_t`/`uint64_t` before shifting, and re-verified all 7 fast tests (`strip`, `trench`, `beam`, `air_weight_mass_and_state_arrays`, `trial_idempotence`, `no_suction_and_passive_closed_cycle`, `mirror_symmetry_fast_and_steady`) passing with zero ASan/UBSan findings.
- **Numerical bugs caught and fixed before recording**:
  1. *Jensen's inequality across the `15e9` unloading cliff*: Initially `query_contact()` averaged the nonlinear contact forces of the four surrounding world nodes (`sum w_k F(e, z_max_k)`), which caused a ~50 % force loss on the front half of the ski wherever `z_max(ix) > e > z_max(ix+1)` and an −11 N error on `settle(0.35)`. Interpolating `z_max(r) = sum w_k z_max_k(r)` and the signed wall gap before integrating reduced `settle(0.35)` error from −11.00 N to +0.93 N.
  2. *Open grid-line stamping V-kink*: `stamp_ski()` originally excluded nodes at `|py - cy| == h_c`, leaving `iy = ±1` empty when gliding along `y = 0` and creating a V-shaped tent kink in `J_pose` col 1/5 (`97 %` discrepancy vs central FD). Closing the neighborhood (`<= 1.01 h_c`) and propagating perturbed intermediate stamps in `compute_col_ift()` brought `J_pose` to `8.38e-4`, `J_vel` to `3.37e-5`, and `J_acc` to `3.68e-8`.
  3. *Trench profile cap inflation*: An early capped `TrenchProfile1D` merge step perturbed `z0` upward on repeated stamps, failing `trench.json`. Switched `StripTrench1D` and steady sweeps to untruncated `ExactTrench1D` and removed the `z0` inflation in `TrenchProfile1D`.

## 6. Conformance and Rung 1 Verification Results

- **Unit & rule suite**: `./check.sh` passes **42 / 42** (including `tests/test_repo_rules.py`).
- **Core conformance**: `core_conformance.check("b")` passes **all 7 checks** (air weight and flexible normal mass, trial idempotence, settle on `0, +0.35, -0.35, +0.9 rad` within `±7 N` and no suction, `J_pose`/`J_vel`/`J_acc` vs central differences, exact mirror symmetry, `strip.json`, and `trench.json`).
- **Rung 1 scorecard** (recorded on clean commit `7f583d7` via `python -m edgehold validate ... --record` into `validation/results/r1.*.b.json` — **16 PASS, 2 MISS, 0 WEAK, 0 CRASHED**):

| Id | Verdict | Value | Limit | Notes & Dumb Baselines |
|---|---|---:|---:|---|
| `r1.beam_static` | **PASS** | `2.082e-09` | `<= 0.005` | 41n = 21.33333 mm, 81n = 21.33333 mm, exact = 21.33333 mm |
| `r1.beam_mode` | **PASS** | `1.355e-07` | `<= 0.01` | 41n = 174.7913, 81n = 174.7913, exact = 174.7913 rad/s |
| `r1.strip_vectors` | **PASS** | `5.77e-16` | `<= 0.005` | 144 cases: `max_depth_rel = 4.44e-16`, `max_side_rel = 5.77e-16` |
| `r1.trench_vectors` | **PASS** | `0.000582` | `<= 0.01` | 16 paths: `max_force_rel = 5.82e-04`, `max_moment_rel = 2.34e-05` |
| `r1.no_suction` | **PASS** | `0` | `>= 0` | Min base/wall normal force across all r1 runs = `0.000e+00 N` |
| `r1.side_cap` | **PASS** | `1` | `<= 1.001` | Max `side / (N tan(edge + tilt))` across all r1 runs = `1.000000` |
| `r1.passive` | **PASS** | `0` | `<= 0.01` | 3 closed cycles: created = `0.0000e+00 J`, dissipated = `11.0141 J` |
| `r1.energy_balance` | **PASS** | `0.002884` | `<= 0.01` | 10 s (4160 steps): in = `1752.25 J`, out = `1747.20 J` (`dS = -3.17`, `pack = 58.91`, `cut = 405.76`, `glide = 1284.12`, `damp = 1.54`) |
| `r1.plough` | **MISS** | `0.3991` | `<= 0.05` | Default straight glide (`mem=True`): `F = 16.24 N` vs `W = 23.37 J/m` (`err = 0.3049`, SPEC 4.3/4.4 sidecut-tail hole `#499`); `mem=False`: `F = 5.29 N`; straight-sided (`sidecut=1e6`): `F = 5.99 N` vs `W = 5.78 J/m` (`err = 0.0362`); fixed-pitch driven carve (`mem=True`): `P/v = 8.42 N` vs `W = 6.02 J/m` (`err = 0.3991`, includes cutting dissipation `T` from drift mismatch) |
| `r1.flat_unload` | **PASS** | `0.001699` | `<= 0.01` | Impulse = `57.0067 N s` vs `56.91 N s`. Dumb baseline `explicit_contact` misses (`71.40 N s`, rel err `0.2546`) |
| `r1.landing` | **PASS** | `0.01015` | `<= 0.02` | `45°@832`: `err = 0.0101` (`9.9974` vs `10.0999 mm`); `flat@1664`: `err = 0.0078` (`5.4781` vs `5.5211 mm`). Diagnostic `45°@416` (no limit): `err = 0.0178`. Dumb baseline `backward_euler_416` misses (`err = 0.0238`) |
| `r1.stiff_radius` | **PASS** | `0.01427` | `<= 0.02` | `20°`: `14.174/14.095` (`0.56%`); `40°`: `11.655/11.491` (`1.43%`); `60°`: `7.414/7.500` (`1.15%`) |
| `r1.carve_clean` | **PASS** | `0.006509` | `<= 0.01` | `20°`: `0.0010`; `40°`: `0.0027`; `60°`: `0.0065` |
| `r1.mirror` | **PASS** | `0` | `<= 1e-06` | `guided_F = 0.00e+00`, `guided_M = 0.00e+00`, `steady_carve = 0.00e+00` |
| `r1.tangent` | **PASS** | `0.0008376` | `<= 0.001` | `J_pose = 8.38e-04`, `J_vel = 3.37e-05`, `J_acc = 3.68e-08` |
| `r1.converge_radius` | **PASS** | `0.00268` | `<= 0.02` | `R(41 = 9.1636, 81 = 9.1392, err = 0.0027)`; `imp_dt = 0.0018`; `imp_nodes = 0.0002` |
| `r1.converge_low` | **MISS** | `0.02219` | `<= 0.02` | `416` vs `832 Hz` (`<10 Hz`, post-drop `0.15–0.55 s` over 4 mm bumps): `rel RMS = 0.0222` (misses `0.02` by `0.0022`) |
| `r1.converge_vib` | **PASS** | `0.01219` | `<= 0.1` | 81 nodes, `1664` vs `3328 Hz` (`<35 Hz`): `rel RMS = 0.0122` |

### Notes on the Two Misses and Performance

- **`r1.plough` (MISS, `0.3991` vs `0.05`)**: On the default sidecut ski in straight glide (`mu = 0`), the SPEC 4.3/4.4 widening-tail hole (`#499`) leaves `F = 16.24 N` against `W = 23.37 J/m` (`30.5 %` short; turning trench memory off drops `F` further to `5.29 N`, confirming memory carries the bulk of the ploughing drag). Removing sidecut (`sidecut = 1e6`) closes straight-glide ploughing to `3.62 %` (`5.99 N` vs `5.78 J/m`). In the time-stepped driven carve, holding fixed zero drift/pitch produces `~2.4 J/m` of non-zero cutting dissipation `T` on top of static base compaction (`8.42 N` vs `6.02 J/m`).
- **`r1.converge_low` (MISS, `0.02219` vs `0.02`)**: At `5 m/s` over bumpy snow (`0.5 m` and `1.2 m` wavelengths), `416 Hz` vs `832 Hz` agrees to `2.22 %` RMS below `10 Hz`, missing the `2.0 %` threshold by `0.22 %` because SDIRK2's `O(v dt)` trench stamping lag (`~2–5 mm`) interacts with the `4 mm` bump slopes. At `1664` vs `3328 Hz` (`r1.converge_vib`, 81 nodes), convergence is `1.22 %` RMS below `35 Hz`.
- **Speed**: Because Core B integrates ~240 midpoint sub-strips over a full 2-D bilinear world-grid trench with exact piecewise-linear profile merging and propagates intermediate stamps through all 12 pose/velocity IFT columns, one `trial()` step on snow takes ~20–40 ms CPU (single-threaded, `-O2`). This is fine for verification, `r1.ab_*`, and offline comparisons, though much heavier than a production real-time core.
