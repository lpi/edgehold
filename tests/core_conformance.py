"""Checks every ski-and-snow core must pass. Core streams: call check(name) from your own test; physics=False is only for the stub."""
import importlib
import dataclasses
import json
import pathlib

import numpy as np

from edgehold.frames import G, qexp, qmatrix, qmul
from edgehold.sim.api import CORES, INFO_KEYS, SNOWS, Ski, Terrain, make_core
from edgehold.sim.guided import guided, pose, retreat

ROOT = pathlib.Path(__file__).resolve().parents[1]
O = np.zeros(3)


def settle(core, terrain, edge, load, dt=1 / 416, T=0.4):
    """Press a guided ski down with a load while it travels along its own axis. Returns the last reaction and sole height."""
    _, h, _, _, r = guided(core, terrain, edge, lambda t: load - 20 * G, T, dt, 20.0, 0.02 + 0.034 * abs(np.sin(edge)), drag=400.0)
    return r, h[-1]


def check(name, physics=True, **options):
    flat = Terrain()
    ski, snow = Ski(), SNOWS["recreational"]
    new = lambda terrain=flat, s=snow: make_core(name, ski, s, terrain, **options)
    # 1. In the air there is only the ski's weight.
    c = new()
    p, q = pose(flat, 0.3, 1.0)
    for _ in range(20):
        r = c.trial(p, q, O, O, O, O, 1 / 416)
        c.commit()
    assert set(INFO_KEYS) <= set(r.info)
    assert np.allclose(r.snow_force, 0) and np.allclose(r.force, [0, 0, -ski.mass * G], atol=0.05)
    # Along and across the ski, which are stiff, all of its mass moves with the boot. Along z_K the ends lag behind within one short step (b1-core-b, #370).
    m = -np.diag(qmatrix(q).T @ r.J_acc[:3, :3] @ qmatrix(q))
    assert np.allclose(m[:2], ski.mass, rtol=0.05) and 0.95 * ski.rho * ski.sole < m[2] < 1.05 * ski.mass, m
    # 2. A trial changes nothing: asking twice gives the same answer.
    c = new()
    settle(c, flat, 0.6, 500)
    p, q = pose(flat, 0.6, 0.012, 5.0 * (0.4 + 1 / 416))
    v = np.array([5.0, 0.1, -0.2])
    a = c.trial(p, q, v, O, O, O, 1 / 416)
    c.trial(p + [0, 0, -0.01], q, v, O, O, O, 1 / 416)
    b = c.trial(p, q, v, O, O, O, 1 / 416)
    assert np.allclose(a.force, b.force, rtol=1e-6, atol=1e-6) and np.allclose(a.moment, b.moment, rtol=1e-6, atol=1e-6)
    # 3. Snow pushes back with the applied load, never pulls, and side force stays under the cap.
    for e in (0.0, 0.35, -0.35, 0.9):
        r, _ = settle(new(), flat, e, 700)
        assert abs(r.force[2] - 700) < 7, (e, r.force)
    c = new()
    settle(c, flat, 0.6, 500)
    p, q = pose(flat, 0.6, 0.3, 5.0 * (0.4 + 1 / 416))
    assert c.trial(p, q, np.array([5.0, 0, 2.0]), O, O, O, 1 / 416).snow_force[2] > -1e-6
    # 4. The three matrices are the derivatives (r1.tangent is stricter, away from kinks).
    c = new()
    r, h = settle(c, flat, 0.6, 700)
    dt = 1 / 416
    p0, q0 = pose(flat, 0.6, h, 5.0 * (0.4 + dt))
    v0 = np.array([5.0, 0.03, -0.01])
    load = lambda P, V, A: (lambda r: np.r_[r.force, r.moment])(c.trial(p0 + P[:3], qmul(qexp(P[3:]), q0), v0 + V[:3], V[3:], A[:3], A[3:], dt))
    z = np.zeros(6)
    r = c.trial(p0, q0, v0, O, O, O, dt)
    for J, eps, at in ((r.J_pose, 1e-7, 0), (r.J_vel, 1e-5, 1), (r.J_acc, 1e-2, 2)):
        put = lambda d: load(*(d if i == at else z for i in range(3)))
        num = np.stack([(put(eps * k) - put(-eps * k)) / (2 * eps) for k in np.eye(6)], 1)
        assert np.abs(J - num).max() < 1e-2 * np.abs(num).max(), (at, np.abs(J - num).max() / np.abs(num).max())
    # 5. Mirror images.
    a, _ = settle(new(), flat, 0.5, 700)
    b, _ = settle(new(), flat, -0.5, 700)
    assert np.allclose(a.force * [1, -1, 1], b.force, rtol=1e-6, atol=1e-3) and np.allclose(a.moment * [-1, 1, -1], b.moment, rtol=1e-6, atol=1e-3)
    if not physics:
        return
    # 6. The strip law itself, against vectors made without either core.
    mod = importlib.import_module(CORES[name])
    vec = json.loads((ROOT / "validation/vectors/strip.json").read_text())
    for k in vec["cases"]:
        d, s = mod.strip(np.radians(k["edge_deg"]), k["load_per_m"], k["v_cross"], vec["waist"], SNOWS[k["snow"]])
        assert abs(d / k["depth"] - 1) < 0.005 and abs(s - k["side_per_m"]) <= 0.005 * max(k["side_per_m"], 1), k
    # 7. Trench memory: straight moves between listed points, every substep committed.
    tr = json.loads((ROOT / "validation/vectors/trench.json").read_text())
    for k in tr["cases"]:
        P, n = np.array(k["points"], float), tr["substeps"]
        path = np.vstack([P[:1]] + [a + (b - a) * np.arange(1, n + 1)[:, None] / n for a, b in zip(P, P[1:])])
        got = np.stack(mod.strip_path(np.radians(path[:, 0]), path[:, 1], path[:, 2], tr["waist"], SNOWS[k["snow"]]), 1)[::n]
        want = np.array(k["base_wall_moment"])
        assert np.abs(got - want)[:, :2].max() < 0.01 * want[:, :2].max() and np.abs(got - want)[:, 2].max() < 0.01 * want[:, 2].max(), (k["name"], k["snow"], got, want)
    # 8. The path inside a step (SPEC 4.3, version 2.3): every step listed, some 10 mm long.
    st = json.loads((ROOT / "validation/vectors/steps.json").read_text())
    for k in st["cases"]:
        P, want = np.array(k["path"]), np.array(k["base_wall_moment"])
        got = np.stack(mod.strip_path(np.radians(P[:, 0]), P[:, 1], P[:, 2], st["waist"], SNOWS[k["snow"]]), 1)
        assert np.abs(got - want)[:, :2].max() < 0.01 * want[:, :2].max() and np.abs(got - want)[:, 2].max() < 0.01 * want[:, 2].max(), (k["name"], k["snow"], np.abs(got - want).max(0))
    # 9. The whole ski leaves its trench inward and upward: no step gives work back, and the sum is that of 1.55 m of strip.
    prism = dataclasses.replace(ski, **st["retreat"]["prism"])
    for k in st["cases"]:
        if k["name"] in ("retreat_416_per_s", "retreat_1664_per_s"):
            w = retreat(mod.make, SNOWS[k["snow"]], int(k["name"].split("_")[1]), prism, flat)
            assert w.min() > -0.01 * w.sum() and abs(w.sum() / (1.55 * k["work_J_per_m"]) - 1) < 0.1, (k["name"], k["snow"], w)
    for s in ("recreational", "race"):
        w = retreat(mod.make, SNOWS[s], 416, ski, flat)
        assert w.min() > -0.01 * w.sum(), (s, w)
    # 10. The same hole twice. Pressing again where the snow is already pressed costs nothing, however slowly the ski touches down.
    for n in (50, 400):
        core, dt, T = mod.make(prism, SNOWS["race"], flat, 41), 0.2 / n, 0.2
        x = np.linspace(0, 1, n + 1)[1:]
        lap = [(0.005 + 0.0045 * sgn * np.cos(np.pi * x), -0.0045 * sgn * np.pi * np.sin(np.pi * x) / T) for sgn in (1, -1)]  # edge from 3 mm above the snow to 6 mm deep and back
        W = []
        for _ in range(2):
            w = 0.0
            for h, vh in lap:
                for a, b in zip(h - 0.0065 + 0.034 * np.sin(np.pi / 4), vh):
                    p, q = pose(flat, np.pi / 4, a)
                    r = core.trial(p, q, np.array([0, 0, b]), O, O, O, dt)
                    core.commit()
                    w -= r.snow_force[2] * b * dt
            W.append(w)
        assert abs(W[1]) < 0.02 * W[0], (n, W)
