"""Faults found by the physics review (review/r-physics.md, findings 1, 2, 7a) as tests. Each failed before its repair in round 2."""
import dataclasses
import math

import numpy as np
import pytest

from edgehold.frames import G, X, Y, Z, qaxis, qexp, qmul
from edgehold.sim import core_a
from edgehold.sim.api import SNOWS, Ski, Terrain
from edgehold.sim.core_a import contact
from edgehold.sim.guided import pose

FLAT, REC, RACE, O3 = Terrain(), SNOWS["recreational"], SNOWS["race"], np.zeros(3)
PLANK = dataclasses.replace(Ski(), camber=0.0, shovel_rise=0.0, EI_mid=8e5, EI_end=6e4)  # rigid and flat


@pytest.mark.parametrize("memory", [True, False])
def test_force_does_not_depend_on_yaw(memory):
    """A rigid flat ski held 2 mm deep and turned on the spot from 0 to 80 deg stands on the same area all the time. With memory it must be truly rigid: PLANK bends by 0.8 mm, so
    turning lifts some places by the 6 um that take all load off race or recreational snow."""
    x = np.linspace(PLANK.tail, PLANK.tip, 10001)
    want = REC.S0 * np.trapezoid(2 * PLANK.half_width(x), x)
    assert abs(want - 10849) < 1
    ski = dataclasses.replace(PLANK, EI_mid=8e8, EI_end=6e7) if memory else PLANK
    c, dt = core_a.make(ski, REC, FLAT, nodes=41, memory=memory, gravity=False), 1 / 416
    got, length = [], []
    for k in range(1, round(math.radians(80) / dt) + 1):
        r = c.trial(np.array([0, 0, -0.002]), qaxis(Z, k * dt), O3, Z, O3, O3, dt)
        c.commit()
        got.append(r.snow_force[2])
        length.append(c.strips()[:, 14].sum())
    assert np.abs(np.array(got) / want - 1).max() < 0.005
    assert np.abs(np.array(length) / (PLANK.tip - PLANK.tail) - 1).max() < 1e-5


def retreat(rate, snow=RACE, deg=45.0, out=-4.0, up=1.5, T=0.025):
    """Press a ski on edge 12 mm deep, then pull it inward and up for 25 ms. Work of the snow force on the ski per step, J: positive is energy handed to the ski."""
    ski, a, dt = dataclasses.replace(Ski(), damping=0.0), math.radians(deg), 1 / rate
    c = core_a.make(ski, snow, FLAT, nodes=41)
    z0, z1 = 0.034 * math.sin(a) + 0.015, 0.034 * math.sin(a) - 0.012
    for k in range(1, 21):
        c.trial(*pose(FLAT, a, z0 + (z1 - z0) * k / 20), np.array([0, 0, -0.5]), O3, O3, O3, dt)
        c.commit()
    W, booked = [], []
    for k in range(1, max(1, round(T / dt)) + 1):
        p, q = pose(FLAT, a, z1 + up * k * dt)
        v = np.array([0, out, up])
        r = c.trial(p + [0, out * k * dt, 0], q, v, O3, O3, O3, dt)
        W.append(r.snow_force @ v * dt)
        booked.append(r.info["cut_J"] + r.info["pack_J"] + r.info["glide_J"])
        c.commit()
    return np.array(W), np.array(booked)


@pytest.mark.parametrize("rate", [416, 832, 1664, 6656])
def test_snow_does_not_push_a_ski_that_leaves(rate):
    """Inward at 4 m/s and up at 1.5 m/s the base moves away from the snow it pressed. It passes over fresh snow beside the trench, but never presses it. Before the repair:
    22 J handed to the ski at 416 steps/s."""
    W, booked = retreat(rate)
    elastic = RACE.S0**2 / 2 / RACE.Ku * 1.55 * (0.012 / math.sin(math.radians(45)) + 0.012)  # J stored in the snow under base and wall: 0.24, which may come back
    assert W[W > 0].sum() < elastic
    assert booked[booked < 0].sum() > -elastic


def test_inertia_of_the_cross_section():
    """A rigid ski spinning in the air: Euler's equations with the inertia of its width, about the long axis and about the normal."""
    ski = Ski(EI_mid=8e8, EI_end=6e7, camber=0.0, shovel_rise=0.0, damping=0.0)
    x = np.linspace(ski.tail, ski.tip, 10001)
    M, Mx, Mxx, J = ski.mass, np.trapezoid(ski.rho * x, x), np.trapezoid(ski.rho * x**2, x), np.trapezoid(ski.twist_inertia(x), x)
    I = np.diag([J, Mxx, Mxx + J])
    w, dw, a = np.array([5.0, 6, 7]), np.array([10.0, 20, 50]), np.array([1.0, 2, 3])
    want = np.cross([Mx, 0, 0], [0, 0, -G] - a) - (I @ dw + np.cross(w, I @ w))
    c = core_a.make(ski, REC, FLAT, nodes=41)
    for _ in range(20):
        r = c.trial(np.array([0, 0, 5.0]), np.array([1.0, 0, 0, 0]), O3, w, a, dw, 1 / 1664)
        c.commit()
    assert np.abs(r.moment - want).max() < 1e-5  # the three terms were worth 0.038, 0 and 0.018 N m


def check_tangent(c, p, q, v, w, a, dw, dt, hard=0.01):
    """Worst error of the three matrices against central differences, as in r1.tangent, and the share of entries left out as kinks."""
    r = c.trial(p, q, v, w, a, dw, dt)
    f0, z6, worst, kinks = np.r_[r.force, r.moment], np.zeros(6), 0.0, 0
    at = lambda P, V, A: (lambda r: np.r_[r.force, r.moment])(c.trial(p + P[:3], qmul(qexp(P[3:]), q), v + V[:3], w + V[3:], a + A[:3], dw + A[3:], dt))
    for k, (J, h) in enumerate(((r.J_pose, 3e-9), (r.J_vel, 1e-6), (r.J_acc, 1e-2))):
        put = lambda d: at(*(d if i == k else z6 for i in range(3)))
        up, dn = (np.stack([s * (put(s * h * u) - f0) / h for u in np.eye(6)], 1) for s in (1, -1))
        num, top = (up + dn) / 2, np.abs(up + dn).max() / 2
        smooth = np.abs(up - dn) < hard * top
        kinks += (~smooth).sum()
        worst = max(worst, np.abs(num - J)[smooth].max() / top)
    return worst, kinks / 108


@pytest.mark.parametrize("edge,rate,sink", [(0.6, 4.0, 0.1), (-0.5, 5.0, 0.1), (0.35, -5.0, 0.05), (0.03, 4.0, 0.05)])
def test_derivatives_of_a_ski_that_has_turned(edge, rate, sink):
    """0.1 s of turning at 4 to 5 rad/s while gliding: the snow planes under the tail were laid some 20 deg ago."""
    c, dt, V = core_a.make(nodes=41), 1 / 832, 6.0
    base = qmul(qaxis(Y, 0.002), qaxis(X, edge))
    for i in range(1, 85):
        t = i * dt
        p, q = np.array([V * t, 0, 0.034 * math.sin(abs(edge)) - 0.002 - sink * t * 0.1]), qmul(qaxis(Z, rate * t), base)
        v, w = np.array([V, 0, -0.1 * sink]), rate * Z
        if i < 84:
            c.trial(p, q, v, w, O3, O3, dt)
            c.commit()
    worst, kinks = check_tangent(c, p, q, v + [0, 0.01, -0.02], w + [0.05, 0.1, 0], np.array([1.0, 2, 3]), np.array([3.0, 20, 3]), dt)
    assert worst < 1e-3 and kinks < 0.6


def test_unloading_starts_from_the_resting_strength():
    """SPEC 4.3: a base that cuts fast presses with S > S0, but once 1 um above its floor it unloads from S0 (finding 4: 1944 N/m instead of 1285)."""
    sn = contact.snow_params(REC)
    H, S0, K, a, W = sn[0], sn[1], sn[4], math.radians(15), 0.068
    vy, vz, ty, tz = (np.zeros((1, contact.MV * k)) for k in (1, 1, 4, 4))
    line, o, m = np.zeros(4), np.zeros(contact.NO), np.zeros(6)
    contact.ends(0.0, 1, 0.005, math.sin(a), W, math.cos(a), line)
    n = contact.update_profile(0, vy[0], vz[0], line, line, False, ty[0], tz[0], 1e-9, 1)
    for S in (S0, 125e3):
        contact.face_force(False, n, vy, vz, 0, 0.0, 1, 0.005 - 1e-6, math.sin(a), W, math.cos(a), H, S, S0, K, 0.0, 0.0, False, line, o, m)
        assert abs(o[0] - 1285) < 1


def test_steps_of_a_flat_landing_and_a_pivot_are_solved():
    """Edge angles that change sign all the time, and new planes laid under a turning ski. One step in 900 is allowed to miss: a flat ski that spins at 3 rad/s."""
    missed = 0
    for edge, rate in ((0.0, 0.0), (0.0, 3.0), (0.3, 3.0)):
        c = core_a.make(nodes=41)
        for k in range(1, 300):
            t, down = k / 416, max(0.0, 0.03 - 0.3 * k / 416)
            p = np.array([3 * t, 0, 0.034 * math.sin(edge) - 0.003 + down])
            c.trial(p, qmul(qaxis(Z, rate * t), qaxis(X, edge)), np.array([3.0, 0, -0.3 * (down > 0)]), rate * Z, O3, O3, 1 / 416)
            missed += c.rounds < 0
            c.commit()
    assert missed <= 1


@pytest.mark.parametrize("deg,sidecut", [(0, 15.0), (45, 1e6), (45, 15.0), (20, 1e6)])
def test_work_against_the_glide_is_the_compaction_left_behind(deg, sidecut):
    """A stiff ski forced straight ahead at a fixed depth, friction off. Loads count per metre of edge: per metre of the ski's axis, as in round 1, the shovel pushed 3 to 10 % too little."""
    snow = dataclasses.replace(RACE, mu=0.0, tilt_deg=((0, 0), (90, 0)))
    ski, a, V, step = dataclasses.replace(Ski(), EI_mid=8e6, EI_end=8e6, GJ_over_EI=10.0, sidecut=sidecut), math.radians(deg), 5.0, 0.0045
    c, z, dt, work, left = core_a.make(ski, snow, FLAT, 41, spacing=0.0065, gravity=False), 0.034 * math.sin(a) - (0.004 if deg else 0.002), step / V, [], []
    for k in range(1, 780):
        down = max(0.0, 1 - k * step / 0.3)
        p, q = pose(FLAT, a, z + 0.02 * down, k * step)
        v = np.array([V, 0, -0.02 / 0.3 * V * (down > 0)])
        r = c.trial(p, q, v, O3, O3, O3, dt)
        c.commit()
        work.append(-r.snow_force @ v * dt)
        left.append(c.left.copy())
    d = left[-1] - left[-300]
    assert abs(sum(work[-299:]) / (299 * step) / (d[:3].sum() / d[3]) - 1) < 0.01
