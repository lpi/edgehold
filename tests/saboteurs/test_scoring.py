"""Scores must mean what they say: the faults that r-circular and r-data found in the scoring itself, each as the case that used to go wrong (CRITERIA.md section 8)."""
import json
import pathlib
import sys

import numpy as np
import pytest

from edgehold.validate import api
from edgehold.validate.rungs import r5a_vibration, r5b_turns

sys.path.insert(0, str(api.ROOT / "validation"))


def test_a_turn_exactly_on_the_limit_counts_whatever_the_rounding():
    t = np.array([1.0, 3.0, 5.0])
    for noise in (-7e-15, 0.0, 7.1e-15):  # align() fitted -7.1e-15 s on a phone recording, and 5 of its turns were lost
        assert r5b_turns.hits(t, t + 0.5 + noise, 0.5) == 3
    assert r5b_turns.hits(t, t + 0.501, 0.5) == 0


def test_a_set_opens_again_only_after_its_one_scoring_and_is_then_seen(tmp_path, monkeypatch):
    class Fake:
        __name__, IDS = "fake", ["r5b.phone_skill"]

        def run(ids):
            api.require_unlocked("phone")
            return [api.Result(ids[0], 0.75, split="locked" if api.unlocked("phone") else "dev")]

    monkeypatch.setattr(api, "rungs", lambda: [Fake])
    monkeypatch.setattr(api, "RECORD", tmp_path / "record")
    with pytest.raises(api.LockedError), api.reopened("phone"):
        pass
    (tmp_path / "record").mkdir()
    (tmp_path / "record/r5b.phone_skill.locked.json").write_text("{}")
    with api.reopened("phone"):
        row = api.run(["r5b.phone_skill"], tmp_path)[0]
    assert row["split"] == "seen" and row["kind"] == "seen" and (tmp_path / "r5b.phone_skill.seen.json").exists()
    with pytest.raises(api.LockedError):
        api.require_unlocked("phone")


def test_the_old_number_stays_beside_the_new_one(tmp_path, monkeypatch):
    class Fake:
        __name__, IDS, value = "fake", ["r5b.turn_skill"], 0.808

        def run(ids):
            return [api.Result(ids[0], Fake.value)]

    monkeypatch.setattr(api, "rungs", lambda: [Fake])
    monkeypatch.setattr(api, "RECORD", tmp_path)
    for Fake.value in (0.808, 0.808, 0.72):
        api.run(["r5b.turn_skill"], tmp_path)
    row = json.loads((tmp_path / "r5b.turn_skill.json").read_text())
    assert row["verdict"] == "MISS" and [(h["value"], h["verdict"]) for h in row["history"]] == [(0.808, "PASS")]


def test_rivals_can_only_make_a_recorded_row_worse(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "RECORD", tmp_path)
    r = api.Result("r5a.along_ski", 2.24, baselines={"white noise": 6.3}, split="locked")
    from dataclasses import asdict
    (tmp_path / "x.json").write_text(json.dumps(asdict(r) | dict(verdict="PASS", commit="abc", kind="held_out")))
    row = api.add_rivals("x", {"line": 0.3}, "why")
    assert row["value"] == 2.24 and row["verdict"] == "WEAK" and row["history"][0]["verdict"] == "PASS" and row["passed_too"] == ["line"] and row["kind"] == "held_out"


def test_a_row_of_a_group_that_a_simple_model_passes_says_so():
    r = api.Result("r6.speed_only", 0.03, baselines={"never advise": 0.0, "always advise": 1.0})
    assert api.verdict(r) == "PASS" and api.passed_too(r) == ["never advise"]
    assert api.passed_too(api.Result("r6.speed_only", 0.06, baselines={"never advise": 0.0})) == []


def test_recorded_rows_name_those_models_and_the_count_is_by_kind():
    import status_table as S
    rows = [json.loads(p.read_text()) for p in sorted(api.RECORD.glob("*.json"))]
    lines = S.counts(rows)
    assert lines[2].startswith("| **held out**") and not any("total" in x.lower() for x in lines)
    marked = {r["id"] for r in rows if r["verdict"] == "PASS" and S.too(r)}
    assert {"r4b.loss_total", "r4b.helper_work"} <= marked  # a tuned point mass gets these too


def test_vibration_rivals_know_only_the_two_open_runs():
    rng = np.random.default_rng(0)
    x = np.abs(r5a_vibration.real.X_M)
    truth = 18 * x
    dev, new = ({r: truth + rng.normal(0, 0.3, 10) for r in runs} for runs in ((4, 5), (6, 7)))
    use = {r: x > 0 for r in (4, 5, 6, 7)}
    got = r5a_vibration.rivals(dev, {r: use[r] for r in dev}, new, {r: use[r] for r in new})
    assert got["straight line in distance, from runs 4-5"] < 1 and got["average of runs 4-5"] < 1 < got["one number from runs 4-5"]


@pytest.mark.data
def test_both_halves_of_the_leg_run_count():
    from edgehold.data.manifest import load
    run = load("leg", only="run1")[0]
    a, b = (r5b_turns.leg_rows(run, half=h)[0] for h in ("second", "first"))
    assert a["left"]["skill"] > 0.8 > 0.75 > b["left"]["skill"]
    assert r5b_turns.turn_skill().value == pytest.approx(min(r["skill"] for q in (a, b) for k, r in q.items() if k != "both"))


@pytest.mark.data
def test_the_simple_detector_is_scored_beside_the_turn_finder():
    r = r5b_turns.phone_skill()
    assert 0.5 < r.baselines[r5b_turns.RIVAL] < r.value - 0.1 and api.verdict(r) == "WEAK"
