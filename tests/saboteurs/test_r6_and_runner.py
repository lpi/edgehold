"""Unit tests for r6_coach scoring logic, dumb baselines, flat-ref helper, and saboteur matrix invariants."""
from __future__ import annotations

import json
import pathlib

from edgehold.analysis import align, attitude
from edgehold.coach import cards
from edgehold.motion import linked_turns
from edgehold.report import Metric, ReviewCard, RunReport, Turn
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
            # edited real motion: development data, but not the source the metrics were first tuned on
            assert {j["source"] for j in mine} == {"edited"}
            assert {j["sub"] for j in mine} == set(r6_coach.FAULT_LIST)


def _rec(kind, source, ours, i, sub=""):
    return dict(id=f"{kind}{source}{sub}{i}", kind=kind, sub=sub, source=source, grade="g2", ours=ours, never=0.0, always=1.0, extra={})


def test_the_worse_motion_source_counts():
    """r-circular, finding 7: 0 of 100 false cues on drawn runs hid 13 of 100 on real motion behind a published 6.5 %."""
    recs = [_rec("r6.strap", "drawn", 0.0, i) for i in range(100)] + [_rec("r6.strap", "edited", float(i < 13), i) for i in range(100)]
    recs += [_rec("r6.null", "drawn", 1.0, i) for i in range(100)] + [_rec("r6.null", "edited", float(i >= 11), i) for i in range(100)]
    recs += [_rec("r6.true_asymmetry", src, float(i < 2), i) for src in ("drawn", "edited") for i in range(100)]
    a = r6_coach.aggregate_records(recs)
    assert abs(a["ours"]["r6.strap"] - 0.13) < 1e-9 and abs(a["pooled"]["r6.strap"] - 0.065) < 1e-9
    assert abs(a["ours"]["r6.null"] - 0.89) < 1e-9 and a["ours"]["r6.true_asymmetry"] == 4


def _day(n=4, lag=0.01, wedge=1.0, reference="flat"):
    """Reports of one parallel skier, compared the way the pipeline does it."""
    from edgehold.analysis import metrics as M
    out = []
    for i in range(n):
        m = dict(turn_count=Metric(12, n=12), turn_duration_s=Metric(2.0, n=12, sd=0.1), speed_mps=Metric(10.0, n=12, sd=0.3), turn_radius_m=Metric(15.0, n=12, sd=1.0), rhythm_cv=Metric(0.1, n=12), boot_lag_s=Metric(lag, n=12, sd=0.01))
        m["wedge_deg"] = Metric(wedge, n=12, sd=1.0) if reference == "flat" else Metric(None, False, "Needs a flat reference today")
        turns = [Turn(k, 2.0 * k, 2.0 * k + 2, "left" if k % 2 else "right", dict(speed_mps=Metric(10.0))) for k in range(12)]
        r = RunReport(f"r{i}", f"2026-12-25T10:{i:02d}:00Z", 40.0, 1.0, reference, True, m, turns, slope_deg=15.0, mount_id="a")
        r.levels = {k: M.level(k, r, out) for k in M.LEVELS}
        out.append(r)
    return [(r, out[:i]) for i, r in enumerate(out)]


def test_parallel_null_counts_only_runs_that_could_have_spoken():
    """r-data, finding 2: the wedge rule was tested 0 times and 39 of 81 runs could not have triggered anything."""
    import math
    v, n = r6_coach._eval_parallel_null([("x", _day())], cards.card)
    assert (v, n["runs"], n["stem"], n["wedge"]) == (0.0, 3, [0, 2], [0, 2])  # the second run of a day has too little to compare with
    v, n = r6_coach._eval_parallel_null([("x", _day(reference="boot"))], cards.card)
    assert math.isnan(v) and n["wedge"] == [0, 0]  # this is what used to be printed as a pass
    v, n = r6_coach._eval_parallel_null([("x", _day(wedge=9.0))], cards.card)
    assert v == 1.0 and n["wedge"] == [2, 2]  # found by the analysis, though the coach keeps quiet at 15 deg of slope
    v, n = r6_coach._eval_parallel_null([("x", _day(lag=0.2))], cards.card)
    assert v == 1.0 and n["stem"] == [2, 2]
    assert r6_coach._eval_parallel_null([("x", _day())], r6_coach.never_advise, probe=cards.card)[0] == 0.0
    assert r6_coach._eval_parallel_null([("x", _day())], r6_coach.always_advise, probe=cards.card)[0] == 1.0


def test_panel_covers_the_protocol_of_section_8():
    from edgehold.validate.saboteurs import panel
    todo = panel.jobs("edited", panel.FRESH_DAYS, people="DE", seed0=panel.FRESH_SEED, band=panel.FRESH_BAND)
    counted = [j for j in todo if j["grade"] != panel.BAND]
    assert len(counted) == 900 and all(sum(j["case"] == c and j["grade"] == g for j in counted) == 25 for c in (*panel.FAULTS, *panel.QUIET) for g in panel.GRADES)
    assert len(todo) - len(counted) == 100 and min(j["seed"] for j in todo) >= 1000 and {j["case"] for j in todo if j.get("one_leg")} == {"uneven_rhythm"}
    for g in panel.GRADES:  # skier and mirror image must not go with the grade
        assert {(j["seed"] % 2, j["seed"] // 2 % 2) for j in counted if j["case"] == "stem" and j["grade"] == g} == {(0, 0), (0, 1), (1, 0), (1, 1)}


def test_panel_scores_the_worst_fault_and_the_dumb_models_fail():
    from edgehold.validate.saboteurs import panel
    day = lambda case, i, right, wrong: dict(case=case, grade="g2", source="edited", people="ABC", right=right, wrong=wrong, never=[0, 0], always=[int(case in panel.FAULTS), int(case in panel.QUIET)], rule="x", errors=[])
    rows = [day(f, i, int(i < (9 if f != "wedge" else 3)), 0) for f in panel.FAULTS for i in range(10)] + [day(c, i, 0, int(c == "strap" and i < 2)) for c in panel.QUIET for i in range(10)]
    s = panel.score(rows)
    assert (s["recall"], s["false"], s["blame"]) == (0.3, 0.2, 0.0)
    assert panel.score(rows, "never") == dict(recall=0.0, false=0.0, blame=0.0) and panel.score(rows, "always") == dict(recall=1.0, false=1.0, blame=1.0)
    assert "**30**" in panel.table(rows)


def test_skiers_d_and_e_stay_shut_until_their_one_scoring(tmp_path, monkeypatch):
    import pytest

    from edgehold.sim import scenarios
    from edgehold.sim.scenarios import edited
    from edgehold.validate import api
    monkeypatch.setattr(api, "RECORD", tmp_path)
    monkeypatch.setattr(edited, "_parts", lambda name, mirror: name)
    with pytest.raises(api.LockedError):
        scenarios.make("edited", "stem", 1.0, 1000, 0, people="DE")
    with pytest.raises(api.LockedError), api.reopened("faults"):
        pass
    (tmp_path / "r6.fresh_recall.locked.json").touch()
    with api.reopened("faults"):
        assert edited.parts("D1", False) == "D1"
    with pytest.raises(api.LockedError):
        edited.parts("D1", False)


def test_the_one_scoring_takes_only_days_of_the_frozen_commit(tmp_path, monkeypatch):
    import pytest

    from edgehold.validate import api
    from edgehold.validate.saboteurs import panel
    monkeypatch.setattr(api, "LOCKLOG", tmp_path)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(api.LockedError):
        panel.fresh_part("0/4", 1)
    (tmp_path / "faults.md").write_text("commit: " + "a" * 40 + "\nfitted: nothing\n")
    with pytest.raises(api.LockedError):  # this copy is another commit
        panel.fresh_part("0/4", 1)
    assert "faults" not in api.UNLOCKED
    (tmp_path / "out/fresh").mkdir(parents=True)
    rows = [dict(id=j["id"], commit="a" * 12) for j in panel.fresh_jobs()]
    f = tmp_path / "out/fresh/locked_0.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert panel.fresh_rows(1) == rows
    f.write_text(json.dumps(dict(id=rows[0]["id"], commit="b" * 12)) + "\n")
    with pytest.raises(ValueError):
        panel.fresh_rows(1)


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
