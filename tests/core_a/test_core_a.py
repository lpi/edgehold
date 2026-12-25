"""Core A: the shared conformance test, and what the assignment asks of this core in particular."""
import math

import numpy as np
import pytest
from core_conformance import check

from edgehold.sim import core_a
from edgehold.sim.api import SNOWS, Ski, Snow, Terrain
from edgehold.sim.core_a import contact
from edgehold.sim.core_a.steady import _make, _March
from edgehold.sim.guided import guided

FLAT = Terrain()


def test_conformance():
    check("a")


@pytest.mark.parametrize("side", [1, -1])
def test_trench_profile_is_the_deepest_of_all_lines(side):
    rng, x = np.random.default_rng(0), np.linspace(-0.1, 0.1, 20001)
    for _ in range(20):
        y, z, ty, tz = (np.zeros(contact.MV * k) for k in (1, 1, 4, 4))
        n, want = 0, 0 * x
        for _ in range(8):
            (y1, y2), (z1, z2) = np.sort(rng.uniform(-0.05, 0.05, 2)), rng.uniform(-0.002, 0.01, 2)
            n = contact.deepen(n, y, z, y1, z1, y2, z2, ty, tz, 1e-8, side, (-1.0, 1.0))
            want = np.maximum(want, np.where((x >= y1) & (x <= y2), z1 + (z2 - z1) * (x - y1) / (y2 - y1), 0))
        assert (np.diff(y[:n]) >= 0).all()
        off = np.abs(np.interp(x, y[:n], z[:n], left=0, right=0) - want)
        assert np.sort(off)[-40] < 1e-7  # all but the few samples that sit on a jump


def carve_under(edge_deg, tilt_deg, memory=True, load=700.0, speed=10.0, travel=4.0, snow="recreational"):
    """A ski on edge, free to sink, pitch, drift and turn, under a load leaning tilt_deg towards the inside of the turn. Returns drift speed and slip across the local
    edge of the tail third, both as shares of the speed, at the end. (The shovel always cuts: it makes the trench.)"""
    core = _make(Ski(), SNOWS[snow], 41, memory=memory)
    m = _March(core, math.radians(edge_deg), speed, core.ds, 0.03, 0.0, True)
    t, drift, slip = math.radians(tilt_deg), [], []
    for i in range(round(travel / core.ds)):
        N = load * min(1.0, (i + 1) * core.ds / 0.3)

        def unbalanced(q, yaw, r):
            left = np.array([-math.sin(yaw), math.cos(yaw), 0])
            D = np.zeros((4, 6))
            D[0, 2], D[1, 3:], D[2, :3], D[3, 5] = 1, left, left, 1
            return D @ np.r_[r.force, r.moment] - [N, 0, -N * math.tan(t), 0], D  # the inside of a right-edge turn is to the right

        m.step(unbalanced, np.arange(4))
        g = core.strips()
        F = g[:, 0] * g[:, 14] * (g[:, 12] < -0.23)
        drift.append(m.u[2] / speed)
        slip.append((F * g[:, 4]).sum() / max(F.sum(), 1e-9) / speed)
    k = round(0.5 / core.ds)
    return np.mean(drift[-k:]), np.mean(slip[-k:])


@pytest.mark.slow
def test_a_ski_in_its_trench_holds_and_slips_by_itself_beyond_the_edge_angle():
    """SPEC 4.3: holds with the load leaning less than the edge, runs away beyond edge + tilt. Nobody tells the core which it is."""
    hold, creep, away = (carve_under(45, 45 + d) for d in (-4, 3, 9))
    assert abs(hold[1]) < 0.001
    assert creep[1] > 0.002
    assert away[0] > 0.3 and away[1] > 0.3  # outwards, to the left on a right edge


@pytest.mark.slow
def test_memory_makes_the_difference():
    held, free = carve_under(45, 41), carve_under(45, 41, memory=False)
    assert abs(free[1]) > 0.002 > 2 * abs(held[1])
    a, b = (core_a.steady_carve(math.radians(50), 800, nodes=41, travel=4.0, spacing=0.0135, memory=m) for m in (True, False))
    assert abs(a["depth"] / b["depth"] - 1) > 0.05


@pytest.mark.slow
def test_hard_snow_and_flat_ski():
    hard = Snow(H=90e9, S0=0.4e6)
    for e in (0.0, 0.5):
        core = core_a.make(snow=hard)
        failed, trial = [], core.trial

        def tr(*a):
            r = trial(*a)
            failed.append(core.rounds < 0)
            return r

        core.trial = tr
        t, h, u, F, r = guided(core, FLAT, e, lambda t: 700.0, 0.5, 1 / 416, 20.0, 0.03 + 0.034 * math.sin(e), drag=400.0, speed=8.0)
        assert np.mean(failed) < 0.01
        want = 700 + (20 + core.ski.mass) * 9.81
        assert abs(F[-80:].mean() - want) < 0.02 * want
        g = core.strips()
        assert g[:, 9].max() < (1e-4 if e == 0 else 1e-2) and g[:, 0].min() >= 0 and g[:, 1].min() >= 0


@pytest.mark.slow
def test_steady_carve_does_not_depend_on_the_step():
    """Race snow at a small load is the hard case: before the path inside a step was followed, depth was 2.2 instead of 4.7 mm at the coarse step."""
    a, b = (core_a.steady_carve(math.radians(50), 600, 10.0, snow=SNOWS["race"], nodes=41, travel=8.0, step=s, spacing=0.0135) for s in (0.013, 0.005))
    assert abs(a["radius"] / b["radius"] - 1) < 0.02 and abs(a["depth"] / b["depth"] - 1) < 0.05
    assert a["depth"] > 4e-3


def test_bumps_with_an_edge_at_exactly_zero():
    k = 2 * np.pi / 0.3
    core = core_a.make(terrain=Terrain(bump=lambda x, y: 1e-3 * np.sin(k * x + 0.5 * k * y)))
    failed, trial = [], core.trial

    def tr(*a):
        r = trial(*a)
        failed.append(core.rounds < 0)
        return r

    core.trial = tr
    guided(core, FLAT, 0.0, lambda t: 700.0, 0.2, 1 / 832, 1.4, 0.02, speed=8.0)
    assert not any(failed)


def test_trial_is_pure_and_reports_every_key():
    from edgehold.sim.api import INFO_KEYS

    core = core_a.make()
    r = guided(core, FLAT, 0.4, lambda t: 700.0, 0.1, 1 / 416, 1.4, 0.03, speed=8.0)[-1]
    assert set(INFO_KEYS) <= set(r.info) and all(np.isfinite(r.info[k]) for k in INFO_KEYS)
    with pytest.raises(RuntimeError):
        core.commit()


@pytest.mark.slow
def test_same_bits_whether_compiled_now_or_loaded_from_the_cache(tmp_path):
    """Board #598: with fast maths a run depended on the state of numba's cache."""
    import os
    import subprocess
    import sys
    code = ("import hashlib; from edgehold.sim.skier import simulate; m = simulate('skid', 0.0, seed=1, duration=1.0); print(hashlib.sha256(m.p.tobytes()).hexdigest())")
    env = os.environ | dict(NUMBA_CACHE_DIR=str(tmp_path), PYTHONPATH=os.pathsep.join(sys.path))
    first, cached = (subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout.strip() for _ in range(2))
    assert first and first == cached
