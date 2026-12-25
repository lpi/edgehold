import numpy as np
import pytest

from edgehold.validate import api
from edgehold.validate.rungs import r5d_cuff as r5d
from skiday.made_up_day import make_day


def test_no_day_is_no_data(tmp_path):
    for root in (tmp_path, tmp_path / "missing"):
        rows = r5d.run(r5d.IDS, root)
        assert [api.verdict(r) for r in rows] == ["NO DATA", "NO DATA"]


def test_third_day_and_other_skiers_stay_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(r5d, "score_days", lambda *_: pytest.fail("a locked day was opened"))
    monkeypatch.setattr(api, "LOCKLOG", tmp_path / "none")
    make_day(tmp_path / "days/a", runs=1, day_number=3)
    rows = r5d.run(r5d.IDS, tmp_path / "days")
    assert all(r.value is None and "1 locked day(s) present and not opened" in r.note for r in rows)


def test_folders(tmp_path):
    for name, date, skier, n in (("a", "2027-01-02", "one", 1), ("b", "2027-01-03", "one", 2), ("c", "2027-01-09", "one", 3), ("d", "2027-02-01", "two", 1)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "day.csv").write_text(f"key,value\ndate,{date}\nskier,{skier}\nday_number,{n}\n")
    dev, locked = r5d._folders(tmp_path)
    assert [d.name for d in dev] == ["a", "b"] and [d.name for d in locked] == ["c", "d"]


def test_pairs():
    t = np.arange(0, 30, 0.02)
    ski = np.radians(40) * np.sin(2 * np.pi * t / 4) + np.radians(6)  # a crooked zero must not matter
    p = r5d.pairs(t, ski, 1.2 * ski + 0.3)
    assert len(p) >= 11 and np.allclose(p, [40, 48], atol=0.1)
    cuff = 1.2 * ski
    cuff[(t > 9) & (t < 9.5)] = np.nan
    assert len(p) - 3 <= len(r5d.pairs(t, ski, cuff)) < len(p)
    assert len(r5d.pairs(t, np.radians(4) * np.sin(t), ski)) == 0  # gliding straight gives no turns


@pytest.mark.slow
def test_scores_a_made_up_day(tmp_path):
    """The cuff bends sideways by 10 % of the ski's edge, so it must read about 10 % more travel, and the rung must say so."""
    edges = (20, 45, 30, 50, 35)
    truth = make_day(tmp_path / "days/a", seed=2, runs=5, turns=14, faults={i + 1: dict(draw=dict(edge=e)) for i, e in enumerate(edges)})
    P, gains, left_out = r5d.score_days([tmp_path / "days/a"])
    assert len(P) == 5 and not left_out and np.median(gains) == pytest.approx(1.10, abs=0.03)
    for name, p in P.items():
        th = np.degrees(truth[int(name.split("/")[1])]["edge"])
        assert p[:, 0].mean() == pytest.approx(np.percentile(abs(th), 95), rel=0.15)
    a, b = r5d.run(r5d.IDS, tmp_path / "days")
    assert api.verdict(a) == "PASS" and 2.5 < a.value < 5 and api.verdict(b) == "PASS"
    assert not api.passes(a.id, a.baselines["always 45 deg"])


@pytest.mark.slow
def test_two_runs_do_not_score_steadiness_and_a_soft_boot_misses(tmp_path):
    make_day(tmp_path / "days/a", seed=4, runs=2, turns=14, flex=0.25)
    a, b = r5d.run(r5d.IDS, tmp_path / "days")
    assert api.verdict(a) == "MISS" and b.value is None and "Needs 5 runs" in b.note
