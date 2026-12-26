"""Every sentence a skier can see, plus a strict checker that rejects rule-breaking text.

All coaching copy follows SPEC.md section 8:
- Headlines: 12 words or fewer, about what the skis do on the snow, phrased as something to try.
- At least three variants per focus so a day does not repeat itself.
- A wedge is a safe way to slow down: never criticised, only invited to finish parallel on easy ground.
- Sensor observations and wins say "boot" (never "ski") for what cuff sensors measure, and percentages instead of dimensionless "spread".
- No blame, no "don't", no body parts we cannot see, nothing that pushes speed or risk, no claim of accuracy.
- numpy and Python standard library only.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Iterable

from ..report import ReviewCard, RunReport
from .rules import (
    WIN_CLOSE_TO_ZERO_LAG_S,
    WIN_CLOSE_TO_ZERO_WEDGE_DEG,
    Decision,
    Win,
    display_turn_count,
)

MAX_HEADLINE_WORDS = 12

# ----------------------------------------------------------------------------
# Focus templates (>= 3 variants each). Keys match rules.py rule_id values.
# Headlines and drills use external ski-on-snow focus; observations describe
# what the boot cuff sensors actually measured ("boot", never "ski").
# ----------------------------------------------------------------------------

FOCUS_TEMPLATES: dict[str, tuple[dict[str, str], ...]] = {
    "wedge": (
        {
            "headline": "Try letting your skis run parallel at the end of easy turns.",
            "observation": "Your boots held a steady {wedge_deg:.0f}° wedge across {runs} gentle runs.",
            "drill": "A wedge keeps speed calm. On an easy green slope, let both skis glide parallel as each turn finishes.",
        },
        {
            "headline": "Let both skis match up as an easy turn finishes.",
            "observation": "Both boots stayed in about a {wedge_deg:.0f}° wedge across {runs} easy runs.",
            "drill": "A wedge is a steady way to slow down. On gentle ground, start in your wedge and let the skis slide parallel at the finish.",
        },
        {
            "headline": "Try bringing both skis parallel to finish a few easy turns.",
            "observation": "Across {runs} calm runs on gentle ground, the boots kept roughly a {wedge_deg:.0f}° wedge.",
            "drill": "Keep your wedge whenever you want to slow down. On a wide easy slope, let both skis run parallel out of the turn.",
        },
    ),
    "rhythm": (
        {
            "headline": "Try linking six easy turns on one calm steady beat.",
            "observation": "Turn times varied by {rhythm_pct:.0f}% on this run, vs {base_pct:.0f}% before across {n_turns} turns.",
            "drill": "On an easy groomer, count a gentle one-two-three through six linked turns so each turn lasts about the same time.",
        },
        {
            "headline": "Let each turn take the same easy count on snow.",
            "observation": "Turn times varied by {rhythm_pct:.0f}% vs {base_pct:.0f}% on earlier runs ({dur_clause}).",
            "drill": "Pick a calm, wide slope and link six smooth turns to a steady count from switch to switch.",
        },
        {
            "headline": "Try keeping six linked turns on an even beat.",
            "observation": "Turn times varied by {rhythm_pct:.0f}% from {base_pct:.0f}% over {n_turns} turns on this run.",
            "drill": "On an easier slope, hum a steady beat and let the skis switch edges on the same count for six turns.",
        },
    ),
    "boot_lag": (
        {
            "headline": "Try tipping both skis onto the new edge together.",
            "observation": "One boot tipped about {lag_ms:.0f} ms after the other at turn switches across {runs} similar runs.",
            "drill": "On an easy smooth slope, make six wide turns and feel both skis roll onto their new edges at the same time.",
        },
        {
            "headline": "Let both skis start rolling into the new turn together.",
            "observation": "Across {runs} similar runs, the inside boot started tipping roughly {lag_ms:.0f} ms after the outside boot.",
            "drill": "On gentle groomed snow, link six slow parallel turns and listen for both edges to catch the snow together.",
        },
        {
            "headline": "Try switching both skis onto their new edges together.",
            "observation": "Boot switches ran about {lag_ms:.0f} ms apart over {runs} similar runs.",
            "drill": "On an easier run, glide across the hill and roll both skis into the next turn in one smooth move.",
        },
    ),
    "inside_ski": (
        {
            "headline": "Try leaving two matching tracks with both skis tipped together.",
            "observation": "Across {runs} similar runs, the inside boot tipped about {inside_pct:.0f}% as far as the outside boot.",
            "drill": "On a gentle groomed slope, make six wide turns and aim to leave two clean, matching tracks in the snow.",
        },
        {
            "headline": "Let the inside ski tip along with the outside ski.",
            "observation": "The inside boot tilted roughly {inside_pct:.0f}% as much as the outside boot over {runs} similar runs.",
            "drill": "On an easier run, glide through six relaxed arcs and let the inside ski roll onto its edge beside the outside ski.",
        },
        {
            "headline": "Try rolling both skis onto matching edges through easy turns.",
            "observation": "Over {runs} similar runs, inside-boot tilt averaged about {inside_pct:.0f}% of the outside boot.",
            "drill": "On wide, easy snow, link six smooth turns and let both skis leave two parallel tracks side by side.",
        },
    ),
}

# ----------------------------------------------------------------------------
# Technique win templates (>= 3 variants per eligible technique metric).
# Strictly describe cuff-sensor measurements ("boot", never "ski").
# ----------------------------------------------------------------------------

WIN_TEMPLATES: dict[str, tuple[str, ...]] = {
    "rhythm_cv": (
        "Steadier rhythm than your last {runs} runs (turn times varied by {now_pct:.0f}% vs {base_pct:.0f}%).",
        "More even turn timing than your last {runs} similar runs ({now_pct:.0f}% vs {base_pct:.0f}%).",
        "Calmer turn rhythm than your last {runs} runs (turn times varied by {now_pct:.0f}% vs {base_pct:.0f}%).",
    ),
    "boot_lag_s": (
        "Both boots tipped closer together than in your last {runs} runs ({now_str} vs {base_ms:.0f} ms).",
        "Smaller boot-to-boot lag than your last {runs} similar runs ({now_str} vs {base_ms:.0f} ms).",
        "Both boots started tipping closer together than in your last {runs} runs ({now_str} vs {base_ms:.0f} ms).",
    ),
    "inside_ski_slope": (
        "Inside boot matched the outside boot more closely than in your last {runs} runs ({now_pct:.0f}% vs {base_pct:.0f}%).",
        "Both boots tipped more closely together than in your last {runs} similar runs ({now_pct:.0f}% vs {base_pct:.0f}%).",
        "Closer inside-boot tilt than in your last {runs} runs ({now_pct:.0f}% vs {base_pct:.0f}%).",
    ),
    "wedge_deg": (
        "Boots ran closer to parallel than in your last {runs} runs (wedge {now_str} vs {base:.0f}°).",
        "Smaller boot wedge than in your last {runs} similar runs ({now_str} vs {base:.0f}°).",
        "Boots finished closer to parallel than in your last {runs} runs ({now_str} vs {base:.0f}°).",
    ),
}

# ----------------------------------------------------------------------------
# Status templates (warmup, steady, waiting, not_enough).
# ----------------------------------------------------------------------------

WARMUP_HEADLINES: tuple[str, ...] = (
    "Warm-up run: learning your boots.",
    "Learning your boots on this first run.",
    "Warm-up run while learning your boots.",
)

STEADY_SAME_HEADLINES: tuple[str, ...] = (
    "No clear difference from your earlier runs.",
    "Steady run with no clear difference from earlier.",
    "No clear difference from your last similar run.",
)

STEADY_WIN_HEADLINES: tuple[str, ...] = (
    "Steady run. Enjoy the next lap.",
    "Smooth, steady turns on this run.",
    "Calm, steady skiing on this run.",
)

STEADY_QUIET_HEADLINES: tuple[str, ...] = (
    "No clear difference to call on this run.",
    "Steady run with no new focus needed.",
    "Calm run. Enjoy skiing the next lap freely.",
)

STEADY_MOVED_HEADLINES: tuple[str, ...] = (
    "Something may have changed. A few similar runs will tell.",
    "One number moved. Two more similar runs will tell.",
    "One trend may be starting. Two more similar runs will tell.",
)

STEADY_BRAKING_HEADLINES: tuple[str, ...] = (
    "Calm run while keeping speed in check.",
    "Steady run. Nothing to change on this pitch.",
    "Calm run. Staying quiet while you control speed.",
)

STEADY_UNKNOWN_BOTH_HEADLINES: tuple[str, ...] = (
    "Run logged. Slope and speed are needed for advice.",
    "Slope and speed were missing, so advice stays quiet.",
    "Run saved without slope or speed. Advice stays quiet.",
)

STEADY_UNKNOWN_SLOPE_HEADLINES: tuple[str, ...] = (
    "Run logged. Slope is needed before giving advice.",
    "Slope was missing on this run, so advice stays quiet.",
    "Run saved without slope. Advice stays quiet here.",
)

STEADY_UNKNOWN_SPEED_HEADLINES: tuple[str, ...] = (
    "Run logged. Speed is needed before giving advice.",
    "Speed was missing on this run, so advice stays quiet.",
    "Run saved without speed. Advice stays quiet here.",
)

STEADY_TILT_WITHHELD_HEADLINES: tuple[str, ...] = (
    "Boot tilt was withheld on this run. Timing only.",
    "Run logged with turn timing. Boot tilt was withheld.",
    "Boot edge travel was withheld here, so advice stays quiet.",
)

SENSOR_NOTICE_HEADLINES: dict[str, tuple[str, ...]] = {
    "check_lr": (
        "Check left and right sensors before the next run.",
        "Left and right sensors may be swapped. Advice paused.",
        "Check left and right boot sensors. Advice stays quiet.",
    ),
    "slipped": (
        "A boot sensor may have slipped. Advice paused for now.",
        "One boot sensor shifted on this run, so advice stays quiet.",
        "A sensor moved during this run. Advice stays quiet.",
    ),
    "mount_changed": (
        "Sensor mounting changed. Learning the new position first.",
        "Boot sensors shifted position, so advice stays quiet.",
        "New sensor mounting noted. Advice resumes after settling in.",
    ),
}

SENSOR_NOTICE_OBSERVATIONS: dict[str, str] = {
    "check_lr": "The two boots read opposite to usual, so advice stays quiet until left and right are checked.",
    "slipped": "One sensor shifted on this run, so advice stays quiet while you check the straps.",
    "mount_changed": "The sensor mounting changed, so advice stays quiet on this run.",
}

STEADY_NO_GYRO_HEADLINES: tuple[str, ...] = (
    "Turn timing logged for this run.",
    "Calm timing summary for this run.",
    "Run logged with turn timing only.",
)

WAITING_HEADLINES: tuple[str, ...] = (
    "Waiting for turns from your boots.",
    "Still receiving turns from your boots.",
    "Waiting for the rest of this run.",
)

NOT_ENOUGH_HEADLINES: tuple[str, ...] = (
    "Not enough clean turns to compare yet.",
    "Not enough steady turns on this run.",
    "Too few clean turns to compare this run.",
)

# ----------------------------------------------------------------------------
# Rule checker: fails the build if ANY sentence or filled number breaks a rule.
# ----------------------------------------------------------------------------

_WORD_RE = re.compile(r"[A-Za-z0-9']+")
_DIGIT_RE = re.compile(r"\d")
_TELEMETRY_RE = re.compile(r"\b(?:deg|degrees?|ms|m/s|km/h|mph|score|points?)\b|°|%", re.IGNORECASE)

_FORBIDDEN_NEGATIVE = (
    r"\bdon'?t\b",
    r"\bdo not\b",
    r"\bnever\b",
    r"\bstop\b",
    r"\bavoid\b",
    r"\bquit\b",
)

_FORBIDDEN_BLAME = (
    r"\bbad\b",
    r"\bbadly\b",
    r"\bwrong\b",
    r"\bpoor\b",
    r"\bpoorly\b",
    r"\bweak\b",
    r"\bweaker\b",
    r"\blazy\b",
    r"\bsloppy\b",
    r"\bfail(?:ed|ing|s)?\b",
    r"\bmistake(?:s)?\b",
    r"\bfault(?:s|y)?\b",
    r"\bproblem(?:s)?\b",
    r"\btoo slow\b",
    r"\btoo fast\b",
    r"\bfix\b",
    r"\bshould have\b",
    r"\bmust\b",
    r"\bworse\b",
    r"\bworst\b",
    r"\bsluggish\b",
    r"\btimid\b",
    r"\bscared\b",
    r"\bnervous\b",
    r"\bstuck in\b",
    r"\bbreak the wedge\b",
    r"\bget out of (?:your|the) wedge\b",
    r"\bstill wedging\b",
)

_FORBIDDEN_BODY_OR_UNOBSERVABLE = (
    r"\bknees?\b",
    r"\bankles?\b",
    r"\bhips?\b",
    r"\bshins?\b",
    r"\bthighs?\b",
    r"\bcal(?:f|ves)\b",
    r"\bpelvis\b",
    r"\btorso\b",
    r"\bchest\b",
    r"\bshoulders?\b",
    r"\barms?\b",
    r"\bhands?\b",
    r"\bhead\b",
    r"\beyes?\b",
    r"\bchin\b",
    r"\bspine\b",
    r"\bbelly\b",
    r"\bcore\b",
    r"\bfeet\b",
    r"\bfoot\b",
    r"\bheels?\b",
    r"\btoes?\b",
    r"\bpoles?\b",
    r"\bweight\b",
    r"\bpressure\b",
    r"\binsoles?\b",
    r"\bforce\b",
    r"\bnewtons?\b",
    r"\blean(?:ing)? back\b",
    r"\bforward lean\b",
    r"\bfore-aft\b",
    r"\bupper body\b",
)

_FORBIDDEN_SPEED_OR_RISK = (
    r"\bfaster\b",
    r"\bharder\b",
    r"\bsteeper\b",
    r"\bpush\b",
    r"\bslam\b",
    r"\bstomp\b",
    r"\baggressive(?:ly)?\b",
    r"\bcharge\b",
    r"\battack\b",
    r"\bsend it\b",
    r"\bgo fast\b",
    r"\bpick up speed\b",
    r"\bmore speed\b",
    r"\bmore edge\b",
    r"\bdeeper edge\b",
    r"\bhigher edge\b",
    r"\bbigger edge\b",
    r"\btip further\b",
    r"\btip more\b",
    r"\blean more\b",
    r"\blean harder\b",
    r"\bright now\b",
    r"\bhurry\b",
    r"\brush\b",
)

_FORBIDDEN_ACCURACY_OR_SYMMETRY = (
    r"\bexact(?:ly)?\b",
    r"\baccurate(?:ly)?\b",
    r"\bprecise(?:ly)?\b",
    r"\bguaranteed?\b",
    r"\bproven\b",
    r"\bproves?\b",
    r"\bconfirmed\b",
    r"\btrue edge\b",
    r"\btrue angle\b",
    r"\bsymmetr(?:ic|ical|y)\b",
    r"\bbalanced left and right\b",
    r"\bequal left and right\b",
    r"\beven left and right\b",
    r"\bperfect(?:ly)?\b",
    r"\bscore\b",
    r"\bpoints?\b",
    r"\bcarv\b",
)

_FORBIDDEN_DISTRACTION = (
    r"\bwhile skiing\b",
    r"\blook at\b",
    r"\blook behind\b",
    r"\bcheck behind\b",
    r"\bcheck your phone\b",
    r"\bwatch the screen\b",
    r"\bmid-run\b",
)

_FORBIDDEN_BROKEN_NUMBER = (
    r"\bnan\b",
    r"\binf\b",
    r"\bnone\b",
    r"\bnull\b",
    r"-0(?:\.0+)?(?:\b|°|%)",
    r"[{}]",
)

_CONTEXT_IN_WIN = (
    r"\bedge travel\b",
    r"\bspeed\b",
    r"\bturn count\b",
    r"\bturn radius\b",
    r"\bm/s\b",
    r"\bkm/h\b",
)

_EASIER_GROUND_RE = re.compile(r"\b(?:easy|easier|gentle|calm|wide|smooth|green)\b", re.IGNORECASE)


def _match_any(text: str, patterns: Iterable[str], tag: str) -> list[str]:
    low = text.lower()
    hits = []
    for pat in patterns:
        m = re.search(pat, low)
        if m:
            hits.append(f"{tag}:{m.group(0)}")
    return hits


def word_count(text: str) -> int:
    return len(_WORD_RE.findall(text))


def check_text(
    text: str,
    *,
    role: str = "general",
    state: str = "",
    rule_id: str = "",
) -> list[str]:
    """Validate one visible string. Returns a list of violations (empty means valid)."""
    cleaned = text.strip()
    if not cleaned:
        return [f"empty:{role}"] if role == "headline" else []

    violations: list[str] = []
    violations += _match_any(cleaned, _FORBIDDEN_NEGATIVE, "negative")
    violations += _match_any(cleaned, _FORBIDDEN_BLAME, "blame")
    violations += _match_any(cleaned, _FORBIDDEN_BODY_OR_UNOBSERVABLE, "unobservable")
    violations += _match_any(cleaned, _FORBIDDEN_SPEED_OR_RISK, "speed_or_risk")
    violations += _match_any(cleaned, _FORBIDDEN_ACCURACY_OR_SYMMETRY, "accuracy_or_symmetry")
    violations += _match_any(cleaned, _FORBIDDEN_DISTRACTION, "distraction")
    violations += _match_any(cleaned, _FORBIDDEN_BROKEN_NUMBER, "broken_number")

    if role == "headline":
        wc = word_count(cleaned)
        if wc > MAX_HEADLINE_WORDS:
            violations.append(f"headline_too_long:{wc}>{MAX_HEADLINE_WORDS}")
        if state == "focus":
            if _DIGIT_RE.search(cleaned):
                violations.append("focus_headline_has_digits")
            if _TELEMETRY_RE.search(cleaned):
                violations.append("focus_headline_has_telemetry")
        if state == "warmup" and "learning" not in cleaned.lower():
            violations.append("warmup_missing_learning_boots")
        if state == "warmup" and "boot" not in cleaned.lower():
            violations.append("warmup_missing_boots")

    if role == "observation" and state == "focus":
        if not _DIGIT_RE.search(cleaned):
            violations.append("focus_observation_missing_number")

    if role == "drill" and state == "focus":
        if not _EASIER_GROUND_RE.search(cleaned):
            violations.append("focus_drill_missing_easier_ground")
        if rule_id == "wedge" and "parallel" not in cleaned.lower():
            violations.append("wedge_drill_missing_parallel")

    if role == "win":
        violations += _match_any(cleaned, _CONTEXT_IN_WIN, "context_in_win")
        if not _DIGIT_RE.search(cleaned):
            violations.append("win_missing_number")

    return violations


def check_card(card: ReviewCard) -> list[str]:
    """Validate every visible text field of a ReviewCard. Returns a list of violations."""
    violations: list[str] = []
    if card.state not in ("focus", "steady", "warmup", "waiting", "not_enough"):
        violations.append(f"unknown_state:{card.state}")

    violations += check_text(card.headline, role="headline", state=card.state, rule_id=card.rule_id)
    if card.observation:
        violations += check_text(card.observation, role="observation", state=card.state, rule_id=card.rule_id)
    elif card.state == "focus":
        violations.append("focus_missing_observation")

    if card.drill:
        violations += check_text(card.drill, role="drill", state=card.state, rule_id=card.rule_id)
    elif card.state == "focus":
        violations.append("focus_missing_drill")

    if card.win:
        if card.state in ("warmup", "waiting", "not_enough"):
            violations.append(f"win_not_allowed_in:{card.state}")
        violations += check_text(card.win, role="win", state=card.state, rule_id=card.rule_id)

    if card.footer:
        violations += check_text(card.footer, role="footer", state=card.state, rule_id=card.rule_id)

    if card.state in ("warmup", "waiting", "not_enough") and card.drill:
        violations.append(f"drill_not_allowed_in:{card.state}")

    return violations


def check_all_templates() -> list[str]:
    """Check every static template in this module using representative realistic numbers."""
    violations: list[str] = []
    sample_focus = {
        "wedge": {"wedge_deg": 12.0, "runs": 3},
        "rhythm": {"rhythm_pct": 28.0, "base_pct": 12.0, "n_turns": 16, "dur_clause": "average 2.1 s"},
        "boot_lag": {"lag_ms": 145.0, "runs": 3},
        "inside_ski": {"inside_pct": 62.0, "runs": 3},
    }
    for rule_id, variants in FOCUS_TEMPLATES.items():
        if len(variants) < 3:
            violations.append(f"fewer_than_3_variants:{rule_id}")
        params = sample_focus[rule_id]
        for idx, tmpl in enumerate(variants):
            for field_name in ("headline", "observation", "drill"):
                filled = tmpl[field_name].format(**params)
                for v in check_text(filled, role=field_name, state="focus", rule_id=rule_id):
                    violations.append(f"{rule_id}[{idx}].{field_name}:{v}")

    sample_wins = {
        "rhythm_cv": {"runs": 3, "now_pct": 11.0, "base_pct": 24.0},
        "boot_lag_s": {"runs": 3, "now_str": "42 ms", "base_ms": 148.0},
        "inside_ski_slope": {"runs": 3, "now_pct": 88.0, "base_pct": 64.0},
        "wedge_deg": {"runs": 3, "now_str": "3°", "base": 12.0},
    }
    for metric_name, variants in WIN_TEMPLATES.items():
        if len(variants) < 3:
            violations.append(f"fewer_than_3_win_variants:{metric_name}")
        for idx, tmpl in enumerate(variants):
            filled = tmpl.format(**sample_wins[metric_name])
            for v in check_text(filled, role="win", state="steady", rule_id=metric_name):
                violations.append(f"win.{metric_name}[{idx}]:{v}")

    steady_pools = (
        STEADY_SAME_HEADLINES
        + STEADY_MOVED_HEADLINES
        + STEADY_WIN_HEADLINES
        + STEADY_QUIET_HEADLINES
        + STEADY_BRAKING_HEADLINES
        + STEADY_UNKNOWN_BOTH_HEADLINES
        + STEADY_UNKNOWN_SLOPE_HEADLINES
        + STEADY_UNKNOWN_SPEED_HEADLINES
        + STEADY_TILT_WITHHELD_HEADLINES
        + STEADY_NO_GYRO_HEADLINES
        + tuple(h for pool in SENSOR_NOTICE_HEADLINES.values() for h in pool)
    )
    if len(STEADY_MOVED_HEADLINES) < 3:
        violations.append("fewer_than_3_variants:STEADY_MOVED_HEADLINES")

    for state, pool in (
        ("warmup", WARMUP_HEADLINES),
        ("steady", steady_pools),
        ("waiting", WAITING_HEADLINES),
        ("not_enough", NOT_ENOUGH_HEADLINES),
    ):
        for idx, h in enumerate(pool):
            for v in check_text(h, role="headline", state=state, rule_id=state):
                violations.append(f"{state}[{idx}]:{v}")

    for key, obs in SENSOR_NOTICE_OBSERVATIONS.items():
        for v in check_text(obs, role="observation", state="steady", rule_id="steady"):
            violations.append(f"sensor_notice.{key}:{v}")

    return violations


# ----------------------------------------------------------------------------
# Deterministic variant selection & rendering
# ----------------------------------------------------------------------------

def variant_index(report: RunReport, history_len: int, n_variants: int) -> int:
    """Deterministic index that stays identical for the same (report, history) and rotates across a day."""
    if n_variants <= 1:
        return 0
    key = (report.mount_id or str(report.run_id or "").rsplit("-", 1)[0]) or "day"
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    seed = int.from_bytes(digest[:4], "little")
    return (seed + history_len) % n_variants


def _safe_nonneg(x: object, *, hi: float = 1e6) -> float:
    if not isinstance(x, (int, float)) or isinstance(x, bool):
        return 0.0
    v = float(x)
    if not math.isfinite(v) or v <= 0.0:
        return 0.0
    return min(v, hi)


def _turn_summary_parts(report: RunReport) -> tuple[int, int, float | None]:
    """Return (display_count, clean_count, duration_s_or_None).

    display_count is b2-metrics' single turn_count (with fallback to clean turns), so
    observation, footer, Turns view, and Day view all show the exact same turn count.
    """
    n_display = display_turn_count(report)
    clean = [t for t in (report.turns or ()) if not getattr(t, "excluded", "")]
    n_clean = len(clean) if report.turns else n_display
    metrics = report.metrics if isinstance(report.metrics, dict) else {}
    td = metrics.get("turn_duration_s")
    dur: float | None = None
    if td is not None and getattr(td, "valid", False) and isinstance(td.value, (int, float)) and not isinstance(td.value, bool):
        v = float(td.value)
        if math.isfinite(v) and 0.05 <= v <= 120.0:
            dur = v
    return n_display, n_clean, dur


def _plural(n: int, singular: str, plural: str | None = None) -> str:
    n = max(0, int(n))
    return f"{n} {singular if n == 1 else (plural or singular + 's')}"


def render_win(win: Win | None, idx: int) -> str:
    if win is None:
        return ""
    pool = WIN_TEMPLATES[win.metric]
    tmpl = pool[idx % len(pool)]
    if win.metric == "rhythm_cv":
        return tmpl.format(
            runs=max(1, int(win.runs)),
            now_pct=_safe_nonneg(win.value * 100.0, hi=1000.0),
            base_pct=_safe_nonneg(win.baseline * 100.0, hi=1000.0),
        )
    if win.metric == "boot_lag_s":
        now_str = (
            "close to 0 ms"
            if abs(win.value) <= WIN_CLOSE_TO_ZERO_LAG_S
            else f"{_safe_nonneg(win.value * 1000.0, hi=10000.0):.0f} ms"
        )
        return tmpl.format(
            runs=max(1, int(win.runs)),
            now_str=now_str,
            base_ms=_safe_nonneg(win.baseline * 1000.0, hi=10000.0),
        )
    if win.metric == "inside_ski_slope":
        return tmpl.format(
            runs=max(1, int(win.runs)),
            now_pct=_safe_nonneg(win.value * 100.0, hi=1000.0),
            base_pct=_safe_nonneg(win.baseline * 100.0, hi=1000.0),
        )
    if win.metric == "wedge_deg":
        now_str = (
            "close to 0°"
            if abs(win.value) <= WIN_CLOSE_TO_ZERO_WEDGE_DEG
            else f"{_safe_nonneg(win.value, hi=90.0):.0f}°"
        )
        return tmpl.format(
            runs=max(1, int(win.runs)),
            now_str=now_str,
            base=_safe_nonneg(win.baseline, hi=90.0),
        )
    return ""


def render_footer(report: RunReport, decision: Decision) -> str:
    n_display, _, _ = _turn_summary_parts(report)
    parts: list[str] = []
    if n_display > 0:
        parts.append(f"{_plural(n_display, 'turn')} recorded.")
    if report.gaps:
        parts.append(f"{_plural(len(report.gaps), 'gap')} left open.")
    if not report.gyro:
        parts.append("No gyro on this sensor: turn timing only.")
    elif decision.tilt_withheld or report.reference == "none":
        parts.append("Boot tilt withheld for this run.")
    elif report.reference == "flat":
        parts.append("Flat reference passed today.")
    elif report.reference == "boot":
        parts.append("Boot tilt centered per run.")
    else:
        parts.append("Boot tilt withheld for this run.")
    if decision.state == "warmup":
        parts.append("Warm-up run.")
    return " ".join(parts)


def render_card(report: RunReport, decision: Decision, history_len: int) -> ReviewCard:
    """Turn a Decision and RunReport into a checked, skier-facing ReviewCard."""
    n_display, n_clean, dur = _turn_summary_parts(report)
    idx = variant_index(report, history_len, 3)

    if decision.state == "waiting":
        raw_rec = report.received if (isinstance(report.received, (int, float)) and not isinstance(report.received, bool) and math.isfinite(float(report.received))) else 0.0
        pct = max(0.0, min(100.0, float(raw_rec) * 100.0))
        headline = WAITING_HEADLINES[idx % len(WAITING_HEADLINES)]
        observation = f"{pct:.0f}% of the recording has arrived. Advice stays held until the run is complete."
        return ReviewCard(
            run_id=report.run_id,
            state="waiting",
            rule_id="waiting",
            headline=headline,
            observation=observation,
            win="",
            drill="",
            focus_turn=decision.focus_turn,
            trace_mode=decision.trace_mode,
            footer=render_footer(report, decision),
        )

    if decision.state == "not_enough":
        headline = NOT_ENOUGH_HEADLINES[idx % len(NOT_ENOUGH_HEADLINES)]
        if n_display > 0 and n_clean < n_display:
            observation = f"Most of the {_plural(n_display, 'turn')} had gaps or rough snow, leaving too few to compare."
        elif n_display > 0:
            observation = f"Only {_plural(n_display, 'turn')} on this run, which is too few to compare."
        else:
            observation = "No linked turns were clear enough to compare on this run."
        return ReviewCard(
            run_id=report.run_id,
            state="not_enough",
            rule_id="not_enough",
            headline=headline,
            observation=observation,
            win="",
            drill="",
            focus_turn=decision.focus_turn,
            trace_mode=decision.trace_mode,
            footer=render_footer(report, decision),
        )

    if decision.state == "warmup":
        headline = WARMUP_HEADLINES[idx % len(WARMUP_HEADLINES)]
        if n_display > 0 and dur is not None:
            observation = f"{_plural(n_display, 'turn')} recorded, about {dur:.1f} s each. No advice on a warm-up run."
        elif n_display > 0:
            observation = f"{_plural(n_display, 'turn')} recorded. No advice on a warm-up run."
        else:
            observation = "First run recorded. No advice on a warm-up run."
        return ReviewCard(
            run_id=report.run_id,
            state="warmup",
            rule_id="warmup",
            headline=headline,
            observation=observation,
            win="",
            drill="",
            focus_turn=decision.focus_turn,
            trace_mode=decision.trace_mode,
            footer=render_footer(report, decision),
        )

    win_text = render_win(decision.win, idx)

    if decision.state == "focus":
        variants = FOCUS_TEMPLATES[decision.rule_id]
        tmpl = variants[idx % len(variants)]
        params: dict[str, object] = {
            "runs": max(1, int(decision.runs_used)),
            "n_turns": max(1, n_display or n_clean),
        }
        if decision.rule_id == "wedge":
            params["wedge_deg"] = _safe_nonneg(decision.value, hi=90.0)
        elif decision.rule_id == "rhythm":
            params["rhythm_pct"] = _safe_nonneg((decision.value or 0.0) * 100.0, hi=1000.0)
            params["base_pct"] = _safe_nonneg((decision.baseline or 0.0) * 100.0, hi=1000.0)
            params["dur_clause"] = f"average {dur:.1f} s" if dur is not None else f"{max(1, n_display or n_clean)} turns"
        elif decision.rule_id == "boot_lag":
            params["lag_ms"] = _safe_nonneg((decision.value or 0.0) * 1000.0, hi=10000.0)
        elif decision.rule_id == "inside_ski":
            params["inside_pct"] = _safe_nonneg((decision.value or 0.0) * 100.0, hi=1000.0)

        return ReviewCard(
            run_id=report.run_id,
            state="focus",
            rule_id=decision.rule_id,
            headline=tmpl["headline"],
            observation=tmpl["observation"].format(**params),
            win=win_text,
            drill=tmpl["drill"],
            focus_turn=decision.focus_turn,
            trace_mode=decision.trace_mode,
            footer=render_footer(report, decision),
        )

    # Steady / calm silence
    if decision.sensor_notice:
        pool = SENSOR_NOTICE_HEADLINES[decision.sensor_notice]
        custom_obs = decision.sensor_notice_text.strip()
        if custom_obs and not check_text(custom_obs, role="observation", state="steady", rule_id="steady"):
            obs_text = custom_obs
        else:
            obs_text = SENSOR_NOTICE_OBSERVATIONS[decision.sensor_notice]
        return ReviewCard(
            run_id=report.run_id,
            state="steady",
            rule_id="steady",
            headline=pool[idx % len(pool)],
            observation=obs_text,
            win="",
            drill="",
            focus_turn=decision.focus_turn,
            trace_mode=decision.trace_mode,
            footer=render_footer(report, decision),
        )

    base_obs = (
        f"{_plural(n_display, 'turn')}, about {dur:.1f} s each."
        if n_display > 0 and dur is not None
        else f"{_plural(n_display, 'turn')} recorded."
        if n_display > 0
        else "Run recorded."
    )

    if not report.gyro:
        headline = STEADY_NO_GYRO_HEADLINES[idx % len(STEADY_NO_GYRO_HEADLINES)]
        observation = f"{base_obs} Turn timing only without a gyro, so advice stays quiet."
    elif decision.safety_held and decision.safety_reason == "braking":
        headline = STEADY_BRAKING_HEADLINES[idx % len(STEADY_BRAKING_HEADLINES)]
        observation = f"{base_obs} Staying quiet while you control your speed."
    elif decision.missing_context:
        if decision.missing_context == "slope":
            headline = STEADY_UNKNOWN_SLOPE_HEADLINES[idx % len(STEADY_UNKNOWN_SLOPE_HEADLINES)]
            observation = f"{base_obs} Without slope, advice stays quiet."
        elif decision.missing_context == "speed":
            headline = STEADY_UNKNOWN_SPEED_HEADLINES[idx % len(STEADY_UNKNOWN_SPEED_HEADLINES)]
            observation = f"{base_obs} Without speed, advice stays quiet."
        else:
            headline = STEADY_UNKNOWN_BOTH_HEADLINES[idx % len(STEADY_UNKNOWN_BOTH_HEADLINES)]
            observation = f"{base_obs} Without slope and speed, advice stays quiet."
    elif win_text:
        headline = STEADY_WIN_HEADLINES[idx % len(STEADY_WIN_HEADLINES)]
        observation = f"{base_obs} Nothing new to work on next lap."
    elif decision.tilt_withheld:
        headline = STEADY_TILT_WITHHELD_HEADLINES[idx % len(STEADY_TILT_WITHHELD_HEADLINES)]
        observation = f"{base_obs} Boot edge travel was withheld on this run, so advice stays quiet."
    elif decision.moved:
        headline = STEADY_MOVED_HEADLINES[idx % len(STEADY_MOVED_HEADLINES)]
        observation = f"{base_obs} A single run is not enough to give advice on it."
    elif decision.compared_same:
        headline = STEADY_SAME_HEADLINES[idx % len(STEADY_SAME_HEADLINES)]
        observation = f"{base_obs} Everything tracked stayed close to your earlier runs."
    else:
        headline = STEADY_QUIET_HEADLINES[idx % len(STEADY_QUIET_HEADLINES)]
        observation = f"{base_obs} Nothing here calls for a change."

    return ReviewCard(
        run_id=report.run_id,
        state="steady",
        rule_id="steady",
        headline=headline,
        observation=observation,
        win=win_text,
        drill="",
        focus_turn=decision.focus_turn,
        trace_mode=decision.trace_mode,
        footer=render_footer(report, decision),
    )
