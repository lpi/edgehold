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
    md = E.markdown(rows, dict(grade="band", red=False, commit="x", command="c"), True)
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


def test_ten_seeds_with_skidders_are_the_default_and_the_worst_shows():
    """The report used to show one seed, the kindest of ten."""
    from edgehold.sim.scenarios.draw_cases import skier
    who = [E.skidder(k) for k in range(10)]
    assert E.SEEDS == tuple(range(1, 11)) and len(set(who)) == 10 and min(who) >= 100 and all(skier(n, "normal")["kind"] == "skid" for n in who)
    run = lambda seed, day, true, err: dict(seed=seed, day=day, run=f"{day}1", put_in="healthy", turns=10, found=10, false=0, switch_ms=20.0, fall=None, crash="", reports=1, card=None,
                                            true=dict(edge_travel_deg=true), est=dict(edge_travel_deg=true + err))
    rows = [run(7, "drawn", 43.0, 1.6), run(1, "drawn", 18.0, -10.8), run(1, "skidding", 20.0, 3.0)]
    s = E.summary(rows)["edge_travel_deg"]
    assert (s["worst"], s["within"], s["given"]) == (pytest.approx(10.8), 2, 3)
    assert {k: v["given"] for k, v in E.by_travel(rows).items()} == {"0 to 25": 2, "25 to 35": 0, "35 to 90": 1}
    md = E.markdown(rows, dict(grade="band", red=False, commit="x", command="c"), False)
    assert "10.8" in md and "| skidding |" in md and "seeds 1, 7" in md and "One seed says little" not in md
    assert "One seed says little" in E.markdown(rows[:1], dict(grade="band", red=False, commit="x", command="c"), False)


def test_left_right_needs_both_zeros(day, tmp_path):
    """Both boots were 4.1 deg sure of zero, and the number holds both errors: 8.2 is more than the 8 deg it must resolve. It was shown before, and read -11.5 on this healthy skier."""
    r = E.run_day(day[:1], "drawn", tmp_path)[0]["report"]
    assert r.reference == "flat" and not r.metrics["lr_edge_diff_deg"].valid and "not exact enough" in r.metrics["lr_edge_diff_deg"].reason
