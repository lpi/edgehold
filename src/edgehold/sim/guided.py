"""A guided sled: one ski that may only move along the snow normal while it is driven forward at constant speed and fixed edge. The rungs r1.landing, r1.flat_unload
and the conformance tests all use it, so both cores face exactly the same experiment. It steps with TR-BDF2 (SPEC.md 4.5), the rule recommended to skier models."""
import numpy as np

from ..frames import G, X, Y, Z, qaxis, qmul, qrot

GAMMA = 2 - np.sqrt(2)  # both stages then have the same leading coefficient, and stiff modes die out instead of ringing


def pose(terrain, edge, height, along=0.0, yaw=0.0):
    """World sole position and q_WK for a ski at a given edge, height of the sole origin above the plane, and distance down the fall line."""
    q = qmul(terrain.q_ws, qmul(qaxis(Z, yaw), qaxis(X, edge)))
    return qrot(terrain.q_ws, np.array([along, 0.0, height])), q


def guided(core, terrain, edge, load, T, dt, extra_mass, height, sink=0.0, speed=5.0, drag=0.0, tol=1e-9):
    """load(t): N pressing down along the normal, on top of the weight of extra_mass. The ski's own weight and inertia come from the core.
    Returns arrays t, height, normal velocity, snow force along the normal, and the last SoleReaction."""
    n, ahead = terrain.normal, qrot(terrain.q_ws, X)
    weight = extra_mass * G * n[2]
    h, u, x, t = height, -sink, 0.0, 0.0

    def solve(t1, step, hb, ub, c):
        """One implicit stage: h1 = hb + c u1, u1 = ub + c a1. Unknown a1."""
        nonlocal acc
        a1, lo, hi = acc, -np.inf, np.inf  # the residual grows with a1, so every trial narrows a bracket; Newton alone can bounce between air and plateau
        for _ in range(100):
            u1 = ub + c * a1
            h1 = hb + c * u1
            p, q = pose(terrain, edge, h1, x + speed * (t1 - t))
            r = core.trial(p, q, speed * ahead + u1 * n, np.zeros(3), a1 * n, np.zeros(3), step)
            res = extra_mass * a1 + weight + load(t1) + drag * u1 - r.force @ n
            k = lambda J: n @ J[:3, :3] @ n
            slope = extra_mass + drag * c - (k(r.J_pose) * c * c + k(r.J_vel) * c + k(r.J_acc))
            lo, hi = (lo, a1) if res > 0 else (a1, hi)
            new = a1 - np.clip(res / slope, -0.5 / c, 0.5 / c)
            if not lo < new < hi:
                new = (lo + hi) / 2 if np.isfinite(lo + hi) else a1 - np.sign(res) * 0.5 / c
            if abs(new - a1) * c < tol:
                break
            a1 = new
        core.commit()
        acc = a1
        return h1, u1, r

    acc = 0.0
    hist = []
    for _ in range(round(T / dt)):
        a0 = acc
        c = GAMMA * dt / 2
        hg, ug, r = solve(t + GAMMA * dt, GAMMA * dt, h + c * u, u + c * a0, c)  # trapezoid to t + gamma dt
        w1, w0 = 1 / (GAMMA * (2 - GAMMA)), (1 - GAMMA) ** 2 / (GAMMA * (2 - GAMMA))
        x += speed * GAMMA * dt
        t += GAMMA * dt
        h, u, r = solve(t + (1 - GAMMA) * dt, (1 - GAMMA) * dt, w1 * hg - w0 * h, w1 * ug - w0 * u, (1 - GAMMA) / (2 - GAMMA) * dt)  # BDF2 to t + dt
        x += speed * (1 - GAMMA) * dt
        t += (1 - GAMMA) * dt
        hist.append((t, h, u, r.snow_force @ n))
    return (*np.array(hist).T, r)


def retreat(make, snow, rate, ski, terrain, edge_deg=45.0, depth=12e-3, v_in=4.0, v_up=1.5, T=0.025, press=20, **options):
    """r-physics finding 2: a ski on its right edge is pressed straight down from the air, rests one step, and leaves inward and upward for T seconds. make: a core
    module's make(). Returns the work done on the snow in every step of the retreat, J: force at the END of the step times the movement. No step may be below 0
    (r1.passive). With the prism ski of validation/vectors/steps.json the sum must come near 1.55 m x work_J_per_m there, and near 1.55 m x converged_J_per_m when the rate is high."""
    dt, a, O = 1 / rate, np.radians(edge_deg), np.zeros(3)
    top = ski.waist / 2 * np.sin(a)
    h0, h1 = top + 1e-3, top - depth
    core, work = make(ski, snow, terrain, 41, memory=True, **options), []

    def step(h, y, v):
        p, q = pose(terrain, edge_deg * np.pi / 180, h)
        v = qrot(terrain.q_ws, np.array([0.0, *v]))
        r = core.trial(p + qrot(terrain.q_ws, np.array([0.0, y, 0.0])), q, v, O, O, O, dt)
        core.commit()
        return -float(r.snow_force @ v) * dt

    down = (h1 - h0) / press / dt
    for k in range(press + 1):
        step(h0 + (h1 - h0) * k / press, 0.0, (0.0, down))
    step(h1, 0.0, (0.0, 0.0))
    for k in range(1, round(T * rate) + 1):  # inward of a right edge is to the right, -y
        work.append(step(h1 + v_up * k * dt, -v_in * k * dt, (-v_in, v_up)))
    return np.array(work)
