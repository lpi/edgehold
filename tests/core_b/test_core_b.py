"""Tests for Core B (independent C++17 + ctypes flexible-ski-on-snow physics core)."""
from __future__ import annotations

import json
import math
import pathlib
import sys
from dataclasses import replace

import numpy as np
import pytest

from edgehold.frames import G, qexp, qmatrix, qmul
from edgehold.sim import core_b
from edgehold.sim.api import INFO_KEYS, SNOWS, Ski, Terrain
from edgehold.sim.guided import guided, pose

ROOT = pathlib.Path(__file__).resolve().parents[2]
O = np.zeros(3)


def test_strip_vectors():
    vec = json.loads((ROOT / "validation/vectors/strip.json").read_text())
    max_d, max_s = 0.0, 0.0
    for k in vec["cases"]:
        d, s = core_b.strip(
            math.radians(k["edge_deg"]),
            k["load_per_m"],
            k["v_cross"],
            vec["waist"],
            SNOWS[k["snow"]],
        )
        max_d = max(max_d, abs(d / k["depth"] - 1.0))
        max_s = max(max_s, abs(s - k["side_per_m"]) / max(k["side_per_m"], 1.0))
    assert max_d <= 0.005
    assert max_s <= 0.005


def test_trench_vectors():
    tr = json.loads((ROOT / "validation/vectors/trench.json").read_text())
    max_f, max_m = 0.0, 0.0
    for k in tr["cases"]:
        P = np.array(k["points"], dtype=float)
        n = tr["substeps"]
        path = np.vstack([P[:1]] + [a + (b - a) * np.arange(1, n + 1)[:, None] / n for a, b in zip(P, P[1:])])
        got = np.stack(core_b.strip_path(np.radians(path[:, 0]), path[:, 1], path[:, 2], tr["waist"], SNOWS[k["snow"]]), 1)[::n]
        want = np.array(k["base_wall_moment"])
        max_f = max(max_f, float(np.abs(got[:, :2] - want[:, :2]).max() / want[:, :2].max()))
        max_m = max(max_m, float(np.abs(got[:, 2] - want[:, 2]).max() / want[:, 2].max()))
    assert max_f <= 0.01
    assert max_m <= 0.01


def test_beam_closed_forms():
    L = 1.60
    EI = 400.0
    mass = 1.6
    uniform = replace(
        Ski(),
        tail=-0.5 * L,
        tip=0.5 * L,
        EI_mid=EI,
        EI_end=EI,
        camber=0.0,
        shovel=0.0,
        shovel_rise=0.0,
        mass=mass,
    )
    rho = mass / L
    load = 100.0
    defl_exact = load * (L ** 3) / (48.0 * EI)
    beta1L = 4.730040744862704
    omega1_exact = (beta1L / L) ** 2 * math.sqrt(EI / rho)

    for nodes in (41, 81):
        defl, omega1 = core_b.beam_tests(uniform, nodes=nodes, load_N=load)
        assert abs(defl / defl_exact - 1.0) <= 0.005
        assert abs(omega1 / omega1_exact - 1.0) <= 0.01


def test_air_weight_mass_and_state_arrays():
    flat = Terrain()
    ski = Ski()
    c = core_b.make(ski, SNOWS["recreational"], flat)
    with pytest.raises(RuntimeError):
        c.commit()

    p, q = pose(flat, 0.3, 1.0)
    for _ in range(15):
        r = c.trial(p, q, O, O, O, O, 1 / 416)
        c.commit()

    assert set(INFO_KEYS) <= set(r.info)
    assert np.allclose(r.snow_force, 0.0)
    assert np.allclose(r.force, [0.0, 0.0, -ski.mass * G], atol=0.05)
    assert c.d.shape == (41, 3) and c.dd.shape == (41, 3) and c.d2.shape == (41, 3)
    m = -np.diag(qmatrix(q).T @ r.J_acc[:3, :3] @ qmatrix(q))
    assert np.allclose(m[:2], ski.mass, rtol=0.05)
    assert 0.95 * ski.rho * ski.sole < m[2] < 1.05 * ski.mass


def test_trial_idempotence():
    flat = Terrain()
    c = core_b.make(Ski(), SNOWS["recreational"], flat)
    dt = 1 / 416
    p, q = pose(flat, 0.5, 0.015, 0.0)
    v = np.array([5.0, 0.0, -0.1])
    for k in range(5):
        pk, qk = pose(flat, 0.5, 0.015 - 0.001 * k, 5.0 * k * dt)
        c.trial(pk, qk, v, O, O, O, dt)
        c.commit()
    p_next, q_next = pose(flat, 0.5, 0.009, 5.0 * 5 * dt)
    a = c.trial(p_next, q_next, np.array([5.0, 0.1, -0.2]), O, O, O, dt)
    c.trial(p_next + np.array([0.0, 0.0, -0.01]), q_next, np.array([5.0, 0.1, -0.2]), O, O, O, dt)
    b = c.trial(p_next, q_next, np.array([5.0, 0.1, -0.2]), O, O, O, dt)
    assert np.allclose(a.force, b.force, rtol=1e-6, atol=1e-6)
    assert np.allclose(a.moment, b.moment, rtol=1e-6, atol=1e-6)


def test_no_suction_and_passive_closed_cycle():
    flat = Terrain()
    ski = Ski()
    snow = SNOWS["recreational"]
    c = core_b.make(ski, snow, flat)
    dt = 1 / 416
    edge = 0.5
    h_air = 0.045
    h_deep = 0.006
    n_cycle = 80
    # Two closed vertical press-and-lift cycles at zero forward speed: net work done ON snow must be >= 0
    w_in = 0.0
    h_prev = h_air
    f_prev = 0.0
    for cyc in range(2):
        for k in range(1, n_cycle + 1):
            phase = 2.0 * math.pi * k / n_cycle
            h = h_air - 0.5 * (h_air - h_deep) * (1.0 - math.cos(phase))
            vz = -0.5 * (h_air - h_deep) * (2.0 * math.pi / (n_cycle * dt)) * math.sin(phase)
            az = -0.5 * (h_air - h_deep) * (2.0 * math.pi / (n_cycle * dt)) ** 2 * math.cos(phase)
            p, q = pose(flat, edge, h, 0.0)
            r = c.trial(p, q, np.array([0.0, 0.0, vz]), O, np.array([0.0, 0.0, az]), O, dt, compute_jacobians=False)
            c.commit()
            assert r.snow_force[2] >= -1e-6
            # Work done by sole on snow/ski = -F_snow . dp
            w_in += -0.5 * (f_prev + r.snow_force[2]) * (h - h_prev)
            h_prev = h
            f_prev = r.snow_force[2]

    diag = c.diagnostics()
    assert diag["min_normal_force"] >= -1e-9
    assert w_in > 0.0  # strictly dissipative, zero energy created


def test_mirror_symmetry_fast_and_steady():
    flat = Terrain()
    dt = 1 / 416
    results = []
    for sgn in (1.0, -1.0):
        c = core_b.make(Ski(), SNOWS["recreational"], flat)
        for k in range(1, 16):
            p, q = pose(flat, sgn * 0.45, 0.012 - 0.0002 * k, 5.0 * k * dt)
            r = c.trial(p, q, np.array([5.0, sgn * 0.15, -0.08]), O, O, O, dt, compute_jacobians=False)
            c.commit()
        results.append(r)
    a, b = results
    assert np.allclose(a.force * [1, -1, 1], b.force, rtol=1e-6, atol=1e-6)
    assert np.allclose(a.moment * [-1, 1, -1], b.moment, rtol=1e-6, atol=1e-6)

    # Steady skid mirror + extra arrays (#364)
    sp = core_b.steady_skid(math.radians(45), math.radians(-15), 700.0, 10.0, Ski(), SNOWS["recreational"])
    sm = core_b.steady_skid(math.radians(-45), math.radians(15), 700.0, 10.0, Ski(), SNOWS["recreational"])
    assert abs(sp["depth"] - sm["depth"]) <= 1e-6 * max(1.0, abs(sp["depth"]))
    assert abs(sp["brake"] - sm["brake"]) <= 1e-6 * max(1.0, abs(sp["brake"]))
    assert abs(sp["side"] + sm["side"]) <= 1e-6 * max(1.0, abs(sp["side"]))
    assert abs(sp["yaw_moment"] + sm["yaw_moment"]) <= 1e-6 * max(1.0, abs(sp["yaw_moment"]))
    for key in ("x", "w", "tau", "e", "p"):
        assert key in sp and len(sp[key]) == 41


@pytest.mark.slow
def test_core_conformance():
    sys.path.insert(0, str(ROOT / "tests"))
    import core_conformance

    core_conformance.check("b")


@pytest.mark.slow
def test_flat_unload_guided():
    flat = Terrain()
    ski = Ski()
    extra_mass = 3.0 - ski.mass
    T_un = 0.15
    c = core_b.make(ski, SNOWS["recreational"], flat)
    dt = 1 / 416
    # Settle stationary flat ski (3 kg total) under 700 N applied load, then ramp 700 -> 0 in 0.15 s
    _, h_s, v_s, _, _ = guided(c, flat, 0.0, lambda t: 700.0, 0.08, dt, extra_mass, 0.002, speed=0.0, drag=400.0)
    t_u, _, _, fn_u, _ = guided(
        c, flat, 0.0,
        lambda t: 700.0 * max(0.0, 1.0 - t / T_un),
        T_un, dt, extra_mass, float(h_s[-1]), sink=-float(v_s[-1]), speed=0.0, drag=0.0,
    )
    impulse = float(np.trapezoid(fn_u, t_u))
    # Target from CRITERIA.md: 56.91 N s (52.50 from load + 4.41 from 3 kg weight)
    assert abs(impulse / 56.91 - 1.0) <= 0.01, (impulse, 56.91)


KNOWN = "a recorded MISS of core B, see {} in STATUS.md. The limit is unchanged; when this passes, remove the mark"


@pytest.mark.slow
@pytest.mark.xfail(strict=True, raises=AssertionError, reason=KNOWN.format("r1.landing"))
def test_landing_guided():
    """Depth of the track against a finer step, as in r1.landing. This test used to start with the ends of the ski in the snow and to divide by a height that passed through zero, so it could only fail."""
    from edgehold.validate.rungs.r1_core_b import _exact_touch_h, _track_depth
    flat, ski, snow = Terrain(), Ski(), SNOWS["recreational"]
    for edge_deg, rate in ((45.0, 832), (0.0, 1664)):
        edge, d = math.radians(edge_deg), []
        for r in (rate, rate * 10):
            c = core_b.make(ski, snow, flat)
            guided(c, flat, edge, lambda t: 0.0, 0.12, 1 / r, 3.0 - ski.mass, _exact_touch_h(ski, edge) + 1e-4, sink=0.3, speed=0.0)
            d.append(_track_depth(c, ski))
        assert abs(d[0] / d[1] - 1.0) <= 0.02, (edge_deg, d)


@pytest.mark.slow
@pytest.mark.xfail(strict=True, raises=AssertionError, reason=KNOWN.format("r1.plough, a gap in SPEC 4.3"))
def test_plough_memory_on_and_off():
    flat = Terrain()
    ski = Ski()
    snow_nf = replace(SNOWS["recreational"], mu=0.0)
    dt = 1 / 416
    edge = 0.4
    # Steady straight glide with memory ON vs memory OFF
    c_on = core_b.make(ski, snow_nf, flat, memory=True)
    _, h_on, _, _, r_on = guided(c_on, flat, edge, lambda t: 700.0 - 20.0 * G, 0.45, dt, 20.0, 0.02 + 0.034 * math.sin(edge), drag=400.0)
    # Compaction work per metre of track at x = 1.5 m (well behind tip and past initial drop)
    w_comp = c_on.compaction_slice_J_per_m(1.5, -0.15, 1.5, 0.15, 600)
    f_back_on = -float(r_on.snow_force[0])
    assert w_comp > 0.0
    assert abs(f_back_on / w_comp - 1.0) <= 0.05, (f_back_on, w_comp)

    c_off = core_b.make(ski, snow_nf, flat, memory=False)
    _, _, _, _, r_off = guided(c_off, flat, edge, lambda t: 700.0 - 20.0 * G, 0.45, dt, 20.0, 0.02 + 0.034 * math.sin(edge), drag=400.0)
    f_back_off = -float(r_off.snow_force[0])
    # Memory OFF must differ substantially from memory ON
    assert abs(f_back_off - f_back_on) > 0.15 * max(f_back_on, 1.0), (f_back_on, f_back_off)


@pytest.mark.slow
@pytest.mark.xfail(strict=True, raises=AssertionError, reason=KNOWN.format("r1.tangent"))
def test_tangent_derivatives():
    flat = Terrain()
    c = core_b.make(Ski(), SNOWS["recreational"], flat)
    dt = 1 / 416
    _, h, _, _, _ = guided(c, flat, 0.6, lambda t: 700.0 - 20.0 * G, 0.4, dt, 20.0, 0.02 + 0.034 * math.sin(0.6), drag=400.0)
    p0, q0 = pose(flat, 0.6, float(h[-1]), 5.0 * (0.4 + dt))
    v0 = np.array([5.0, 0.03, -0.01])
    z = np.zeros(6)
    load = lambda P, V, A: (lambda r: np.r_[r.force, r.moment])(
        c.trial(p0 + P[:3], qmul(qexp(P[3:]), q0), v0 + V[:3], V[3:], A[:3], A[3:], dt)
    )
    r = c.trial(p0, q0, v0, O, O, O, dt)
    for J, eps, at in ((r.J_pose, 1e-7, 0), (r.J_vel, 1e-5, 1), (r.J_acc, 1e-2, 2)):
        put = lambda d: load(*(d if i == at else z for i in range(3)))
        num = np.stack([(put(eps * k) - put(-eps * k)) / (2 * eps) for k in np.eye(6)], 1)
        rel = float(np.abs(J - num).max() / np.abs(num).max())
        assert rel <= 0.001, (at, rel)


@pytest.mark.slow
def test_steady_carve_beam_refinement():
    """The 61-node beam used to silently change the spacing of the snow strips."""
    depths = []
    for n in (41, 61, 81):
        r = core_b.steady_carve(math.radians(50), 600, 10, snow=SNOWS["race"], nodes=n)
        assert r["residual"] < 1e-4
        depths.append(r["depth"])
    assert min(depths) > 0
    assert max(depths) / min(depths) - 1 < 0.03
