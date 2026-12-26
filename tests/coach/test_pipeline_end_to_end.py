"""End-to-end tests running b1-metrics' real pipeline directly into edgehold.coach.cards."""
from __future__ import annotations

import pytest

from edgehold import fixture
from edgehold.analysis import pipeline
from edgehold.coach import cards, words
from edgehold.recording import read_skr
from edgehold.report import review_card, to_json
from edgehold.sim import scenarios
from edgehold.sim.render import render


def _run_day(source: str, cases: list[tuple[str, str]], *, seed: int = 2, grade: str = "g3", red: bool = False):
    """Render and analyse a multi-run day with one mounting, returning (reports, cards)."""
    hist = []
    out_cards = []
    setup = None
    for idx, (case, strength) in enumerate(cases):
        m = scenarios.make(source, case, strength, seed=seed, run=idx)
        r = render(
            m,
            grade,
            seed=5000 + 31 * seed + idx,
            chatter=0.3,
            session=f"{source}-{case}-{seed}",
            **(dict(red=red) if setup is None else dict(setup=setup)),
        )
        setup = r.truth["setup"]
        reps, msg = pipeline.analyse_bytes(r.skr, hist)
        assert len(reps) == 1, f"{source}/{case} run {idx}: {msg}"
        rep = reps[0]
        c = cards.card(rep, hist)
        assert words.check_card(c) == [], f"Checker failed on {source}/{case}: {words.check_card(c)}"
        assert review_card(to_json(c)) == c
        hist.append(rep)
        out_cards.append(c)
    return hist, out_cards


def test_fixture_recording_through_pipeline_and_coach():
    rec = read_skr(fixture.DIR / "linked_turns.skr")
    rep1, = pipeline.analyse(rec)
    c1 = cards.card(rep1, [])
    assert c1.state == "warmup" and "learning" in c1.headline.lower()
    assert words.check_card(c1) == []

    rep2, = pipeline.analyse(rec, history=[rep1])
    c2 = cards.card(rep2, [rep1])
    assert c2.state == "steady" and c2.win == ""
    # linked_turns.skr has no GNSS (slope and speed are unknown), so the headline says that instead of "No clear difference"
    assert "no clear difference" not in c2.headline.lower()
    assert "slope" in c2.headline.lower() and "speed" in c2.headline.lower()
    assert words.check_card(c2) == []


@pytest.mark.slow
def test_pipeline_null_pair_and_speed_only_and_braking_and_safety_wedge():
    # Same skier, same intent, 2 runs with Red perturbation -> run 2 is steady with no win
    _, null_cards = _run_day("drawn", [("healthy", "strong"), ("healthy", "strong")], seed=3, red=True)
    assert null_cards[0].state == "warmup"
    assert null_cards[1].state == "steady" and null_cards[1].win == ""
    assert "no clear difference" in null_cards[1].headline.lower()

    # Speed-only with Red perturbation -> no technique cue, no context win
    _, spd_cards = _run_day("drawn", [("healthy", "strong"), ("speed_only", "strong")], seed=3, red=True)
    assert spd_cards[1].state == "steady" and spd_cards[1].win == ""

    # Deliberate braking skids -> no criticism
    _, brk_cards = _run_day("drawn", [("brake_on_purpose", "strong")] * 3, seed=4, red=True)
    assert brk_cards[0].state == "warmup"
    assert all(c.state == "steady" for c in brk_cards[1:])

    # Safety wedge on steep slowing ground -> never fires wedge or any criticism
    _, sw_cards = _run_day("drawn", [("safety_wedge", "strong")] * 3, seed=4, red=True)
    assert sw_cards[0].state == "warmup"
    assert all(c.rule_id != "wedge" for c in sw_cards)
    assert all(c.state == "steady" for c in sw_cards[1:])


@pytest.mark.slow
def test_pipeline_detects_stem_flat_inside_and_uneven_rhythm():
    # Strong stem across 3 runs -> boot_lag focus on run 3
    reps_stem, stem_cards = _run_day("drawn", [("stem", "strong")] * 3, seed=1, red=False)
    assert stem_cards[0].state == "warmup"
    assert stem_cards[1].state == "steady"
    assert reps_stem[2].levels["boot_lag_s"].state == "present"
    assert stem_cards[2].state == "focus" and stem_cards[2].rule_id == "boot_lag"

    # Strong flat_inside across 3 runs -> inside_ski focus on run 3
    reps_ins, ins_cards = _run_day("drawn", [("flat_inside", "strong")] * 3, seed=1, red=False)
    assert ins_cards[0].state == "warmup"
    assert reps_ins[2].levels["inside_ski_slope"].state == "present"
    assert ins_cards[2].state == "focus" and ins_cards[2].rule_id == "inside_ski"

    # Uneven rhythm after 3 healthy runs -> rhythm focus on run 4
    rhy_reps, rhy_cards = _run_day(
        "drawn",
        [("healthy", "strong"), ("healthy", "strong"), ("healthy", "strong"), ("uneven_rhythm", "strong")],
        seed=1,
        red=False,
    )
    assert rhy_reps[3].changes["rhythm_cv"].state == "up"
    assert rhy_cards[3].state == "focus" and rhy_cards[3].rule_id == "rhythm"


@pytest.mark.slow
def test_pipeline_no_gyro_is_calm_summary():
    _, cards_g6 = _run_day("drawn", [("healthy", "strong"), ("uneven_rhythm", "strong")], seed=2, grade="g6", red=False)
    assert cards_g6[0].state == "warmup"
    assert cards_g6[1].state == "steady" and cards_g6[1].win == ""
    assert cards_g6[1].trace_mode == "timing"


@pytest.mark.slow
@pytest.mark.data
def test_pipeline_edited_real_motion_stem_and_flat_inside():
    reps_stem, stem_cards = _run_day("edited", [("stem", "strong")] * 3, seed=0, red=False)
    assert reps_stem[2].levels["boot_lag_s"].state == "present"
    assert stem_cards[2].state == "focus" and stem_cards[2].rule_id == "boot_lag"

    reps_ins, ins_cards = _run_day("edited", [("flat_inside", "strong")] * 3, seed=0, red=False)
    assert reps_ins[2].levels["inside_ski_slope"].state == "present"
    assert ins_cards[2].state == "focus" and ins_cards[2].rule_id == "inside_ski"
