"""What analysis hands to coaching (RunReport) and coaching hands to the screen (ReviewCard). Plain JSON, no NaN: null means missing."""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field

# name: (unit, smallest change that means anything between two runs or None, policy, use). Reasons are in SPEC.md section 8.
# policy: "show"; "trend" = only over 3 or more comparable runs; "flat" = valid only when RunReport.reference is "flat", otherwise withheld with a reason, never 0;
#         "research" = computed and scored, never shown to a skier. Anything not listed is not measured.
# use: "context" = describes the run, never a cue and never a win; "technique" = may lead to a cue or a win when its policy allows.
METRICS = {
    "turn_count": ("", None, "show", "context"),
    "turn_duration_s": ("s", 0.3, "show", "context"),
    "edge_travel_deg": ("deg", 4.0, "show", "context"),
    "speed_mps": ("m/s", 1.0, "show", "context"),
    "turn_radius_m": ("m", None, "show", "context"),
    "rhythm_cv": ("", 0.10, "show", "technique"),
    "boot_lag_s": ("s", 0.06, "trend", "technique"),
    "inside_ski_slope": ("", 0.3, "trend", "technique"),
    "wedge_deg": ("deg", 5.0, "flat", "technique"),
    "lr_edge_diff_deg": ("deg", 8.0, "flat", "technique"),
    "edge_build_frac": ("", 0.08, "research", "technique"),
    "edge_rate_dps": ("deg/s", None, "research", "context"),
    "skid_class": ("", None, "research", "technique"),
    "skid_index": ("", None, "research", "technique"),
    "slip_growth_deg": ("deg", None, "research", "technique"),  # outside ski, second half of the turn against the first: a tail that washes out. b1-skid #504
    "extra_turning_deg": ("deg", None, "research", "technique"),  # outside boot turns more, late in the turn, than its edge explains. The same fault, seen another way
    "vibration_ratio": ("", None, "research", "context"),
    "peak_edge_deg": ("deg", None, "research", "context"),
}
NOT_MEASURED = ("fore-aft balance", "left/right weight split", "force in newtons", "skid angle in degrees", "hips, shoulders and hands", "one overall score")


@dataclass
class Metric:
    value: float | str | None
    valid: bool = True
    reason: str = ""  # why it is withheld, in words a skier understands
    n: int = 1  # turns behind it
    sd: float | None = None


@dataclass
class Turn:
    index: int
    t0: float  # s from the start of the run, host clock
    t1: float
    dir: str  # "left" or "right"
    metrics: dict = field(default_factory=dict)  # name -> Metric
    excluded: str = ""  # "", "entry", "exit", "gap", "rough", "slow", "low_confidence"
    number: int | None = None  # 1 to metrics["turn_count"], or None for a swing that is not counted as a turn of this run


NOT_COUNTED = ("entry", "exit", "low_confidence")  # run-in, run-out, and swings that may not be turns. metrics["turn_count"] is all the others, and the only number of turns shown


def number_turns(turns):
    """Fill Turn.number and return how many turns count. THE definition of the number of turns in a run."""
    n = 0
    for t in turns:
        t.number = None if t.excluded in NOT_COUNTED else (n := n + 1)
    return n


@dataclass
class Trace:
    """Boot tilt for the screen. deg is null inside a gap. Positive = tipped right, the same sign as edge."""
    side: str
    t: list
    deg: list


@dataclass
class Change:
    """This run against the skier's own earlier comparable runs. Beyond the limit means beyond BOTH the smallest meaningful change and the turn-to-turn spread."""
    state: str  # "up", "down", "same" (no clear difference), "unknown" (reason says why)
    delta: float | None = None  # this run minus the mean of the earlier ones
    limit: float | None = None  # what abs(delta) had to exceed
    runs: list = field(default_factory=list)  # run_ids of the earlier runs used
    reason: str = ""  # in words a skier understands


@dataclass
class Level:
    """A value that is there in every run and therefore never shows as a change. Judged over this run and the last two comparable ones."""
    state: str  # "present", "absent", "unknown" (reason says why)
    value: float | None = None  # mean over the runs used
    limit: float | None = None
    runs: list = field(default_factory=list)  # run_ids, this run included
    reason: str = ""


@dataclass
class Check:
    """Something the skier should look at before the numbers are trusted. What it spoils is already withheld. Coaching: say it calmly and give no advice from tilt."""
    code: str  # "moved": a sensor does not sit as it did when the flat reference was taken. "slipped": it moved during this run. "left_right": the sensors may be on the wrong boots
    side: str = ""  # "left", "right" or "" if it is not one boot
    t: float | None = None  # s from the start of the run, where that is known
    text: str = ""  # one sentence for the skier


@dataclass
class RunReport:
    run_id: str
    t0_utc: str
    duration_s: float
    received: float  # fraction of expected samples present, 0 to 1
    reference: str  # "boot": zero is the middle of the range; "flat": a real flat reference passed today; "none": angles withheld
    gyro: bool
    metrics: dict = field(default_factory=dict)  # run-level, name -> Metric
    turns: list = field(default_factory=list)
    traces: list = field(default_factory=list)
    gaps: list = field(default_factory=list)  # [t0, t1, side]
    notes: list = field(default_factory=list)
    mount_id: str = ""  # changes whenever the sensor was re-clipped (mount_changed event); runs with different ids are not compared on tilt
    slope_deg: float | None = None  # mean slope from phone GNSS or barometer, null if unknown; part of deciding which runs are comparable
    changes: dict = field(default_factory=dict)  # name -> Change, for metrics that have a smallest meaningful change
    steeper: dict = field(default_factory=dict)  # name -> Change against the skier's own runs on gentler ground (4 to 15 deg less), research and technique metrics.
    # reason is never empty when speed or turn size changed too: then slope is not the only possible cause. For review, never a cue
    mount: dict = field(default_factory=dict)  # side -> what attitude.learn_mount() returned, so that a flat reference lasts until the sensor is re-clipped. For the analysis of later runs only
    levels: dict = field(default_factory=dict)  # name -> Level, for boot_lag_s, inside_ski_slope and wedge_deg
    checks: list = field(default_factory=list)  # of Check
    descent: str = ""  # reports that are parts of one descent (a wait, a file cut by the app) share this. Comparisons use at most one report per descent
    speed_change: list = field(default_factory=list)  # [m/s gained from the first to the last clean turn, its error (1 sigma)] from the phone's speed AND position, [] if unknown. Use it, not
    # the speeds of single turns, to tell whether the skier was slowing down: those wander by 1 m/s
    bridged: list = field(default_factory=list)  # [t0, t1, side, deg]: those gaps that the analysis carried by a smooth curve, and how far off the boot's angles may be afterwards (1 sigma). They
    # stay in `gaps` too, and the traces stay open there
    height: list = field(default_factory=list)  # [first, last] m above sea level by the phone's GNSS, [] if unknown. Only to tell a wait from a lift


@dataclass
class ReviewCard:
    run_id: str
    state: str  # "focus", "steady", "warmup", "waiting", "not_enough". "waiting" may become another state; a coaching headline on screen never changes
    rule_id: str
    headline: str  # the one thing to try next, 12 words at most, or a calm status line
    observation: str
    win: str = ""
    drill: str = ""
    focus_turn: int | None = None
    trace_mode: str = "none"  # "paired", "single", "timing", "none"
    footer: str = ""


def _clean(x):
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if hasattr(x, "item") and getattr(x, "ndim", 1) == 0:
        x = x.item()
    return None if isinstance(x, float) and not math.isfinite(x) else x


def to_json(obj, **kw):
    return json.dumps(_clean(asdict(obj)), allow_nan=False, **kw)


def _m(d, kind=Metric):
    for k in d:
        if k not in METRICS:
            raise ValueError(f"unknown metric {k}; add it to METRICS or do not report it")
    return {k: kind(**v) for k, v in d.items()}


def run_report(s):
    d = json.loads(s)
    d["metrics"] = _m(d["metrics"])
    d["turns"] = [Turn(**{**t, "metrics": _m(t["metrics"])}) for t in d["turns"]]
    d["traces"] = [Trace(**t) for t in d["traces"]]
    d["changes"], d["steeper"], d["levels"] = _m(d.get("changes", {}), Change), _m(d.get("steeper", {}), Change), _m(d.get("levels", {}), Level)
    d["checks"] = [Check(**c) for c in d.get("checks", [])]
    return RunReport(**d)


def review_card(s):
    return ReviewCard(**json.loads(s))
