"""Coaching decision rules: turn a RunReport and history into at most one calm focus, or silence.

Follows SPEC.md section 8 and report.py metric policies strictly:
- Uses only metrics marked `use == "technique"` in report.METRICS whose `policy != "research"` and `Metric.valid` is True.
- Context metrics (edge travel, speed, turn count, turn duration, turn radius) are never a cue and never a win.
- Focus priority: wedge (flat reference, every run behind the cue on easy ground at steady gentle speed)
  -> rhythm (change vs own earlier runs, held back while braking or on steep >24 deg ground)
  -> levels seen in 3 comparable runs (boot lag, inside ski; held back while braking or when slope/speed unknown)
  -> steady.
- Sensor integrity flags from metrics/attitude (check left/right, slipped sensor, changed mounting) pause advice with one calm sentence.
- No gyro (`report.gyro is False`): never give a rhythm cue or win; turn count/rhythm are unreliable on slow or wedge turns.
- numpy and Python standard library only.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np

from ..analysis import metrics as M
from ..report import METRICS, Change, Level, Metric, RunReport

# Thresholds (all documented with status measured/derived/guessed in docs/coaching.md)
MIN_CLEAN_TURNS = 4  # derived from pipeline.MIN_TURNS_RUN
MAX_EXCLUDED_FRAC_FOR_FEW = 0.60  # guessed: if >60% turns excluded and <6 clean remain, pause coaching
FEW_CLEAN_WHEN_MOSTLY_EXCLUDED = 6  # guessed
MIN_RECEIVED_FOR_ANALYSIS = 0.50  # guessed: below half coverage with no valid technique metrics -> not_enough
WAITING_RECEIVED_MAX = 0.85  # guessed: syncing threshold when report signals partial arrival

EASY_SLOPE_MAX_DEG = 13.0  # guessed: green/easy slope (~12 deg) plus ~1 deg GNSS altitude margin
GENTLE_SPEED_MAX_MPS = 8.0  # guessed: ~29 km/h gentle beginner/cruising speed ceiling
STEEP_SLOPE_DEG = 24.0  # guessed: black-run steepness (~45% grade), above normal blue/red groomers (8-22 deg)

FALLING_SPEED_DROP_MPS = 1.2  # guessed: fitted end-to-end speed drop over clean turns (above ~0.5 m/s GNSS median error)
FALLING_SPEED_FRAC = 0.15  # guessed: at least 15% slowdown along the run
FALLING_SPEED_ABS_MPS = 2.0  # guessed: large absolute slowdown counts at any speed
MIN_SPEED_TREND_TURNS = 4  # guessed: fewest turns with valid speed to fit a speed trend

MIN_WIN_RUNS = 2  # SPEC section 8: a win needs >= 2 earlier comparable runs
WIN_CLOSE_TO_ZERO_LAG_S = 0.005  # 5 ms band around zero for "close to 0 ms"
WIN_CLOSE_TO_ZERO_WEDGE_DEG = 0.5  # 0.5 deg band around zero for "close to 0 deg"

# Sensible physical bounds to reject corrupted/extreme values without crashing
_METRIC_BOUNDS: dict[str, tuple[float, float]] = {
    "turn_count": (0.0, 100000.0),
    "turn_duration_s": (0.05, 120.0),
    "edge_travel_deg": (0.0, 180.0),
    "speed_mps": (0.0, 100.0),
    "turn_radius_m": (0.5, 5000.0),
    "rhythm_cv": (0.0, 10.0),
    "boot_lag_s": (-10.0, 10.0),
    "inside_ski_slope": (-10.0, 10.0),
    "wedge_deg": (-90.0, 90.0),
    "lr_edge_diff_deg": (-90.0, 90.0),
}

# Eligible technique metrics for coaching, derived directly from report.METRICS
TECHNIQUE_POLICIES = {
    name: policy
    for name, (_, _, policy, use) in METRICS.items()
    if use == "technique" and policy != "research"
}


@dataclass(frozen=True)
class Win:
    """One verified technique improvement against >= 2 earlier comparable runs."""

    metric: str
    value: float
    baseline: float
    delta: float
    runs: int


@dataclass(frozen=True)
class Decision:
    """Result of evaluating a RunReport against the skier's own earlier runs."""

    state: str  # "focus", "steady", "warmup", "waiting", "not_enough"
    rule_id: str  # "wedge", "rhythm", "boot_lag", "inside_ski", "steady", "warmup", "waiting", "not_enough"
    metric: str | None = None
    value: float | None = None
    baseline: float | None = None
    runs_used: int = 0
    win: Win | None = None
    focus_turn: int | None = None
    trace_mode: str = "none"
    reason: str = ""
    compared_same: bool = False  # True when at least one number could be compared with earlier runs and none of them moved
    moved: bool = False  # True when a 3-run level metric moved in the fault direction and can lead to a cue
    safety_held: bool = False  # True when steep ground, falling speed, or unknown slope/speed held back a cue
    safety_reason: str = ""  # "braking" (steep/slowing) or "unknown_context" (slope/speed unknown)
    missing_context: str = ""  # "both", "slope", "speed", or ""
    sensor_notice: str = ""  # "check_lr", "slipped", "mount_changed", or ""
    sensor_notice_text: str = ""  # optional calm sentence from b2-metrics RunReport.checks
    tilt_withheld: bool = False  # True on gyro runs when edge_travel_deg is withheld (e.g. skidded/uncertain axis)


def _is_finite_num(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


def _in_bounds(x: object, lo: float, hi: float) -> bool:
    if not _is_finite_num(x):
        return False
    v = float(x)
    return lo <= v <= hi


def _finite_metric(report: RunReport, name: str) -> Metric | None:
    metrics = report.metrics if isinstance(report.metrics, dict) else {}
    m = metrics.get(name)
    if m is None or not getattr(m, "valid", False):
        return None
    if not _is_finite_num(m.value):
        return None
    bounds = _METRIC_BOUNDS.get(name)
    if bounds is not None and not _in_bounds(m.value, bounds[0], bounds[1]):
        return None
    return m


def eligible_technique(report: RunReport, name: str) -> Metric | None:
    """Return Metric iff `name` is an eligible non-research technique metric with valid finite value."""
    policy = TECHNIQUE_POLICIES.get(name)
    if policy is None:
        return None
    if policy == "flat" and report.reference != "flat":
        return None
    return _finite_metric(report, name)


def _clean_turns(report: RunReport) -> list:
    return [t for t in (report.turns or ()) if not getattr(t, "excluded", "")]


def display_turn_count(report: RunReport) -> int:
    """Single turn count shared across observation, footer, and UI: prefers metrics['turn_count'] when valid."""
    m = _finite_metric(report, "turn_count")
    if m is not None:
        return max(0, int(round(float(m.value))))
    clean = _clean_turns(report)
    if report.turns:
        return len(clean)
    return 0


def _clean_turn_count(report: RunReport) -> int:
    clean = _clean_turns(report)
    if report.turns:
        return len(clean)
    return display_turn_count(report)


def _sensor_notice(report: RunReport) -> tuple[str, str]:
    """Detect sensor-integrity flags from b2-metrics/b2-attitude: (code, optional_text).

    Codes returned: "", "check_lr", "slipped", or "mount_changed".
    """
    # 0. b2-metrics RunReport.checks: list of Check(code, side, t, text) or dict equivalents
    checks = getattr(report, "checks", None) or ()
    code_map = {
        "left_right": "check_lr",
        "check_lr": "check_lr",
        "swapped": "check_lr",
        "slipped": "slipped",
        "slip": "slipped",
        "moved": "mount_changed",
        "mount_changed": "mount_changed",
    }
    found_checks: list[tuple[str, str]] = []
    for chk in checks:
        c_code = chk.get("code", "") if isinstance(chk, dict) else getattr(chk, "code", "")
        c_text = chk.get("text", "") if isinstance(chk, dict) else getattr(chk, "text", "")
        mapped = code_map.get(str(c_code).lower(), "")
        if mapped:
            found_checks.append((mapped, str(c_text or "").strip()))
    for prio in ("check_lr", "slipped", "mount_changed"):
        for mapped, c_text in found_checks:
            if mapped == prio:
                return mapped, c_text

    # 1. Structured flags/warnings attribute if provided
    for attr in ("flags", "warnings", "alerts"):
        raw = getattr(report, attr, None)
        if raw:
            items = raw.keys() if isinstance(raw, dict) else raw
            low_items = {str(x).lower() for x in items if x}
            if any(k in low_items for k in ("check_lr", "check_left_right", "left_right", "swapped", "swapped_boots", "left_right_swapped")):
                return "check_lr", ""
            if any(k in low_items for k in ("slip", "slipped", "sensor_slip", "sensor_slipped")):
                return "slipped", ""
            if any(k in low_items for k in ("moved", "mount_changed", "mounting_changed", "mount_moved", "shifted_mount")):
                return "mount_changed", ""

    # 2. Structured mount metadata per boot (b2-attitude / b2-metrics)
    mount = getattr(report, "mount", None)
    if isinstance(mount, dict):
        for info in mount.values():
            if not isinstance(info, dict):
                continue
            if info.get("swapped") or info.get("check_left_right"):
                return "check_lr", ""
            if info.get("slipped") or (info.get("slipped_at") is not None and _is_finite_num(info.get("slipped_at"))) or (info.get("slip_t") is not None and _is_finite_num(info.get("slip_t"))):
                return "slipped", ""
            if info.get("moved") or info.get("mount_changed"):
                return "mount_changed", ""

    # 3. Plain-text notes and withheld metric reasons from pipeline/metrics
    texts: list[str] = [str(n).lower() for n in (report.notes or ()) if n is not None]
    metrics = report.metrics if isinstance(report.metrics, dict) else {}
    for name in ("boot_lag_s", "inside_ski_slope", "edge_travel_deg", "wedge_deg"):
        m = metrics.get(name)
        if m is not None and not getattr(m, "valid", True) and getattr(m, "reason", ""):
            texts.append(str(m.reason).lower())
    blob = " | ".join(texts)

    if (
        "check left and right" in blob
        or "swapped boot" in blob
        or "boots may be swapped" in blob
        or "sensors may be swapped" in blob
        or ("left and right" in blob and any(w in blob for w in ("swap", "check", "opposite")))
    ):
        return "check_lr", ""
    if (
        "sensor slipped" in blob
        or "boot sensor slipped" in blob
        or "slipped during" in blob
        or "slipped mid-run" in blob
        or "sensor shifted during" in blob
        or "sensor moved during" in blob
        or ("slipped" in blob and any(w in blob for w in ("sensor", "boot", "strap", "band", "mount")))
    ):
        return "slipped", ""
    if (
        "mount_changed" in blob
        or "mounting changed" in blob
        or "sensor mounting changed" in blob
        or "clipped on again" in blob
        or "re-clipped" in blob
        or "reclipped" in blob
        or "carried mounting" in blob
        or "mount shifted" in blob
    ):
        return "mount_changed", ""
    return "", ""


def _is_waiting(report: RunReport, waiting: bool) -> bool:
    if waiting:
        return True
    if not _is_finite_num(report.received):
        return False
    rec = float(report.received)
    if rec >= WAITING_RECEIVED_MAX:
        return False
    notes_lower = " ".join(str(n) for n in (report.notes or ()) if n is not None).lower()
    if "sync" in notes_lower or "waiting" in notes_lower or "arriving" in notes_lower:
        return True
    metrics = report.metrics if isinstance(report.metrics, dict) else {}
    if rec > 0.0 and len(report.turns or ()) == 0 and not any(getattr(m, "valid", False) for m in metrics.values()):
        return True
    return False


def _speed_falling(report: RunReport) -> bool:
    """True if turn-by-turn speed falls steadily across this run (active braking / slowing)."""
    sc = getattr(report, "speed_change", None)  # from phone speed AND position: single-turn speeds wander by 1 m/s and look like braking on steady runs
    if isinstance(sc, (list, tuple)) and len(sc) == 2 and _is_finite_num(sc[0]):
        v = _finite_metric(report, "speed_mps")
        return sc[0] <= -FALLING_SPEED_ABS_MPS or (v is not None and v.value > 0 and sc[0] <= -FALLING_SPEED_DROP_MPS and -sc[0] / v.value >= FALLING_SPEED_FRAC)
    clean = _clean_turns(report)
    speeds = []
    for t in clean:
        t_metrics = t.metrics if isinstance(getattr(t, "metrics", None), dict) else {}
        sm = t_metrics.get("speed_mps")
        if sm is not None and getattr(sm, "valid", False) and _in_bounds(sm.value, 0.0, 100.0):
            speeds.append(float(sm.value))
    if len(speeds) < MIN_SPEED_TREND_TURNS:
        return False
    y = np.asarray(speeds, dtype=float)
    x = np.arange(len(y), dtype=float)
    x_centered = x - x.mean()
    denom = float(x_centered @ x_centered)
    if denom <= 0.0:
        return False
    slope = float((x_centered @ (y - y.mean())) / denom)
    dv = slope * (len(y) - 1)  # fitted change from first clean turn to last clean turn
    mean_v = float(y.mean())
    if dv <= -FALLING_SPEED_ABS_MPS:
        return True
    return mean_v > 0.0 and dv <= -FALLING_SPEED_DROP_MPS and (-dv / mean_v) >= FALLING_SPEED_FRAC


def _context_safety(report: RunReport) -> tuple[bool, bool, bool, str]:
    """Return (easy_gentle_steady, braking, unknown_ctx, missing_context).

    - easy_gentle_steady: True only when slope is known & in [0, EASY_SLOPE_MAX_DEG], speed is known & in [0, GENTLE_SPEED_MAX_MPS],
      and speed is not falling. Required for EVERY run behind a wedge invitation.
    - braking: True when slope > STEEP_SLOPE_DEG or speed is falling across clean turns.
    - unknown_ctx: True when slope or speed is unknown/invalid.
    - missing_context: "both", "slope", "speed", or "".
    """
    slope_ok = _in_bounds(report.slope_deg, -90.0, 90.0)
    slope = float(report.slope_deg) if slope_ok else None
    speed_m = _finite_metric(report, "speed_mps")
    speed = float(speed_m.value) if speed_m is not None else None
    falling = _speed_falling(report)

    steep = slope is not None and slope > STEEP_SLOPE_DEG
    braking = steep or falling
    unknown_ctx = (slope is None) or (speed is None)
    missing_context = (
        "both"
        if (slope is None and speed is None)
        else "slope"
        if slope is None
        else "speed"
        if speed is None
        else ""
    )
    easy_gentle_steady = (
        slope is not None
        and speed is not None
        and 0.0 <= slope <= EASY_SLOPE_MAX_DEG
        and speed <= GENTLE_SPEED_MAX_MPS
        and not falling
    )
    return easy_gentle_steady, braking, unknown_ctx, missing_context


def _run_is_gentle_wedge(report: RunReport) -> bool:
    """True iff `report` itself is a flat-referenced, valid-wedge run on easy ground at steady gentle speed."""
    if report.reference != "flat":
        return False
    if eligible_technique(report, "wedge_deg") is None:
        return False
    return _context_safety(report)[0]


def _safe_change(name: str, report: RunReport, prior: Sequence[RunReport]) -> Change:
    try:
        ch = M.change(name, report, prior)
        if ch.delta is not None and not _is_finite_num(ch.delta):
            return Change("unknown", reason="Non-finite comparison")
        return ch
    except (ValueError, TypeError, ZeroDivisionError, OverflowError, KeyError, AttributeError):
        return Change("unknown", reason="Could not compare")


def _safe_level(name: str, report: RunReport, prior: Sequence[RunReport]) -> Level:
    try:
        lv = M.level(name, report, prior)
        if lv.value is not None and not _is_finite_num(lv.value):
            return Level("unknown", limit=lv.limit, reason="Non-finite level")
        return lv
    except (ValueError, TypeError, ZeroDivisionError, OverflowError, KeyError, AttributeError):
        return Level("unknown", reason="Could not compare")


def _resolve_comparisons(
    report: RunReport, prior: Sequence[RunReport]
) -> tuple[dict[str, Change], dict[str, Level]]:
    """Use report.changes/levels when present; otherwise compute non-destructively from prior runs."""
    if report.changes:
        changes = dict(report.changes)
    elif prior:
        changes = {
            name: _safe_change(name, report, prior)
            for name, (_, lim, policy, _) in METRICS.items()
            if lim is not None and policy != "research"
        }
    else:
        changes = {}

    if report.levels:
        levels = dict(report.levels)
    elif prior:
        levels = {name: _safe_level(name, report, prior) for name in M.LEVELS}
    else:
        levels = {}

    return changes, levels


def _resolve_gentle_wedge_level(
    report: RunReport, prior: Sequence[RunReport], wedge_lv: Level | None
) -> Level | None:
    """Return a verified `present` wedge Level ONLY when every contributing run is easy, gentle, and steady."""
    by_id = {r.run_id: r for r in prior}
    by_id[report.run_id] = report

    def _valid_gentle_level(lv: Level | None) -> bool:
        if lv is None or lv.state != "present":
            return False
        if not _in_bounds(lv.value, 0.0, 90.0) or float(lv.value) <= 0.0:
            return False
        runs = list(lv.runs or ())
        if len(runs) < M.LEVEL_RUNS:
            return False
        if not all(rid in by_id and _run_is_gentle_wedge(by_id[rid]) for rid in runs):
            return False
        # If RunReport.descent is set by b2-metrics, ensure runs come from >= 3 distinct descents
        descents = [str(getattr(by_id[rid], "descent", "") or "") for rid in runs]
        if all(descents) and len(set(descents)) < M.LEVEL_RUNS:
            return False
        return True

    if _valid_gentle_level(wedge_lv):
        return wedge_lv

    gentle_prior = [r for r in prior if _run_is_gentle_wedge(r)]
    if len(gentle_prior) < M.LEVEL_RUNS - 1:
        return None
    recomputed = _safe_level("wedge_deg", report, gentle_prior)
    return recomputed if _valid_gentle_level(recomputed) else None


def _pick_win(
    report: RunReport,
    changes: dict[str, Change],
    focus_metric: str | None,
    easy_gentle_steady: bool,
    braking: bool,
    unknown_ctx: bool,
) -> Win | None:
    """Select at most one technique win against >= 2 earlier comparable runs.

    Never praises context, missing/unverified data, braking runs, or unknown slope/speed.
    Never clamps meaningfully negative lag/wedge values into fake zeros.
    """
    if not report.gyro or braking or unknown_ctx:
        return None

    candidates = ("boot_lag_s", "inside_ski_slope", "rhythm_cv", "wedge_deg")
    for name in candidates:
        if name == focus_metric:
            continue
        m = eligible_technique(report, name)
        if m is None:
            continue
        c = changes.get(name)
        if c is None or not _is_finite_num(c.delta) or len(c.runs or ()) < MIN_WIN_RUNS:
            continue
        val = float(m.value)
        delta = float(c.delta)
        base = val - delta
        if not math.isfinite(base):
            continue

        if name == "boot_lag_s":
            # Meaningful drop from a real positive lag; reject meaningfully negative inversion (< -5 ms)
            if c.state == "down" and 0.04 <= base <= 10.0 and -WIN_CLOSE_TO_ZERO_LAG_S <= val <= 10.0:
                return Win(name, val, base, delta, len(c.runs))
        elif name == "inside_ski_slope":
            # Meaningful rise toward matched boots (<= 1.25), from below 0.90
            if c.state == "up" and 0.0 <= base <= 0.90 and 0.0 <= val <= 1.25:
                return Win(name, val, base, delta, len(c.runs))
        elif name == "rhythm_cv":
            # Meaningful drop in turn-time variation
            if c.state == "down" and 0.0 <= val <= 10.0 and 0.0 <= base <= 10.0:
                return Win(name, val, base, delta, len(c.runs))
        elif name == "wedge_deg":
            # Meaningful drop in wedge angle ONLY on gentle, steady ground with a flat reference; reject < -0.5 deg
            if (
                easy_gentle_steady
                and c.state == "down"
                and 5.0 <= base <= 90.0
                and -WIN_CLOSE_TO_ZERO_WEDGE_DEG <= val <= 90.0
            ):
                return Win(name, val, base, delta, len(c.runs))
    return None


def _has_actionable_move(
    report: RunReport,
    changes: dict[str, Change],
    easy_gentle_steady: bool,
    braking: bool,
    unknown_ctx: bool,
) -> bool:
    """True only when a 3-run level metric moved in the fault direction where two more similar runs can really lead to a cue."""
    if braking or unknown_ctx:
        return False

    lag_m = eligible_technique(report, "boot_lag_s")
    lag_ch = changes.get("boot_lag_s")
    if lag_m is not None and lag_ch is not None and lag_ch.state == "up" and float(lag_m.value) > 0.06:
        return True

    ins_m = eligible_technique(report, "inside_ski_slope")
    ins_ch = changes.get("inside_ski_slope")
    if ins_m is not None and ins_ch is not None and ins_ch.state == "down" and 0.0 <= float(ins_m.value) < 0.70:
        return True

    if easy_gentle_steady:
        w_m = eligible_technique(report, "wedge_deg")
        w_ch = changes.get("wedge_deg")
        if w_m is not None and w_ch is not None and w_ch.state == "up" and float(w_m.value) > 5.0:
            return True

    return False


def _trace_mode(report: RunReport) -> str:
    if not report.gyro or report.reference == "none" or not report.traces:
        return "timing" if report.turns else "none"
    sides = {t.side for t in report.traces if any(v is not None for v in (t.deg or ()))}
    if len(sides) >= 2:
        return "paired"
    if len(sides) == 1:
        return "single"
    return "timing" if report.turns else "none"


def _focus_turn(report: RunReport, rule_id: str) -> int | None:
    if not report.turns:
        return None
    clean = _clean_turns(report)
    pool = clean if clean else list(report.turns)

    def _turn_val(t, metric_name: str) -> float | None:
        t_metrics = t.metrics if isinstance(getattr(t, "metrics", None), dict) else {}
        tm = t_metrics.get(metric_name)
        if tm is not None and getattr(tm, "valid", False) and _is_finite_num(tm.value):
            return float(tm.value)
        return None

    if rule_id == "boot_lag":
        valid = [(v, t.index) for t in pool if (v := _turn_val(t, "boot_lag_s")) is not None]
        if valid:
            return max(valid)[1]
    elif rule_id == "inside_ski":
        valid = [(v, t.index) for t in pool if (v := _turn_val(t, "inside_ski_slope")) is not None]
        if valid:
            return min(valid)[1]
    elif rule_id == "wedge":
        valid = [(v, t.index) for t in pool if (v := _turn_val(t, "wedge_deg")) is not None]
        if valid:
            return max(valid)[1]
    elif rule_id == "rhythm":
        durs = [
            (float(t.t1) - float(t.t0), t.index)
            for t in pool
            if _is_finite_num(t.t0) and _is_finite_num(t.t1) and float(t.t1) > float(t.t0)
        ]
        if durs:
            med = float(np.median([d for d, _ in durs]))
            return max(durs, key=lambda pair: abs(pair[0] - med))[1]

    return pool[len(pool) // 2].index


def pick(report: RunReport, history: Sequence[RunReport] = (), *, waiting: bool = False) -> Decision:
    """Pick at most one coaching focus (or calm status) for `report` given `history`."""
    prior = [r for r in history if r is not report]
    mode = _trace_mode(report)

    # 1. Waiting / syncing
    if _is_waiting(report, waiting):
        return Decision(
            state="waiting",
            rule_id="waiting",
            focus_turn=_focus_turn(report, "waiting"),
            trace_mode=mode,
            reason="Recording is still arriving",
        )

    # 2. Not enough clean data
    n_clean = _clean_turn_count(report)
    n_total = len(report.turns or ())
    mostly_excluded = (
        n_total > 0
        and (n_total - n_clean) / n_total > MAX_EXCLUDED_FRAC_FOR_FEW
        and n_clean < FEW_CLEAN_WHEN_MOSTLY_EXCLUDED
    )
    any_tech_valid = any(eligible_technique(report, name) is not None for name in TECHNIQUE_POLICIES)
    low_coverage_empty = (
        _is_finite_num(report.received)
        and float(report.received) < MIN_RECEIVED_FOR_ANALYSIS
        and not any_tech_valid
    )
    if n_clean < MIN_CLEAN_TURNS or mostly_excluded or low_coverage_empty:
        return Decision(
            state="not_enough",
            rule_id="not_enough",
            focus_turn=_focus_turn(report, "not_enough"),
            trace_mode=mode,
            reason="Too few clean turns",
        )

    # 3. Sensor-integrity notices from b2-metrics/b2-attitude (slip, changed mount, swapped left/right)
    notice, notice_text = _sensor_notice(report)
    if notice:
        return Decision(
            state="steady",
            rule_id="steady",
            focus_turn=_focus_turn(report, "steady"),
            trace_mode=mode,
            reason=notice,
            sensor_notice=notice,
            sensor_notice_text=notice_text,
        )

    # 4. First recorded run is always a silent warm-up
    if len(prior) == 0:
        return Decision(
            state="warmup",
            rule_id="warmup",
            focus_turn=_focus_turn(report, "warmup"),
            trace_mode=mode,
            reason="First recorded run",
        )

    # 5. No gyro -> calm summary only (b1-turns #490, b1-metrics #491)
    if not report.gyro:
        return Decision(
            state="steady",
            rule_id="steady",
            focus_turn=_focus_turn(report, "steady"),
            trace_mode=mode,
            reason="No gyro on this sensor",
            compared_same=False,
        )

    changes, levels = _resolve_comparisons(report, prior)
    easy_gentle_steady, braking, unknown_ctx, missing_context = _context_safety(report)
    braking_or_unverified = braking or unknown_ctx
    safety_reason = "braking" if braking else ("unknown_context" if unknown_ctx else "")
    tilt_withheld = _finite_metric(report, "edge_travel_deg") is None

    # 6. Focus priority order (SPEC.md section 8):
    #    (a) wedge (flat reference; EVERY contributing run on easy ground at steady gentle speed)
    #    (b) rhythm (change against the skier's own earlier runs; held back while braking or on steep >24 deg ground)
    #    (c) levels in 3 comparable runs: boot_lag, then inside_ski (held back while braking or when slope/speed unknown)
    #    (d) else steady
    focus_rule: str | None = None
    focus_metric: str | None = None
    focus_value: float | None = None
    focus_baseline: float | None = None
    focus_runs = 0
    safety_held = False

    # (a) Wedge invitation
    wedge_m = eligible_technique(report, "wedge_deg")
    wedge_lv = levels.get("wedge_deg")
    if wedge_m is not None:
        wedge_lim = (
            float(wedge_lv.limit)
            if (wedge_lv is not None and _is_finite_num(wedge_lv.limit))
            else M.LEVELS["wedge_deg"][0]
        )
        wedge_now_over = float(wedge_m.value) > wedge_lim
        if easy_gentle_steady and wedge_now_over:
            verified_wedge = _resolve_gentle_wedge_level(report, prior, wedge_lv)
            if verified_wedge is not None:
                focus_rule = "wedge"
                focus_metric = "wedge_deg"
                focus_value = float(verified_wedge.value)
                focus_runs = max(len(verified_wedge.runs), 3)
        elif (
            not easy_gentle_steady
            and wedge_now_over
            and wedge_lv is not None
            and wedge_lv.state == "present"
            and _in_bounds(wedge_lv.value, 0.0, 90.0)
        ):
            safety_held = True

    # (b) Rhythm against the skier's own earlier comparable runs
    if focus_rule is None:
        rhythm_m = eligible_technique(report, "rhythm_cv")
        rhythm_ch = changes.get("rhythm_cv")
        if (
            rhythm_m is not None
            and rhythm_ch is not None
            and rhythm_ch.state == "up"
            and _is_finite_num(rhythm_ch.delta)
            and len(rhythm_ch.runs or ()) >= 1
        ):
            if braking:
                safety_held = True
            else:
                val = float(rhythm_m.value)
                if 0.0 < val <= 10.0:
                    focus_rule = "rhythm"
                    focus_metric = "rhythm_cv"
                    focus_value = val
                    focus_baseline = max(0.0, min(10.0, val - float(rhythm_ch.delta)))
                    focus_runs = len(rhythm_ch.runs)

    # (c) Levels seen in 3 comparable runs: boot lag, then inside ski
    # The present run must lie nearer to the limit than to health (as in metrics.level), so a cured fault never keeps firing.
    if focus_rule is None:
        for rule_id, metric_name, bounds in (
            ("boot_lag", "boot_lag_s", (0.0, 10.0)),
            ("inside_ski", "inside_ski_slope", (0.0, 10.0)),
        ):
            m = eligible_technique(report, metric_name)
            lv = levels.get(metric_name)
            if (
                m is not None
                and lv is not None
                and lv.state == "present"
                and _in_bounds(lv.value, bounds[0], bounds[1])
                and (rule_id != "boot_lag" or float(lv.value) > 0.0)
            ):
                default_lim, side = M.LEVELS[metric_name]
                lim = float(lv.limit) if _is_finite_num(lv.limit) else default_lim
                if side * (float(m.value) - (lim + M.HEALTHY[metric_name]) / 2) <= 0.0:
                    continue
                if braking_or_unverified:
                    safety_held = True
                    continue
                focus_rule = rule_id
                focus_metric = metric_name
                focus_value = float(lv.value)
                focus_runs = max(len(lv.runs or ()), 3)
                break

    win = _pick_win(report, changes, focus_metric, easy_gentle_steady, braking, unknown_ctx)

    if focus_rule is not None:
        return Decision(
            state="focus",
            rule_id=focus_rule,
            metric=focus_metric,
            value=focus_value,
            baseline=focus_baseline,
            runs_used=focus_runs,
            win=win,
            focus_turn=_focus_turn(report, focus_rule),
            trace_mode=mode,
            missing_context=missing_context,
            tilt_withheld=tilt_withheld,
        )

    # (d) Steady / calm silence
    states = {n: c.state for n, c in changes.items() if c is not None}
    compared_same = (
        not unknown_ctx
        and not tilt_withheld
        and "same" in states.values()
        and not ({"up", "down"} & set(states.values()))
    )
    moved = win is None and _has_actionable_move(report, changes, easy_gentle_steady, braking, unknown_ctx)
    return Decision(
        state="steady",
        rule_id="steady",
        win=win,
        focus_turn=_focus_turn(report, "steady"),
        trace_mode=mode,
        compared_same=compared_same,
        moved=moved,
        safety_held=safety_held,
        safety_reason=(safety_reason or "braking") if safety_held else safety_reason,
        missing_context=missing_context,
        tilt_withheld=tilt_withheld,
    )
