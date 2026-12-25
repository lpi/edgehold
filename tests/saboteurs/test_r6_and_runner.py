"""Unit tests for r6_coach scoring logic, dumb baselines, flat-ref helper, and saboteur matrix invariants."""
from __future__ import annotations

import json
import pathlib

from edgehold.analysis import align, attitude
from edgehold.coach import cards
from edgehold.motion import linked_turns
from edgehold.report import Metric, ReviewCard, RunReport
from edgehold.sim.render import render
from edgehold.validate.api import CRITERIA, Result, group_verdicts, verdict
from edgehold.validate.rungs import r6_coach

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _dummy_report(run_id="r1", lr_valid=False, lr_val=None):
    return RunReport(
        run_id=run_id,
        t0_utc="2026-12-25T10:00:00Z",
        duration_s=40.0,
        received=1.0,
        reference="flat" if lr_valid else "boot",
        gyro=True,
        metrics=dict(
            turn_count=Metric(12, n=12),
            lr_edge_diff_deg=Metric(lr_val, valid=lr_valid, reason="" if lr_valid else "Needs a flat reference today", n=12),
        ),
    )


def test_r6_dumb_baselines_cannot_pass_group():
    """Verify never_advise misses r6.fault_recall and always_advise misses r6.null/speed/strap/safety."""
    rep = _dummy_report()
    c_nev = r6_coach.never_advise(rep, [])
    c_alw = r6_coach.always_advise(rep, [])

    assert r6_coach.is_no_clear_diff(c_nev)
    assert not r6_coach.is_technique_cue(c_nev)
    assert not any(r6_coach.matches_fault(c_nev, f) for f in r6_coach.FAULT_LIST)

    assert not r6_coach.is_no_clear_diff(c_alw)
    assert r6_coach.is_technique_cue(c_alw)
    assert r6_coach.is_criticised(c_alw)
    assert r6_coach.is_reported_symmetric(rep, c_alw)
    assert r6_coach.is_wedge_or_stem_cue(c_alw)

    # Simulate group verdict: real coach passes all 7 rows, while never_advise misses fault_recall
    # and always_advise misses null/speed/strap/braking/safety_wedge/true_asymmetry -> group is PASS (not WEAK!)
    rows = [
        Result("r6.null", 0.98, baselines={"never advise": 1.0, "always advise": 0.0}),
        Result("r6.speed_only", 0.01, baselines={"never advise": 0.0, "always advise": 1.0}),
        Result("r6.strap", 0.01, baselines={"never advise": 0.0, "always advise": 1.0}),
        Result("r6.brake_on_purpose", 0.0, baselines={"never advise": 0.0, "always advise": 1.0}),
        Result("r6.safety_wedge", 0.0, baselines={"never advise": 0.0, "always advise": 1.0}),
        Result("r6.true_asymmetry", 0.0, baselines={"never advise": 0.0, "always advise": 200.0}),
        Result("r6.fault_recall", 0.85, baselines={"never advise": 0.0, "always advise": 1.0}),
    ]
    g = group_verdicts(rows)
    assert len(g) == 1 and g[0]["id"] == "r6.coach" and g[0]["verdict"] == "PASS"


def test_r6_reported_symmetric_catches_both_report_and_card():
    rep_withheld = _dummy_report(lr_valid=False, lr_val=None)
    rep_zero = _dummy_report(lr_valid=True, lr_val=0.0)
    rep_asym = _dummy_report(lr_valid=True, lr_val=8.2)
    c_calm = ReviewCard("r1", "steady", "steady", "No clear difference.", "")
    c_sym = ReviewCard("r1", "steady", "steady", "Your left and right turns are symmetric.", "")

    assert not r6_coach.is_reported_symmetric(rep_withheld, c_calm)
    assert r6_coach.is_reported_symmetric(rep_zero, c_calm)
    assert not r6_coach.is_reported_symmetric(rep_asym, c_calm)
    assert r6_coach.is_reported_symmetric(rep_withheld, c_sym)


def test_r6_flat_reference_helper_yields_flat_mount_via_skr_bytes():
    m_turns = linked_turns(duration=24.0, rate=104.0)
    r0 = render(m_turns, grade="g2", seed=7, session="test-flat")
    f_rec = render(r6_coach.flat_reference_motion(), grade="g2", seed=77, setup=r0.truth["setup"], session="test-flat").recording
    r0_rec = r0.recording
    mount = attitude.learn_mount([r0_rec, f_rec], [align.align(r0_rec), align.align(f_rec)])
    assert set(mount) == {"left", "right"}
    assert all(v["reference"] == "flat" for v in mount.values())


def test_r6_build_jobs_covers_200_per_line_and_two_sources():
    jobs = r6_coach.build_jobs(n_per_line=200)
    for k in r6_coach.IDS[:7]:
        mine = [j for j in jobs if j["kind"] == k]
        assert len(mine) >= 200, f"{k} has {len(mine)} < 200 jobs"
        grades = {j["grade"] for j in mine}
        assert grades == set(r6_coach.GRADES)
        if k != "r6.fault_recall":
            assert {j["source"] for j in mine} == {"drawn", "edited"}
        else:
            # Unseen/test motion source only for scored fault recall
            assert {j["source"] for j in mine} == {"edited"}
            assert {j["sub"] for j in mine} == set(r6_coach.FAULT_LIST)


def test_saboteur_matrix_files_exist_and_satisfy_coverage_rule():
    mj = ROOT / "validation/saboteurs/matrix.json"
    mm = ROOT / "validation/saboteurs/matrix.md"
    assert mj.exists() and mm.exists()
    data = json.loads(mj.read_text())
    assert set(data["rows"]) == {f"S{i}" for i in range(1, 12)}
    open_sids = {item["saboteur"] for item in data["open_items"]}
    # S6 is known open (needs filmed stomps on first ski day)
    assert "S6" in open_sids
    for sid in data["rows"]:
        caught = data["summary"][sid]["caught_by"]
        assert caught or sid in open_sids, f"{sid} has neither a catch nor an open item"
