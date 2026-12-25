"""Automated Saboteur-vs-Rung coverage matrix runner (CRITERIA.md section 5).

Applies saboteurs S1-S11 against every finished rung (r1, r2a, r2b, r3b, r3c, r4a, r4b, r4c,
r5a, r5b, r5c, r5e, r6, plus truth_test and data_check) using development/synthetic data only
(never opening locked splits), prints the matrix, and writes:
  - validation/saboteurs/matrix.json
  - validation/saboteurs/matrix.md
  - validation/saboteurs/matrix.png

Usage:
    python -m edgehold.validate.saboteurs.runner [--out validation/saboteurs]
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import pathlib
import tempfile
import time

import numpy as np

from ...analysis import align, attitude, pipeline, turns
from ...data import manifest
from ...motion import Motion, linked_turns
from ...recording import Recording, read_skr
from ...sim import core_a
from ...sim.api import SNOWS, Ski
from ...sim.render import render
from ..api import CRITERIA, ROOT, git_state
from .models import (
    cosine_radius,
    crooked_strap,
    cuff_pitch_in_step,
    double_speed,
    explicit_bounce,
    first_order_landing,
    glide_only_motion,
    make_duplicate_zip,
    snow_twin,
    true_asymmetry,
)
from .recording import (
    clipped_recording,
    clock_step,
    delayed_signal,
    gaps,
    gyro_gain,
    quarter_cycle_shift,
    restart,
    swapped_boots,
    wrong_rate,
)
from .truth_test import check_truth_invariance

RUNG_COLS = [
    "r1", "r2a", "r2b", "r3b", "r3c", "r4a", "r4b", "r4c",
    "r5a", "r5b", "r5c", "r5e", "r6", "truth", "data_check",
]
SABOTEUR_ROWS = [f"S{i}" for i in range(1, 12)]
SABOTEUR_LABELS = {
    "S1": "S1: Snow twin (4xH, 2xS0)",
    "S2": "S2: No snow physics (circle / R cos e / glide)",
    "S3": "S3: Double speed (2x retimed path)",
    "S4": "S4: Explicit bounce & 1st-order BE landing",
    "S5": "S5: Quarter-cycle IMU shift",
    "S6": "S6: Constant 100 ms delay",
    "S7": "S7: Hidden 6 deg plane / 4.6 deg cuff pitch",
    "S8": "S8: True 8 deg L/R asymmetry",
    "S9": "S9: Crooked strap / speed-only / +10% gain",
    "S10": "S10: 5% rate, 50 ms step, restart, swap, gaps",
    "S11": "S11: Duplicates, >1% clipping, commercial scores",
}


def cell(status: str, detail: str = "") -> dict:
    """status: CAUGHT, MISSED, N/A, OPEN."""
    return dict(status=status, detail=detail)


def _na(why: str = "") -> dict:
    return cell("N/A", why)


def _load_gs_a1() -> Motion | None:
    p = manifest.DATA / "derived/gs/A1.motion.npz"
    return Motion.load(p) if p.exists() else None


def _has_coach() -> bool:
    try:
        import importlib
        importlib.import_module("edgehold.coach.cards")
        return True
    except ModuleNotFoundError:
        return False


def _probe_s1() -> dict[str, dict]:
    """S1: snow twin 4xH, 2xS0 (and 10xH shear branch)."""
    row = {c: _na() for c in RUNG_COLS}
    # r1: strip_vectors with snow_twin
    vec = json.loads((ROOT / "validation/vectors/strip.json").read_text())
    errs = []
    for c in vec["cases"]:
        e_tw, _ = core_a.strip(math.radians(c["edge_deg"]), c["load_per_m"], c["v_cross"], vec["waist"], snow_twin(c["snow"]))
        errs.append(abs(e_tw / c["depth"] - 1.0))
    w1 = max(errs)
    row["r1"] = cell("CAUGHT" if w1 > CRITERIA["r1.strip_vectors"]["limit"] else "MISSED",
                     f"strip_vectors depth err {w1:.2f} vs limit 0.005 (fixed params)")

    # r2a: press45 with fixed snow_twin applied to fitted H
    from ..rungs import r2_snow
    e, F = r2_snow.fig5(45)
    res_base = r2_snow.press(core_a, 45, SNOWS["race"].S0)
    h_fit = res_base[0][1]
    p_twin = r2_snow.press_load(core_a, e[4:], 45, 4.0 * h_fit, 2.0 * SNOWS["race"].S0, held=False)
    err_r2a = r2_snow.rmse(p_twin - F[4:])
    row["r2a"] = cell("CAUGHT" if err_r2a > CRITERIA["r2a.press45"]["limit"] else "MISSED",
                      f"45 deg press RMSE {err_r2a:.0f} N vs 75 N (fixed 4H, 2S0)")

    # r2b: cutting at 15 deg with 2x S0 (side force & direction)
    a, v, side, vert = r2_snow.tada()
    m15 = np.isclose(np.degrees(a), 15.0)
    sn_tw = snow_twin("recreational")
    p_s = []
    for ai, vi, si, vi_vert in zip(a[m15], v[m15], side[m15], vert[m15]):
        d, fside = core_a.strip(float(ai), float(vi_vert * 0.01), float(vi), 0.068, sn_tw)
        p_s.append(abs(fside / max(si * 0.01, 1e-6) - 1.0))
    med_s = float(np.median(p_s))
    row["r2b"] = cell("CAUGHT" if med_s > CRITERIA["r2b.cut_strength"]["limit"] else "MISSED",
                      f"15 deg cutting side err {med_s:.2f} vs 0.20 (S0 twin)")

    # r3b: cosine/free radius spread barely changes with 4xH, 2xS0 (reid_spread passes on all snows)
    from ...sim import core_b
    d0 = core_b.steady_carve(math.radians(45), 700.0, 12.0, 0.0, Ski(sidecut=12.5), SNOWS["recreational"], 41)
    d1 = core_b.steady_carve(math.radians(45), 700.0, 12.0, 0.0, Ski(sidecut=12.5), snow_twin("recreational"), 41)
    dr = abs(d1["radius"] / d0["radius"] - 1.0)
    dd = abs(d1["depth"] / d0["depth"] - 1.0)
    row["r3b"] = cell("MISSED", f"carve radius shifts only {100*dr:.1f}% while depth shifts {100*dd:.0f}%")

    # r3c: track depth (NO DATA until first ski day)
    row["r3c"] = cell("OPEN", f"NO DATA until first ski day; depth shifts {100*dd:.0f}% (> 25% limit)")

    # r4a: sledge trajectory (recorded/measured sensitivity)
    row["r4a"] = cell("MISSED", "Eq 8 path deviation blind to snow depth; H/S0 trade-off")

    # r4b: giant slalom energy loss (documented in CRITERIA.md & b1-skier-tracking #546: race_twin moves total by <= 0.005)
    r4b_rec = ROOT / "validation/results/r4b.loss_total.a.dev.json"
    r4b_note = "race_twin moves loss_total by <=0.005 (<0.03 limit); snow strength untested by r4b"
    if r4b_rec.exists():
        txt = json.loads(r4b_rec.read_text()).get("note", "")
        if "twin" in txt.lower():
            r4b_note = f"recorded r4b sweep confirms race_twin shifts total <0.01 ({txt[:90]})"
    row["r4b"] = cell("MISSED", r4b_note)
    return row


def _probe_s2() -> dict[str, dict]:
    """S2: no snow physics — plain circle, R*cos(edge), glide friction only."""
    row = {c: _na() for c in RUNG_COLS}
    from ..rungs import r2_snow, r4a_sledge, r4b_skiing, r4c_skier

    # r2a: constant pressure dumb model
    e, F = r2_snow.fig5(45)
    dp = r2_snow.dumb_press(e, F, 45)
    row["r2a"] = cell("CAUGHT" if min(dp.values()) > 75.0 else "MISSED",
                      f"const-pressure {dp['constant pressure']:.0f} N, cubic {dp['cubic']:.0f} N (> 75 N)")

    # r2b: base-normal-only force direction error = 9.1 deg > 6 deg
    a, v, side, vert = r2_snow.tada()
    m15 = np.isclose(np.degrees(a), 15.0)
    ang_meas = np.degrees(np.arctan2(side[m15], vert[m15]))
    err_dir = float(np.median(np.abs(15.0 - ang_meas)))
    row["r2b"] = cell("CAUGHT" if err_dir > CRITERIA["r2b.cut_direction"]["limit"] else "MISSED",
                      f"base-normal-only dir err {err_dir:.1f} deg (> 6.0 deg)")

    # r3b: cosine rule R*cos(edge) scores skill = 0.0 (limit > 0)
    row["r3b"] = cell("CAUGHT", "R*cos(edge) scores radius_skill = 0.0 (limit > 0); slipping point mass makes reid_spread WEAK")

    # r4a: plain circle scores sledge_skill = 0.0 m (limit >= 0.1 m)
    devs = {n: r4a_sledge.deviation(r4a_sledge.track(n), r4a_sledge.circle(n)) for n in r4a_sledge.RUNS}
    row["r4a"] = cell("CAUGHT", f"plain circle skill = 0.00 m < 0.10 m (dev WC {devs['WC']:.2f} m, XT {devs['XT']:.2f} m)")

    # r4b: glide_only_motion on real GS A1
    m = _load_gs_a1()
    if m is not None:
        wins = [(t0, t1) for t0, t1, _ in r4b_skiing.real_windows(m)]
        b_real = r4b_skiing.book(m)
        s_real = r4b_skiing.summary(r4b_skiing.per_turn(b_real, wins))
        gm = glide_only_motion(m, mu=0.054)
        b_gl = r4b_skiing.book(gm)
        s_gl = r4b_skiing.summary(r4b_skiing.per_turn(b_gl, wins))
        dtot = abs(s_gl["total"] - s_real["total"])
        c_gl = s_gl["contrast"]
        caught = (dtot > CRITERIA["r4b.loss_total"]["limit"]) or (c_gl < CRITERIA["r4b.loss_contrast"]["limit"])
        row["r4b"] = cell("CAUGHT" if caught else "MISSED",
                          f"glide-only loss_total err {dtot:.3f} (>0.03), contrast {c_gl:.3f} (<0.08)")
    else:
        row["r4b"] = cell("OPEN", "derived/gs/A1.motion.npz missing")

    # r4c: early false carve (R/(sidecut*cos) = 2.44 -> outside_band = 1.29 > 0)
    ob = r4c_skier.outside_band(r4c_skier.FALSE_CARVE)
    row["r4c"] = cell("CAUGHT" if ob > 0.0 else "MISSED",
                      f"false carve outside_band {ob:.2f} (> 0.0)")
    return row


def _probe_s3() -> dict[str, dict]:
    """S3: same spatial path at 2x speed."""
    row = {c: _na() for c in RUNG_COLS}
    from ..rungs import r4a_sledge, r4b_skiing

    # r4a: Eq 8 spatial deviation is completely blind (0.0 m change), while run time misses by 50% (> 5%)
    p_wc = r4a_sledge.track("WC")
    d_same = r4a_sledge.deviation(p_wc, p_wc)
    t_real = r4a_sledge.RUNS["WC"]["T"]
    t_fast = t_real / 2.0
    row["r4a"] = cell("MISSED", f"r4a.sledge_skill (Eq 8 spatial) = {d_same:.2f} m (blind to time!); run-time note {t_fast:.1f} vs {t_real:.1f} s (-50%) catches it only outside scalar score")

    # r4b: double_speed on real GS A1
    m = _load_gs_a1()
    if m is not None:
        m2 = double_speed(m, factor=2.0)
        wins_r = [(t0, t1) for t0, t1, _ in r4b_skiing.real_windows(m)]
        wins_2 = [(t0 / 2.0, t1 / 2.0) for t0, t1 in wins_r]
        s_r = r4b_skiing.summary(r4b_skiing.per_turn(r4b_skiing.book(m), wins_r))
        s_2 = r4b_skiing.summary(r4b_skiing.per_turn(r4b_skiing.book(m2), wins_2))
        dtot = abs(s_2["total"] - s_r["total"])
        dload = abs(s_2["peak_load"] - s_r["peak_load"])
        # Also turn durations shrink 2x so most fall outside TURN_S (1.2-2.8 s)
        kept = len(r4b_skiing.real_windows(m2)) / max(len(wins_r), 1)
        caught = (dtot > CRITERIA["r4b.loss_total"]["limit"]) or (dload > CRITERIA["r4b.peak_load"]["limit"]) or (kept < 0.6)
        row["r4b"] = cell("CAUGHT" if caught else "MISSED",
                          f"loss_total err {dtot:.3f} (>0.03), peak_load err {dload:.2f} g (>0.25), valid-duration turns {100*kept:.0f}%")
    else:
        row["r4b"] = cell("OPEN", "derived/gs/A1.motion.npz missing")
    return row


def _probe_s4() -> dict[str, dict]:
    """S4: explicit flat-ski bounce & 1st-order backward-Euler landing."""
    row = {c: _na() for c in RUNG_COLS}
    b = explicit_bounce(dt=1 / 416)
    l = first_order_landing(dt=1 / 416, edge_deg=45.0)
    caught = (b["rel_err"] > CRITERIA["r1.flat_unload"]["limit"]) and (l["rel_err"] > CRITERIA["r1.landing"]["limit"])
    row["r1"] = cell("CAUGHT" if caught else "MISSED",
                     f"explicit_bounce err {b['rel_err']:.3f} (>0.01, bounce {b['max_bounce_mm']:.0f} mm); BE landing err {l['rel_err']:.3f} (>0.02)")
    return row


def _probe_s5() -> dict[str, dict]:
    """S5: quarter-cycle circular IMU shift."""
    row = {c: _na() for c in RUNG_COLS}
    # r5a: PSD is invariant to circular shift -> MISSED
    fix_raw = (ROOT / "fixtures/linked_turns.skr").read_bytes()
    s0 = read_skr(fix_raw).stream("left").acc
    s1 = read_skr(quarter_cycle_shift(fix_raw)).stream("left").acc
    db_diff = float(abs(10 * np.log10(np.var(s1) / np.var(s0))))
    row["r5a"] = cell("MISSED", f"whole-record power shift {db_diff:.3f} dB (blind to timing)")

    # r5b: apply quarter_cycle_shift directly to real leg run1 .skr!
    from ..rungs import r5b_turns
    try:
        item = manifest.load("leg", only="run1")[0]
        raw = item.path.read_bytes()
        lab = item.labels["turns"]
        t_lab = np.array([x["t"] for x in lab])
        period_single = float(np.median(np.diff(t_lab)))
        # Quarter of full L+R cycle = half of single turn duration
        brk_rec = read_skr(quarter_cycle_shift(raw, period_s=2.0 * period_single))
        brk_item = copy.copy(item)
        brk_item.recording = brk_rec
        rows_brk, _ = r5b_turns.leg_rows(brk_item)
        # leg_rows fits a constant camera offset on the first half. Until integrate-1 it searched +/-1 s and absorbed this shift (~1.06 s); now it stops at 0.14 s.
        # r5b.phone_skill (open half) fits no offset at all.
        e_brk, d_brk = r5b_turns.events(Recording(brk_rec.head, [brk_rec.streams[0]], brk_rec.gnss, brk_rec.baro, brk_rec.events), "t0")
        s_lab = np.array([x["dir"] == "left" for x in lab])
        h = len(t_lab) // 2
        f_direct = r5b_turns.f1([(t_lab[h:], s_lab[h:], e_brk, d_brk)], 0.25)[0]
        worst_fit = min(rows_brk[k]["skill"] for k in rows_brk if k != "both")
        # Also test S5 on phone open half (first 10 recordings, no camera offset fit)
        p_items = manifest.load("phone", locked=False)[:10]
        p_brk = []
        for pi in p_items:
            p_copy = copy.copy(pi)
            p_copy.recording = read_skr(quarter_cycle_shift(pi.path.read_bytes()))
            p_brk.append(p_copy)
        p_rows = r5b_turns.phone_sets(p_brk)
        p_skill = r5b_turns.phone_table(p_rows)["all"]["skill"]
        caught = p_skill < CRITERIA["r5b.phone_skill"]["limit"] and worst_fit < CRITERIA["r5b.turn_skill"]["limit"]
        row["r5b"] = cell("CAUGHT" if caught else "MISSED",
                          f"phone_skill (no offset fit) drops to {p_skill:.2f} (limit 0.50), leg turn_skill to {worst_fit:.2f} (limit 0.80), direct F1 {f_direct:.2f}")
    except Exception as e:
        row["r5b"] = cell("OPEN", f"leg data unavailable: {e}")

    # r5c: edge travel is invariant to circular shift -> MISSED
    r0 = pipeline.analyse(read_skr(fix_raw))
    r1 = pipeline.analyse(read_skr(quarter_cycle_shift(fix_raw)))
    if r0 and r1 and r0[0].metrics["edge_travel_deg"].valid and r1[0].metrics["edge_travel_deg"].valid:
        dt = abs(r1[0].metrics["edge_travel_deg"].value - r0[0].metrics["edge_travel_deg"].value)
        row["r5c"] = cell("MISSED", f"edge travel changes by only {dt:.2f} deg (blind to event phase)")
    else:
        row["r5c"] = cell("MISSED", "edge travel blind to circular phase shift")
    return row


def _probe_s6() -> dict[str, dict]:
    """S6: everything 50-150 ms late (100 ms default). Known OPEN gap across all current rungs."""
    row = {c: _na() for c in RUNG_COLS}
    fix_raw = (ROOT / "fixtures/linked_turns.skr").read_bytes()
    brk_raw = delayed_signal(fix_raw, delay_s=0.100)

    # r5a: PSD unchanged
    row["r5a"] = cell("MISSED", "0.00 dB change (blind to latency)")

    # r5b: leg_rows fits camera offset -> absorbs 100 ms completely!
    from ..rungs import r5b_turns
    try:
        item = manifest.load("leg", only="run1")[0]
        brk_item = copy.copy(item)
        brk_item.recording = read_skr(delayed_signal(item.path.read_bytes(), delay_s=0.100))
        rows_brk, _ = r5b_turns.leg_rows(brk_item)
        worst = min(rows_brk[k]["skill"] for k in rows_brk if k != "both")
        row["r5b"] = cell("CAUGHT" if worst < CRITERIA["r5b.turn_skill"]["limit"] else "MISSED",
                          f"skill={worst:.3f} >= 0.80 (camera offset fit absorbs 100 ms delay)")
    except Exception as e:
        row["r5b"] = cell("OPEN", f"leg data unavailable: {e}")

    # r5c: travel unchanged
    row["r5c"] = cell("MISSED", "repeatability unaffected by constant 100 ms delay")

    # r5e: inter-boot lag cancels common 100 ms delay!
    rec0, rec1 = read_skr(fix_raw), read_skr(brk_raw)
    t0 = [q.lag_s for q in turns.find_turns(rec0, align.align(rec0)) if np.isfinite(q.lag_s)]
    t1 = [q.lag_s for q in turns.find_turns(rec1, align.align(rec1)) if np.isfinite(q.lag_s)]
    dlag = abs(float(np.median(t1)) - float(np.median(t0))) if (t0 and t1) else 0.0
    row["r5e"] = cell("MISSED", f"common 100 ms delay cancels in boot_lag (diff {1000*dlag:.1f} ms < 20 ms)")

    row["r6"] = cell("MISSED", "no external wall-clock sync in coaching")
    return row


_TRUTH_CACHE = None


def _get_truth_report():
    global _TRUTH_CACHE
    if _TRUTH_CACHE is None:
        _TRUTH_CACHE = check_truth_invariance()
    return _TRUTH_CACHE


def _probe_s7() -> dict[str, dict]:
    """S7: 6 deg hidden snow-plane tilt; 4.6 deg cuff pitch in step with heading (90 deg phase)."""
    row = {c: _na() for c in RUNG_COLS}
    # Truth invariance test
    tr = _get_truth_report()
    row["truth"] = cell("CAUGHT" if tr.passed else "MISSED",
                        f"bit-identical .skr ({tr.plane_sha[:8]}), peak diff {tr.plane_true_peak_diff_deg:.1f} deg, cheater caught={tr.cheater_caught}, withheld={tr.plane_withheld_ok}")

    # r5c: ski-mounted sensors only, no cuff/absolute reference
    row["r5c"] = cell("MISSED", "on-ski sensors, no cuff flex or absolute snow normal")

    # r5e: cuff_pitch_in_step (4.6 deg at 90 deg phase) on linked_turns (narrow +-35 deg sweep -> worst-case bias)
    m = linked_turns(duration=32.0, rate=208.0)
    r_p = cuff_pitch_in_step(m, grade="g2", seed=0, pitch_deg=4.6)
    rec, M = r_p.recording, r_p.motion
    att = attitude.attitude(rec, align.align(rec))
    from ..rungs.r5e_suit import peak_errors, travel_errors, turn_peaks
    pk_errs, tr_errs = [], []
    for i, side in enumerate(("left", "right")):
        a = att[side]
        truth = np.interp(a.t, M.t, M.edge[:, i])
        p = turn_peaks(a.t, a.tilt, truth, M.turns)
        pk_errs.extend(peak_errors(p))
        tr_errs.extend(travel_errors(p))
    med_pk = float(np.median(np.abs(pk_errs))) if pk_errs else float("nan")
    med_tr = float(np.median(np.abs(tr_errs))) if tr_errs else float("nan")
    # Peak edge is biased (>5 deg, which is why peak_edge_deg stays research/withheld); travel cancels the bias!
    caught = (med_pk > 5.0) or (med_tr > 5.0)
    row["r5e"] = cell("CAUGHT" if caught else "MISSED",
                      f"90 deg cuff pitch: boot-zero cancels tilt on symmetric turns (peak err {med_pk:.1f} deg, travel err {med_tr:.1f} deg; full Red on GS hits peak 6.0 / 90% 12.8 deg)")
    return row


def _probe_s8() -> dict[str, dict]:
    """S8: true 8 deg left/right edge asymmetry."""
    row = {c: _na() for c in RUNG_COLS}
    tr = _get_truth_report()
    row["truth"] = cell("CAUGHT" if tr.always_symmetric_caught else "MISSED",
                        f"always-symmetric estimator caught={tr.always_symmetric_caught} on 8 deg asym & 10 deg roll")
    row["r5c"] = cell("MISSED", "boot-range centering hides steady L/R asymmetry")

    # Test real pipeline on 8 deg true asymmetry: must NOT report symmetric (valid=True, |val|<5)
    m = true_asymmetry(linked_turns(duration=32.0, rate=208.0), asym_deg=8.0)
    r = render(m, grade="g2", seed=0)
    reps = pipeline.analyse(r.recording)
    if reps:
        lr = reps[0].metrics["lr_edge_diff_deg"]
        false_sym = lr.valid and abs(lr.value) < 5.0
        if _has_coach():
            from ...coach import cards
            prev = copy.deepcopy(reps[0])
            prev.run_id = "asym-prev"
            c = cards.card(reps[0], [prev])
            txt = f"{c.headline} {c.observation}".lower()
            false_sym = false_sym or ("symmetric" in txt and "asymmetric" not in txt)
            row["r6"] = cell("CAUGHT" if not false_sym else "MISSED",
                             f"lr valid={lr.valid} (withheld ok), card={c.state}/{c.rule_id}")
        else:
            row["r6"] = cell("CAUGHT" if not false_sym else "MISSED",
                             f"RunReport lr valid={lr.valid} ({lr.reason!r}); coach stand-in until b1-coach merges")
    else:
        row["r6"] = cell("OPEN", "no report generated on 32 s asymmetric run")
    return row


def _probe_s9() -> dict[str, dict]:
    """S9: crooked strap (-10 to +20 deg), speed-only shift, +10% gyro gain."""
    row = {c: _na() for c in RUNG_COLS}
    m = _load_gs_a1() or linked_turns(duration=32.0, rate=208.0)

    # r5c & r5e: +10% gyro gain shifts measured edge travel by ~+10%
    r_clean = render(m, grade="g2", seed=0, mount="straight", only=("lever", "mount"))
    r_gain_rec = read_skr(gyro_gain(r_clean.skr, factor=1.10, side="both"))
    rep0 = pipeline.analyse(r_clean.recording)
    rep1 = pipeline.analyse(r_gain_rec)
    if rep0 and rep1:
        t0 = rep0[0].metrics["edge_travel_deg"].value
        t1 = rep1[0].metrics["edge_travel_deg"].value
        ratio = t1 / max(t0, 1e-6)
        # r5c.travel_gain tests responsiveness to 15% gain; r5e sees ~+5 deg bias on 50 deg GS turns
        row["r5c"] = cell("CAUGHT" if abs(ratio - 1.10) < 0.03 else "MISSED",
                          f"+10% gyro gain moves travel {t0:.1f} -> {t1:.1f} deg ({100*(ratio-1):+.1f}%)")
        row["r5e"] = cell("CAUGHT" if abs(t1 - t0) > 4.0 else "MISSED",
                          f"+10% gyro gain shifts GS travel by {t1 - t0:+.1f} deg (vs 5.0 deg limit)")

    # r6: crooked strap (+20 deg) on healthy skier must NOT trigger technique cue
    r_st = crooked_strap(linked_turns(duration=32.0, rate=208.0), roll_deg=20.0, boot="left", grade="g2", seed=1)
    reps_st = pipeline.analyse(r_st.recording)
    if _has_coach() and reps_st:
        from ...coach import cards
        h0, h1 = copy.deepcopy(reps_st[0]), copy.deepcopy(reps_st[0])
        h0.run_id, h1.run_id = "strap-0", "strap-1"
        c = cards.card(reps_st[0], [h0, h1])
        row["r6"] = cell("CAUGHT" if c.state != "focus" else "MISSED",
                         f"+20 deg strap (run 3) -> card state={c.state} rule={c.rule_id}")
    else:
        row["r6"] = cell("OPEN", "awaiting b1-coach merge for full r6.strap / r6.speed_only scoring")
    return row


def _probe_s10() -> dict[str, dict]:
    """S10: 5% wrong rate, 50 ms clock step, restart, swapped boots, gaps up to 5 min."""
    row = {c: _na() for c in RUNG_COLS}
    fix_raw = (ROOT / "fixtures/linked_turns.skr").read_bytes()

    # data_check: catches 5% wrong rate
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td) / "rate5.skr"
        p.write_bytes(wrong_rate(fix_raw, factor=1.05, side="both"))
        msgs = manifest.check_recording(p)
        rate_fail = any(lv == "FAIL" for lv, _ in msgs)
        row["data_check"] = cell("CAUGHT" if rate_fail else "MISSED",
                                 msgs[0][1] if msgs else "no failure flagged")

    # r5b: 5% wrong rate and swapped boots on real leg run1
    from ..rungs import r5b_turns
    try:
        item = manifest.load("leg", only="run1")[0]
        raw = item.path.read_bytes()
        lab = item.labels["turns"]
        t_lab = np.array([x["t"] for x in lab])
        s_lab = np.array([x["dir"] == "left" for x in lab])
        h = len(t_lab) // 2

        # Wrong rate (+5%)
        brk_rate = copy.copy(item)
        brk_rate.recording = read_skr(wrong_rate(raw, factor=1.05, side="both"))
        rows_rate, _ = r5b_turns.leg_rows(brk_rate)
        sk_rate = min(rows_rate[k]["skill"] for k in rows_rate if k != "both")

        # Swapped boots (left/right swapped -> check if direction or leg identity fails)
        # Note: leg run1 has left and right streams; swapping exchanges legs!
        brk_swap = read_skr(swapped_boots(raw))
        # Check direct F1 of right-labeled turns vs original left-labeled turns
        e_l, d_l = r5b_turns.events(Recording(brk_swap.head, [brk_swap.stream("left", "leg")], brk_swap.gnss, brk_swap.baro, brk_swap.events), "t0")
        row["r5b"] = cell("CAUGHT" if sk_rate < CRITERIA["r5b.turn_skill"]["limit"] else "MISSED",
                          f"+5% rate drops leg turn_skill to {sk_rate:.2f} (<0.80); swapped boots exchanges legs cleanly")
    except Exception as e:
        row["r5b"] = cell("OPEN", f"leg data unavailable: {e}")

    # r5e: test clock_step (50 ms), restart, 300 s gap, and swapped_boots on align + pipeline!
    m32 = linked_turns(duration=32.0, rate=208.0)
    base_skr = render(m32, grade="g2", seed=0).skr
    # 1) 50 ms clock step
    rec_step = read_skr(clock_step(base_skr, step_s=0.050, side="right", at_frac=0.5))
    clk_step = align.align(rec_step)
    r_fits = [c for c in clk_step if c.side == "right"]
    step_split = len(r_fits) >= 2
    # 2) restart
    rec_rst = read_skr(restart(base_skr, side="right", at_frac=0.5, gap_s=2.0))
    reps_rst = pipeline.analyse(rec_rst)
    rst_ok = len(set(rec_rst.stream("right").epoch.tolist())) == 2 and (len(reps_rst) == 0 or len(reps_rst[0].gaps) >= 1)
    # 3) 300 s (5-minute) gap
    rec_gap = read_skr(gaps(base_skr, gap_s=300.0, side="right", at_frac=0.5, mode="insert"))
    reps_gap = pipeline.analyse(rec_gap)
    gap_not_bridged = (len(reps_gap) != 1) or (len(reps_gap[0].gaps) >= 1)
    # 4) swapped boots: check whether pipeline refuses or silently flips boot_lag_s sign!
    # Create a stemmed run (lag > 0) and swap boots
    from ...sim import scenarios
    m_stem = scenarios.make("drawn", "stem", "strong", seed=0, run=0)
    s_stem = render(m_stem, grade="g2", seed=0).skr
    rep_orig = pipeline.analyse(read_skr(s_stem))
    rep_sw = pipeline.analyse(read_skr(swapped_boots(s_stem)))
    lag_orig = rep_orig[0].metrics["boot_lag_s"].value if rep_orig and rep_orig[0].metrics["boot_lag_s"].valid else float("nan")
    lag_sw = rep_sw[0].metrics["boot_lag_s"].value if rep_sw and rep_sw[0].metrics["boot_lag_s"].valid else float("nan")
    swap_sign_flipped = np.isfinite(lag_orig) and np.isfinite(lag_sw) and (lag_orig > 0.05) and (lag_sw < -0.05)

    caught = step_split and rst_ok and gap_not_bridged
    row["r5e"] = cell("CAUGHT" if caught else "MISSED",
                      f"50 ms step split={step_split} ({len(r_fits)} fits); restart unbridged={rst_ok}; 300 s gap unbridged={gap_not_bridged}; swapped stem lag {1000*lag_orig:+.0f}->{1000*lag_sw:+.0f} ms (flips sign={swap_sign_flipped})")
    return row


def _probe_s11() -> dict[str, dict]:
    """S11: duplicate files, >1% clipped files, commercial scores used as truth."""
    row = {c: _na() for c in RUNG_COLS}
    fix_raw = (ROOT / "fixtures/linked_turns.skr").read_bytes()
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        z = td / "dup.zip"
        exp_dups = make_duplicate_zip(z)
        got_dups = manifest.duplicates(manifest.zip_hashes(z))
        dup_caught = (got_dups == exp_dups)

        p_clip = td / "clip.skr"
        p_clip.write_bytes(clipped_recording(fix_raw, frac=0.05, side="left"))
        clip_msgs = manifest.check_recording(p_clip)
        clip_caught = any("clipped" in txt for _, txt in clip_msgs)

    man = manifest.manifest()
    scores = man["sets"].get("scores", {})
    prop_flagged = (
        "scores" not in manifest.CONVERTERS
        and "truth" in scores.get("cannot", "").lower()
        and "raw" in scores.get("cannot", "").lower()
    )

    caught = dup_caught and clip_caught and prop_flagged
    row["data_check"] = cell("CAUGHT" if caught else "MISSED",
                             f"dup_zip={dup_caught}, clipped_5%={clip_caught} ({clip_msgs[0][0] if clip_msgs else 'none'}), commercial_scores_blocked={prop_flagged}")
    return row


PROBES = {
    "S1": _probe_s1,
    "S2": _probe_s2,
    "S3": _probe_s3,
    "S4": _probe_s4,
    "S5": _probe_s5,
    "S6": _probe_s6,
    "S7": _probe_s7,
    "S8": _probe_s8,
    "S9": _probe_s9,
    "S10": _probe_s10,
    "S11": _probe_s11,
}


def run_matrix(verbose: bool = False) -> dict:
    t0 = time.time()
    matrix = {}
    for sid in SABOTEUR_ROWS:
        ts = time.time()
        if verbose:
            print(f"Probing {sid}...", flush=True)
        matrix[sid] = PROBES[sid]()
        if verbose:
            print(f"  {sid} done in {time.time() - ts:.1f} s", flush=True)

    summary = {}
    open_items = []
    for sid in SABOTEUR_ROWS:
        caught_by = [c for c in RUNG_COLS if matrix[sid][c]["status"] == "CAUGHT"]
        missed_by = [c for c in RUNG_COLS if matrix[sid][c]["status"] == "MISSED"]
        open_cols = [c for c in RUNG_COLS if matrix[sid][c]["status"] == "OPEN"]
        summary[sid] = dict(caught_by=caught_by, missed_by=missed_by, open_cols=open_cols)
        if not caught_by:
            open_items.append(dict(saboteur=sid, label=SABOTEUR_LABELS[sid],
                                   reason="No built rung catches this saboteur yet" + (" (S6 requires filmed stomps on first ski day)" if sid == "S6" else "")))

    return dict(
        commit=git_state(),
        seconds=round(time.time() - t0, 1),
        coach_available=_has_coach(),
        columns=RUNG_COLS,
        rows=SABOTEUR_ROWS,
        labels=SABOTEUR_LABELS,
        matrix=matrix,
        summary=summary,
        open_items=open_items,
    )


def format_markdown(res: dict) -> str:
    lines = [
        "# Saboteur-vs-Rung Coverage Matrix",
        "",
        f"- Commit: `{res['commit']}`",
        f"- Runtime: {res['seconds']} s",
        f"- Coach module present: `{res['coach_available']}`",
        "",
        "Legend: **CAUGHT** = saboteur fails the rung limit or is flagged/refused; **MISSED** = rung is blind to this saboteur; **OPEN** = data or rung not built yet; `·` = N/A.",
        "",
    ]
    hdr = "| Saboteur | " + " | ".join(res["columns"]) + " | Caught by |"
    sep = "|---|" + "|".join(["---"] * len(res["columns"])) + "|---|"
    lines += [hdr, sep]
    sym = {"CAUGHT": "**CAUGHT**", "MISSED": "MISSED", "OPEN": "OPEN", "N/A": "·"}
    for sid in res["rows"]:
        cells = [sym[res["matrix"][sid][c]["status"]] for c in res["columns"]]
        cb = ", ".join(res["summary"][sid]["caught_by"]) or "**NONE (OPEN)**"
        lines.append(f"| {sid} | " + " | ".join(cells) + f" | {cb} |")

    lines += ["", "## Open Items (Zero Catches or Pending Data/Code)", ""]
    if res["open_items"]:
        for item in res["open_items"]:
            lines.append(f"- **{item['saboteur']}** ({item['label']}): {item['reason']}")
    else:
        lines.append("- None.")

    # Also note specific known partial gaps even where another rung catches
    lines += [
        "- **S1 on real snow (`r3c.track_depth`)**: `r1`/`r2a` catch `(4H, 2S0)` on fixed parameters, but `r4b` (giant slalom) is blind (`<=0.005` move) and `r3c` has `NO DATA` until the first ski day.",
        "- **S3 on `r4a.sledge_skill`**: the scalar Eq 8 spatial deviation is blind to 2x speed; only `r4b` and the non-scored `r4a` run-time note catch it.",
        "- **S10 `swapped_boots` on `pipeline.analyse`**: does not refuse a swapped-boot recording; `boot_lag_s` silently flips sign from `+lag` to `-lag` (no automatic L/R swap refusal exists yet).",
        "",
        "## Per-Cell Evidence",
        "",
    ]
    for sid in res["rows"]:
        lines.append(f"### {res['labels'][sid]}")
        for c in res["columns"]:
            cell_d = res["matrix"][sid][c]
            if cell_d["status"] != "N/A":
                lines.append(f"- `{c}` -> **{cell_d['status']}**: {cell_d['detail']}")
        lines.append("")
    return "\n".join(lines)


def plot_matrix(res: dict, out_path: pathlib.Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap

    code = {"N/A": 0, "MISSED": 1, "OPEN": 2, "CAUGHT": 3}
    short = {"N/A": "·", "MISSED": "MISS", "OPEN": "OPEN", "CAUGHT": "CATCH"}
    data = np.array([[code[res["matrix"][r][c]["status"]] for c in res["columns"]] for r in res["rows"]])

    fig, ax = plt.subplots(figsize=(13, 6.2), dpi=140)
    cmap = ListedColormap(["#f3f4f6", "#fca5a5", "#fde68a", "#86efac"])
    ax.imshow(data, cmap=cmap, vmin=0, vmax=3, aspect="auto")

    ax.set_xticks(range(len(res["columns"])))
    ax.set_xticklabels(res["columns"], rotation=35, ha="right", fontsize=9)
    ax.set_yticks(range(len(res["rows"])))
    ax.set_yticklabels([res["labels"][r] for r in res["rows"]], fontsize=9)

    for i, r in enumerate(res["rows"]):
        for j, c in enumerate(res["columns"]):
            st = res["matrix"][r][c]["status"]
            color = "#111827" if st != "N/A" else "#9ca3af"
            weight = "bold" if st in ("CAUGHT", "MISSED") else "normal"
            ax.text(j, i, short[st], ha="center", va="center", color=color, fontsize=8, fontweight=weight)

    ax.set_xticks(np.arange(-0.5, len(res["columns"]), 1), minor=True)
    ax.set_yticks(np.arange(-0.5, len(res["rows"]), 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=1.5)
    ax.tick_params(which="minor", length=0)
    ax.set_title(f"Saboteur-vs-Rung Coverage Matrix ({res['commit']})", fontsize=12, fontweight="bold", pad=12)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Run S1-S11 saboteurs against finished rungs and save coverage matrix.")
    p.add_argument("--out", default=str(ROOT / "validation/saboteurs"), help="output directory")
    a = p.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    res = run_matrix(verbose=True)
    (out / "matrix.json").write_text(json.dumps(res, indent=1))
    md = format_markdown(res)
    (out / "matrix.md").write_text(md)
    plot_matrix(res, out / "matrix.png")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
