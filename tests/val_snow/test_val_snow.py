"""Rungs 2, 3 and 4a: wrong laws miss, planted unit errors are caught, and the stepping of the free body is right."""
import math

import numpy as np
import pytest

from edgehold.frames import G
from edgehold.sim.api import SNOWS, Ski, Snow, Terrain, make_core
from edgehold.validate.api import passes
from edgehold.validate.rungs import r2_snow as r2
from edgehold.validate.rungs import r3_ski as r3
from edgehold.validate.rungs import r4a_sledge as r4


def needs(*names):
    """Some tables come from papers for which we found no licence to pass them on, so they are not published with the code (data/SOURCES.md)."""
    gone = [n for n in names if not (r2.DATA / n).exists()]
    return pytest.mark.skipif(bool(gone), reason="not in this copy: " + ", ".join(gone))


FIG5, TADA, RUN, PRESS = "moessner2013_fig5.csv", "tada2005.csv", "federolf2005_run.csv", "federolf2005_press.csv"


def by_id(rs):
    return {r.id: r for r in rs}


@needs(FIG5)
def test_press_known_miss_and_wrong_laws_miss():
    law = r2.Reference
    known, free, flat = (r2.r2a(i, "", law) for i in ("r2a.press45", "r2a.press45_free", "r2a.press0"))
    assert known.value == pytest.approx(278, abs=3) and not passes(known.id, known.value)  # CRITERIA.md rung 2
    assert free.value == pytest.approx(28, abs=2) and passes(free.id, free.value) and passes(flat.id, flat.value)
    for r in (known, free, flat):
        assert set(r.baselines) == {"constant pressure", "cubic"} and not any(passes(r.id, v) for v in r.baselines.values())


def test_fit_recovers_a_planted_hardness():
    e = np.linspace(0.2, 1.8, 7) * 1e-3
    load = lambda x, H: r2.press_load(r2.Reference, x, 45, H, 0.4e6, False)
    H, end = r2.fit_H(load, e, load(e, 0.3e9))
    assert H == pytest.approx(0.3e9, rel=1e-3) and not end


@needs(TADA)
def test_cutting_fit_and_wrong_laws():
    r = by_id(r2.r2b(["r2b.cut_strength", "r2b.cut_direction"], "", r2.Reference))
    s, d = r["r2b.cut_strength"], r["r2b.cut_direction"]
    assert passes(s.id, s.value) and passes(d.id, d.value)
    assert not passes(s.id, s.baselines["constant strength"]) and not passes(s.id, s.baselines["speed only, no edge angle"])
    assert all(not passes(d.id, v) for v in d.baselines.values())
    assert passes(s.id, s.baselines["force along the base normal"])  # so the strength row reads WEAK: it cannot see the direction


@needs(FIG5, TADA, RUN)
@pytest.mark.parametrize("name,col,factor", [
    ("moessner2013_fig5.csv", "load_N", 9.81), ("moessner2013_fig5.csv", "load_N", 1e-3), ("moessner2013_fig5.csv", "depth_mm", 10), ("moessner2013_fig5.csv", "depth_mm", 1e-3),
    ("tada2005.csv", "V_mps", 3.6), ("tada2005.csv", "PT_kPa", 1e-3), ("federolf2005_run.csv", "fz_left_N", 1 / 9.81), ("federolf2005_run.csv", "edge_right_deg", math.pi / 180),
    ("federolf2005_run.csv", "x_right_m", 100), ("federolf2005_run.csv", "t_s", 1e3)])
def test_planted_unit_errors_are_caught(monkeypatch, name, col, factor):
    real = r2.table
    bad = lambda n: [{k: str(float(v) * factor) if k == col else v for k, v in r.items()} for r in real(n)] if n == name else real(n)
    monkeypatch.setattr(r2, "table", bad)
    monkeypatch.setattr(r3, "table", bad)
    with pytest.raises(ValueError):
        {"m": lambda: r2.fig5(45), "t": r2.tada, "f": r3.arcs}[name[0]]()


@needs(PRESS)
def test_plate_tests_show_a_ceiling_well_above_ours():
    """Federolf's plate on a racing piste. Not a criterion: the evidence quoted in docs/streams/b1-val-snow.md."""
    _, a, D, F = r2.plate_runs("68")
    err = {n: r2.fit_plate(n, a, D, F) for n in list(r2.FORMS)[:2] + ["H z, no plateau"]}
    ours, free, none = err.values()
    assert free[2] < 0.3 < 0.5 < min(ours[2], none[2]) and 1.0e6 < free[1] < 1.6e6


@needs(RUN)
def test_arcs_and_dumb_radius():
    A = r3.arcs()
    assert len(A) == 12 and sum(x["edge"] >= 45 for x in A) == 8 and all(5 < x["R"] < 40 for x in A)
    real, own = np.array([t[2:] for t in r3.turned(A, np.array([x["R"] for x in A]))]).T
    assert np.abs(own / real - 1).max() < 0.3  # the radii must add up to the change of heading
    r = r3.radius_skill("", object())
    assert r.value is None and r.baselines["sidecut x cos(edge)"] == 0 and not any(passes(r.id, v) for v in r.baselines.values())
    t = np.linspace(0, 0.7, 20)
    assert r3.circle(3 + 9 * np.cos(t), 1 + 9 * np.sin(t)) == pytest.approx(9, rel=1e-9)


def test_point_mass_passes_reid_so_the_row_is_weak():
    ratio, *_ = r3.spread_ratio({e: r3.point_mass(e) for e in r3.LOW + r3.HIGH})
    assert ratio == pytest.approx(6.69, abs=0.01) and passes("r3b.reid_spread", ratio)
    assert r3.spread_ratio({e: r3.REID["sidecut"] * math.cos(math.radians(e)) for e in r3.LOW + r3.HIGH})[0] == 99


class Spring:
    """A frictionless linear spring on a massless point: closed forms for the stepping."""

    def __init__(self, k):
        self.k, self.n = k, 0

    def trial(self, p, q, v, w, a, dw, dt):
        from edgehold.sim.api import SoleReaction

        J = np.zeros((6, 6))
        J[2, 2] = -self.k
        f = np.array([0, 0, -self.k * p[2]])
        return SoleReaction(f, np.zeros(3), J, np.zeros((6, 6)), np.zeros((6, 6)), f, {})

    def commit(self):
        self.n += 1


def test_glider_is_second_order_and_falls_right():
    k, m = 4000.0, 10.0
    w = math.sqrt(k / m)
    err = []
    for dt in (1 / 200, 1 / 400):
        g = r3.Glider([(Spring(k), (0, 0, 0), 0.0)], Terrain(), m, free=(1, 1, 1, 0, 0, 0))
        g.a[2] = -0.01 * w * w  # it cannot know the acceleration before the start
        t, s, u, _ = g.run([0, 0, -m * G / k + 0.01, 0, 0, 0], [3, 0, 0, 0, 0, 0], 0.5, dt)
        err.append(np.abs(s[:, 2] + m * G / k - 0.01 * np.cos(w * t)).max())
        assert np.allclose(s[:, 0], 3 * t) and g.hard == 0
    assert 3.4 < err[0] / err[1] < 4.6
    g = r3.Glider([(Spring(0.0), (0, 0, 0), 0.0)], Terrain(0.3), m, (0, 0, 0), (1, 1, 1))
    g.a[:3] = G * np.array([math.sin(0.3), 0, -math.cos(0.3)])
    t, s, *_ = g.run([0, 0, 0, 0, 0, 0], [0] * 6, 0.5, 1 / 100)
    assert np.allclose(s[-1, :3], 0.125 * G * np.array([math.sin(0.3), 0, -math.cos(0.3)]), atol=1e-6)


def test_glider_derivative():
    ski, ter = Ski(), Terrain(0.2)
    g = r3.Glider([(make_core("stub", ski, SNOWS["race"], ter), (0.1, y, -0.5), 0.6) for y in (0.12, -0.12)], ter, 80, (0, 0, 0.1), (8, 9, 2))
    s, u, a, c = np.array([0, 0, 0.515, 0.3, 0.02, -0.03]), np.array([8, -1, -0.02, -0.4, 0.1, 0.05]), np.array([1.0, 2, 3, 0.5, -0.3, 0.2]), 7e-4
    f = lambda a: g._load(s + c * (u + c * a), u + c * a, a, 0.002, c)
    K = f(a)[1]
    num = np.array([(f(a + 1e-3 * e)[0] - f(a - 1e-3 * e)[0]) / 2e-3 for e in np.eye(6)]).T
    assert np.abs(K - num).max() < 1e-3 * np.abs(num).max()


@needs("moessner2006_fig3_WC.csv", "moessner2006_fig3_XT.csv")
def test_sledge_paths():
    for n in r4.RUNS:
        p = r4.track(n)
        c, l = r4.deviation(p, r4.circle(n)), r4.deviation(p, r4.straight_down(n))
        assert 1.5 < c < 2.5 and l > 20  # nothing fitted: the circle is 2 m off, a straight line far more
    assert r4.deviation(np.array([[1.0, 0.3], [2.0, -0.1]]), np.array([[0.0, 0], [5.0, 0]])) == pytest.approx(0.3)


def test_a_missing_table_is_named_not_a_crash(monkeypatch, tmp_path):
    from edgehold.validate import api

    monkeypatch.setattr(r2, "DATA", tmp_path)
    for m, ids in ((r2, r2.IDS), (r4, r4.IDS), (r3, ["r3b.radius_skill"])):
        for r in api._score(m, list(ids)):
            assert api.verdict(r) in ("NOT SCORED", "NO DATA") and "not in this copy" in r.note, (r.id, r.note)


def test_no_trench_misses_in_the_recorded_sledge_run():
    """The run takes 40 minutes, so this reads its record."""
    import json

    from edgehold.validate.api import RECORD

    r = json.loads((RECORD / "r4a.sledge_skill.a.json").read_text())
    assert not passes(r["id"], r["baselines"]["no trench memory"]) and not passes(r["id"], r["baselines"]["straight line"])


def test_criteria_are_untouched():
    """The limits these rungs are scored against, as frozen."""
    from edgehold.validate.api import CRITERIA

    want = {"r2a.press45": ("<=", 75), "r2a.press45_free": ("<=", 75), "r2a.press0": ("<=", 75), "r2b.cut_strength": ("<=", 0.2), "r2b.cut_direction": ("<=", 6), "r3a.bend": ("<=", 0.1),
            "r3b.radius_skill": (">", 0), "r3b.reid_spread": (">=", 5), "r3c.track_depth": ("<=", 0.25), "r4a.sledge_skill": (">=", 0.1)}
    assert {k: (CRITERIA[k]["op"], CRITERIA[k]["limit"]) for k in want} == want
