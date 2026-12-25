"""The sensors along the ski must feel what differentiating their positions twice gives, and the script must be self-consistent."""
from types import SimpleNamespace

import numpy as np
import pytest

from edgehold.frames import qmatrix, qexp, qmul
from edgehold.sim.roughness import real
from edgehold.sim.roughness.rider import BONAFIDE, sensor_rows
from edgehold.sim.roughness.script import Arc, Script


def test_sensor_kinematics_against_differentiated_positions():
    ski, nodes = BONAFIDE, 81
    x = np.linspace(ski.tail, ski.tip, nodes)
    core = SimpleNamespace(d=np.zeros(3 * nodes), dd=np.zeros(3 * nodes), d2=np.zeros(3 * nodes))
    read = sensor_rows(core, ski)
    amp, om = 0.02, 30.0
    axis1, axis2 = np.array([0.3, 0.5, -0.2]), np.array([0.1, -0.2, 0.9])
    q = lambda t: qmul(qexp(axis1 * np.sin(4 * t)), qexp(axis2 * np.sin(3 * t)))
    p = lambda t: np.array([5 * t, np.sin(2 * t), 0.1 * np.cos(7 * t)])
    here = lambda t: p(t) + (qmatrix(q(t)) @ np.stack([real.X_M, 0 * real.X_M, ski.rest_height(real.X_M) + 0.025 + amp * real.X_M ** 2 * np.sin(om * t)])).T
    t, h = 0.4, 1e-4
    d2 = lambda f: (f(t + h) - 2 * f(t) + f(t - h)) / h ** 2
    R = qmatrix(q(t))
    spin = lambda s: (lambda S: np.array([S[2, 1], S[0, 2], S[1, 0]]))((qmatrix(q(s + h)) - qmatrix(q(s - h))) / (2 * h) @ qmatrix(q(s)).T)
    w, dw = spin(t), (spin(t + h) - spin(t - h)) / (2 * h)
    for arr, f in ((core.d, np.sin(om * t)), (core.dd, om * np.cos(om * t)), (core.d2, -om ** 2 * np.sin(om * t))):
        arr[0::3], arr[1::3] = amp * x ** 2 * f, 2 * amp * x * f
    got = read(R.T @ d2(p), R.T @ w, R.T @ dw)
    np.testing.assert_allclose(got, d2(here) @ R, atol=0.02)


@pytest.mark.parametrize("s", [Script(4), Script(5, 20, 60), Arc(4.0, attack=0.3)])
def test_path_runs_at_constant_speed_in_its_own_direction(s):
    t = np.linspace(0.1, s.T - 0.1, 400)
    v = s.pos.derivative()(t)
    np.testing.assert_allclose(np.hypot(*v.T), s.V, rtol=2e-3)
    np.testing.assert_allclose(np.unwrap(np.arctan2(v[:, 1], v[:, 0])), s.path(t), atol=5e-3)


def test_script_turns_and_edges_agree_in_sign():
    """Right edge in the snow (edge > 0) goes with a path that bends to the right."""
    for run in real.DEV:
        s = Script(run)
        t = np.arange(1, s.T - 1, 0.05)
        assert np.corrcoef(s.edge(t), -s.path.derivative()(t))[0, 1] > 0.9


@pytest.mark.slow
def test_ride_on_core_a():
    """Smooth snow, nearly straight: the ski carries its share of the skier and every sensor reads 1 g. Rough snow shakes the tip more than the boot."""
    from edgehold.frames import G
    from edgehold.sim.roughness import Roughness
    from edgehold.sim.roughness.rider import Rider, shake
    calm = shake("a", Arc(1.0, radius=1e4, edge=0.0), None, nodes=41, rate=1664.0)  # at 416 steps/s a flat ski on glassy snow still chatters
    late = calm["t"] > 0.4
    assert calm["foot"][late, 5].mean() == pytest.approx((Rider().mass + Rider().gear) / 2 * G * np.cos(np.radians(12)), rel=0.05)
    np.testing.assert_allclose(np.linalg.norm(calm["acc"][late].mean(0), axis=1), 1.0, atol=0.1)  # the tip still rings from being set down
    assert calm["failed"] <= 0.005 * calm["stages"]
    rough = shake("a", Arc(1.2, radius=1e4, edge=0.15), Roughness(0.005, 1), nodes=41, rate=1664.0)
    sd = rough["acc"][len(rough["t"]) // 3:, :, 2].std(0)
    assert sd[4] > 2 * sd[real.FOOT] > 0.1
    assert rough["failed"] <= 0.005 * rough["stages"]
