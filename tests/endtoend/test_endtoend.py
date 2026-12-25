"""The one command that runs the whole chain: files, numbers and the report, and a wrong analysis must show in it."""
import json

import pytest

from edgehold import endtoend as E
from edgehold.report import review_card, run_report
from edgehold.sim import scenarios


@pytest.fixture(scope="module")
def day():
    return [(c, scenarios.make("drawn", c, s, seed=7, run=i)) for i, (c, s) in enumerate([("healthy", 0.0), ("stem", 1.0)])]


def test_chain_and_report(day, tmp_path):
    rows = E.run_day(day, "drawn", tmp_path)
    s = E.summary(rows)
    assert all(r["found"] >= 0.8 * r["turns"] > 0 and not r["crash"] for r in rows)
    assert s["edge_travel_deg"]["given"] == 2 and s["edge_travel_deg"]["worst"] < 4 and s["turn_duration_s"]["worst"] < 0.3
    assert rows[1]["est"]["boot_lag_s"] > 0.2 > 0.06 > abs(rows[0]["est"]["boot_lag_s"])
    for r in rows:
        assert run_report((tmp_path / f"{r['run']}.report.json").read_text()).turns and review_card((tmp_path / f"{r['run']}.card.json").read_text()).headline
    assert E.figure(rows, tmp_path / "t.png")
    md = E.markdown(rows, dict(grade="band", red=False, seed=7, commit="x", command="c"), True)
    assert "verification" in md and "drawn2" in md
    json.dumps(s)


def test_a_wrong_analysis_shows(day, tmp_path, monkeypatch):
    from edgehold.validate.grades import estimators
    monkeypatch.setattr(estimators, "real", _broken(estimators.real))
    s = E.summary(E.run_day(day[:1], "drawn", tmp_path))
    assert s["edge_travel_deg"]["within"] == 0


def _broken(real):
    def f(rec, earlier=()):
        a = real(rec, earlier)
        a.run["edge_travel_deg"] *= 1.33
        return a
    return f


def test_left_right_needs_both_zeros(day, tmp_path):
    """Both boots were 4.1 deg sure of zero, and the number holds both errors: 8.2 is more than the 8 deg it must resolve. It was shown before, and read -11.5 on this healthy skier."""
    r = E.run_day(day[:1], "drawn", tmp_path)[0]["report"]
    assert r.reference == "flat" and not r.metrics["lr_edge_diff_deg"].valid and "not exact enough" in r.metrics["lr_edge_diff_deg"].reason
