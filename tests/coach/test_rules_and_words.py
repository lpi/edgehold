"""Unit tests for coaching rules, text checker, determinism, safety gates, and CLI."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from edgehold import fixture
from edgehold.coach import cards, rules, words
from edgehold.report import METRICS, Change, Level, Metric, ReviewCard, RunReport, Trace, Turn, review_card, to_json


def make_report(
    run_id: str = "day-2",
    *,
    n_turns: int = 16,
    excluded_turns: int = 0,
    dur_s: float = 2.1,
    speed_mps: float | None = 9.5,
    turn_speeds: list[float] | None = None,
    slope_deg: float | None = 14.0,
    reference: str = "boot",
    gyro: bool = True,
    received: float = 1.0,
    mount_id: str = "day/0",
    rhythm_cv: float | None = 0.14,
    boot_lag_s: float | None = 0.02,
    inside_ski_slope: float | None = 0.94,
    wedge_deg: float | None = None,
    lr_edge_diff_deg: float | None = None,
    edge_travel_deg: float | None = 42.0,
    changes: dict | None = None,
    levels: dict | None = None,
    notes: list[str] | None = None,
    gaps: list | None = None,
    extra_metrics: dict | None = None,
) -> RunReport:
    turns = []
    t = 0.0
    for i in range(n_turns):
        ex = "rough" if i < excluded_turns else ""
        sp = turn_speeds[i] if (turn_speeds is not None and i < len(turn_speeds)) else speed_mps
        tm = {
            "turn_duration_s": Metric(dur_s),
            "speed_mps": Metric(sp) if sp is not None else Metric(None, False, "No speed"),
            "boot_lag_s": Metric(boot_lag_s) if boot_lag_s is not None else Metric(None, False, "Withheld"),
            "inside_ski_slope": Metric(inside_ski_slope) if inside_ski_slope is not None else Metric(None, False, "Withheld"),
            "wedge_deg": Metric(wedge_deg) if (wedge_deg is not None and reference == "flat") else Metric(None, False, "Needs a flat reference today"),
        }
        turns.append(Turn(i, t, t + dur_s, "right" if i % 2 == 0 else "left", tm, ex))
        t += dur_s

    n_clean = n_turns - excluded_turns
    metrics = {
        "turn_count": Metric(n_turns, n=n_turns),
        "turn_duration_s": Metric(dur_s, n=n_clean, sd=0.15) if n_clean >= 3 else Metric(None, False, "Too few turns", n_clean),
        "edge_travel_deg": Metric(edge_travel_deg, n=n_clean, sd=2.0) if (gyro and edge_travel_deg is not None and n_clean >= 4) else Metric(None, False, "Withheld"),
        "speed_mps": Metric(speed_mps, n=n_clean, sd=0.5) if speed_mps is not None else Metric(None, False, "No speed from the phone for this run"),
        "turn_radius_m": Metric(15.0, n=n_clean, sd=1.5) if (gyro and speed_mps is not None and n_clean >= 4) else Metric(None, False, "Withheld"),
        "rhythm_cv": Metric(rhythm_cv, n=n_clean) if (rhythm_cv is not None and n_clean >= 8) else Metric(None, False, "Too few turns", n_clean),
        "boot_lag_s": Metric(boot_lag_s, n=n_clean, sd=0.03) if (gyro and boot_lag_s is not None and n_clean >= 6) else Metric(None, False, "Withheld"),
        "inside_ski_slope": Metric(inside_ski_slope, n=n_clean, sd=0.08) if (gyro and inside_ski_slope is not None and n_clean >= 5) else Metric(None, False, "Withheld"),
        "wedge_deg": Metric(wedge_deg, n=n_clean, sd=1.5) if (gyro and reference == "flat" and wedge_deg is not None and n_clean >= 5) else Metric(None, False, "Needs a flat reference today"),
        "lr_edge_diff_deg": Metric(lr_edge_diff_deg, n=n_clean, sd=2.0) if (gyro and reference == "flat" and lr_edge_diff_deg is not None and n_clean >= 8) else Metric(None, False, "Needs a flat reference today"),
    }
    if extra_metrics:
        metrics.update(extra_metrics)

    traces = [Trace("left", [0.0, 1.0], [0.0, 20.0]), Trace("right", [0.0, 1.0], [0.0, 20.0])] if (gyro and reference != "none") else []
    return RunReport(
        run_id=run_id,
        t0_utc="2026-12-25T10:00:00Z",
        duration_s=t,
        received=received,
        reference=reference,
        gyro=gyro,
        metrics=metrics,
        turns=turns,
        traces=traces,
        gaps=gaps or [],
        notes=notes or [],
        mount_id=mount_id,
        slope_deg=slope_deg,
        changes=changes or {},
        levels=levels or {},
    )


def test_all_templates_pass_checker():
    assert words.check_all_templates() == []
    for focus, variants in words.FOCUS_TEMPLATES.items():
        assert len(variants) >= 3, focus
        headlines = {v["headline"] for v in variants}
        assert len(headlines) >= 3, f"{focus} should have 3 distinct headlines"


@pytest.mark.parametrize(
    ("text", "role", "state", "rule_id", "expected_tag"),
    [
        ("Don't lean back in your turns.", "headline", "focus", "boot_lag", "negative"),
        ("Never ski in a wedge on blue runs.", "drill", "focus", "wedge", "negative"),
        ("Your inside ski is lazy and weak.", "observation", "focus", "inside_ski", "blame"),
        ("Drive your outside knee and keep your shoulders square.", "drill", "focus", "inside_ski", "unobservable"),
        ("Put more weight and pressure on the outside foot.", "headline", "focus", "boot_lag", "unobservable"),
        ("Lean harder and ski faster on steeper slopes.", "drill", "focus", "boot_lag", "speed_or_risk"),
        ("Try to get more edge in every turn.", "headline", "focus", "inside_ski", "speed_or_risk"),
        ("Exact true edge angle is symmetric left and right.", "observation", "steady", "steady", "accuracy_or_symmetry"),
        ("Check your phone while skiing down the run.", "drill", "focus", "rhythm", "distraction"),
        ("Tip both skis to 42 deg on each turn.", "headline", "focus", "inside_ski", "focus_headline_has_digits"),
        ("One two three four five six seven eight nine ten eleven twelve thirteen.", "headline", "focus", "rhythm", "headline_too_long"),
        ("Boot lag dropped to nan ms on this run.", "observation", "focus", "boot_lag", "broken_number"),
        ("Boot lag dropped to -0 ms on this run.", "observation", "focus", "boot_lag", "broken_number"),
        ("More edge travel than yesterday (48 deg vs 40 deg).", "win", "steady", "steady", "context_in_win"),
        ("Faster speed than earlier runs (12 m/s vs 9 m/s).", "win", "steady", "steady", "context_in_win"),
        ("Boots tipped at different times across recent runs.", "observation", "focus", "boot_lag", "focus_observation_missing_number"),
        ("Link six turns in a row on the fall line.", "drill", "focus", "rhythm", "focus_drill_missing_easier_ground"),
        ("A wedge helps slow down on easy ground.", "drill", "focus", "wedge", "wedge_drill_missing_parallel"),
        ("First run recorded.", "headline", "warmup", "warmup", "warmup_missing_learning_boots"),
    ],
)
def test_checker_rejects_rule_violations(text, role, state, rule_id, expected_tag):
    hits = words.check_text(text, role=role, state=state, rule_id=rule_id)
    assert any(expected_tag in h for h in hits), f"Expected {expected_tag} in {hits} for {text!r}"


def test_same_report_gives_same_card():
    h0 = make_report("day-1")
    h1 = make_report("day-2")
    r = make_report(
        "day-3",
        boot_lag_s=0.16,
        levels={"boot_lag_s": Level("present", 0.16, 0.06, ["day-1", "day-2", "day-3"])},
    )
    c1 = cards.card(r, [h0, h1])
    c2 = cards.card(r, [h0, h1])
    assert c1 == c2
    assert to_json(c1) == to_json(c2)
    assert review_card(to_json(c1)) == c1


def test_variants_rotate_across_a_day():
    h = [make_report(f"day-{i}") for i in range(5)]
    headlines = []
    for k in range(3):
        r = make_report(
            f"day-{k + 3}",
            boot_lag_s=0.15,
            levels={"boot_lag_s": Level("present", 0.15, 0.06, ["day-0", "day-1", f"day-{k + 3}"])},
        )
        c = cards.card(r, h[: k + 2])
        assert c.state == "focus" and c.rule_id == "boot_lag"
        headlines.append(c.headline)
    assert len(set(headlines)) == 3


def test_warmup_run_is_silent_even_with_strong_faults():
    r = make_report(
        "day-1",
        reference="flat",
        slope_deg=8.0,
        speed_mps=4.5,
        wedge_deg=18.0,
        boot_lag_s=0.25,
        inside_ski_slope=0.50,
        levels={
            "wedge_deg": Level("present", 18.0, 5.0, ["a", "b", "day-1"]),
            "boot_lag_s": Level("present", 0.25, 0.06, ["a", "b", "day-1"]),
            "inside_ski_slope": Level("present", 0.50, 0.70, ["a", "b", "day-1"]),
        },
        changes={"rhythm_cv": Change("up", 0.20, 0.10, ["a", "b"])},
    )
    c = cards.card(r, history=[])
    assert c.state == "warmup" and c.rule_id == "warmup"
    assert "learning" in c.headline.lower() and "boot" in c.headline.lower()
    assert c.win == "" and c.drill == ""
    assert words.check_card(c) == []


def test_waiting_and_not_enough_states():
    w_rep = make_report("day-6", received=0.72, notes=["Sync still in progress (72%)."])
    wc = cards.card(w_rep, [make_report("day-1")])
    assert wc.state == "waiting" and wc.rule_id == "waiting" and wc.win == "" and wc.drill == ""
    assert "72%" in wc.observation

    wc2 = cards.card(make_report("day-6"), [make_report("day-1")], waiting=True)
    assert wc2.state == "waiting"

    few = make_report("day-3", n_turns=8, excluded_turns=6, reference="none")
    fc = cards.card(few, [make_report("day-1")])
    assert fc.state == "not_enough" and fc.rule_id == "not_enough" and fc.win == "" and fc.drill == ""
    assert words.check_card(fc) == []


def test_focus_priority_order():
    hist = [make_report("day-1"), make_report("day-2")]
    gentle_hist = [
        make_report("day-1", reference="flat", slope_deg=8.0, speed_mps=5.0, wedge_deg=14.0),
        make_report("day-2", reference="flat", slope_deg=8.0, speed_mps=5.0, wedge_deg=14.0),
    ]
    all_levels = {
        "wedge_deg": Level("present", 14.0, 5.0, ["day-1", "day-2", "day-3"]),
        "boot_lag_s": Level("present", 0.16, 0.06, ["day-1", "day-2", "day-3"]),
        "inside_ski_slope": Level("present", 0.58, 0.70, ["day-1", "day-2", "day-3"]),
    }
    rhythm_up = {"rhythm_cv": Change("up", 0.16, 0.10, ["day-1", "day-2"])}

    # 1. Wedge wins first when flat ref + easy ground + gentle steady speed across all 3 runs
    r1 = make_report("day-3", reference="flat", slope_deg=8.0, speed_mps=5.0, wedge_deg=14.0, boot_lag_s=0.16, inside_ski_slope=0.58, rhythm_cv=0.30, levels=all_levels, changes=rhythm_up)
    c1 = cards.card(r1, gentle_hist)
    assert c1.state == "focus" and c1.rule_id == "wedge"

    # 2. Without flat ref (or steeper ground), rhythm wins over boot_lag and inside_ski
    r2 = make_report("day-3", reference="boot", slope_deg=15.0, speed_mps=10.0, boot_lag_s=0.16, inside_ski_slope=0.58, rhythm_cv=0.30, levels=all_levels, changes=rhythm_up)
    c2 = cards.card(r2, hist)
    assert c2.state == "focus" and c2.rule_id == "rhythm"

    # 3. Without rhythm change, boot_lag wins over inside_ski
    r3 = make_report("day-3", reference="boot", slope_deg=15.0, speed_mps=10.0, boot_lag_s=0.16, inside_ski_slope=0.58, levels=all_levels, changes={"rhythm_cv": Change("same", 0.01, 0.10, ["day-1", "day-2"])})
    c3 = cards.card(r3, hist)
    assert c3.state == "focus" and c3.rule_id == "boot_lag"

    # 4. Without boot_lag, inside_ski wins
    r4 = make_report(
        "day-3",
        reference="boot",
        slope_deg=15.0,
        speed_mps=10.0,
        boot_lag_s=0.02,
        inside_ski_slope=0.58,
        levels={"boot_lag_s": Level("absent", 0.02, 0.06, ["day-1", "day-2", "day-3"]), "inside_ski_slope": all_levels["inside_ski_slope"]},
    )
    c4 = cards.card(r4, hist)
    assert c4.state == "focus" and c4.rule_id == "inside_ski"


def test_safety_wedge_and_braking_never_criticised():
    hist = [make_report("day-1"), make_report("day-2")]
    wedge_lvl = {"wedge_deg": Level("present", 16.0, 5.0, ["day-1", "day-2", "day-3"])}
    lag_lvl = {"boot_lag_s": Level("present", 0.18, 0.06, ["day-1", "day-2", "day-3"])}

    # Safety wedge on steep ground (18 deg) -> steady, NO wedge cue
    c_steep_wedge = cards.card(make_report("day-3", reference="flat", slope_deg=18.0, speed_mps=5.5, wedge_deg=16.0, levels=wedge_lvl), hist)
    assert c_steep_wedge.state == "steady" and c_steep_wedge.rule_id == "steady"

    # Safety wedge while speed is falling (7.0 -> 3.5 m/s) even on easy ground -> steady, NO wedge cue
    slowing = [7.0 - 0.25 * i for i in range(16)]
    c_slow_wedge = cards.card(make_report("day-3", reference="flat", slope_deg=9.0, speed_mps=5.2, turn_speeds=slowing, wedge_deg=16.0, levels=wedge_lvl), hist)
    assert c_slow_wedge.state == "steady" and c_slow_wedge.rule_id == "steady"

    # Wedge with unknown slope or unknown speed -> steady, NO wedge cue
    c_no_slope = cards.card(make_report("day-3", reference="flat", slope_deg=None, speed_mps=5.0, wedge_deg=16.0, levels=wedge_lvl), hist)
    c_no_speed = cards.card(make_report("day-3", reference="flat", slope_deg=8.0, speed_mps=None, wedge_deg=16.0, levels=wedge_lvl), hist)
    assert c_no_slope.state == "steady" and c_no_speed.state == "steady"

    # Falling speed, steep ground (>24 deg), unknown slope, or unknown speed blocks boot_lag & inside_ski too
    for bad_kw in (
        dict(slope_deg=26.0, speed_mps=8.0),
        dict(slope_deg=14.0, speed_mps=5.2, turn_speeds=slowing),
        dict(slope_deg=None, speed_mps=9.0),
        dict(slope_deg=14.0, speed_mps=None),
    ):
        c = cards.card(make_report("day-3", boot_lag_s=0.18, levels=lag_lvl, **bad_kw), hist)
        assert c.state == "steady", f"Expected steady for {bad_kw}, got {c}"

    # Rhythm IS still allowed when slope is unknown (it does not push a braking skier to go faster)
    c_rhy = cards.card(make_report("day-3", slope_deg=None, speed_mps=None, rhythm_cv=0.30, changes={"rhythm_cv": Change("up", 0.16, 0.10, ["day-1", "day-2"])}), hist)
    assert c_rhy.state == "focus" and c_rhy.rule_id == "rhythm"


def test_context_and_research_metrics_are_never_cue_or_win():
    hist = [make_report("day-1"), make_report("day-2")]
    r = make_report(
        "day-3",
        edge_travel_deg=55.0,
        speed_mps=14.0,
        changes={
            "edge_travel_deg": Change("up", 14.0, 4.0, ["day-1", "day-2"]),
            "speed_mps": Change("up", 4.5, 1.0, ["day-1", "day-2"]),
            "turn_duration_s": Change("down", -0.6, 0.3, ["day-1", "day-2"]),
            "rhythm_cv": Change("same", -0.02, 0.10, ["day-1", "day-2"]),
        },
        extra_metrics={
            "edge_build_frac": Metric(0.75, n=16),
            "skid_class": Metric("skidded", n=16),
            "skid_index": Metric(0.85, n=16),
            "slip_growth_deg": Metric(18.0, n=16),
            "extra_turning_deg": Metric(14.0, n=16),
            "vibration_ratio": Metric(3.5, n=16),
            "peak_edge_deg": Metric(58.0, n=16),
        },
    )
    c = cards.card(r, hist)
    assert c.state == "steady" and c.win == "" and c.drill == ""
    assert "no clear difference" in (c.headline + " " + c.observation).lower()


def test_small_changes_give_no_clear_difference():
    hist = [make_report("day-1")]
    r = make_report(
        "day-2",
        rhythm_cv=0.16,
        changes={
            "rhythm_cv": Change("same", 0.02, 0.10, ["day-1"], "No clear difference"),
            "edge_travel_deg": Change("same", 1.5, 4.0, ["day-1"], "No clear difference"),
        },
    )
    c = cards.card(r, hist)
    assert c.state == "steady" and c.win == ""
    assert "no clear difference" in c.headline.lower()


def test_missing_data_never_becomes_praise_and_win_requires_two_runs():
    hist = [make_report("day-1"), make_report("day-2")]

    # Invalid metric with a Change("down") must NEVER become praise
    r_invalid = make_report(
        "day-3",
        rhythm_cv=None,
        boot_lag_s=None,
        changes={
            "rhythm_cv": Change("down", -0.15, 0.10, ["day-1", "day-2"]),
            "boot_lag_s": Change("down", -0.10, 0.06, ["day-1", "day-2"]),
        },
    )
    c_inv = cards.card(r_invalid, hist)
    assert c_inv.win == ""

    # Valid improvement against only 1 earlier run -> NO win (SPEC requires >= 2 earlier runs)
    r_one = make_report(
        "day-2",
        rhythm_cv=0.09,
        changes={"rhythm_cv": Change("down", -0.14, 0.10, ["day-1"])},
    )
    assert cards.card(r_one, [make_report("day-1")]).win == ""

    # Valid improvement against 2 earlier runs -> win appears!
    r_two = make_report(
        "day-3",
        rhythm_cv=0.09,
        changes={"rhythm_cv": Change("down", -0.14, 0.10, ["day-1", "day-2"])},
    )
    c_two = cards.card(r_two, hist)
    assert c_two.state == "steady" and c_two.win != "" and "9%" in c_two.win
    assert words.check_card(c_two) == []


def test_no_gyro_gives_no_rhythm_cue_or_win():
    hist = [make_report("day-1", gyro=False, reference="none"), make_report("day-2", gyro=False, reference="none")]
    r_up = make_report("day-3", gyro=False, reference="none", rhythm_cv=0.35, changes={"rhythm_cv": Change("up", 0.20, 0.10, ["day-1", "day-2"])})
    r_dn = make_report("day-3", gyro=False, reference="none", rhythm_cv=0.08, changes={"rhythm_cv": Change("down", -0.18, 0.10, ["day-1", "day-2"])})
    c_up = cards.card(r_up, hist)
    c_dn = cards.card(r_dn, hist)
    assert c_up.state == "steady" and c_up.win == "" and c_up.trace_mode == "timing"
    assert c_dn.state == "steady" and c_dn.win == "" and c_dn.trace_mode == "timing"


def test_cli_and_webengine_bridge(tmp_path, capsys):
    out_dir = tmp_path / "cards"
    assert cards.main([str(fixture.DIR / "run_report.json"), "--out", str(out_dir), "--json"]) == 0
    captured = capsys.readouterr().out
    c = review_card(captured)
    assert c.state == "warmup" and (out_dir / "fixture.card.json").exists()

    # Bad / missing file returns 2 with clean message on stderr
    assert cards.main([str(tmp_path / "missing.json")]) == 2
    assert "Traceback" not in capsys.readouterr().err

    # Webengine bridge uses edgehold.coach.cards.card automatically
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root))
    try:
        import webengine.bridge as bridge

        assert bridge.COACH == "edgehold.coach"
        res = json.loads(bridge.analyse_bytes((fixture.DIR / "linked_turns.skr").read_bytes(), "linked_turns.skr", "[]"))
        assert res["ok"] is True and len(res["cards"]) == 1
        assert res["cards"][0]["state"] == "warmup"
    finally:
        sys.path.remove(str(root))


def test_a_moved_number_is_not_called_unchanged():
    """A strong stem on its first run: the lag moved by 0.34 s, the rule must wait for 3 runs, and the card said "everything tracked stayed close to your earlier runs"."""
    from edgehold.validate.rungs.r6_coach import is_no_clear_diff
    same, up = Change("same", 0.0, 0.06, ["r1"]), Change("up", 0.34, 0.06, ["r1"])
    prior = [make_report("r1")]
    moved = cards.card(make_report("r2", boot_lag_s=0.36, changes={"boot_lag_s": up, "rhythm_cv": same}), prior)
    assert moved.state == "steady" and "No clear difference" not in moved.headline and "stayed close" not in moved.observation and not is_no_clear_diff(moved)
    faster = cards.card(make_report("r2", changes={"speed_mps": up, "rhythm_cv": same}), prior)
    assert "stayed close" not in faster.observation and is_no_clear_diff(faster)
    calm = cards.card(make_report("r2", changes={"boot_lag_s": same, "rhythm_cv": same}), prior)
    assert "stayed close" in calm.observation and is_no_clear_diff(calm)
