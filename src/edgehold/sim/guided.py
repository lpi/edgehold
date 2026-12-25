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
