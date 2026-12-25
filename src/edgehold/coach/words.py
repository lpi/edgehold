"""Every sentence a skier can see, plus a strict checker that rejects rule-breaking text.

All coaching copy follows SPEC.md section 8:
- Headlines: 12 words or fewer, about what the skis do on the snow, phrased as something to try.
- At least three variants per focus so a day does not repeat itself.
- A wedge is a safe way to slow down: never criticised, only invited to finish parallel on easy ground.
- No blame, no "don't", no body parts we cannot see, nothing that pushes speed or risk, no claim of accuracy.
- numpy and Python standard library only.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Iterable

from ..report import ReviewCard, RunReport
from .rules import Decision, Win

MAX_HEADLINE_WORDS = 12

# ----------------------------------------------------------------------------
# Focus templates (>= 3 variants each). Keys match rules.py rule_id values.
# ----------------------------------------------------------------------------

FOCUS_TEMPLATES: dict[str, tuple[dict[str, str], ...]] = {
    "wedge": (
        {
            "headline": "Try letting your skis run parallel at the end of easy turns.",
            "observation": "Your skis held a steady {wedge_deg:.0f}° wedge across {runs} gentle runs.",
            "drill": "A wedge keeps speed calm. On an easy green slope, let both skis glide parallel as each turn finishes.",
        },
        {
            "headline": "Let both skis match up as an easy turn finishes.",
            "observation": "Both skis stayed in about a {wedge_deg:.0f}° wedge across {runs} easy runs.",
            "drill": "A wedge is a steady way to slow down. On gentle ground, start in your wedge and let the skis slide parallel at the finish.",
        },
        {
            "headline": "Try bringing both skis parallel to finish a few easy turns.",
            "observation": "Across {runs} calm runs on gentle ground, the skis kept roughly a {wedge_deg:.0f}° wedge.",
            "drill": "Keep your wedge whenever you want to slow down. On a wide easy slope, let both skis run parallel out of the turn.",
        },
    ),
    "rhythm": (
        {
            "headline": "Try linking six easy turns on one calm steady beat.",
            "observation": "Turn times varied more than before (spread {rhythm_cv:.2f} vs {base_cv:.2f} across {n_turns} turns).",
            "drill": "On an easy groomer, count a gentle one-two-three through six linked turns so each turn lasts about the same time.",
        },
        {
            "headline": "Let each turn take the same easy count on snow.",
            "observation": "Turn lengths varied more than earlier runs (spread {rhythm_cv:.2f} vs {base_cv:.2f}, {dur_clause}).",
            "drill": "Pick a calm, wide slope and link six smooth turns to a steady count from switch to switch.",
        },
        {
            "headline": "Try keeping six linked turns on an even beat.",
            "observation": "Rhythm spread moved to {rhythm_cv:.2f} from {base_cv:.2f} over {n_turns} turns on this run.",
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
            "observation": "Over {runs} similar runs, inside-ski tilt averaged about {inside_pct:.0f}% of the outside ski.",
            "drill": "On wide, easy snow, link six smooth turns and let both skis leave two parallel tracks side by side.",
        },
    ),
}

# ----------------------------------------------------------------------------
# Technique win templates (>= 3 variants per eligible technique metric).
# ----------------------------------------------------------------------------

WIN_TEMPLATES: dict[str, tuple[str, ...]] = {
    "rhythm_cv": (
        "Steadier rhythm than your last {runs} runs (spread {now:.2f} vs {base:.2f}).",
        "More even turn timing than your last {runs} similar runs (spread {now:.2f} vs {base:.2f}).",
        "Calmer turn rhythm than your last {runs} runs ({now:.2f} vs {base:.2f}).",
    ),
    "boot_lag_s": (
        "Both boots tipped closer together than in your last {runs} runs ({now_ms:.0f} ms vs {base_ms:.0f} ms).",
        "Smaller boot-to-boot lag than your last {runs} similar runs ({now_ms:.0f} ms vs {base_ms:.0f} ms).",
        "Skis started turning closer together than in your last {runs} runs ({now_ms:.0f} ms vs {base_ms:.0f} ms).",
    ),
    "inside_ski_slope": (
        "Inside ski matched the outside ski more closely than in your last {runs} runs ({now_pct:.0f}% vs {base_pct:.0f}%).",
        "Both skis tipped more closely together than in your last {runs} similar runs ({now_pct:.0f}% vs {base_pct:.0f}%).",
        "Closer inside-ski tilt than in your last {runs} runs ({now_pct:.0f}% vs {base_pct:.0f}%).",
    ),
    "wedge_deg": (
        "Skis ran closer to parallel than in your last {runs} runs (wedge {now:.0f}° vs {base:.0f}°).",
        "Smaller wedge than in your last {runs} similar runs ({now:.0f}° vs {base:.0f}°).",
        "Skis finished closer to parallel than in your last {runs} runs ({now:.0f}° vs {base:.0f}°).",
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
)

STEADY_BRAKING_HEADLINES: tuple[str, ...] = (
    "Calm run while keeping speed steady.",
    "Steady run. Nothing to change on this pitch.",
    "Calm run. Staying quiet while you control speed.",
)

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
        "rhythm": {"rhythm_cv": 0.28, "base_cv": 0.12, "n_turns": 16, "dur_clause": "average 2.1 s"},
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
        "rhythm_cv": {"runs": 3, "now": 0.11, "base": 0.24},
        "boot_lag_s": {"runs": 3, "now_ms": 42.0, "base_ms": 148.0},
        "inside_ski_slope": {"runs": 3, "now_pct": 88.0, "base_pct": 64.0},
        "wedge_deg": {"runs": 3, "now": 3.0, "base": 12.0},
    }
    for metric_name, variants in WIN_TEMPLATES.items():
        if len(variants) < 3:
            violations.append(f"fewer_than_3_win_variants:{metric_name}")
        for idx, tmpl in enumerate(variants):
            filled = tmpl.format(**sample_wins[metric_name])
            for v in check_text(filled, role="win", state="steady", rule_id=metric_name):
                violations.append(f"win.{metric_name}[{idx}]:{v}")

    for state, pool in (
        ("warmup", WARMUP_HEADLINES),
        ("steady", STEADY_SAME_HEADLINES + STEADY_MOVED_HEADLINES + STEADY_WIN_HEADLINES + STEADY_QUIET_HEADLINES + STEADY_BRAKING_HEADLINES + STEADY_NO_GYRO_HEADLINES),
        ("waiting", WAITING_HEADLINES),
        ("not_enough", NOT_ENOUGH_HEADLINES),
    ):
        for idx, h in enumerate(pool):
            for v in check_text(h, role="headline", state=state, rule_id=state):
                violations.append(f"{state}[{idx}]:{v}")

    return violations


# ----------------------------------------------------------------------------
# Deterministic variant selection & rendering
# ----------------------------------------------------------------------------

def variant_index(report: RunReport, history_len: int, n_variants: int) -> int:
    """Deterministic index that stays identical for the same (report, history) and rotates across a day."""
    if n_variants <= 1:
        return 0
    key = report.mount_id or report.run_id.rsplit("-", 1)[0]
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    seed = int.from_bytes(digest[:4], "little")
    return (seed + history_len) % n_variants


def _safe_nonneg(x: float) -> float:
    return 0.0 if abs(x) < 1e-9 else max(0.0, float(x))


def _turn_summary_parts(report: RunReport) -> tuple[int, int, float | None]:
    clean = [t for t in report.turns if not t.excluded]
    n_total = len(report.turns)
    tc = report.metrics.get("turn_count")
    if n_total > 0:
        n_clean = len(clean)
    elif tc is not None and tc.valid and isinstance(tc.value, (int, float)) and math.isfinite(float(tc.value)):
        n_clean = int(round(float(tc.value)))
        n_total = n_clean
    else:
        n_clean = 0
    td = report.metrics.get("turn_duration_s")
    dur = float(td.value) if td is not None and td.valid and isinstance(td.value, (int, float)) and math.isfinite(float(td.value)) else None
    return n_total, n_clean, dur


def _plural(n: int, singular: str, plural: str | None = None) -> str:
    return f"{n} {singular if n == 1 else (plural or singular + 's')}"


def render_win(win: Win | None, idx: int) -> str:
    if win is None:
        return ""
    pool = WIN_TEMPLATES[win.metric]
    tmpl = pool[idx % len(pool)]
    if win.metric == "rhythm_cv":
        return tmpl.format(runs=win.runs, now=_safe_nonneg(win.value), base=_safe_nonneg(win.baseline))
    if win.metric == "boot_lag_s":
        return tmpl.format(
            runs=win.runs,
            now_ms=_safe_nonneg(win.value * 1000.0),
            base_ms=_safe_nonneg(win.baseline * 1000.0),
        )
    if win.metric == "inside_ski_slope":
        return tmpl.format(
            runs=win.runs,
            now_pct=_safe_nonneg(win.value * 100.0),
            base_pct=_safe_nonneg(win.baseline * 100.0),
        )
    if win.metric == "wedge_deg":
        return tmpl.format(runs=win.runs, now=_safe_nonneg(win.value), base=_safe_nonneg(win.baseline))
    return ""


def render_footer(report: RunReport, decision: Decision) -> str:
    n_total, n_clean, _ = _turn_summary_parts(report)
    parts: list[str] = []
    if n_total > 0:
        if n_clean < n_total:
            parts.append(f"{_plural(n_total, 'turn')} recorded, {n_clean} clean.")
        else:
            parts.append(f"{_plural(n_total, 'turn')} recorded.")
    if report.gaps:
        parts.append(f"{_plural(len(report.gaps), 'gap')} left open.")
    if not report.gyro:
        parts.append("No gyro on this sensor: turn timing only.")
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
    n_total, n_clean, dur = _turn_summary_parts(report)
    idx = variant_index(report, history_len, 3)

    if decision.state == "waiting":
        pct = max(0.0, min(100.0, (report.received if math.isfinite(report.received) else 0.0) * 100.0))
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
        if n_total > 0 and n_clean < n_total:
            observation = f"Found {_plural(n_total, 'turn')}, with {n_clean} clean after leaving out gaps or rough sections."
        elif n_clean > 0:
            observation = f"Only {_plural(n_clean, 'clean turn')} on this run, which is too few to compare."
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
        if n_clean > 0 and dur is not None:
            observation = f"{_plural(n_clean, 'turn')} recorded, about {dur:.1f} s each. No advice on a warm-up run."
        elif n_clean > 0:
            observation = f"{_plural(n_clean, 'turn')} recorded. No advice on a warm-up run."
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
            "runs": max(1, decision.runs_used),
            "n_turns": max(1, n_clean),
        }
        if decision.rule_id == "wedge":
            params["wedge_deg"] = _safe_nonneg(decision.value or 0.0)
        elif decision.rule_id == "rhythm":
            params["rhythm_cv"] = _safe_nonneg(decision.value or 0.0)
            params["base_cv"] = _safe_nonneg(decision.baseline or 0.0)
            params["dur_clause"] = f"average {dur:.1f} s" if dur is not None else f"{n_clean} clean turns"
        elif decision.rule_id == "boot_lag":
            params["lag_ms"] = _safe_nonneg((decision.value or 0.0) * 1000.0)
        elif decision.rule_id == "inside_ski":
            params["inside_pct"] = _safe_nonneg((decision.value or 0.0) * 100.0)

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
    if not report.gyro:
        headline = STEADY_NO_GYRO_HEADLINES[idx % len(STEADY_NO_GYRO_HEADLINES)]
    elif win_text:
        headline = STEADY_WIN_HEADLINES[idx % len(STEADY_WIN_HEADLINES)]
    elif decision.safety_held and decision.safety_reason == "braking":
        headline = STEADY_BRAKING_HEADLINES[idx % len(STEADY_BRAKING_HEADLINES)]
    elif decision.moved:
        headline = STEADY_MOVED_HEADLINES[idx % len(STEADY_MOVED_HEADLINES)]
    elif decision.compared_same:
        headline = STEADY_SAME_HEADLINES[idx % len(STEADY_SAME_HEADLINES)]
    else:
        headline = STEADY_QUIET_HEADLINES[idx % len(STEADY_QUIET_HEADLINES)]

    base_obs = (
        f"{_plural(n_clean, 'turn')}, about {dur:.1f} s each."
        if n_clean > 0 and dur is not None
        else f"{_plural(n_clean, 'turn')} recorded."
        if n_clean > 0
        else "Run recorded."
    )
    if not report.gyro:
        observation = f"{base_obs} Turn timing only without a gyro, so advice stays quiet."
    elif decision.safety_held and decision.safety_reason == "unknown_context":
        observation = f"{base_obs} Without slope and speed, advice stays quiet."
    elif decision.safety_held:
        observation = f"{base_obs} Staying quiet while you control your speed."
    elif win_text:
        observation = f"{base_obs} Nothing new to work on next lap."
    elif decision.moved:
        observation = f"{base_obs} A single run is not enough to give advice on it."
    elif decision.compared_same:
        observation = f"{base_obs} Everything tracked stayed close to your earlier runs."
    else:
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
