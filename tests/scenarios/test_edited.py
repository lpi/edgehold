"""Edited real motion. Needs derived/gs from edgehold.data.gs."""
import numpy as np
import pytest

from edgehold.sim import scenarios as sc

from .test_drawn import derivative_errors, spin_error

pytestmark = pytest.mark.data
D = np.pi / 180


def pair(case, seed, run=0, strength="strong", rate=104.0):
    m = sc.make("edited", case, strength, seed, run, rate=rate)
    return m, sc.make("edited", "healthy", 0, seed, run, rate=rate, conditions=m.meta["conditions"])


def test_variant_zero_is_the_measured_run():
    from edgehold.data import gs
    for seed, name in ((0, "A1"), (1, "B1"), (2, "C1")):
        m, b = sc.make("edited", "healthy", 0, seed, 0, rate=240.0), gs.load_run(name)
        n = min(len(m.t), len(b.t))
        s = slice(300, n - 300)  # the ends of the file are held, not extrapolated
        assert m.meta["base"] == name
        assert np.abs(m.p[:n] - b.p[:n]).max() < 1e-6 and np.abs(m.a[s] - b.a[s]).max() < 1e-2 and np.abs(m.w[s] - b.w[s]).max() < 1e-4 and np.abs(m.com[:n] - b.com[:n]).max() < 1e-6
        assert np.abs(m.edge[s] - b.edge[s]).max() < 1.0 * D  # only the snow normal was smoothed


def test_mirror_image():
    a, b = sc.make("edited", "healthy", 0, 0, 0), sc.make("edited", "healthy", 0, 3, 0)
    flip = np.array([1, -1, 1])
    assert np.abs(a.p[:, ::-1] * flip - b.p).max() < 1e-9 and np.abs(a.edge[:, ::-1] + b.edge).max() < 1e-9 and np.abs(a.lam[:, ::-1] + b.lam).max() < 1e-12
    assert [x["dir"] for x in a.turns] != [x["dir"] for x in b.turns]


@pytest.mark.parametrize("case", ["healthy", "stem", "stem_push", "flat_inside", "uneven_rhythm", "wedge", "brake_on_purpose", "asymmetry", "washout_early", "washout_ice"])
def test_accelerations_are_the_derivatives(case):
    e = [derivative_errors(sc.make("edited", case, "strong", seed=7, run=0, rate=r)) for r in (416.0, 832.0)]
    assert e[1][0] < 1e-4 and e[1][1] < (1.5e-1 if case == "washout_ice" else 1e-2) and e[1][2] < 2e-1, (case, e)
    assert all(b < 1e-4 or b < a / 1.8 for a, b in zip(*e)), (case, e)
    assert spin_error(sc.make("edited", case, "strong", seed=7, run=0, rate=832.0)) < 1e-3


@pytest.mark.parametrize("seed", [0, 4, 8, 13])
def test_one_thing_changes_and_the_run_stays_plausible(seed):
    """Bounds we state: path within 0.05 m and speed within 1 % for every fault but uneven rhythm; there, average speed within 6 %, speed never above the real run's."""
    for case, key, lo, hi in (("stem", "lag_flat_s", .33, .45), ("wedge", "toe_in_deg", 38, 48), ("flat_inside", "inside_ratio", .5, .65), ("uneven_rhythm", "rhythm_cv", .245, .255), ("skidded_entry", None, 0, 0)):
        m, h = pair(case, seed)
        a, b = m.meta["truth"], h.meta["truth"]
        if key:
            assert lo < a[key] < hi, (case, a[key])
        sa, sb = (np.linalg.norm(x.v.mean(1), axis=1) for x in (m, h))
        assert np.linalg.norm(m.a, axis=-1).max() < 100
        if case == "uneven_rhythm":
            assert abs(a["speed_mps"] / b["speed_mps"] - 1) < .06 and sa.max() < sb.max() * 1.02
        else:
            foot = lambda x: (x.p - .14 * _zk(x)).mean(1)
            assert np.abs(foot(m) - foot(h)).max() < .05
            assert abs(a["speed_mps"] / b["speed_mps"] - 1) < .01
            assert [x["t0"] for x in m.turns] == [x["t0"] for x in h.turns]
        assert a["turns"] == b["turns"] == 14


def _zk(m):
    from edgehold.frames import Z, qrot
    return qrot(m.q, np.broadcast_to(Z, m.p.shape))


def test_speed_changes_bring_only_the_lean_that_balance_needs():
    for seed in (0, 5, 9):
        m, h = pair("speed_only", seed)
        k = m.meta["amount"]
        a, b = m.meta["truth"], h.meta["truth"]
        assert abs(a["speed_mps"] / b["speed_mps"] / k - 1) < .03
        i = np.abs(h.edge[:, 0]) > 25 * D
        assert np.allclose(np.tan(m.edge[i]) / np.tan(h.edge[i]), k, rtol=.12) or np.median(np.abs(np.tan(m.edge[i]) / np.tan(h.edge[i]) - k)) < .03
        assert abs(a["rhythm_cv"] - b["rhythm_cv"]) < 1e-9 and not m.meta["is_fault"]


def test_force_and_lean_stay_in_balance():
    """Lean of the skis against lean of the force on the body in the middle of the turns: edited runs are no further apart than twice the measured ones plus 3 deg."""
    def gap(m):
        f = m.meta["mass_kg"]
        F = np.gradient(np.gradient(m.com, m.t, axis=0), m.t, axis=0) + [0, 0, 9.81]
        side = np.cross(m.n[:, 0], m.v.mean(1))
        side /= np.linalg.norm(side, axis=1, keepdims=True) + 1e-9
        tilt = np.arctan2(-(F * side).sum(1), (F * m.n[:, 0]).sum(1))  # positive: pushed to the right, as in a right turn
        mid = np.concatenate([np.flatnonzero((m.t > x["t0"] + .3 * (x["t1"] - x["t0"])) & (m.t < x["t1"] - .3 * (x["t1"] - x["t0"]))) for x in m.turns if not x["exit"]])
        assert f > 0
        return np.degrees(np.median(np.abs(np.abs(m.edge.mean(1)[mid]) - np.abs(tilt[mid]))))
    real = gap(sc.make("edited", "healthy", 0, 0, 0))
    for seed in (0, 6, 9, 12):
        for c in ("normal", "gentle", "steep_slowing"):
            assert gap(sc.make("edited", "healthy", 0, seed, 0, conditions=c)) < 2 * real + 3


def test_same_seed_same_bytes(tmp_path):
    from edgehold.sim.scenarios.library import write
    a, b = (write(sc.make("edited", "uneven_rhythm", 1.0, 8, 1), tmp_path / f"{i}.npz") for i in (0, 1))
    assert a == b


def test_steep_is_the_same_motion_on_a_steeper_hill():
    a, b = (sc.make("edited", "healthy", 0, 7, 1, conditions=c) for c in ("normal", "steep"))
    i = len(a.t) // 2
    assert 5.9 < np.degrees(np.arccos(b.n[i, 0, 2]) - np.arccos(a.n[i, 0, 2])) < 10.1
    assert np.abs(a.edge - b.edge).max() < 1e-9 and max(derivative_errors(b)) < 1 and np.allclose(np.linalg.norm(a.v, axis=-1), np.linalg.norm(b.v, axis=-1))


def test_gentle_runs_lie_on_a_gentle_hill():
    """A wedge on the race hill (17 deg) cannot be coached by design, so a wedge run there tested nothing."""
    slope = lambda m: np.degrees(np.median(np.arccos(m.n[(m.t > m.turns[0]["t0"]) & (m.t < m.turns[-1]["t0"]), 0, 2])))
    for seed in range(0, 24, 5):
        m, h = pair("wedge", seed)
        race = sc.make("edited", "wedge", "strong", seed, 0, hill="race")
        assert 5.5 < slope(m) < 11.5 and 5.5 < slope(h) < 11.5 and slope(race) > 15
        assert np.abs(m.edge - race.edge).max() < 1e-9 and np.allclose(np.linalg.norm(m.v, axis=-1), np.linalg.norm(race.v, axis=-1))
        assert max(derivative_errors(m)) < 1


def test_a_flick_in_the_stop_is_no_turn():
    from edgehold.sim.scenarios.edited import RUNS, run_out
    from edgehold.data import gs
    t = np.r_[0, np.cumsum([2.1, 2.2, 2.0, 1.9, 2.07, 0.55, 1.05])]
    assert np.allclose(np.diff(run_out(t)), [2.1, 2.2, 2.0, 1.9, 3.67])
    for name in (*RUNS["A"], *RUNS["B"], *RUNS["C"]):  # nothing changes for the runs used so far
        s = np.array([x["t0"] for x in gs.load_run(name).turns] + [gs.load_run(name).turns[-1]["t1"]])
        assert np.array_equal(run_out(s), s)
