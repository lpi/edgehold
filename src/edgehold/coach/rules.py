"""Coaching decision rules: turn a RunReport and history into at most one calm focus, or silence.

Follows SPEC.md section 8 and report.py metric policies strictly:
- Uses only metrics marked `use == "technique"` in report.METRICS whose `policy != "research"` and `Metric.valid` is True.
- Context metrics (edge travel, speed, turn count, turn duration, turn radius) are never a cue and never a win.
- Focus priority: wedge (flat reference, easy ground, gentle steady speed only) -> rhythm (change vs own earlier runs)
  -> levels seen in 3 comparable runs (boot lag, inside ski) -> steady.
- Safety gate: with falling speed, steep ground, or slope/speed unknown, stay with rhythm or steady.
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
    moved: bool = False  # True when a technique number moved, but no rule may speak about it yet (a trend needs 3 alike runs)
    safety_held: bool = False  # True when steep ground, falling speed, or unknown slope/speed held back non-rhythm cues
    safety_reason: str = ""  # "braking" (steep/slowing) or "unknown_context" (slope/speed unknown)


def _finite_metric(report: RunReport, name: str) -> Metric | None:
    m = report.metrics.get(name)
    if m is None or not m.valid:
        return None
    if not isinstance(m.value, (int, float)) or isinstance(m.value, bool):
        return None
    if not math.isfinite(float(m.value)):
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
    return [t for t in report.turns if not t.excluded]


def _turn_count(report: RunReport) -> int:
    clean = _clean_turns(report)
    if report.turns:
        return len(clean)
    m = _finite_metric(report, "turn_count")
    return int(round(float(m.value))) if m is not None else 0


def _is_waiting(report: RunReport, waiting: bool) -> bool:
    if waiting:
        return True
    if not math.isfinite(report.received):
        return False
    if report.received >= WAITING_RECEIVED_MAX:
        return False
    notes_lower = " ".join(report.notes).lower()
    if "sync" in notes_lower or "waiting" in notes_lower or "arriving" in notes_lower:
        return True
    if report.received > 0.0 and len(report.turns) == 0 and not any(m.valid for m in report.metrics.values()):
        return True
    return False


def _speed_falling(report: RunReport) -> bool:
    """True if turn-by-turn speed falls steadily across this run (active braking / slowing)."""
    clean = _clean_turns(report)
    speeds = []
    for t in clean:
        sm = t.metrics.get("speed_mps")
        if sm is not None and sm.valid and isinstance(sm.value, (int, float)) and math.isfinite(float(sm.value)):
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


def _context_safety(report: RunReport) -> tuple[bool, bool, str]:
    """Return (easy_gentle_steady, braking_or_unverified, safety_reason).

    - easy_gentle_steady: True only when slope is known & <= EASY_SLOPE_MAX_DEG, speed is known & <= GENTLE_SPEED_MAX_MPS,
      and speed is not falling. Required for a wedge invitation.
    - braking_or_unverified: True when slope is unknown, speed is unknown, slope > STEEP_SLOPE_DEG, or speed is falling.
      When True, only rhythm or steady is allowed.
    """
    slope = report.slope_deg
    slope_ok = slope is not None and isinstance(slope, (int, float)) and math.isfinite(float(slope))
    speed_m = _finite_metric(report, "speed_mps")
    speed = float(speed_m.value) if speed_m is not None else None
    falling = _speed_falling(report)

    steep = slope_ok and float(slope) > STEEP_SLOPE_DEG
    braking = steep or falling
    unknown_ctx = (not slope_ok) or (speed is None)
    braking_or_unverified = braking or unknown_ctx
    safety_reason = "braking" if braking else ("unknown_context" if unknown_ctx else "")
    easy_gentle_steady = (
        slope_ok
        and speed is not None
        and float(slope) <= EASY_SLOPE_MAX_DEG
        and speed <= GENTLE_SPEED_MAX_MPS
        and not falling
    )
    return easy_gentle_steady, braking_or_unverified, safety_reason


def _resolve_comparisons(
    report: RunReport, prior: Sequence[RunReport]
) -> tuple[dict[str, Change], dict[str, Level]]:
    """Use report.changes/levels when present; otherwise compute non-destructively from prior runs."""
    if report.changes:
        changes = dict(report.changes)
    elif prior:
        changes = {
            name: M.change(name, report, prior)
            for name, (_, lim, policy, _) in METRICS.items()
            if lim is not None and policy != "research"
        }
    else:
        changes = {}

    if report.levels:
        levels = dict(report.levels)
    elif prior:
        levels = {name: M.level(name, report, prior) for name in M.LEVELS}
    else:
        levels = {}

    return changes, levels


def _pick_win(
    report: RunReport,
    changes: dict[str, Change],
    focus_metric: str | None,
    easy_gentle_steady: bool,
) -> Win | None:
    """Select at most one technique win against >= 2 earlier comparable runs. Never praises context or missing data."""
    if not report.gyro:
        return None

    # Order of preference for technique wins (never context, never research, never same metric as current focus)
    candidates = ("boot_lag_s", "inside_ski_slope", "rhythm_cv", "wedge_deg")
    for name in candidates:
        if name == focus_metric:
            continue
        m = eligible_technique(report, name)
        if m is None:
            continue
        c = changes.get(name)
        if c is None or c.delta is None or len(c.runs) < MIN_WIN_RUNS:
            continue
        val = float(m.value)
        delta = float(c.delta)
        if not (math.isfinite(val) and math.isfinite(delta)):
            continue
        base = val - delta

        if name == "boot_lag_s":
            # Meaningful drop from a real positive lag (not noise around zero or negative inversion)
            if c.state == "down" and base >= 0.04 and val >= -0.03:
                return Win(name, val, base, delta, len(c.runs))
        elif name == "inside_ski_slope":
            # Meaningful rise toward matched skis (<= 1.0), not overshooting well above 1
            if c.state == "up" and base <= 0.90 and val <= 1.25:
                return Win(name, val, base, delta, len(c.runs))
        elif name == "rhythm_cv":
            # Meaningful drop in turn-time spread
            if c.state == "down" and val >= 0.0:
                return Win(name, val, base, delta, len(c.runs))
        elif name == "wedge_deg":
            # Meaningful drop in wedge angle ONLY on gentle, steady ground with a flat reference
            if easy_gentle_steady and c.state == "down" and base >= 5.0 and val >= -3.0:
                return Win(name, val, base, delta, len(c.runs))
    return None


def _trace_mode(report: RunReport) -> str:
    if not report.gyro or report.reference == "none" or not report.traces:
        return "timing" if report.turns else "none"
    sides = {t.side for t in report.traces if any(v is not None for v in t.deg)}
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
        tm = t.metrics.get(metric_name)
        if tm is not None and tm.valid and isinstance(tm.value, (int, float)) and math.isfinite(float(tm.value)):
            return float(tm.value)
        return None

    if rule_id == "boot_lag":
        scored = [(_turn_val(t, "boot_lag_s"), t.index) for t in pool]
        valid = [(v, idx) for v, idx in scored if v is not None]
        if valid:
            return max(valid)[1]
    elif rule_id == "inside_ski":
        scored = [(_turn_val(t, "inside_ski_slope"), t.index) for t in pool]
        valid = [(v, idx) for v, idx in scored if v is not None]
        if valid:
            return min(valid)[1]
    elif rule_id == "wedge":
        scored = [(_turn_val(t, "wedge_deg"), t.index) for t in pool]
        valid = [(v, idx) for v, idx in scored if v is not None]
        if valid:
            return max(valid)[1]
    elif rule_id == "rhythm":
        durs = [(float(t.t1 - t.t0), t.index) for t in pool if t.t1 > t.t0]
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
    n_clean = _turn_count(report)
    n_total = len(report.turns)
    mostly_excluded = (
        n_total > 0
        and (n_total - n_clean) / n_total > MAX_EXCLUDED_FRAC_FOR_FEW
        and n_clean < FEW_CLEAN_WHEN_MOSTLY_EXCLUDED
    )
    any_tech_valid = any(eligible_technique(report, name) is not None for name in TECHNIQUE_POLICIES)
    low_coverage_empty = (
        math.isfinite(report.received)
        and report.received < MIN_RECEIVED_FOR_ANALYSIS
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

    # 3. First recorded run is always a silent warm-up
    if len(prior) == 0:
        return Decision(
            state="warmup",
            rule_id="warmup",
            focus_turn=_focus_turn(report, "warmup"),
            trace_mode=mode,
            reason="First recorded run",
        )

    # 4. No gyro -> calm summary only (b1-turns #490, b1-metrics #491)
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
    easy_gentle_steady, braking_or_unverified, safety_reason = _context_safety(report)

    # 5. Focus priority order (SPEC.md section 8):
    #    (a) wedge (flat reference, easy ground, gentle steady speed only; level over 3 comparable runs)
    #    (b) rhythm (change against the skier's own earlier runs)
    #    (c) levels in 3 comparable runs: boot_lag, then inside_ski (only when not braking/steep/unknown)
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
    if (
        wedge_m is not None
        and wedge_lv is not None
        and wedge_lv.state == "present"
        and wedge_lv.value is not None
        and math.isfinite(float(wedge_lv.value))
    ):
        if easy_gentle_steady:
            focus_rule = "wedge"
            focus_metric = "wedge_deg"
            focus_value = float(wedge_lv.value)
            focus_runs = max(len(wedge_lv.runs), 3)
        else:
            safety_held = True

    # (b) Rhythm against the skier's own earlier comparable runs
    if focus_rule is None:
        rhythm_m = eligible_technique(report, "rhythm_cv")
        rhythm_ch = changes.get("rhythm_cv")
        if (
            rhythm_m is not None
            and rhythm_ch is not None
            and rhythm_ch.state == "up"
            and rhythm_ch.delta is not None
            and math.isfinite(float(rhythm_ch.delta))
            and len(rhythm_ch.runs) >= 1
        ):
            val = float(rhythm_m.value)
            focus_rule = "rhythm"
            focus_metric = "rhythm_cv"
            focus_value = val
            focus_baseline = max(0.0, val - float(rhythm_ch.delta))
            focus_runs = len(rhythm_ch.runs)

    # (c) Levels seen in 3 comparable runs: boot lag, then inside ski
    if focus_rule is None:
        for rule_id, metric_name in (("boot_lag", "boot_lag_s"), ("inside_ski", "inside_ski_slope")):
            m = eligible_technique(report, metric_name)
            lv = levels.get(metric_name)
            if (
                m is not None
                and lv is not None
                and lv.state == "present"
                and lv.value is not None
                and math.isfinite(float(lv.value))
            ):
                if braking_or_unverified:
                    safety_held = True
                    continue
                focus_rule = rule_id
                focus_metric = metric_name
                focus_value = float(lv.value)
                focus_runs = max(len(lv.runs), 3)
                break

    win = _pick_win(report, changes, focus_metric, easy_gentle_steady)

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
        )

    # (d) Steady / calm silence
    states = {n: c.state for n, c in changes.items() if c is not None}
    compared_same = "same" in states.values() and not {"up", "down"} & set(states.values())
    moved = win is None and any(s in ("up", "down") and METRICS[n][3] == "technique" and METRICS[n][2] != "research" for n, s in states.items())
    return Decision(
        state="steady",
        rule_id="steady",
        win=win,
        focus_turn=_focus_turn(report, "steady"),
        trace_mode=mode,
        compared_same=compared_same,
        moved=moved,
        safety_held=safety_held,
        safety_reason=(safety_reason or "braking") if safety_held else "",
    )
