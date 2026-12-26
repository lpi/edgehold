"""Does the comparison catch planted faults? The reference plays both cores, so no real core is needed here."""
from dataclasses import replace

import numpy as np
import pytest

from edgehold.sim.api import SNOWS, Ski, Snow
from edgehold.validate import api
from edgehold.validate.compare_cores import ab, probes, reference as ref
from edgehold.validate.rungs import r1_ab

CARVE = dict(kind="carve", snow="recreational", edge_deg=50, load=1000, speed=10, cop=0.0)
SKID = dict(kind="skid", snow="recreational", edge_deg=30, attack_deg=-25, load=800, speed=8)


def test_cases_are_the_frozen_ones():
    cs = ab.cases()
    assert len(cs) == 32 and sum(c["kind"] == "carve" for c in cs) == 18
    assert all(np.sign(c["edge_deg"]) != np.sign(c["attack_deg"]) for c in cs if c["kind"] == "skid")
    assert len({ab.name(c) for c in cs}) == 32


def test_missing_core_is_not_built(monkeypatch):
    monkeypatch.setattr(ab, "core", lambda letter, steady=True: None)
    assert r1_ab.run(list(r1_ab.IDS)) == []


def test_worst_case_counts_and_dumb_model_misses(monkeypatch):
    """Two equal cores but for one case that is 5 % off."""
    class Fake:
        def __init__(self, k):
            self.k = k

        def steady_carve(self, edge, load, speed, cop, ski, snow, nodes):
            off = self.k if load == 1200 and edge > 1 and snow.H > 0.2e9 else 1.0
            return dict(radius=9.0 * off, depth=5e-3, twist_tip=0.0, twist_tail=0.0)

        def steady_skid(self, edge, attack, load, speed, ski, snow, nodes):
            return dict(side=1.0, brake=300.0, yaw_moment=0.0, depth=5e-3)

    monkeypatch.setattr(r1_ab.os, "cpu_count", lambda: 1)
    monkeypatch.setattr(ab, "core", lambda letter, steady=True: Fake(1.0 if letter == "a" else 1.05))
    rs = {r.id: r for r in r1_ab.run(list(r1_ab.IDS))}
    assert rs["r1.ab_radius"].value == pytest.approx(0.05) and "race 65 deg" in rs["r1.ab_radius"].note
    assert api.verdict(rs["r1.ab_radius"]) == "MISS" and api.verdict(rs["r1.ab_depth"]) == "PASS"
    assert all(not api.passes(r.id, v) for r in rs.values() for v in r.baselines.values())


def test_stiffness_error_of_5_percent_is_seen_by_the_bend_test():
    """Turn radius hardly notices 5 % of stiffness, so the harness measures stiffness directly."""
    give = lambda ski: probes.bend_reference(300, ski)["height"] - probes.bend_reference(100, ski)["height"]
    good, bad = give(Ski()), give(Ski(EI_mid=820 * 1.05, EI_end=60 * 1.05))
    assert 0.03 < ab.rel(good, bad) < 0.06


def test_twist_stiffness_error_of_5_percent_is_seen_in_the_skid():
    twist = lambda ski: ab.answer(ab.Reference(ski_change=lambda s: ski), SKID, 41)["twist_tail"]
    assert ab.rel(twist(Ski()), twist(Ski(GJ_over_EI=0.36 * 1.05))) > 0.03


def test_beam_reference_against_the_formula():
    """Uniform beam on two supports, pushed over a very short sole: F a^3 / 48 EI."""
    ski = Ski(tail=-0.75, tip=0.75, EI_mid=100.0, EI_end=100.0, camber=0.0, shovel_rise=0.0, sole=0.01)
    B = ref.Beam(ski, 301)
    m = 3 * 301
    big = np.zeros((m + 3, m + 3))
    big[:m, :m], big[:m, m:], big[m:, :m] = B.K, B.C.T, B.C
    rhs = np.zeros(m + 3)
    k = [int(np.argmin(abs(B.x - x))) for x in (-0.5, 0.5)]
    rhs[[3 * k[0], 3 * k[1]]] = 50.0
    w = np.linalg.solve(big, rhs)[3 * k[0]]
    assert w == pytest.approx(100 * 1.0**3 / (48 * 100), rel=1e-3)


def test_reference_skid_mirror_and_cap():
    a = ref.skid(0.5, -0.3, 800, 8, Ski(), SNOWS["recreational"], 41)
    b = ref.skid(-0.5, 0.3, 800, 8, Ski(), SNOWS["recreational"], 41)
    assert a["res"] < 1e-2 and a["brake"] == pytest.approx(b["brake"], rel=1e-6) and a["side"] == pytest.approx(-b["side"], rel=1e-6)
    assert a["side"] < 0 < a["brake"]


@pytest.mark.slow
def test_march_and_direct_solution_agree():
    """Same spacing of the snow (19 mm), but strips on the nodes in one and between them in the other, so only to about 2 %."""
    a = ab.Reference(sub=2).steady_carve(np.radians(50), 1000, 10, 0.0, Ski(), SNOWS["recreational"], 41)
    b = ref.carve(np.radians(50), 1000, 10, 0.0, Ski(), SNOWS["recreational"], 81)
    assert b["res"] < 0.1
    for k in ("depth", "radius", "path"):
        assert a[k] == pytest.approx(b[k], rel=0.025)


@pytest.mark.slow
@pytest.mark.parametrize("fault", [ref.Law(wall_sign=-1.0), ref.Law(memory=False)], ids=["wall pushes the wrong way", "no trench"])
def test_planted_contact_faults_miss(fault):
    """The faulty model either fails a limit of r1.ab or cannot reach a steady state at all."""
    good = [ab.answer(ab.Reference(), c, 41) for c in (CARVE, SKID)]
    try:
        bad = [ab.answer(ab.Reference(fault), c, 41) for c in (CARVE, SKID)]
    except RuntimeError:
        return
    got = ab.compare(good, bad, [CARVE, SKID])
    assert any(not api.passes(i, v[0]) for i, v in got.items()), {k: v[0] for k, v in got.items()}


@pytest.mark.slow
@pytest.mark.parametrize("ski, law, closes", [(Ski(sidecut=1e5), ref.Law(), True), (Ski(), ref.Law(wall_by_depth=False, path=False), False), (Ski(), ref.Law(), True)],
                         ids=["no sidecut", "sidecut: one wall point per place, as in SPEC 2.2", "sidecut, wall remembered per depth, SPEC 2.3"])
def test_straight_glide_leaves_as_much_work_as_it_costs(ski, law, closes):
    sn = replace(SNOWS["recreational"], mu=0.0, tilt_deg=((0, 0), (90, 0)))
    a = ref.glide(np.radians(10), 700, 5, ski, sn, 41, sub=4, law=law, lengths=2.0)
    assert a["bad"] == 0
    assert (ab.rel(a["drag"], a["work"]) < 0.08) == closes, (a["drag"], a["work"])
