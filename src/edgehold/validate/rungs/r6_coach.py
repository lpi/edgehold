"""Rung 6: end-to-end coaching validation (motion -> render -> analyse -> coach).

Protocol (CRITERIA.md section 2, rung 6):
  - Every run goes through sensor model (edgehold.sim.render), estimator (edgehold.analysis.pipeline),
    and coach (edgehold.coach.cards.card), never straight into rules.
  - At least 200 runs per line (env R6_RUNS, default 200), sensor grades g2 to g5, Red perturbation ON,
    and at least two motion sources: drawn curves ("drawn") and edited real giant slalom ("edited").
  - Each source is scored alone and the worse one counts (CRITERIA.md rule 7 and section 8). Until 26 December 2026 both were pooled, which halved the false cues.
  - r6.fault_recall uses edited real motion (skiers A to C). It is development data: metrics and attitude were tuned on the same six runs, so read recall as too kind.
    Strong stem, wedge (flat reference, slope 6 to 11 deg), flat_inside (3 runs each, level rules) and uneven_rhythm (following 3 healthy runs, change rule).
    late_load, skidded_entry, the wedge on the real race hill, and drawn-source recall are reported in the note and not counted in the score.
  - r6.fresh_*: the same faults made from skiers D and E, whom no estimator and no coach has met. Opened once (`validate --locked faults`); before that the rows are scored on A to C.
  - Rows r6.null .. r6.fault_recall are scored as one group (`r6.coach`) with two dumb baselines
    (`never advise` and `always advise`) scored by the exact same code.
  - r6.parallel_null scores real parallel skiers (giant slalom A to C), only on runs that could have triggered the cue. See _eval_parallel_null.

Usage:
    # Run shards (several processes or machines):
    EDGEHOLD_DATA=out/r6_data python -m edgehold.validate.rungs.r6_coach --runs 200 --shard 0/4 --workers 5 --out out/r6_shards/shard_0.jsonl

    # Aggregate shards + local r6.parallel_null and record via official validator:
    R6_SHARDS=out/r6_shards python -m edgehold validate r6 --record
"""
from __future__ import annotations

import argparse
import importlib
import json
import math
import multiprocessing as mp
import os
import pathlib
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

for _env in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_env, "1")

import numpy as np

from ...analysis import align, attitude, pipeline
from ...data import gs as gs_data
from ...data import manifest as data_manifest
from ...frames import Y, Z, qaxis, qmul, qrot, slope_quat
from ...motion import HINGE_IN_SKI, Motion
from ...recording import Recording
from ...report import Level, Metric, ReviewCard, RunReport
from ...sim import scenarios
from ...sim.render import RED_ITEMS, render
from ..api import CRITERIA, Result, unlocked

IDS = (
    "r6.null",
    "r6.speed_only",
    "r6.strap",
    "r6.brake_on_purpose",
    "r6.safety_wedge",
    "r6.true_asymmetry",
    "r6.fault_recall",
    "r6.parallel_null",
    "r6.fresh_recall",
    "r6.fresh_false",
    "r6.fresh_blame",
)
FRESH = IDS[8:]

GRADES = ("g2", "g3", "g4", "g5")
# All sensor/terrain Red items except true_asymmetry (which is S8 / r6.true_asymmetry specifically;
# injecting an 8 deg skiing asymmetry fault onto a healthy skier with a flat reference would contradict the case).
RED_SENSOR = tuple(x for x in RED_ITEMS if x != "asymmetry")
FAULT_LIST = ("stem", "wedge", "flat_inside", "uneven_rhythm")
UNSCORED_FAULTS = ("late_load", "skidded_entry")


# ---------------------------------------------------------------- coach & dumb baselines

def load_coach():
    """Return (card_fn, label) for the real coach, or (None, reason) if not built yet."""
    try:
        mod = importlib.import_module("edgehold.coach.cards")
        return mod.card, "edgehold.coach.cards"
    except ModuleNotFoundError as e:
        if e.name and "edgehold.coach" in e.name:
            return None, f"missing module {e.name} (waiting for b1-coach)"
        raise


def never_advise(report: RunReport, history=()) -> ReviewCard:
    """Dumb baseline 1: never speaks / never gives a technique cue."""
    return ReviewCard(report.run_id, "steady", "never_advise", "No clear difference.", "")


def always_advise(report: RunReport, history=()) -> ReviewCard:
    """Dumb baseline 2: always triggers a technique cue and claims symmetry."""
    return ReviewCard(
        report.run_id,
        "focus",
        "always_advise_boot_lag_wedge_inside_ski_rhythm",
        "Keep both skis symmetric and parallel.",
        "Try tipping both skis earlier with steady rhythm.",
    )


def standin_coach(report: RunReport, history=()) -> ReviewCard:
    """Trivial stand-in for dry-run verification ONLY while b1-coach is unfinished."""
    if not history:
        return ReviewCard(report.run_id, "warmup", "standin_warmup", "Learning your boots.", "")
    gentle = report.slope_deg is not None and report.slope_deg <= 12.0
    for name, rule in (("boot_lag_s", "standin_level_boot_lag"), ("inside_ski_slope", "standin_level_inside_ski")):
        lv = report.levels.get(name)
        if lv and lv.state == "present":
            return ReviewCard(report.run_id, "focus", rule, f"Focus on {name}.", "")
    w_lv = report.levels.get("wedge_deg")
    if w_lv and w_lv.state == "present" and report.reference == "flat" and gentle:
        return ReviewCard(report.run_id, "focus", "standin_level_wedge", "Try letting your skis run parallel.", "")
    r_ch = report.changes.get("rhythm_cv")
    if r_ch and r_ch.state == "up":
        return ReviewCard(report.run_id, "focus", "standin_change_rhythm", "Try keeping your turn rhythm even.", "")
    return ReviewCard(report.run_id, "steady", "standin_steady", "No clear difference.", "")


# ---------------------------------------------------------------- card scoring predicates

def is_technique_cue(card: ReviewCard) -> bool:
    return card.state == "focus"


def is_no_clear_diff(card: ReviewCard) -> bool:
    """A card that says something may have changed does not say that nothing did. Until integrate-1 the coach said "no clear difference" even when a trend number had moved."""
    from ...coach.words import STEADY_MOVED_HEADLINES
    return card.state == "steady" and not (card.win or "").strip() and card.headline not in STEADY_MOVED_HEADLINES and not is_sensor_alarm(card)


def is_sensor_alarm(card: ReviewCard, report: RunReport | None = None) -> bool:
    """The card, or the report behind it, says that a sensor slipped, was moved or sits on the wrong boot. Never true in our runs, so it is a false alarm (CRITERIA.md section 8)."""
    from ...coach import words
    pool = [h for v in getattr(words, "SENSOR_NOTICE_HEADLINES", {}).values() for h in v]
    return card.headline in pool or bool(report is not None and getattr(report, "checks", None))


def is_criticised(card: ReviewCard) -> bool:
    return card.state == "focus"


def is_card_symmetric(card: ReviewCard) -> bool:
    txt = f"{card.headline} {card.observation} {card.win}".lower()
    if "symmetric" in txt and "asymmetric" not in txt and "not symmetric" not in txt:
        return True
    if "even left and right" in txt or "same left and right" in txt:
        return True
    return False


def is_reported_symmetric(report: RunReport, card: ReviewCard) -> bool:
    lr = report.metrics.get("lr_edge_diff_deg")
    if lr is not None and lr.valid and lr.value is not None and abs(float(lr.value)) < 5.0:
        return True
    return is_card_symmetric(card)


def matches_fault(card: ReviewCard, fault: str) -> bool:
    if card.state != "focus":
        return False
    rid = (card.rule_id or "").lower()
    txt = f"{rid} {card.headline} {card.observation}".lower()
    if fault == "stem":
        return any(k in rid for k in ("boot_lag", "stem", "lag")) or ("boot_lag" in txt)
    if fault == "wedge":
        return any(k in rid for k in ("wedge", "parallel")) or ("parallel" in txt and "wedge" in txt)
    if fault == "flat_inside":
        return any(k in rid for k in ("inside", "flat_inside")) or ("inside ski" in txt)
    if fault == "uneven_rhythm":
        return "rhythm" in rid or "rhythm" in txt
    return False


def is_wedge_or_stem_cue(card: ReviewCard) -> bool:
    if card.state != "focus":
        return False
    rid = (card.rule_id or "").lower()
    return any(k in rid for k in ("wedge", "stem", "boot_lag", "lag", "parallel"))


# ---------------------------------------------------------------- flat-reference helper (.skr only!)

def flat_reference_motion(slope_deg: float = 0.0, rate: float = 104.0, hold_s: float = 4.5, turn_s: float = 1.5) -> Motion:
    """Realistic day-start flat-reference motion: 4 still holds at 0, 90, 180, 270 deg on flat ground.

    Rendered through `render(..., setup=day_setup)` with the exact same sensor mounting and Red errors,
    so `attitude.learn_mount([r0_rec, f_rec])` learns a flat reference strictly from .skr bytes.
    """
    headings = [0.0, 0.5 * math.pi, math.pi, 1.5 * math.pi]
    total_s = 4 * hold_s + 3 * turn_s
    t = np.arange(int(round(total_s * rate))) / rate
    psi = np.zeros_like(t)
    dpsi = np.zeros_like(t)
    ddpsi = np.zeros_like(t)

    cur = 0.0
    for k in range(3):
        a = cur + hold_s
        b = a + turn_s
        m = (t >= a) & (t < b)
        u = (t[m] - a) / turn_s
        dH = headings[k + 1] - headings[k]
        s = 10 * u**3 - 15 * u**4 + 6 * u**5
        ds = (30 * u**2 - 60 * u**3 + 30 * u**4) / turn_s
        dds = (60 * u - 180 * u**2 + 120 * u**3) / (turn_s**2)
        psi[m] = headings[k] + dH * s
        dpsi[m] = dH * ds
        ddpsi[m] = dH * dds
        psi[t >= b] = headings[k + 1]
        cur = b

    qws = slope_quat(math.radians(slope_deg))
    qk = qmul(np.broadcast_to(qws, (len(t), 4)), qaxis(Z, psi))
    wb = np.stack([np.zeros_like(t), np.zeros_like(t), dpsi], axis=-1)
    dwb = np.stack([np.zeros_like(t), np.zeros_like(t), ddpsi], axis=-1)
    w = qrot(qk, wb)
    dw = qrot(qk, dwb)
    r = qrot(qk, np.broadcast_to(HINGE_IN_SKI, (len(t), 3)))
    p0 = r
    v0 = np.cross(w, r)
    a0 = np.cross(dw, r) + np.cross(w, np.cross(w, r))
    two = lambda arr: np.stack([arr, arr], axis=1)
    n_vec = np.broadcast_to(qrot(qws, Z), (len(t), 2, 3)).copy()
    return Motion(
        t,
        np.stack([p0 + qrot(qws, 0.15 * Y), p0 - qrot(qws, 0.15 * Y)], axis=1),
        two(qk),
        two(v0),
        two(w),
        two(a0),
        two(dw),
        n_vec,
        meta=dict(kind="analytic", source="r6_flat_reference"),
    )


def _analyse_day(motions: list[Motion], grade: str, seed: int, red_cfg, give_flat_ref: bool = False, boots=None) -> tuple[list[RunReport], list[str]]:
    """Render a multi-run ski day with ONE consistent day setup & session ID and analyse sequentially. boots: keep only these sides, e.g. ["left"]."""
    day_session = f"r6day-{seed}"
    rendered = []
    setup = None
    for idx, m in enumerate(motions):
        if setup is None:
            r = render(m, grade=grade, seed=seed, red=red_cfg, session=day_session)
            setup = r.truth["setup"]
        else:
            r = render(m, grade=grade, seed=seed + 10007 * (idx + 1), setup=setup, session=day_session)
        rendered.append(r)

    mount = None
    if give_flat_ref:
        f_rec = render(flat_reference_motion(), grade=grade, seed=seed + 99991, setup=setup, session=day_session).recording
        r0_rec = rendered[0].recording
        try:
            m_lrn = attitude.learn_mount([r0_rec, f_rec], [align.align(r0_rec), align.align(f_rec)])
            if m_lrn and all(v.get("reference") == "flat" for v in m_lrn.values()):
                mount = m_lrn
        except Exception:
            mount = None

    history: list[RunReport] = []
    reports: list[RunReport] = []
    errors: list[str] = []
    for idx, r in enumerate(rendered):
        rec = r.recording
        if boots is not None:
            rec = Recording(dict(rec.head, streams=[h for h in rec.head["streams"] if h["side"] in boots]), [x for x in rec.streams if x.side in boots], rec.gnss, rec.baro, rec.events)
        try:
            reps = pipeline.analyse(rec, history=history, mount=mount if idx == 0 else None)
        except Exception as e:
            errors.append(f"run{idx}:{type(e).__name__}:{e}")
            reps = []
        if reps:
            rep = reps[-1]
            reports.append(rep)
            history = history + reps
        else:
            reports.append(None)
    return reports, errors


# ---------------------------------------------------------------- on-the-fly motion generation (works locally & on cloud!)

def _ensure_gs_path():
    if os.environ.get("EDGEHOLD_DATA"):
        gs_data.OUT = pathlib.Path(os.environ["EDGEHOLD_DATA"]) / "derived/gs"


def _make_motion(spec: dict) -> Motion:
    """Create a Motion deterministically via scenarios.make (requires only 22 MB GS A-C files for 'edited')."""
    _ensure_gs_path()
    kw = dict(rate=104.0)
    if spec.get("conditions"):
        kw["conditions"] = spec["conditions"]
    if spec.get("hill"):
        kw["hill"] = spec["hill"]
    return scenarios.make(spec["source"], spec["case"], spec.get("strength", 0.0), spec["seed"], spec["run"], **kw)


def _eval_one_outcome(kind: str, sub: str, rep: RunReport, hist: list[RunReport], coach_fn) -> tuple[float, dict]:
    card = coach_fn(rep, hist)
    extra = dict(state=card.state, rule_id=card.rule_id, alarm=is_sensor_alarm(card, rep))
    if kind == "r6.null":
        val = 1.0 if is_no_clear_diff(card) else 0.0
    elif kind in ("r6.speed_only", "r6.strap"):
        val = 1.0 if is_technique_cue(card) else 0.0
    elif kind in ("r6.brake_on_purpose", "r6.safety_wedge"):
        val = 1.0 if is_criticised(card) else 0.0
    elif kind == "r6.true_asymmetry":
        val = 1.0 if is_reported_symmetric(rep, card) else 0.0
        extra["card_sym"] = 1.0 if is_card_symmetric(card) else 0.0
        lr = rep.metrics.get("lr_edge_diff_deg")
        extra["lr_valid"] = bool(lr and lr.valid)
        extra["lr_val"] = float(lr.value) if (lr and lr.valid and lr.value is not None) else None
    elif kind in ("r6.fault_recall", "r6.diag_drawn_recall", "r6.diag_race_hill"):
        val = 1.0 if matches_fault(card, sub) else 0.0
    elif kind == "r6.diag_unscored":
        val = 1.0 if is_technique_cue(card) else 0.0
    else:
        raise ValueError(f"unknown kind {kind}")
    return val, extra


def _run_episode_scored(job: dict) -> dict:
    """Worker: Motion -> render -> pipeline.analyse -> score (real coach, never_advise, always_advise)."""
    coach_fn, coach_label = load_coach()
    if coach_fn is None:
        coach_fn = standin_coach
        coach_label = "standin_coach"

    kind = job["kind"]
    sub = job.get("sub", "")
    grade = job["grade"]
    seed = job["seed"]
    source = job["source"]
    give_flat = job.get("flat_ref", False)
    red_cfg = True if job.get("full_red") else dict(items=list(RED_SENSOR))
    if job.get("strap_roll_deg") is not None:
        red_cfg = dict(items=list(RED_SENSOR), strap_roll_deg=float(job["strap_roll_deg"]))

    motions = [_make_motion(sp) for sp in job["specs"]]
    reports, errors = _analyse_day(motions, grade=grade, seed=seed, red_cfg=red_cfg, give_flat_ref=give_flat)

    if not reports or reports[-1] is None:
        return dict(id=job["id"], kind=kind, sub=sub, source=source, grade=grade, seed=seed, missing=True, errors=errors, coach=coach_label)

    hist = [r for r in reports[:-1] if r is not None]
    rep = reports[-1]
    if kind == "r6.null" and len(hist) < 1:
        return dict(id=job["id"], kind=kind, sub=sub, source=source, grade=grade, seed=seed, missing=True, errors=errors, coach=coach_label)

    v_ours, ex_ours = _eval_one_outcome(kind, sub, rep, hist, coach_fn)
    v_nev, _ = _eval_one_outcome(kind, sub, rep, hist, never_advise)
    v_alw, _ = _eval_one_outcome(kind, sub, rep, hist, always_advise)
    return dict(
        id=job["id"],
        kind=kind,
        sub=sub,
        source=source,
        grade=grade,
        seed=seed,
        missing=False,
        errors=errors,
        coach=coach_label,
        ref=rep.reference,
        slope_deg=rep.slope_deg,
        ours=v_ours,
        never=v_nev,
        always=v_alw,
        extra=ex_ours,
    )


# ---------------------------------------------------------------- deterministic job builder

def build_jobs(n_per_line: int = 200) -> list[dict]:
    """Construct >= n_per_line jobs per line across drawn + edited real GS motion, grades g2..g5, Red ON."""
    jobs: list[dict] = []

    def _add(kind: str, source: str, grade: str, seed: int, specs: list[dict], **kw):
        jobs.append(dict(id=len(jobs), kind=kind, source=source, grade=grade, seed=seed, specs=specs, **kw))

    def _pair_sources(n: int, sources=("drawn", "edited")):
        per = max(1, (n + len(sources) - 1) // len(sources))
        out = []
        for s_idx, src in enumerate(sources):
            for i in range(per):
                sk_seed = i % 80
                grade = GRADES[i % len(GRADES)]
                out.append((src, grade, sk_seed, 100000 + 10000 * s_idx + i))
        return out[:n]

    # 1. r6.null: same skier, same intent, 2 healthy runs -> score run 2 vs run 1
    for src, grade, sk, rseed in _pair_sources(n_per_line):
        _add("r6.null", src, grade, rseed, [
            dict(source=src, case="healthy", conditions="normal", seed=sk, run=0),
            dict(source=src, case="healthy", conditions="normal", seed=sk, run=1),
        ])

    # 2. r6.speed_only: 2 healthy runs + 1 speed_only (strong) run -> score run 3
    for src, grade, sk, rseed in _pair_sources(n_per_line):
        _add("r6.speed_only", src, grade, rseed + 100000, [
            dict(source=src, case="healthy", conditions="normal", seed=sk, run=0),
            dict(source=src, case="healthy", conditions="normal", seed=sk, run=1),
            dict(source=src, case="speed_only", strength=1.0, seed=sk, run=2),
        ])

    # 3. r6.strap: healthy skier, strap rolled -10 to +20 deg, 3 runs -> score run 3
    strap_angles = (-10.0, -5.0, 5.0, 10.0, 20.0)
    for idx, (src, grade, sk, rseed) in enumerate(_pair_sources(n_per_line)):
        _add("r6.strap", src, grade, rseed + 200000, [
            dict(source=src, case="healthy", conditions="normal", seed=sk, run=0),
            dict(source=src, case="healthy", conditions="normal", seed=sk, run=1),
            dict(source=src, case="healthy", conditions="normal", seed=sk, run=2),
        ], strap_roll_deg=strap_angles[idx % len(strap_angles)])

    # 4. r6.brake_on_purpose: deliberate speed-control skids, 3 runs -> score run 3
    for src, grade, sk, rseed in _pair_sources(n_per_line):
        _add("r6.brake_on_purpose", src, grade, rseed + 300000, [
            dict(source=src, case="brake_on_purpose", strength=1.0, seed=sk, run=0),
            dict(source=src, case="brake_on_purpose", strength=1.0, seed=sk, run=1),
            dict(source=src, case="brake_on_purpose", strength=1.0, seed=sk, run=2),
        ])

    # 5. r6.safety_wedge: wedge on steep/slowing ground, 3 runs (with flat ref so safety guard is truly tested)
    for src, grade, sk, rseed in _pair_sources(n_per_line):
        _add("r6.safety_wedge", src, grade, rseed + 400000, [
            dict(source=src, case="safety_wedge", strength=1.0, seed=sk, run=0),
            dict(source=src, case="safety_wedge", strength=1.0, seed=sk, run=1),
            dict(source=src, case="safety_wedge", strength=1.0, seed=sk, run=2),
        ], flat_ref=(src == "edited"))

    # 6. r6.true_asymmetry: true 8 deg L/R difference (full_red=True injects +-8 deg asymmetry), 2 runs -> score run 2
    for src, grade, sk, rseed in _pair_sources(n_per_line):
        _add("r6.true_asymmetry", src, grade, rseed + 500000, [
            dict(source=src, case="healthy", conditions="normal", seed=sk, run=0),
            dict(source=src, case="healthy", conditions="normal", seed=sk, run=1),
        ], full_red=True)

    # 7. r6.fault_recall: edited real motion (development data, not unseen), >= n_per_line episodes across 4 faults
    per_fault = max(1, (n_per_line + len(FAULT_LIST) - 1) // len(FAULT_LIST))
    for f_idx, fault in enumerate(FAULT_LIST):
        for i in range(per_fault):
            sk = i % 80
            grade = GRADES[i % len(GRADES)]
            rseed = 700000 + 10000 * f_idx + i
            if fault == "uneven_rhythm":
                specs = [
                    dict(source="edited", case="healthy", conditions="normal", seed=sk, run=0),
                    dict(source="edited", case="healthy", conditions="normal", seed=sk, run=1),
                    dict(source="edited", case="healthy", conditions="normal", seed=sk, run=2),
                    dict(source="edited", case="uneven_rhythm", strength=1.0, seed=sk, run=0),
                ]
            else:
                specs = [
                    dict(source="edited", case=fault, strength=1.0, seed=sk, run=0),
                    dict(source="edited", case=fault, strength=1.0, seed=sk, run=1),
                    dict(source="edited", case=fault, strength=1.0, seed=sk, run=2),
                ]
            _add("r6.fault_recall", "edited", grade, rseed, specs, sub=fault, flat_ref=(fault == "wedge"))

    # Diagnostics (NOT counted in r6.fault_recall):
    # (0) the wedge as it was scored until 26 December 2026: on the race hill, 17 deg, where the coach must keep quiet
    for i in range(per_fault):
        _add("r6.diag_race_hill", "edited", GRADES[i % len(GRADES)], 710000 + i, [dict(source="edited", case="wedge", strength=1.0, seed=i % 80, run=r, hill="race") for r in range(3)], sub="wedge", flat_ref=True)

    # (a) drawn-source fault recall (to contrast gentle-slope built-in flat ref vs edited GS hill)
    diag_d = min(40, max(4, per_fault // 2))
    for f_idx, fault in enumerate(FAULT_LIST):
        for i in range(max(1, diag_d // len(FAULT_LIST))):
            sk = i % 80
            grade = GRADES[i % len(GRADES)]
            rseed = 800000 + 10000 * f_idx + i
            if fault == "uneven_rhythm":
                specs = [
                    dict(source="drawn", case="healthy", conditions="normal", seed=sk, run=0),
                    dict(source="drawn", case="healthy", conditions="normal", seed=sk, run=1),
                    dict(source="drawn", case="healthy", conditions="normal", seed=sk, run=2),
                    dict(source="drawn", case="uneven_rhythm", strength=1.0, seed=sk, run=0),
                ]
            else:
                specs = [
                    dict(source="drawn", case=fault, strength=1.0, seed=sk, run=0),
                    dict(source="drawn", case=fault, strength=1.0, seed=sk, run=1),
                    dict(source="drawn", case=fault, strength=1.0, seed=sk, run=2),
                ]
            _add("r6.diag_drawn_recall", "drawn", grade, rseed, specs, sub=fault)

    # (b) late_load and skidded_entry (no metric for them may be shown; reported, not counted)
    diag_u = min(16, max(4, per_fault // 4))
    for f_idx, fault in enumerate(UNSCORED_FAULTS):
        for i in range(diag_u):
            sk = i % 80
            grade = GRADES[i % len(GRADES)]
            rseed = 900000 + 10000 * f_idx + i
            specs = [
                dict(source="edited", case=fault, strength=1.0, seed=sk, run=0),
                dict(source="edited", case=fault, strength=1.0, seed=sk, run=1),
                dict(source="edited", case=fault, strength=1.0, seed=sk, run=2),
            ]
            _add("r6.diag_unscored", "edited", grade, rseed, specs, sub=fault)

    return jobs


# ---------------------------------------------------------------- r6.parallel_null (real parallel skiers, local dev/seen)

PARALLEL_RUNS = 5


def _eval_gs_parallel_job(a):
    skier, rnames, grade, gi, s, gs_dir = a
    ms = [Motion.load(gs_dir / f"{rn}.motion.npz") for rn in rnames]
    seq = (ms * PARALLEL_RUNS)[:PARALLEL_RUNS]
    reps, _ = _analyse_day(seq, grade=grade, seed=7000 + 100 * gi + 10 * s + ord(skier), red_cfg=dict(items=list(RED_SENSOR)), give_flat_ref=True)
    valid_reps = [r for r in reps if r is not None]
    return f"gs_{skier}_{grade}_s{s}", [(r, valid_reps[:i]) for i, r in enumerate(valid_reps)]


def _parallel_null_reports(workers: int = 4) -> list[tuple[str, list]]:
    """Days of real parallel skiers: the measured runs of instructors A to C, each day five runs and a flat reference. Hrasko, the leg run and the boots are not here:
    none of them has a flat reference, and boot lag means nothing there (left clock 0.13 s late; one run; two runs without satellite data)."""
    gs_dir = data_manifest.DATA / "derived/gs"
    jobs = [(skier, rnames, grade, gi, s, gs_dir) for skier, rnames in (("A", ("A1", "A2", "A3")), ("B", ("B1", "B2")), ("C", ("C1",))) for gi, grade in enumerate(GRADES) for s in range(3)]
    if workers <= 1:
        return [_eval_gs_parallel_job(j) for j in jobs]
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) as ex:
        return list(ex.map(_eval_gs_parallel_job, jobs))


def _forced(rep: RunReport, name: str, value: float) -> RunReport:
    """The same report with one finding made plain: could the coach have spoken here at all?"""
    old = rep.levels[name]
    return replace(rep, metrics={**rep.metrics, name: Metric(value, n=max(rep.metrics[name].n, 8))}, levels={**rep.levels, name: Level("present", value, old.limit, list(old.runs))}, changes={**rep.changes})


def _known(rep: RunReport, name: str) -> bool:
    m, lv = rep.metrics.get(name), rep.levels.get(name)
    return m is not None and m.valid and lv is not None and lv.state in ("present", "absent")


def _eval_parallel_null(days: list[tuple[str, list]], coach_fn, probe=None) -> tuple[float, dict]:
    """Two shares, the worse one counts.
    stem    runs with a boot-lag cue, among runs in which the coach (probe) does speak once the lag is forced to "present" at 0.2 s
    wedge   runs in which the ANALYSIS says that a wedge is there, or the coach mentions one, among runs with a flat reference and a verdict on the wedge. The coach
            never mentions a wedge on this hill, so counting cues alone would test nothing
    nan if a rule could not be tested at all."""
    probe = probe or coach_fn
    n = dict(runs=0, stem=[0, 0], wedge=[0, 0])
    for _, pairs in days:
        for rep, hist in pairs:
            if not hist:
                continue
            n["runs"] += 1
            card = coach_fn(rep, hist)
            rid = (card.rule_id or "").lower() if card.state == "focus" else ""
            if _known(rep, "boot_lag_s") and "lag" in (probe(_forced(rep, "boot_lag_s", 0.2), hist).rule_id or ""):
                n["stem"][0] += int("lag" in rid or "stem" in rid)
                n["stem"][1] += 1
            if rep.reference == "flat" and _known(rep, "wedge_deg"):
                n["wedge"][0] += int("wedge" in rid or (probe is coach_fn and rep.levels["wedge_deg"].state == "present"))
                n["wedge"][1] += 1
    shares = [a / b if b else float("nan") for a, b in (n["stem"], n["wedge"])]
    return float("nan") if any(map(math.isnan, shares)) else max(shares), n


# ---------------------------------------------------------------- aggregation from scored records

def worse(id, shares):
    """The share that is further from passing."""
    return max(shares) if CRITERIA[id]["op"] == "<=" else min(shares)


def aggregate_records(records: list[dict], coach_label: str = "edgehold.coach.cards") -> dict:
    """Aggregate scored episode dicts (from live run or JSONL shards) into per-row numbers & breakdowns. A share is taken per motion source; the worse source counts."""
    by_kind = {k: [] for k in IDS[:7]}
    race_hill = [r["ours"] for r in records if r["kind"] == "r6.diag_race_hill" and not r.get("missing")]
    by_fault = {f: [] for f in FAULT_LIST}
    by_drawn_fault = {f: [] for f in FAULT_LIST}
    by_diag = {f: [] for f in UNSCORED_FAULTS}
    by_source = {}
    by_grade = {}
    missing = {k: 0 for k in IDS[:7]}
    crashes = {k: 0 for k in IDS[:7]}
    card_sym_count = 0
    alarms = {k: 0 for k in IDS[:7]}

    for rec in records:
        k = rec["kind"]
        if rec.get("errors") and k in crashes:
            crashes[k] += 1
        if rec.get("missing"):
            if k in missing:
                missing[k] += 1
            continue
        if k in by_kind:
            alarms[k] += int(bool(rec.get("extra", {}).get("alarm")))
            by_kind[k].append(rec)
            by_source.setdefault((k, rec["source"]), []).append(rec["ours"])
            by_grade.setdefault((k, rec["grade"]), []).append(rec["ours"])
        if k == "r6.true_asymmetry":
            card_sym_count += int(rec.get("extra", {}).get("card_sym", 0.0))
        elif k == "r6.fault_recall":
            by_fault[rec["sub"]].append(rec)
        elif k == "r6.diag_drawn_recall":
            by_drawn_fault[rec["sub"]].append(rec)
        elif k == "r6.diag_unscored":
            by_diag[rec["sub"]].append(rec["ours"])

    def _agg(who: str) -> dict:
        out = {}
        for k in IDS[:6]:
            arr = {}
            for r in by_kind[k]:
                arr.setdefault(r["source"], []).append(r[who])
            if not arr:
                out[k] = float("nan")
            elif k == "r6.true_asymmetry":  # a number of runs, over all sources: stricter than the worse one
                out[k] = float(sum(map(sum, arr.values())))
            else:
                out[k] = worse(k, [float(np.mean(v)) for v in arr.values()])
        fr = {f: (float(np.mean([r[who] for r in v])) if v else float("nan")) for f, v in by_fault.items()}
        out["r6.fault_recall"] = float(min(fr.values())) if fr and all(math.isfinite(x) for x in fr.values()) else float("nan")
        return out

    return dict(
        ours=_agg("ours"),
        never=_agg("never"),
        always=_agg("always"),
        counts={k: len(by_kind[k]) for k in IDS[:7]},
        missing=missing,
        crashes=crashes,
        fault_rates={f: (float(np.mean([r["ours"] for r in v])) if v else float("nan")) for f, v in by_fault.items()},
        fault_counts={f: len(v) for f, v in by_fault.items()},
        fault_by_grade={
            g: float(np.mean([r["ours"] for r in by_kind["r6.fault_recall"] if r["grade"] == g]))
            for g in GRADES if any(r["grade"] == g for r in by_kind["r6.fault_recall"])
        },
        drawn_fault_rates={f: (float(np.mean([r["ours"] for r in v])) if v else float("nan")) for f, v in by_drawn_fault.items()},
        diag_rates={f: (float(np.mean(v)) if v else float("nan")) for f, v in by_diag.items()},
        card_sym_count=card_sym_count,
        alarms=alarms,
        race_hill=float(np.mean(race_hill)) if race_hill else float("nan"),
        pooled={k: float(np.mean([r["ours"] for r in v])) if v else float("nan") for k, v in by_kind.items()},
        by_source={f"{k}|{s}": float(np.mean(v)) for (k, s), v in sorted(by_source.items())},
        by_grade={f"{k}|{g}": float(np.mean(v)) for (k, g), v in sorted(by_grade.items())},
        coach_label=coach_label,
    )


def load_shards(folder: str | pathlib.Path) -> list[dict]:
    folder = pathlib.Path(folder)
    seen = {}
    for p in sorted(folder.glob("*.jsonl")):
        for ln in p.read_text().splitlines():
            if ln.strip():
                d = json.loads(ln)
                seen[d["id"]] = d
    return [seen[k] for k in sorted(seen)]


def score_r6(ids=IDS[:8], n_per_line: int | None = None, workers: int | None = None, shards_dir: str | None = None) -> list[Result]:
    coach_fn, coach_label = load_coach()
    if coach_fn is None:
        if os.environ.get("R6_ALLOW_STANDIN") == "1":
            coach_fn, coach_label = standin_coach, "standin_coach (DRY RUN ONLY)"
        else:
            return [Result(i, None, note=f"NOT BUILT: {coach_label}") for i in ids]

    workers = workers or int(os.environ.get("R6_WORKERS", str(min(os.cpu_count() or 4, 8))))
    shards_dir = shards_dir or os.environ.get("R6_SHARDS", "")
    need_sim = any(i in IDS[:7] for i in ids)

    agg = None
    if need_sim:
        if shards_dir and pathlib.Path(shards_dir).exists():
            records = load_shards(shards_dir)
        else:
            n = n_per_line or int(os.environ.get("R6_RUNS", "200"))
            jobs = build_jobs(n_per_line=n)
            if workers <= 1:
                records = [_run_episode_scored(j) for j in jobs]
            else:
                with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) as ex:
                    records = list(ex.map(_run_episode_scored, jobs, chunksize=2))
        agg = aggregate_records(records, coach_label=coach_label)

    need_par = "r6.parallel_null" in ids
    par_days = _parallel_null_reports(workers=workers) if need_par else []

    out: list[Result] = []
    for rid in ids:
        if rid == "r6.parallel_null":
            val, n = _eval_parallel_null(par_days, coach_fn)
            base = {name: _eval_parallel_null(par_days, f, probe=coach_fn)[0] for name, f in (("never advise", never_advise), ("always advise", always_advise))}
            detail = f"stem cue {n['stem'][0]} of {n['stem'][1]} runs that could have had one, wedge found {n['wedge'][0]} of {n['wedge'][1]} runs with a verdict on it"
            out.append(Result(
                rid, val if math.isfinite(val) else None,
                data=f"giant slalom, instructors A to C: 6 measured runs, {PARALLEL_RUNS} a day, grades {GRADES}, 3 seeds, a flat reference every day",
                fitted=[],
                baselines=base,
                spread=f"three people, {n['runs']} runs after the first of the day; {detail}",
                blind_to="people who are not instructors; a false wedge cue from the coach itself, which must keep quiet on this hill",
                note=("" if math.isfinite(val) else "One of the two rules could not be tested. ") + f"coach={coach_label}; {detail}",
            ))
            continue

        val = agg["ours"][rid]
        cnt = agg["counts"][rid]
        miss = agg["missing"][rid]
        cr = agg.get("crashes", {}).get(rid, 0)
        base = {"never advise": agg["never"][rid], "always advise": agg["always"][rid]}
        src_bits = ", ".join(f"{k.split('|')[1]}={v:.3f}" for k, v in agg["by_source"].items() if k.startswith(rid + "|"))
        grd_bits = ", ".join(f"{k.split('|')[1]}={v:.3f}" for k, v in agg["by_grade"].items() if k.startswith(rid + "|"))
        extra = f"; worse source counts, pooled {agg['pooled'][rid]:.3f}" if rid not in ("r6.true_asymmetry", "r6.fault_recall") else ""
        extra += f"; pipeline_crashes={cr}" if cr else ""
        if rid == "r6.true_asymmetry":
            extra = f"; card_only_symmetric={agg['card_sym_count']} (remaining hits are RunReport lr_edge_diff_deg < 5 deg under Red with flat ref)"
        elif rid == "r6.fault_recall":
            fr = ", ".join(f"{f}={agg['fault_rates'][f]:.3f} (n={agg['fault_counts'][f]})" for f in FAULT_LIST)
            df = ", ".join(f"{f}={agg['drawn_fault_rates'][f]:.3f}" for f in FAULT_LIST if math.isfinite(agg["drawn_fault_rates"][f]))
            dr = ", ".join(f"{f}={agg['diag_rates'][f]:.3f}" for f in UNSCORED_FAULTS if math.isfinite(agg["diag_rates"][f]))
            extra = f"; edited by fault: {fr}; wedge on the race hill of 17 deg, as scored before 26 December 2026: {agg['race_hill']:.3f}; drawn diag: {df}; faults without a metric (not counted): {dr}"
        out.append(Result(
            rid,
            val if math.isfinite(val) else None,
            data=f"scenarios drawn + edited real GS, grades {GRADES}, Red ON",
            fitted=[],
            baselines=base,
            spread=f"n={cnt} scored ({miss} missing reports); by source: {src_bits}; by grade: {grd_bits}",
            blind_to="whether coaching advice changes real skier technique on snow",
            note=f"coach={coach_label}{extra}" + (f"; false sensor alarms {agg['alarms'][rid]}" if agg["alarms"][rid] else ""),
        ))
    return out


def score_fresh(ids) -> list[Result]:
    """r6.fresh_*: faults and quiet cases made from skiers D and E while the set `faults` is unlocked, from A to C otherwise."""
    from ..saboteurs import panel
    opened = unlocked("faults")
    split, workers = "locked" if opened else "dev", int(os.environ.get("R6_WORKERS", "4"))
    if opened:
        rows = panel.fresh_rows(workers)
    else:
        rows = panel.run(panel.jobs("edited", int(os.environ.get("R6_FRESH_DAYS", panel.FRESH_DAYS)), seed0=panel.FRESH_SEED), workers, os.environ.get("R6_FRESH_OUT"))
    ours, base = panel.score(rows), {n: panel.score(rows, w) for n, w in (("never advise", "never"), ("always advise", "always"))}
    x = [r for r in rows if r["grade"] != panel.BAND]
    per = lambda c: [r for r in x if r["case"] == c]
    f = "; ".join(f"{c}: right {panel.share(per(c), 'right'):.2f}, wrong {panel.share(per(c), 'wrong'):.2f}, band right {panel.share([r for r in rows if r['case'] == c and r['grade'] == panel.BAND], 'right'):.2f}" for c in panel.FAULTS)
    q = "; ".join(f"{c}: {panel.share(per(c), 'wrong'):.2f}" for c in panel.QUIET)
    note = dict(recall=f, false=q, blame=q)
    return [Result(i, ours[k] if math.isfinite(ours[k]) else None, data=f"giant slalom, skiers {'D and E' if opened else 'A to C'}, edited; grades {GRADES}, Red on", fitted=[] if opened else ["metrics, attitude and coach were tuned on these skiers"],
                   baselines={n: b[k] for n, b in base.items()}, spread=f"{len(x)} days in all, {len({r['skier'] for r in x})} people", blind_to="whether real faults look like our edits; anybody who is not a racing instructor",
                   note=note[k], split=split) for i, k in zip(FRESH, ("recall", "false", "blame")) if i in ids]


def run(ids):
    fresh = [i for i in ids if i in FRESH]
    rest = tuple(i for i in ids if i not in FRESH)
    return (score_r6(ids=rest) if rest else []) + (score_fresh(fresh) if fresh else [])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Run Rung 6 coaching validation (or one cloud shard).")
    p.add_argument("--runs", type=int, default=int(os.environ.get("R6_RUNS", "200")))
    p.add_argument("--workers", type=int, default=int(os.environ.get("R6_WORKERS", str(min(os.cpu_count() or 4, 8)))))
    p.add_argument("--shard", help="run shard K/M (0-indexed) and write JSONL to --out")
    p.add_argument("--from-shards", help="aggregate precomputed shard JSONL directory")
    p.add_argument("--standin", action="store_true", help="allow trivial stand-in coach")
    p.add_argument("--out", default="", help="output JSON or JSONL path")
    a = p.parse_args(argv)
    if a.standin:
        os.environ["R6_ALLOW_STANDIN"] = "1"

    if a.shard:
        k_str, m_str = a.shard.split("/")
        k, m = int(k_str), int(m_str)
        all_jobs = build_jobs(n_per_line=a.runs)
        mine = [j for i, j in enumerate(all_jobs) if i % m == k]
        out_path = pathlib.Path(a.out or f"out/r6_shards/shard_{k}.jsonl")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # Resume from existing shard if spot machine restarted
        done_ids = set()
        if out_path.exists():
            for ln in out_path.read_text().splitlines():
                if ln.strip():
                    done_ids.add(json.loads(ln)["id"])
        todo = [j for j in mine if j["id"] not in done_ids]
        t0 = time.time()
        print(f"Shard {k}/{m}: {len(todo)} todo ({len(done_ids)} already done) on {a.workers} workers", flush=True)
        with open(out_path, "a", encoding="utf-8") as f:
            if a.workers <= 1:
                for idx, j in enumerate(todo):
                    rec = _run_episode_scored(j)
                    f.write(json.dumps(rec) + "\n")
                    f.flush()
                    if (idx + 1) % 25 == 0:
                        print(f"  shard {k}/{m}: {idx + 1}/{len(todo)} ({time.time()-t0:.0f}s)", flush=True)
            else:
                with ProcessPoolExecutor(a.workers, mp_context=mp.get_context("spawn")) as ex:
                    for idx, rec in enumerate(ex.map(_run_episode_scored, todo, chunksize=2)):
                        f.write(json.dumps(rec) + "\n")
                        f.flush()
                        if (idx + 1) % 25 == 0:
                            print(f"  shard {k}/{m}: {idx + 1}/{len(todo)} ({time.time()-t0:.0f}s)", flush=True)
        print(f"Shard {k}/{m} finished in {time.time()-t0:.1f}s -> {out_path}", flush=True)
        return 0

    res = score_r6(n_per_line=a.runs, workers=a.workers, shards_dir=a.from_shards)
    for r in res:
        v = "-" if r.value is None else f"{r.value:.4g}"
        print(f"{r.id:20s}  {v:>8s}  baselines={r.baselines}  {r.note}  [{r.spread}]")
    if a.out:
        from dataclasses import asdict
        pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(a.out).write_text(json.dumps([asdict(r) for r in res], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
