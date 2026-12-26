"""Regression, safety, wording, and fuzz tests for b2-coach (review/r-coach.md findings 1, 7, 10 + b2 requirements)."""
from __future__ import annotations

import math

import numpy as np
import pytest

from edgehold.analysis import metrics as M
from edgehold.coach import cards, rules, words
from edgehold.report import Change, Level, Metric, ReviewCard, RunReport, Trace, Turn, review_card, to_json

from test_rules_and_words import make_report


# ---------------------------------------------------------------------------
# (1) SAFETY: every run behind a wedge cue must itself be easy, gentle, steady
# ---------------------------------------------------------------------------

def test_wedge_safety_rejects_steeper_faster_prior_runs():
    """probe_coach.py section A: two 18 deg / 10.5 m/s safety wedges + one 12.5 deg / 7.8 m/s gentle run."""
    r1 = make_report("w-1", reference="flat", slope_deg=18.0, speed_mps=10.5, wedge_deg=16.0)
    r2 = make_report("w-2", reference="flat", slope_deg=18.0, speed_mps=10.5, wedge_deg=16.0)
    r3 = make_report("w-3", reference="flat", slope_deg=12.5, speed_mps=7.8, wedge_deg=12.0)
    M.against(r2, [r1])
    M.against(r3, [r1, r2])
    c = cards.card(r3, [r1, r2])
    assert c.rule_id != "wedge", f"Wedge cue must not pool steeper/faster prior runs: {c}"
    assert "3 gentle runs" not in c.observation.lower()
    assert words.check_card(c) == []


def test_wedge_safety_rejects_prior_slowing_run():
    """A gentle-slope prior run where speed fell steadily cannot back a wedge invitation."""
    slowing = [7.5 - 0.3 * i for i in range(16)]
    r1 = make_report("ws-1", reference="flat", slope_deg=9.0, speed_mps=5.2, turn_speeds=slowing, wedge_deg=14.0)
    r2 = make_report("ws-2", reference="flat", slope_deg=9.0, speed_mps=5.2, wedge_deg=14.0)
    r3 = make_report("ws-3", reference="flat", slope_deg=9.0, speed_mps=5.2, wedge_deg=14.0)
    M.against(r2, [r1])
    M.against(r3, [r1, r2])
    c = cards.card(r3, [r1, r2])
    assert c.rule_id != "wedge"
    assert words.check_card(c) == []


def test_wedge_fires_only_when_three_gentle_steady_runs_exist():
    """Three gentle steady runs plus an unrelated steeper safety-wedge run in between still uses only the 3 gentle runs."""
    g1 = make_report("g-1", reference="flat", slope_deg=8.0, speed_mps=5.0, wedge_deg=12.0)
    g2 = make_report("g-2", reference="flat", slope_deg=8.5, speed_mps=5.2, wedge_deg=12.0)
    steep = make_report("s-1", reference="flat", slope_deg=14.0, speed_mps=8.0, wedge_deg=24.0)
    g3 = make_report("g-3", reference="flat", slope_deg=8.0, speed_mps=5.0, wedge_deg=12.0)
    hist = [g1, g2, steep]
    M.against(g3, hist)
    c = cards.card(g3, hist)
    assert c.state == "focus" and c.rule_id == "wedge"
    # Value must reflect the 3 gentle 12 deg runs, not the 24 deg steep safety wedge
    assert "12°" in c.observation
    assert words.check_card(c) == []


def test_level_does_not_survive_cure():
    """b2-page #732: once the current run is inside the limit, a stale 3-run mean Level('present') must not keep coaching it."""
    hist = [
        make_report("cure-1", boot_lag_s=0.45, inside_ski_slope=0.50, reference="flat", slope_deg=8.0, speed_mps=5.0, wedge_deg=18.0),
        make_report("cure-2", boot_lag_s=0.45, inside_ski_slope=0.50, reference="flat", slope_deg=8.0, speed_mps=5.0, wedge_deg=18.0),
        make_report("cure-3", boot_lag_s=0.45, inside_ski_slope=0.50, reference="flat", slope_deg=8.0, speed_mps=5.0, wedge_deg=18.0),
    ]
    # Run 4: skier fixed boot lag (20 ms), inside ski (94%), and wedge (2 deg), even though 3-run means stay over limit
    r4 = make_report(
        "cure-4",
        reference="flat",
        slope_deg=8.0,
        speed_mps=5.0,
        boot_lag_s=0.02,
        inside_ski_slope=0.94,
        wedge_deg=2.0,
        changes={"boot_lag_s": Change("down", -0.43, 0.06, ["cure-1", "cure-2", "cure-3"])},
        levels={
            "boot_lag_s": Level("present", 0.31, 0.105, ["cure-2", "cure-3", "cure-4"]),
            "inside_ski_slope": Level("present", 0.65, 0.70, ["cure-2", "cure-3", "cure-4"]),
            "wedge_deg": Level("present", 12.7, 5.0, ["cure-2", "cure-3", "cure-4"]),
        },
    )
    c4 = cards.card(r4, hist)
    assert c4.state == "steady", f"Cured run must not receive stale level focus: {c4}"
    assert "20 ms" in c4.win and "450 ms" in c4.win, c4.win
    assert words.check_card(c4) == []


# ---------------------------------------------------------------------------
# (2) No rhythm cue while braking or on steep ground (> STEEP_SLOPE_DEG)
# ---------------------------------------------------------------------------

def test_rhythm_held_back_while_braking_or_steep():
    """probe_coach.py section E: rhythm must not fire while actively slowing or on steep ground."""
    hist = [make_report("b-1"), make_report("b-2")]
    slowing = [12.0 - 0.5 * i for i in range(14)]

    # Steep 28 deg + slowing (exact probe_coach.py section E)
    r_steep_slow = make_report(
        "sr-3",
        n_turns=14,
        slope_deg=28.0,
        speed_mps=8.5,
        turn_speeds=slowing,
        rhythm_cv=0.31,
        changes={"rhythm_cv": Change("up", 0.16, 0.10, ["b-1", "b-2"])},
    )
    c1 = cards.card(r_steep_slow, hist)
    assert c1.state == "steady" and c1.rule_id == "steady"
    assert words.check_card(c1) == []

    # Actively slowing on moderate 14 deg slope (e.g. safety wedge / deliberate braking)
    r_slow = make_report(
        "sr-4",
        n_turns=14,
        slope_deg=14.0,
        speed_mps=8.5,
        turn_speeds=slowing,
        rhythm_cv=0.31,
        changes={"rhythm_cv": Change("up", 0.16, 0.10, ["b-1", "b-2"])},
    )
    c2 = cards.card(r_slow, hist)
    assert c2.state == "steady" and c2.rule_id == "steady"

    # Steep black pitch (>24 deg) without slowing
    r_steep = make_report(
        "sr-5",
        n_turns=14,
        slope_deg=26.0,
        speed_mps=9.0,
        rhythm_cv=0.31,
        changes={"rhythm_cv": Change("up", 0.16, 0.10, ["b-1", "b-2"])},
    )
    c3 = cards.card(r_steep, hist)
    assert c3.state == "steady" and c3.rule_id == "steady"

    # Normal steady run on 15 deg blue/red groomer -> rhythm STILL fires
    r_normal = make_report(
        "sr-6",
        n_turns=14,
        slope_deg=15.0,
        speed_mps=9.5,
        rhythm_cv=0.31,
        changes={"rhythm_cv": Change("up", 0.16, 0.10, ["b-1", "b-2"])},
    )
    c4 = cards.card(r_normal, hist)
    assert c4.state == "focus" and c4.rule_id == "rhythm"


# ---------------------------------------------------------------------------
# (3) Wins: no fake 0 for -25 ms / -2.5 deg; "close to 0" only when truly close;
#     no win when slope or speed is unknown
# ---------------------------------------------------------------------------

def test_wins_never_clamp_negative_lag_or_wedge_to_zero():
    """probe_coach.py section B1: -25 ms lag and -2.5 deg wedge must never be printed as 0."""
    hist = [make_report("b-1", boot_lag_s=0.08), make_report("b-2", boot_lag_s=0.08)]
    r_neg_lag = make_report(
        "b-3",
        boot_lag_s=-0.025,
        changes={"boot_lag_s": Change("down", -0.105, 0.06, ["b-1", "b-2"])},
    )
    c_lag = cards.card(r_neg_lag, hist)
    assert c_lag.win == "", f"-25 ms lag must not produce a fake 0 ms win: {c_lag.win!r}"
    assert words.check_card(c_lag) == []

    r_neg_wedge = make_report(
        "bw-3",
        reference="flat",
        slope_deg=9.0,
        speed_mps=5.5,
        wedge_deg=-2.5,
        changes={"wedge_deg": Change("down", -12.5, 5.0, ["b-1", "b-2"])},
    )
    c_wedge = cards.card(r_neg_wedge, hist)
    assert c_wedge.win == "", f"-2.5 deg wedge must not produce a fake 0 deg win: {c_wedge.win!r}"
    assert words.check_card(c_wedge) == []


def test_wins_show_close_to_zero_only_when_close_to_zero():
    hist = [make_report("z-1", boot_lag_s=0.10), make_report("z-2", boot_lag_s=0.10)]
    r_near_lag = make_report(
        "z-3",
        boot_lag_s=0.002,
        changes={"boot_lag_s": Change("down", -0.098, 0.06, ["z-1", "z-2"])},
    )
    c_lag = cards.card(r_near_lag, hist)
    assert "close to 0 ms" in c_lag.win.lower(), c_lag.win
    assert words.check_card(c_lag) == []

    r_near_wedge = make_report(
        "zw-3",
        reference="flat",
        slope_deg=9.0,
        speed_mps=5.5,
        wedge_deg=0.3,
        changes={"wedge_deg": Change("down", -9.7, 5.0, ["z-1", "z-2"])},
    )
    c_wedge = cards.card(r_near_wedge, hist)
    assert "close to 0°" in c_wedge.win.lower(), c_wedge.win
    assert words.check_card(c_wedge) == []


def test_no_win_when_slope_or_speed_is_unknown():
    """probe_coach.py section B2: no win when slope or speed is unknown."""
    hist = [make_report("u-1", boot_lag_s=0.16), make_report("u-2", boot_lag_s=0.16)]
    for ctx in (
        dict(slope_deg=None, speed_mps=None),
        dict(slope_deg=None, speed_mps=9.5),
        dict(slope_deg=14.0, speed_mps=None),
    ):
        r = make_report(
            "u-3",
            boot_lag_s=0.02,
            inside_ski_slope=0.58,
            changes={"boot_lag_s": Change("down", -0.14, 0.06, ["u-1", "u-2"])},
            levels={"inside_ski_slope": Level("present", 0.58, 0.70, ["u-1", "u-2", "u-3"])},
            **ctx,
        )
        c = cards.card(r, hist)
        assert c.win == "", f"Must not award win under {ctx}: {c.win!r}"
        assert words.check_card(c) == []


# ---------------------------------------------------------------------------
# (4) "Two more similar runs will tell" only for actionable fault-direction moves
# ---------------------------------------------------------------------------

def test_moved_warning_not_shown_for_lr_diff_or_run2_improvement():
    """probe_coach.py section C: lr_edge_diff_deg and Run 2 improvements must not trigger 'moved' warnings."""
    hist = [make_report("m-1"), make_report("m-2")]

    # lr_edge_diff_deg has no focus or win rule -> never triggers STEADY_MOVED_HEADLINES
    r_lr = make_report(
        "lr-2",
        reference="flat",
        lr_edge_diff_deg=12.0,
        changes={"lr_edge_diff_deg": Change("up", 10.0, 8.0, ["m-1"])},
    )
    for k in range(3):
        c = cards.card(r_lr, hist[: max(1, k + 1)])
        assert c.headline not in words.STEADY_MOVED_HEADLINES, c
        assert "not enough to give advice" not in c.observation.lower()

    # rhythm_cv improving on Run 2 (1 earlier run) -> NOT a warning
    r_rhy_imp = make_report(
        "ri-2",
        rhythm_cv=0.10,
        changes={"rhythm_cv": Change("down", -0.14, 0.10, ["m-1"])},
    )
    c_imp = cards.card(r_rhy_imp, [hist[0]])
    assert c_imp.headline not in words.STEADY_MOVED_HEADLINES, c_imp
    assert "not enough to give advice" not in c_imp.observation.lower()
    assert words.check_card(c_imp) == []

    # boot_lag_s improving on Run 2 -> NOT a warning
    r_lag_imp = make_report(
        "li-2",
        boot_lag_s=0.04,
        changes={"boot_lag_s": Change("down", -0.12, 0.06, ["m-1"])},
    )
    c_limp = cards.card(r_lag_imp, [hist[0]])
    assert c_limp.headline not in words.STEADY_MOVED_HEADLINES, c_limp

    # wedge_deg moving up on steep ground -> NOT a warning (cannot lead to a wedge cue there)
    r_steep_w = make_report(
        "sw-2",
        reference="flat",
        slope_deg=18.0,
        speed_mps=10.5,
        wedge_deg=14.0,
        changes={"wedge_deg": Change("up", 8.0, 5.0, ["m-1"])},
    )
    c_sw = cards.card(r_steep_w, [hist[0]])
    assert c_sw.headline not in words.STEADY_MOVED_HEADLINES, c_sw

    # boot_lag_s moving UP in the fault direction on normal steady ground -> DOES trigger moved!
    r_lag_up = make_report(
        "lu-2",
        boot_lag_s=0.18,
        changes={"boot_lag_s": Change("up", 0.14, 0.06, ["m-1"])},
    )
    c_lup = cards.card(r_lag_up, [hist[0]])
    assert c_lup.headline in words.STEADY_MOVED_HEADLINES, c_lup
    assert len(words.STEADY_MOVED_HEADLINES) >= 3


# ---------------------------------------------------------------------------
# (5) Unknown slope or speed -> headline says that, never "No clear difference"
# ---------------------------------------------------------------------------

def test_unknown_slope_or_speed_headline_says_so():
    """probe_coach.py section D: unknown slope or speed never prints 'No clear difference'."""
    hist = [make_report("uk-1"), make_report("uk-2")]
    cases = [
        (dict(slope_deg=None, speed_mps=None), ("slope", "speed")),
        (dict(slope_deg=None, speed_mps=9.5), ("slope",)),
        (dict(slope_deg=14.0, speed_mps=None), ("speed",)),
    ]
    for ctx, expected_words in cases:
        for with_level in (True, False):
            lv = {"boot_lag_s": Level("present", 0.16, 0.06, ["uk-1", "uk-2", "uk-3"])} if with_level else {}
            for m_id in ("ukA", "ukB", "ukC"):
                r = make_report(
                    "uk-3",
                    mount_id=m_id,
                    boot_lag_s=0.16 if with_level else 0.02,
                    levels=lv,
                    changes={"rhythm_cv": Change("same", 0.01, 0.10, ["uk-1", "uk-2"])},
                    **ctx,
                )
                c = cards.card(r, hist)
                assert c.state == "steady"
                assert "no clear difference" not in c.headline.lower(), c.headline
                for w in expected_words:
                    assert w in c.headline.lower(), f"Expected {w!r} in headline {c.headline!r}"
                assert words.check_card(c) == []


# ---------------------------------------------------------------------------
# (6) Words: percent not spread; boot not ski for sensor observations/wins;
#     no "keeping speed steady" when speed fell
# ---------------------------------------------------------------------------

def test_wording_percent_boot_and_braking_copy():
    hist = [make_report("w-1"), make_report("w-2")]

    # Rhythm focus says percent ("varied by 29%"), never "spread"
    for k in range(3):
        r = make_report(
            f"rhy-{k}",
            mount_id=f"rhy/{k}",
            rhythm_cv=0.29,
            changes={"rhythm_cv": Change("up", 0.17, 0.10, ["w-1", "w-2"])},
        )
        c = cards.card(r, hist[: max(1, k + 1)])
        assert c.state == "focus" and c.rule_id == "rhythm"
        assert "spread" not in c.observation.lower(), c.observation
        assert "29%" in c.observation, c.observation
        assert words.check_card(c) == []

    # Rhythm win says percent, never "spread"
    for k in range(3):
        r = make_report(
            f"rw-{k}",
            mount_id=f"rw/{k}",
            rhythm_cv=0.11,
            changes={"rhythm_cv": Change("down", -0.13, 0.10, ["w-1", "w-2"])},
        )
        c = cards.card(r, hist)
        assert c.win != "" and "spread" not in c.win.lower() and "11%" in c.win, c.win

    # All sensor observation & win templates say "boot", never "ski"
    for rule_id, variants in words.FOCUS_TEMPLATES.items():
        for tmpl in variants:
            assert "ski" not in tmpl["observation"].lower(), f"{rule_id} observation says 'ski': {tmpl['observation']}"
    for metric_name, variants in words.WIN_TEMPLATES.items():
        for tmpl in variants:
            assert "ski" not in tmpl.lower(), f"{metric_name} win says 'ski': {tmpl}"

    # No braking headline says "keeping speed steady"
    for h in words.STEADY_BRAKING_HEADLINES:
        assert "keeping speed steady" not in h.lower(), h


# ---------------------------------------------------------------------------
# (7) Bad / negative turn duration never crashes cards.card()
# ---------------------------------------------------------------------------

def test_negative_turn_duration_never_crashes():
    """probe_coach.py section F: slightly negative turn_duration_s (-0.001) must not crash."""
    h = [make_report("p-0")]
    r_focus = make_report("c-1", dur_s=2.1, rhythm_cv=0.30, changes={"rhythm_cv": Change("up", 0.15, 0.10, ["p-0"])})
    r_focus.metrics["turn_duration_s"] = Metric(-0.001, n=14, sd=0.1)
    for k in range(3):
        c = cards.card(r_focus, [make_report(f"p-{j}") for j in range(k + 1)])
        assert words.check_card(c) == []

    r_steady = make_report("c-2", dur_s=2.1)
    r_steady.metrics["turn_duration_s"] = Metric(-0.001, n=14, sd=0.1)
    c2 = cards.card(r_steady, h)
    assert words.check_card(c2) == []


# ---------------------------------------------------------------------------
# (8) Flagged slip, changed mounting, or "check left and right" -> one calm sentence, no advice
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("notes", "expected_tokens"),
    [
        (["Left sensor slipped during this run."], ("slip", "shift", "moved")),
        (["Mounting changed since earlier runs."], ("mount", "position", "shifted")),
        (["Check left and right sensors: boots may be swapped."], ("left and right",)),
    ],
)
def test_sensor_integrity_flags_give_calm_sentence_and_no_advice(notes, expected_tokens):
    hist = [
        make_report("s-1", reference="flat", slope_deg=8.0, speed_mps=5.0, wedge_deg=14.0, boot_lag_s=0.18),
        make_report("s-2", reference="flat", slope_deg=8.0, speed_mps=5.0, wedge_deg=14.0, boot_lag_s=0.18),
    ]
    r = make_report(
        "s-3",
        reference="flat",
        slope_deg=8.0,
        speed_mps=5.0,
        wedge_deg=14.0,
        boot_lag_s=0.18,
        rhythm_cv=0.32,
        notes=notes,
        levels={
            "wedge_deg": Level("present", 14.0, 5.0, ["s-1", "s-2", "s-3"]),
            "boot_lag_s": Level("present", 0.18, 0.06, ["s-1", "s-2", "s-3"]),
        },
        changes={
            "rhythm_cv": Change("up", 0.18, 0.10, ["s-1", "s-2"]),
            "inside_ski_slope": Change("up", 0.35, 0.30, ["s-1", "s-2"]),
        },
    )
    c = cards.card(r, hist)
    assert c.state == "steady" and c.rule_id == "steady"
    assert c.win == "" and c.drill == ""
    combined = f"{c.headline} {c.observation}".lower()
    assert any(tok in combined for tok in expected_tokens), f"Expected one of {expected_tokens} in {combined!r}"
    assert words.check_card(c) == []


def test_b2_metrics_checks_interface_and_forbidden_word_fallback():
    """Supports b2-metrics RunReport.checks (Check(code, side, t, text)) and falls back cleanly if text breaks check_text."""
    from types import SimpleNamespace

    hist = [make_report("ck-1"), make_report("ck-2")]
    for code, raw_text, expected in (
        ("slipped", "Left boot sensor moved during this run, so tilt was withheld.", "left boot sensor moved"),
        ("moved", "Right sensor sits in a new position, so the flat reference was cleared.", "new position"),
        # Deliberately include forbidden word 'wrong' to verify fallback keeps check_card() clean
        ("left_right", "The sensors may be on the wrong boots.", "left and right"),
    ):
        r = make_report(
            "ck-3",
            boot_lag_s=0.18,
            levels={"boot_lag_s": Level("present", 0.18, 0.06, ["ck-1", "ck-2", "ck-3"])},
        )
        r.checks = [SimpleNamespace(code=code, side="left", t=12.0, text=raw_text)]
        c = cards.card(r, hist)
        assert c.state == "steady" and c.win == "" and c.drill == ""
        assert expected in f"{c.headline} {c.observation}".lower()
        assert words.check_card(c) == []


# ---------------------------------------------------------------------------
# (9) Single turn count across observation and footer
# ---------------------------------------------------------------------------

def test_single_turn_count_used_in_observation_and_footer():
    hist = [make_report("t-1")]
    r = make_report("t-2", n_turns=21, excluded_turns=7)
    r.metrics["turn_count"] = Metric(18, n=21)
    c = cards.card(r, hist)
    assert "18 turns" in c.observation, c.observation
    assert "18 turns" in c.footer, c.footer
    assert "21 turns" not in c.footer and "14 turns" not in c.observation and "14 clean" not in c.footer
    assert words.check_card(c) == []


# ---------------------------------------------------------------------------
# Intermediate whose tails wash out: skidded run with withheld edge travel
# ---------------------------------------------------------------------------

def test_skidded_run_with_withheld_edge_travel_is_honest_and_never_claims_washout():
    hist = [make_report("sk-1", slope_deg=10.0, speed_mps=8.0), make_report("sk-2", slope_deg=10.0, speed_mps=8.0)]
    r = make_report(
        "sk-3",
        slope_deg=18.0,
        speed_mps=9.0,
        edge_travel_deg=None,
        boot_lag_s=None,
        inside_ski_slope=None,
        changes={"rhythm_cv": Change("same", 0.02, 0.10, ["sk-1", "sk-2"])},
        extra_metrics={
            "skid_class": Metric("skidded", n=16),
            "skid_index": Metric(0.82, n=16),
            "slip_growth_deg": Metric(15.5, n=16),
            "extra_turning_deg": Metric(12.0, n=16),
        },
    )
    c = cards.card(r, hist)
    assert c.state == "steady" and c.win == "" and c.drill == ""
    text = f"{c.headline} {c.observation} {c.footer}".lower()
    assert "no clear difference" not in c.headline.lower(), c.headline
    assert "withheld" in text, text
    for forbidden in ("tail", "wash", "skid", "slip", "fore-aft", "pressure", "weight"):
        assert forbidden not in text, f"Must not mention {forbidden!r}: {text!r}"
    assert words.check_card(c) == []


# ---------------------------------------------------------------------------
# DONE criterion: 200 random reports with missing, negative, extreme values
# ---------------------------------------------------------------------------

def test_200_random_reports_with_bad_numbers_pass_check_card():
    rng = np.random.default_rng(20261226)
    weird_floats = [
        None, 0.0, -0.0, -1e-6, -0.001, -0.025, -2.5, -50.0, -1e6, -1e308,
        1e-6, 0.002, 0.05, 0.15, 0.35, 0.65, 1.5, 5.0, 12.0, 28.0, 95.0,
        1e6, 1e308, float("nan"), float("inf"), float("-inf"),
    ]

    def pick_val():
        return weird_floats[int(rng.integers(len(weird_floats)))]

    def rand_metric():
        valid = bool(rng.integers(2))
        v = pick_val() if valid else (None if rng.random() < 0.7 else pick_val())
        n = int(rng.choice([-5, 0, 1, 3, 12, 1000000]))
        sd = pick_val() if rng.random() < 0.5 else None
        return Metric(v, valid=valid, reason="" if valid else "Withheld", n=n, sd=sd)

    history: list[RunReport] = []
    for i in range(200):
        n_turns = int(rng.choice([0, 1, 3, 4, 8, 14, 25]))
        turns = []
        t = 0.0
        for k in range(n_turns):
            dt_v = float(rng.choice([-1.0, -0.001, 0.0, 0.5, 2.1, 1e6]))
            t1 = t + dt_v
            sp = pick_val()
            tm = {
                "turn_duration_s": rand_metric(),
                "speed_mps": Metric(sp, valid=sp is not None and rng.random() < 0.7),
                "boot_lag_s": rand_metric(),
                "inside_ski_slope": rand_metric(),
                "wedge_deg": rand_metric(),
            }
            ex = str(rng.choice(["", "", "", "entry", "exit", "rough", "gap"]))
            turns.append(Turn(k, t, t1, "right" if k % 2 == 0 else "left", tm, ex))
            t = max(t, t1)

        ms = {
            name: rand_metric()
            for name in (
                "turn_count", "turn_duration_s", "edge_travel_deg", "speed_mps",
                "turn_radius_m", "rhythm_cv", "boot_lag_s", "inside_ski_slope",
                "wedge_deg", "lr_edge_diff_deg",
            )
            if rng.random() < 0.85
        }

        changes = {}
        for name in ("rhythm_cv", "boot_lag_s", "inside_ski_slope", "wedge_deg", "lr_edge_diff_deg", "edge_travel_deg", "speed_mps"):
            if rng.random() < 0.5:
                st = str(rng.choice(["up", "down", "same", "unknown"]))
                rids = [r.run_id for r in history[-int(rng.integers(0, 4)):]] if history else []
                changes[name] = Change(st, pick_val(), pick_val(), rids)

        levels = {}
        for name in ("boot_lag_s", "inside_ski_slope", "wedge_deg"):
            if rng.random() < 0.5:
                st = str(rng.choice(["present", "absent", "unknown"]))
                rids = [r.run_id for r in history[-int(rng.integers(0, 3)):]] + [f"rnd-{i}"]
                levels[name] = Level(st, pick_val(), pick_val(), rids)

        note_pool = [
            [],
            ["Sync still in progress."],
            ["Left sensor slipped during this run."],
            ["Mounting changed since earlier run."],
            ["Check left and right sensors."],
        ]
        rep = RunReport(
            run_id=f"rnd-{i}",
            t0_utc="2026-12-26T10:00:00Z",
            duration_s=float(rng.choice([-5.0, 0.0, 30.0, 1e9])),
            received=float(rng.choice([-1.0, 0.0, 0.4, 0.72, 1.0, 2.5, float("nan"), float("inf")])),
            reference=str(rng.choice(["boot", "flat", "none"])),
            gyro=bool(rng.integers(2)),
            metrics=ms,
            turns=turns,
            traces=[Trace("left", [0.0, 1.0], [0.0, 20.0])] if rng.random() < 0.5 else [],
            gaps=[[0.0, 1.0, "left"]] if rng.random() < 0.3 else [],
            notes=list(note_pool[int(rng.integers(len(note_pool)))]),
            mount_id=str(rng.choice(["", "day/0", "day/1"])),
            slope_deg=pick_val(),
            changes=changes if rng.random() < 0.7 else {},
            levels=levels if rng.random() < 0.7 else {},
        )
        prior_slice = history[-int(rng.integers(0, min(len(history), 5) + 1)):] if history else []
        c = cards.card(rep, prior_slice, waiting=bool(rng.random() < 0.1))
        assert isinstance(c, ReviewCard)
        violations = words.check_card(c)
        assert violations == [], f"rnd-{i} failed check_card: {violations} | card={c}"
        assert review_card(to_json(c)) == c
        history.append(rep)


def test_joint_speed_and_position_trend_and_legacy_fallback():
    r = make_report("trend", speed_mps=6.0, turn_speeds=[8 - .3*i for i in range(16)])
    assert rules._speed_falling(r)
    r.speed_change = [0.0, 0.3]
    assert not rules._speed_falling(r)
    r.speed_change = [-4.0, 0.3]
    assert rules._speed_falling(r)
    r.speed_change = [float("nan"), 0.3]
    assert rules._speed_falling(r)


def test_last_run_nearer_to_limit_still_counts_in_three_run_level():
    runs = [make_report(str(i), boot_lag_s=v) for i, v in enumerate((.25, .25, .09))]
    for i, r in enumerate(runs):
        M.against(r, runs[:i])
    lv = runs[-1].levels["boot_lag_s"]
    assert lv.limit / 2 < .09 < lv.limit and lv.state == "present"
    assert cards.card(runs[-1], runs[:-1]).rule_id == "boot_lag"
