import hashlib

import numpy as np
import pytest

from edgehold.motion import Motion
from edgehold.frames import qrot
from edgehold.sim import scenarios as sc
from edgehold.sim.scenarios.cases import WASHOUT
from edgehold.sim.scenarios.jets import Jet, RJet, VJet, bump, step
from edgehold.sim.scenarios.library import write

D = np.pi / 180
LINKED = list(sc.CASES)


def diff(x, dt):
    return (-x[4:] + 8 * x[3:-1] - 8 * x[1:-3] + x[:-4]) / 12 / dt


def derivative_errors(m):
    dt = m.t[1] - m.t[0]
    return [np.abs(diff(a, dt) - b[2:-2]).max() for a, b in ((m.p, m.v), (m.v, m.a), (m.w, m.dw))]


def spin_error(m):
    """Angular velocity against the attitude itself."""
    dt = m.t[1] - m.t[0]
    dq = diff(m.q, dt)
    w = 2 * (m.q[2:-2, ..., :1] * dq[..., 1:] - dq[..., :1] * m.q[2:-2, ..., 1:] - np.cross(dq[..., 1:], m.q[2:-2, ..., 1:]))
    return np.abs(w - m.w[2:-2]).max()


def test_jets_against_finite_differences():
    t = np.arange(0, 3, 1e-3)
    a = step(t, .5, 2.0) * 1.3 + bump(t, 1, 1.0) * .4
    b = (Jet(t, 1.0) * 2).sin() * .5 + (a * .7).tanh() / (a * a + 1)
    r = RJet.about([0, 0, 1.], b) * RJet.about([1., 0, 0], a)
    v = r.rotate(VJet.of(a, b, a * b))
    ok = np.min([abs(t[2:-2] - k) for k in (.5, 1, 2, 2.5)], 0) > 3e-3  # away from the joins, where the fourth derivative jumps
    for x, d, dd in ((b.x, b.d, b.dd), (v.x, v.d, v.dd)):
        assert np.abs(diff(x, 1e-3) - d[2:-2])[ok].max() < 1e-7 and np.abs(diff(d, 1e-3) - dd[2:-2])[ok].max() < 1e-6
    assert np.abs(diff(r.w, 1e-3) - r.dw[2:-2])[ok].max() < 1e-6
    assert np.abs(b.integral(1e-3).x[-1] - np.trapezoid(b.x, t)) < 1e-6


@pytest.mark.parametrize("case", ["skating", *(pytest.param(c, marks=pytest.mark.slow) for c in ("stem_push", "healthy", "stem", "flat_inside", "wedge", "skidded_entry", "brake_on_purpose", "chairlift", "descent"))])
def test_accelerations_are_the_derivatives(case):
    """Finite differences converge to the stated values: the error at least halves with the step, or is already tiny.
    (Halving is all one can ask where two smooth pieces join: there the third derivative jumps.)"""
    e = [derivative_errors(sc.make("drawn", case, "strong", seed=4, run=1, rate=r)) for r in (416.0, 832.0)]
    for coarse, fine in zip(*e):
        assert fine < 2e-3 or fine < coarse / 1.8, (case, e)
    assert e[1][0] < 1e-4 and e[1][1] < 6e-2 and e[1][2] < 3e-2, (case, e)
    assert spin_error(sc.make("drawn", case, "strong", seed=4, run=1, rate=832.0)) < 1e-3


@pytest.mark.parametrize("case", [*sc.CASES, *sc.QUIET, *sc.MIXED])
def test_every_case_is_plausible(case):
    for seed in (1,):
        m = sc.make("drawn", case, "strong", seed=seed, run=0)
        sp = np.linalg.norm(m.v, axis=-1)
        assert sp.max() < 25 and np.abs(m.edge).max() < 85 * D
        assert sp[-20:].max() < 1e-6, "every run ends standing still"
        assert np.linalg.norm(m.a, axis=-1).max() < (120 if case == "fall" else 45)
        k = m.meta
        assert k["kind"] == "analytic" and k["mass_kg"] > 0 and k["case"] == case and k["segments"]
        if case in sc.QUIET and case != "fall":
            assert k["truth"]["turns"] == 0
        elif case in sc.CASES:
            assert k["truth"]["turns"] == 16
            d = [x["dir"] for x in m.turns]
            assert all(a != b for a, b in zip(d, d[1:]))


def test_same_seed_same_bytes_and_another_seed_differs(tmp_path):
    h = [write(sc.make("drawn", "stem", 1.0, seed=s, run=0), tmp_path / f"{i}.motion.npz") for i, s in enumerate((3, 3, 5))]
    assert h[0] == h[1] != h[2]
    m = Motion.load(tmp_path / "0.motion.npz")
    assert hashlib.sha256((tmp_path / "0.motion.npz").read_bytes()).hexdigest() == h[0]
    assert np.allclose(m.a, sc.make("drawn", "stem", 1.0, seed=3, run=0).a, atol=1e-4)


def pair(case, seed, run=1, strength="strong"):
    m = sc.make("drawn", case, strength, seed, run)
    return m, sc.make("drawn", "healthy", 0, seed, run, conditions=m.meta["conditions"])


@pytest.mark.parametrize("seed", [1, pytest.param(0, marks=pytest.mark.slow), pytest.param(2, marks=pytest.mark.slow)])
def test_a_fault_changes_its_number_and_leaves_the_rest(seed):
    for case, key, lo, hi in (("stem", "lag_flat_s", .25, .45), ("wedge", "toe_in_deg", 42, 50), ("flat_inside", "inside_ratio", .5, .6), ("uneven_rhythm", "rhythm_cv", .249, .251)):
        m, h = pair(case, seed)
        a, b = m.meta["truth"], h.meta["truth"]
        assert lo <= a[key] <= hi, (case, a[key])
        assert abs(a[key] - b[key]) > .08
        assert abs(a["speed_mps"] - b["speed_mps"]) < .05 * b["speed_mps"], case
        assert all(x["fault"] == case for x in m.turns if not (x["entry"] or x["exit"])) and all(x["fault"] is None for x in h.turns)
        if case != "uneven_rhythm":
            assert abs(a["rhythm_cv"] - b["rhythm_cv"]) < 1e-6 and np.allclose([x["t0"] for x in m.turns], [x["t0"] for x in h.turns])
            assert np.abs(m.p.mean(1) - h.p.mean(1)).max() < .2, f"{case} must not move the path"


def test_harmless_changes_are_not_called_faults():
    for case in ("speed_only", "brake_on_purpose", "safety_wedge", "asymmetry", "healthy", *sc.QUIET):
        m = sc.make("drawn", case, "strong", 2, 0)
        assert not m.meta["is_fault"] and all(x["fault"] is None for x in m.turns)
    for s in (0, 1):
        m, h = pair("speed_only", s)
        a, b = m.meta["truth"], h.meta["truth"]
        assert abs(a["speed_mps"] / b["speed_mps"] - 1) > .2
        assert abs(a["rhythm_cv"] - b["rhythm_cv"]) < 1e-6 and abs(a["toe_in_deg"] - b["toe_in_deg"]) < 1 and a["lag_flat_s"] < .15
    a = sc.make("drawn", "asymmetry", "strong", 1, 0).meta["truth"]["lr_edge_diff_deg"] - sc.make("drawn", "healthy", 0, 1, 0).meta["truth"]["lr_edge_diff_deg"]
    assert 9 < a < 13


def test_labels_agree_with_the_motion():
    """Carve needs little sideways slip and a radius that fits the sidecut; lean must roughly balance speed and radius."""
    seen = set()
    for s in range(7):
        m = sc.make("drawn", "healthy", 0, s, 0)
        e = np.abs(m.edge)
        for x in m.turns:
            T = x["t1"] - x["t0"]
            i = (m.t > x["t0"] + T / 4) & (m.t < x["t1"] - T / 4)
            o = 0 if x["dir"] == "right" else 1
            q = x["truth"]
            seen.add(x["style"])
            assert np.sign(m.edge[i, o].mean()) == (1 if o == 0 else -1)
            if x["style"] == "carve":
                assert np.degrees(np.abs(m.attack[i, o])).mean() <= 2 and .6 <= q["radius_m"] / (m.meta["sidecut_m"] * np.cos(e[i, o].mean())) <= 1.15
            if x["style"] == "skid":
                assert (m.slip[i, o] > 0).all()
            if not (x["entry"] or x["exit"]):
                v = np.linalg.norm(m.v[i], axis=-1).mean()
                lean = np.degrees(np.arctan(v ** 2 / q["radius_m"] / 9.81))
                assert abs(lean - np.degrees(e[i, o].mean())) < 16
    assert {"carve", "mixed", "skid"} <= seen


def test_drawn_load_is_shared_and_late_load_moves_only_the_load():
    m, h = pair("late_load", 1)
    assert np.allclose(m.q, h.q) and np.allclose(m.a, h.a) and not np.allclose(m.snow_force, h.snow_force)
    n = (h.snow_force * h.n).sum(-1)
    assert (n > 0).all() and np.allclose(n.sum(1), (m.snow_force * m.n).sum(-1).sum(1))


def test_flat_reference_has_two_opposite_headings():
    m = sc.make("drawn", "wedge", "weak", 0, 0)
    f = [x for x in m.meta["segments"] if x["kind"] == "flat_reference"]
    x = [m.q[(m.t > a["t0"]) & (m.t < a["t1"])] for a in f]
    from edgehold.frames import X, qrot
    d = [qrot(k[:, 0], np.broadcast_to(X, (len(k), 3))).mean(0) for k in x]
    assert len(f) == 2 and d[0] @ d[1] < -.98 and all(np.ptp(k, axis=0).max() < 1e-6 for k in x)
    assert all(np.abs(m.edge[(m.t > a["t0"]) & (m.t < a["t1"])]).max() < 1e-9 for a in f)


@pytest.mark.parametrize("case", list(WASHOUT))
def test_tail_washes_out_late_in_the_turn(case):
    """The tail swings out in the second half (anywhere for ice), the tip holds, the path of the skier stays, and only turns with a swing are called faulty."""
    m, h = pair(case, 1)
    bad = [x for x in m.turns if x["fault"]]
    assert {x["fault"] for x in bad} == {"washout"} and {x["cause"] for x in bad} == {WASHOUT[case]}
    assert np.median([x["truth"]["late_swing_deg"] for x in bad]) > 14 > 5 > np.median([x["truth"]["late_swing_deg"] for x in h.turns])
    for x in bad:
        i = np.flatnonzero((m.t >= x["t0"]) & (m.t < x["t1"]))
        o = 0 if x["dir"] == "right" else 1
        peak = i[np.argmax(m.slip[i, o])]
        assert m.slip[peak, o] > 1 and (case == "washout_ice" or .5 < (m.t[peak] - x["t0"]) / (x["t1"] - x["t0"]) < .97)
        tip = lambda k: k.p[i, o] + qrot(k.q[i, o], np.tile([.5, 0, -.14], (len(i), 1)))
        if case not in ("washout_edge", "washout_early", "washout_late"):  # there the edge changes too, which moves the boot
            assert np.abs(tip(m) - tip(h)).max() < .02
    clean = [x for x in m.turns if x.get("clean")]
    assert all(x["fault"] is None for x in clean) and bool(clean) == (case == "washout_ice")
    if case == "washout_load":
        i = np.argmax(np.abs(m.attack[:, 0] - h.attack[:, 0]) * (np.linalg.norm(m.v[:, 0], axis=1) > 3) * (m.t < bad[-1]["t1"]))
        assert abs(m.attack[i, 0] - h.attack[i, 0]) > 2.5 * abs(m.attack[i, 1] - h.attack[i, 1])


def test_steep_is_the_same_skier_on_a_steeper_hill():
    a, b = (sc.make("drawn", "healthy", 0, 3, 1, conditions=c) for c in ("normal", "steep"))
    slope = lambda m: np.degrees(np.arccos(m.n[-1, 0, 2]))
    assert 5 < slope(b) - slope(a) < 11 and np.abs(a.edge - b.edge).max() < 1e-9 and np.abs(a.attack - b.attack)[np.linalg.norm(a.v[:, 0], axis=1) > 1].max() < .02


def test_stem_push_opens_one_ski_around_the_switch():
    for seed in (1, 2):
        m, h = pair("stem_push", seed)
        a, b = m.meta["truth"], h.meta["truth"]
        assert 25 < a["opening_deg"] < 32 and b["opening_deg"] < 4 and abs(a["toe_in_deg"] - b["toe_in_deg"]) < 4
        for x in [x for x in m.turns if x["fault"]][:6]:
            i = (m.t > x["t0"] - .2) & (m.t < x["t0"] + .2)
            o = 0 if x["dir"] == "right" else 1
            moved = np.degrees(np.abs(m.attack[i] - h.attack[i])).max(0)
            assert moved[o] > 20 and moved[1 - o] < 2, "only the new outside ski opens"
