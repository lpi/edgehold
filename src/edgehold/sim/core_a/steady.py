"""Steady carve and steady skid, found by marching the core until its trench is its own. Exact meaning of load, depth, radius and signs: SPEC.md 4.5 and board #297.

The ski is made weightless (one millionth of its mass, no gravity), so `load` is the force of the snow. The free motions of the sole get a small guide mass that
only decides how fast the steady state is reached: it moves in axes that turn with the ski, so in the steady state it carries no load."""
import dataclasses
import math

import numpy as np

from ...frames import X, Y, Z, qaxis, qmul, qrot
from ..api import Ski, Snow, Terrain
from .core import CoreA

MASS, INERTIA = 6.0, 0.6  # of the guide, kg and kg m^2


def _rotvec(q1, q0):
    """Rotation from q0 to q1 as a vector."""
    d = qmul(q1, q0 * np.array([1, -1, -1, -1]))
    d = d if d[0] > 0 else -d
    s = np.linalg.norm(d[1:])
    return d[1:] * (2 if s < 1e-12 else 2 * math.atan2(s, d[0]) / s)


class _March:
    """free: which of (height, pitch, drift, yaw) may move. target(R, F, M) gives the four unbalanced loads."""

    def __init__(self, core, edge, speed, step, height, yaw, turning):
        self.core, self.edge, self.V, self.dt, self.travel, self.turning = core, edge, speed, step / speed, step, turning
        self.x = np.array([0.0, 0.0, height, 0.0, yaw])  # x, y, height, pitch, yaw
        self.u = np.zeros(4)  # sink-up, pitch, drift, yaw rates
        self.q = self.attitude(0.0, yaw)
        self.unsolved = 0

    def attitude(self, pitch, yaw):
        """Pitch and yaw with asin(n . y_K) held exactly at the edge angle."""
        return qmul(qaxis(Z, yaw), qmul(qaxis(Y, pitch), qaxis(X, math.asin(math.sin(self.edge) / math.cos(pitch)))))

    def propose(self, u):
        dt = self.dt
        yaw, pitch = self.x[4] + dt * u[3], self.x[3] + dt * u[1]
        q = self.attitude(pitch, yaw)
        if self.turning:
            along, left = math.sqrt(max(0.0, self.V**2 - u[2] ** 2)), u[2]
            way = lambda c, s: np.array([along * c - left * s, along * s + left * c, u[0]])
            v = way(math.cos(yaw), math.sin(yaw))
            half = dt * u[3] / 2  # the chord of an arc points along the heading in the middle of the step; with the end heading the path would crab by step / 2R
            p = self.x[:3] + dt * math.sin(half + 1e-300) / (half + 1e-300) * way(math.cos(yaw - half), math.sin(yaw - half)) * [1, 1, 0] + [0, 0, dt * u[0]]
        else:
            v = np.array([self.V, 0.0, u[0]])
            p = self.x[:3] + dt * v
        r = self.core.trial(p, q, v, _rotvec(q, self.q) / dt, np.zeros(3), np.zeros(3), dt)
        return p, q, pitch, yaw, v, r

    def step(self, unbalanced, free):
        dt, u = self.dt, self.u.copy()
        M = np.array([MASS, INERTIA, MASS, INERTIA])
        best = None
        for it in range(25):
            p, q, pitch, yaw, v, r = self.propose(u)
            g, dirs = unbalanced(q, yaw, r)  # loads on the guide, and for each the (force, moment) direction it is measured along
            res = (M * (u - self.u) / dt - g)[free]
            size = np.abs(res).max()
            if best is None or size < best[0]:
                best = (size, u.copy())
            if size < 1e-3:
                break
            J = r.J_pose * dt + r.J_vel
            left = np.array([-math.sin(yaw), math.cos(yaw), 0])
            move = np.zeros((6, 4))  # how each rate moves the sole velocity and turning rate
            move[:3, 0], move[3:, 1], move[:3, 2], move[3:, 3] = Z, left, left, Z
            A = np.diag(M / dt) - dirs @ J @ move
            du = np.zeros(4)
            du[free] = np.linalg.solve(A[np.ix_(free, free)], -res)
            cap = np.array([0.3, 2.0, 0.3, 2.0])
            u += du * min(1.0, 1 / max(np.abs(du / cap).max(), 1e-12)) * (1.0 if it < 12 else 0.5)
        else:
            self.unsolved += int(best[0] > 1.0)
            p, q, pitch, yaw, v, r = self.propose(best[1])
            u = best[1]
        self.work = -dt * float(r.force @ v + r.moment @ _rotvec(q, self.q) / dt)
        self.core.commit()
        self.x, self.q, self.u, self.v = np.array([*p, pitch, yaw]), q, u, v
        return r


def _make(ski, snow, nodes, **options):
    return CoreA(dataclasses.replace(ski, mass=ski.mass * 1e-6), snow, Terrain(), nodes, gravity=False, **options)


def _shape(core, m, x):
    """Ski shape at places x: bending, twist, loaded edge in world axes, depth."""
    ski = core.ski
    xn = np.linspace(ski.tail, ski.tip, core.beam.N)
    w, tau = np.interp(x, xn, core.d[0::3]), np.interp(x, xn, core.d[2::3])
    y = np.cos(tau)[:, None] * Y + np.sin(tau)[:, None] * Z  # across the base
    n = qrot(m.q * [1, -1, -1, -1], Z)
    s = np.where(y @ n >= 0, 1.0, -1.0)
    k = x[:, None] * X + (w + ski.rest_height(x))[:, None] * Z - (s * ski.half_width(x))[:, None] * y
    r = m.x[:3] + qrot(np.broadcast_to(m.q, (len(x), 4)), k)
    return w, tau, r, -r[:, 2]


def _load(core, x):
    """Snow force per metre along z_K at places x."""
    g = core.strips()
    g = g[g[:, 14] > 0]
    o = np.argsort(g[:, 12])
    return np.interp(x, g[o, 12], g[o, 15])


def _circle(P):
    """Least-squares circle through points in the plane, by distance."""
    c = P.mean(0)
    A = np.c_[2 * (P - c), np.ones(len(P))]
    s = np.linalg.lstsq(A, ((P - c) ** 2).sum(1), rcond=None)[0]
    o, R = s[:2], math.sqrt(s[2] + s[0] ** 2 + s[1] ** 2)
    for _ in range(20):
        d = P - c - o
        l = np.hypot(*d.T)
        J = np.c_[-d / l[:, None], -np.ones(len(P))]
        step = np.linalg.lstsq(J, -(l - R), rcond=None)[0]
        o, R = o + step[:2], R + step[2]
    return R


def _left(core, before):
    """Work found in the snow behind the ski, J per metre of track: base, wall, friction across the edge."""
    d = core.left - before
    return d[:3] / d[3] if d[3] > 0 else d[:3] * math.nan


def _average(rows):
    return {k: np.mean([r[k] for r in rows], 0) if np.ndim(rows[0][k]) else float(np.mean([r[k] for r in rows])) for k in rows[0]}


def steady_carve(edge, load, speed=10.0, cop=0.0, ski=Ski(), snow=Snow(), nodes=81, travel=10.0, step=0.0045, spacing=0.0045, **options):
    """dict(radius, depth, twist_tip, twist_tail), means over the last ski length, plus yaw_radius = speed / yaw rate, drift (rad, from ski axis), drag (N), the arrays
    x, w, tau, e, p along the ski, work (J per metre of travel put in through the boot), left (J per metre of track found in the snow behind: base, wall, friction across the edge), slip (load-weighted outward speed across the local edge / speed) and unsolved (steps that missed their balance by over 1 N).
    Stations 4.5 mm apart and steps of 4.5 mm by default: at 600 N, stations of 10 mm give depths 3 to 16 % off (first core comparison, board #549), and still coarser ones settle in a state,
    nose up and tail hanging, that a travelling ski leaves when the snow is resolved."""
    core = _make(ski, snow, nodes, spacing=spacing, **options)
    m = _March(core, edge, speed, step or core.ds, abs(math.sin(edge)) * ski.waist / 2 + 1e-3, 0.0, True)
    free = np.array([0, 1, 2, 3])
    x = np.linspace(ski.tail, ski.tip, nodes)
    rows, n = [], round(travel / m.travel)
    ramp = max(1, round(0.3 / m.travel))
    for i in range(n):
        N = load * min(1.0, (i + 1) / ramp)

        def unbalanced(q, yaw, r):
            y, z = qrot(q, Y), qrot(q, Z)
            D = np.zeros((4, 6))
            D[0, :3], D[1, 3:], D[2, :3], D[3, 3:] = z, y, y, z
            g = D @ np.r_[r.force, r.moment] - [N, -cop * N, 0, 0]
            # balance along z_K and y_K, driven by motion up and to the left
            c, s = math.cos(m.edge), math.sin(m.edge)
            T = np.array([[c, 0, s, 0], [0, c, 0, -s], [-s, 0, c, 0], [0, s, 0, c]])
            return T @ g, T @ D

        r = m.step(unbalanced, free)
        if i >= n - round((ski.tip - ski.tail) / m.travel):
            left = core.left.copy() if not rows else left
            w, tau, P, e = _shape(core, m, x)
            g = core.strips()
            F = g[:, 0] * g[:, 14]
            behind = np.r_[0.0, x[(x < 0) & (e > 0)]]
            Pc = _shape(core, m, behind)[2][:, :2]
            rows.append(dict(work=m.work / m.travel, radius=_circle(Pc) if len(behind) > 3 else math.nan, depth=_shape(core, m, np.zeros(1))[3][0], twist_tip=tau[-1], twist_tail=tau[0],
                             yaw_rate=m.u[3], drift=math.atan2(m.u[2], speed), drag=-float(r.force @ qrot(m.q, X)), slip=float((F * g[:, 4]).sum() / max(F.sum(), 1e-9) / speed),
                             w=w, tau=tau, e=e, p=_load(core, x), held=float(r.force @ qrot(m.q, Z)), sideways=float(r.force @ qrot(m.q, Y))))
    out = _average(rows)
    out.update(x=x, yaw_radius=speed / abs(out["yaw_rate"]) if out["yaw_rate"] else math.inf, unsolved=m.unsolved, core=core, left=_left(core, left))
    return out


def steady_skid(edge, attack, load, speed=8.0, ski=Ski(), snow=Snow(), nodes=81, travel=6.0, step=None, **options):
    """dict(side, brake, yaw_moment, depth), means over the last ski length: side positive to the left of travel, brake against travel, yaw_moment about n at the sole
    origin; plus the arrays x, w, tau, e, p, and work and left as in steady_carve."""
    core = _make(ski, snow, nodes, **options)
    m = _March(core, edge, speed, step or core.ds, abs(math.sin(edge)) * ski.waist / 2 + 1e-3, attack, False)
    free = np.array([0, 1])
    x = np.linspace(ski.tail, ski.tip, nodes)
    rows, n = [], round(travel / m.travel)
    ramp = max(1, round(0.3 / m.travel))
    D = np.zeros((4, 6))
    D[0, 2], D[1, 3:] = 1, [-math.sin(attack), math.cos(attack), 0]
    for i in range(n):
        N = load * min(1.0, (i + 1) / ramp)
        r = m.step(lambda q, yaw, r: (D @ np.r_[r.force, r.moment] - [N, 0, 0, 0], D), free)
        if i >= n - round((ski.tip - ski.tail) / m.travel):
            left = core.left.copy() if not rows else left
            w, tau, P, e = _shape(core, m, x)
            rows.append(dict(work=m.work / m.travel, side=float(r.force[1]), brake=-float(r.force[0]), yaw_moment=float(r.moment[2]), depth=_shape(core, m, np.zeros(1))[3][0], w=w, tau=tau, e=e, p=_load(core, x), held=float(r.force[2])))
    out = _average(rows)
    out.update(x=x, unsolved=m.unsolved, core=core, left=_left(core, left))
    return out
