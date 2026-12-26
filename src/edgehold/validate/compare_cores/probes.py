"""Experiments on a core through its public functions only: make(), trial(), commit(), strip_path(), steady_carve(), steady_skid(). Written without looking at the
cores or at their authors' rung code. Every probe returns plain numbers; `expected` values come from mathematics or from reference.py.

A "core" here is a module-like object: sim.core_a, sim.core_b, the stub, or a deliberately broken copy from faults.py."""
from __future__ import annotations

import json
from dataclasses import replace

import numpy as np
from scipy.optimize import brentq

from ...frames import G, X, Y, Z, qaxis, qexp, qmatrix, qmul, qrot
from ...sim.api import SNOWS, Ski, Snow, Terrain
from ...sim.guided import GAMMA, guided, pose, retreat
from . import reference as ref

O = np.zeros(3)
FLAT = Terrain()


def no_friction(snow):
    return replace(snow, mu=0.0, tilt_deg=((0, 0), (90, 0)))


# ---------------------------------------------------------------- ski stiffness, by a bend test on two hard blocks

BLOCK_SNOW = Snow(H=2e8, S0=1e12, mu=0.0, tilt_deg=((0, 0), (90, 0)))


def two_ridges(x, y):
    """Snow surface: two smooth ridges across the ski, under tail and shovel, 5 cm high. Between them the snow is far below the ski."""
    return 0.05 - (np.abs(np.asarray(x, float)) - 0.6) ** 2 / 0.6 + 0.0 * np.asarray(y, float)


def bend_test(mod, F=300.0, ski=Ski(), nodes=81, dt=1 / 400):
    """A flat, guided ski is pressed down slowly on two ridges of firm snow. The way the sole goes down between two loads measures bending stiffness from outside;
    the turn radius cannot, because it hardly depends on it. Returns the height of the sole above the ridge tops and the load."""
    ter = Terrain(bump=two_ridges)
    core = mod.make(ski, BLOCK_SNOW, ter, nodes)
    M = 1.4 + ski.mass
    _, h, _, f, r = guided(core, ter, 0.0, lambda t: F * min(1.0, t / 0.3) - M * G, 0.5, dt, 1.4, 0.062, speed=0.0, drag=300.0)
    return dict(height=float(h[-1] - 0.05), load=float(f[-1]), drift=float(abs(h[-1] - h[-20])))


def bend_reference(F, ski=Ski(), nodes=161, sub=4):
    """The same test on my own beam: static, snow force H e W on fine strips."""
    B = ref.Beam(ski, nodes)
    m, n = 3 * nodes, (nodes - 1) * sub
    hs = B.h / sub
    x = ski.tail + (np.arange(n) + 0.5) * hs
    el = np.arange(n) // sub
    xi, h = (x - B.x[el]) / B.h, B.h
    N = np.zeros((n, m + 4))
    i = np.arange(n)
    for k, v in ((0, 1 - 3 * xi**2 + 2 * xi**3), (1, h * (xi - 2 * xi**2 + xi**3)), (3, 3 * xi**2 - 2 * xi**3), (4, h * (xi**3 - xi**2))):
        N[i, 3 * el + k] = v
    N[:, m + 3] = 1.0  # height of the sole
    k = BLOCK_SNOW.H * 2 * ski.half_width(x) * hs
    gap = two_ridges(x, 0) - ski.rest_height(x)
    big = np.zeros((m + 4, m + 4))
    big[:m, :m], big[:m, m:m + 3], big[m:m + 3, :m] = B.K, 1e3 * B.C.T, 1e3 * B.C
    U, on = np.zeros(m + 4), gap > gap.max() - 1e-4
    for _ in range(200):
        J = big + (N[on].T * k[on]) @ N[on]
        rhs = N[on].T @ (k[on] * gap[on])
        rhs[m + 3] -= F
        U = np.linalg.solve(J, rhs)
        new = gap - N @ U > 0
        if (new == on).all():
            break
        on = new
    else:
        raise RuntimeError("bend_reference did not settle")
    return dict(height=float(U[m + 3] - 0.05), load=float((k * (gap - N @ U))[on].sum()))


# ---------------------------------------------------------------- small checks of the contact


RIGID = Ski(EI_mid=1e6, EI_end=1e6, GJ_over_EI=1.0, camber=0.0, sidecut=1e4, shovel_rise=0.0)


def press_down(mod, edge, snow=SNOWS["recreational"], nodes=41, depth=6e-3, speed=0.05, dt=1 / 1664):
    """A rigid ski without sidecut (bending lets strips slide along the wall) is lowered slowly and evenly, straight down, into fresh snow, friction off. Base and wall must balance (SPEC 4.2), so the side force is zero while the
    ski sinks. A wall with the wrong sign gives 2 sin(edge) cos(edge) of the load. Returns side / vertical force, averaged over the last half of the way."""
    core = mod.make(RIGID, no_friction(snow), FLAT, nodes)
    top = 0.034 * abs(np.sin(edge)) + 0.008
    n = round((top - 0.034 * abs(np.sin(edge)) + depth) / speed / dt)
    f = np.zeros(3)
    for k in range(1, n + 1):
        p, q = pose(FLAT, edge, top - k * dt * speed)
        r = core.trial(p, q, -speed * Z, O, O, O, dt)
        core.commit()
        if k > n - round(depth / 2 / speed / dt):
            f += r.snow_force
    return float(f[1] / f[2])


def unload(mod, dt=1 / 1664, nodes=81):
    """Flat ski, 3 kg in all, 700 N taken away in 0.15 s. Impulse of the snow, minus what is left as upward momentum; expected 56.91 N s."""
    core = mod.make(Ski(), SNOWS["recreational"], FLAT, nodes)
    M = 3.0
    t0 = 0.4
    load = lambda t: 700.0 * np.clip((t0 + 0.15 - t) / 0.15, 0, 1)
    t, h, u, f, _ = guided(core, FLAT, 0.0, load, t0 + 0.15, dt, 1.4, 0.01, speed=5.0, drag=0.0)
    k = round(t0 / dt)
    imp = np.trapezoid(f[k - 1:], t[k - 1:])
    want = 700 * 0.15 / 2 + M * G * 0.15 + M * (u[-1] - u[k - 1])
    return dict(impulse=float(imp), expected=56.91, up=float(u[-1]), error=float(abs(imp / 56.91 - 1)), book=float(abs(imp / want - 1)))


def landing(mod, edge, dt, nodes=81, load=0.0, T=0.06):
    """3 kg in all come down at 0.3 m/s. Final depth of the sole (its lowest point), m."""
    core = mod.make(Ski(), SNOWS["recreational"], FLAT, nodes)
    h0 = 0.034 * abs(np.sin(edge)) + 0.0062
    _, h, _, _, _ = guided(core, FLAT, edge, lambda t: load, T, dt, 1.4, h0, sink=0.3, speed=5.0)
    return float(0.034 * abs(np.sin(edge)) - h.min())


def cycles(mod, edge, snow, depth=6e-3, laps=3, n=200, nodes=41, side=0.0, T=0.4):
    """The sole is moved slowly along a closed loop, down, sideways and up, over the same place. Work of the boot per lap, J: the first lap digs, later ones must not
    give energy back. Gravity cancels over a lap."""
    core = mod.make(Ski(), no_friction(snow), FLAT, nodes)
    hi = 0.034 * abs(np.sin(edge)) + 0.012
    lo = 0.034 * abs(np.sin(edge)) - depth
    s = 1.0 if edge >= 0 else -1.0
    pts = np.array([[0, hi], [0, lo], [s * side, lo + side * np.tan(abs(edge)) * 0.5], [s * side, hi], [0, hi]]) if side else np.array([[0, hi], [0, lo], [0, hi]])
    out, dt = [], T / n
    ramp = lambda x: x * x * (3 - 2 * x)
    dr = lambda x: 6 * x * (1 - x)
    f_old = None
    for lap in range(laps):
        W = 0.0
        for a, b in zip(pts, pts[1:]):
            for k in range(1, n + 1):
                x = k / n
                y, h = a + (b - a) * ramp(x)
                vy, vh = (b - a) * dr(x) / T
                p, q = pose(FLAT, edge, h)
                r = core.trial(p + y * Y, q, vy * Y + vh * Z, O, O, O, dt)
                core.commit()
                f = r.force
                x0 = (k - 1) / n
                d = (b - a) * (ramp(x) - ramp(x0))
                g = f if f_old is None else (f + f_old) / 2
                W -= g[1] * d[0] + g[2] * d[1]
                f_old = f
        out.append(W)
    return np.array(out)


def paths(mod, root):
    """strip_path on the vectors of SPEC 4.3, both files: worst force error as a share of the largest force of the path, and worst moment error, per path."""
    out = {}
    for file in ("trench", "steps"):
        d = json.loads((root / f"validation/vectors/{file}.json").read_text())
        for c in d["cases"]:
            P, n = np.array(c.get("points", c.get("path")), float), d.get("substeps", 1)
            full = np.vstack([P[:1]] + [a + (b - a) * np.arange(1, n + 1)[:, None] / n for a, b in zip(P, P[1:])])
            got = np.stack(mod.strip_path(np.radians(full[:, 0]), full[:, 1], full[:, 2], d["waist"], SNOWS[c["snow"]]), 1)[::n]
            want = np.array(c["base_wall_moment"])
            err = np.abs(got - want)
            out[f"{c['name']} {c['snow']}"] = (float(err[:, :2].max() / want[:, :2].max()), float(err[:, 2].max() / want[:, 2].max()))
    return out


def leaving(mod, root, rates=(416, 1664, 6656)):
    """The ski leaves its trench inward and upward (r-physics finding 2). Per ski, snow and step rate: work on the snow, the worst single step, both J, and for the prism ski
    what the law says: at this rate, and for endless small steps. Forces are read at the end of each step."""
    d = json.loads((root / "validation/vectors/steps.json").read_text())
    out = []
    for snow in ("recreational", "race"):
        for tag, ski in (("prism", replace(Ski(), **d["retreat"]["prism"])), ("default", Ski())):
            for rate in rates:
                w = retreat(mod.make, SNOWS[snow], rate, ski, FLAT)
                L = ski.tip - ski.tail
                law = [L * c["work_J_per_m"] for c in d["cases"] if c["name"] == f"retreat_{rate}_per_s" and c["snow"] == snow]
                out.append(dict(ski=tag, snow=snow, rate=rate, work=float(w.sum()), worst_step=float(w.min()), law=law[0] if tag == "prism" else None,
                                converged=L * d["retreat"]["converged_J_per_m"][snow] if tag == "prism" else None))
    return out


def straight_glide(mod, edge, load=700.0, snow=SNOWS["recreational"], nodes=81, speed=5.0, dt=1 / 1664, T=0.8, **options):
    """Friction off, straight ahead at fixed edge. The backward force must equal the work of compacting the trench. Returns drag from the reaction, the core's own
    books per metre, and depth, averaged over the last quarter."""
    core = mod.make(Ski(), no_friction(snow), FLAT, nodes, **options)
    rec = []
    spy = _Spy(core, rec)
    guided(spy, FLAT, edge, lambda t: load * min(1.0, t / 0.1) - 3.0 * G, T, dt, 1.4, 0.034 * abs(np.sin(edge)) + 0.008, speed=speed, drag=400.0)
    rec = rec[-(len(rec) // 4):]
    dist = sum(r[2] for r in rec) * speed
    return dict(drag=float(-sum(r[0].snow_force @ X * r[2] for r in rec) / sum(r[2] for r in rec)), load=float(np.mean([r[0].snow_force @ Z for r in rec])),
                pack=float(sum(r[0].info["pack_J"] + r[0].info["cut_J"] for r in rec) / dist), depth=float(np.mean([r[0].info["depth"] for r in rec])))


class _Spy:
    """Passes calls through and keeps every committed reaction with its step length."""

    def __init__(self, core, rec):
        self.core, self.rec = core, rec

    def trial(self, p, q, v, w, a, dw, dt):
        self.last = (self.core.trial(p, q, v, w, a, dw, dt), np.array(p), dt)
        return self.last[0]

    def commit(self):
        self.core.commit()
        r, p, dt = self.last
        self.rec.append((r, p, dt))


def tangents(mod, edge=0.5, load=700.0, snow=SNOWS["recreational"], nodes=41, dt=1 / 416, shifts=((0, 0, 0), (0.05, 0, 0), (0, 0.4, 0), (0, 0, 0.3))):
    """The three 6 x 6 matrices against central differences, at several states: settled, sliding outward, yawing, rolling. Two step sizes; the better one counts,
    entry by entry. Error as a share of the largest entry of its row block (force or moment)."""
    out = {}
    for lat, yaw, roll in shifts:
        core = mod.make(Ski(), snow, FLAT, nodes)
        _, h, _, _, _ = guided(core, FLAT, edge, lambda t: load - 1.4 * G, 0.3, dt, 1.4, 0.034 * abs(np.sin(edge)) + 0.006, drag=400.0)
        p0, q0 = pose(FLAT, edge, h[-1] - 2e-5, 5.0 * (0.3 + dt))
        v0, w0 = np.array([5.0, lat, -2e-5 / dt]), np.array([roll, 0, yaw])
        z = np.zeros(6)

        def f(P, V, A):
            r = core.trial(p0 + P[:3], qmul(qexp(P[3:]), q0), v0 + V[:3], w0 + V[3:], A[:3], A[3:], dt)
            return np.r_[r.force, r.moment]

        r = core.trial(p0, q0, v0, w0, O, O, dt)
        if r.info.get("rounds", 1) < 0:  # the core says it did not solve this state from a cold start
            out[("unsolved first trial", lat, yaw, roll)] = 1.0
            r = core.trial(p0, q0, v0, w0, O, O, dt)
        for name, J, at, steps in (("pose", r.J_pose, 0, (1e-7, 1e-8)), ("vel", r.J_vel, 1, (1e-5, 1e-6)), ("acc", r.J_acc, 2, (1e-1, 1e-2))):
            best = np.inf
            for eps in steps:
                put = lambda d: f(*(d if i == at else z for i in range(3)))
                num = np.stack([(put(eps * k) - put(-eps * k)) / (2 * eps) for k in np.eye(6)], 1)
                err = max(np.abs(J - num)[b].max() / max(np.abs(num)[b].max(), 1e-9) for b in (slice(0, 3), slice(3, 6)))
                best = min(best, err)
            out[(name, lat, yaw, roll)] = float(best)
    return out


# ---------------------------------------------------------------- a free carve through trial() and commit()


class Rig:
    """A light guide holds the edge angle of one ski and leaves everything else free: x, y, height, yaw, pitch. It pushes with `load` along the base normal at
    x = cop, pulls along the heading to keep the speed, and cancels the weight and the centripetal force of ski and guide, so that in steady motion the SNOW carries
    exactly the load. Stepped with TR-BDF2, solved with the core's own derivatives. This is how a skier model would use the core, not how steady_carve() does."""

    M, I = 1.4, np.array([0.05, 0.15, 0.15])  # guide mass, inertia about its axes (kg m^2); small, they only matter while settling

    def __init__(self, core, edge, load, speed=10.0, cop=0.0, ski=Ski(), damp=(0, 0, 400, 0, 20), terrain=FLAT, start=-1e-3, ramp=0.0, along="base"):
        self.core, self.edge, self.load, self.V, self.cop, self.ski, self.terrain = core, edge, load, speed, cop, ski, terrain
        self.ramp = ramp  # s over which the load comes on; start: height of the sole above the point where a flat edge would touch, m
        self.damp, self.along = np.array(damp, float), along
        self.s = np.array([0, 0, 0.034 * abs(np.sin(edge)) + start, 0, 0], float)  # x, y, z, yaw, pitch
        self.u = np.array([speed, 0, 0, 0, 0], float)
        self.a = np.zeros(5)
        self.t, self.hard, self.lost, self.log, self.ff = 0.0, 0, 0, [], np.zeros(3)  # hard, lost: stages the rig or the core did not solve

    def kin(self, s):
        qz = qaxis(Z, s[3])
        ax = qrot(qz, Y)
        q = qmul(qmul(qz, qaxis(Y, s[4])), qaxis(X, np.arcsin(np.sin(self.edge) / np.cos(s[4]))))
        return q, ax

    def stage(self, sb, ub, c, dt, a):
        load = self.load(self.t) if callable(self.load) else self.load * min(1.0, 0.05 + self.t / self.ramp if self.ramp else 1.0)
        for it in range(40):
            u = ub + c * a
            s = sb + c * u
            q, ax = self.kin(s)
            w = u[3] * Z + u[4] * ax
            dw = a[3] * Z + a[4] * ax + u[4] * np.cross(u[3] * Z, ax)
            r = self.core.trial(s[:3], q, u[:3], w, a[:3], dw, dt)
            B = np.zeros((6, 5))
            B[:3, :3], B[3:, 3], B[3:, 4] = np.eye(3), Z, ax
            R = qmatrix(q)
            head = np.array([np.cos(s[3]), np.sin(s[3]), 0])
            m = self.M + self.ski.mass
            push = -load * (R[:, 2] if self.along == "base" else Z)
            F = push + m * G * Z + self.ff + 2000.0 * (self.V - u[:3] @ head) * head
            Mo = np.cross(self.cop * R[:, 0], push)
            D = self.damp * self.settling
            g = B.T @ np.r_[r.force + F - self.M * G * Z - self.M * a[:3], r.moment + Mo] - D * u - np.r_[0, 0, 0, self.I[2] * a[3], self.I[1] * a[4]]
            J = B.T @ (r.J_pose * c * c + r.J_vel * c + r.J_acc) @ B
            J[:3, :3] -= 2000.0 * c * np.outer(head, head)
            J -= np.diag(D * c + np.r_[self.M, self.M, self.M, self.I[2], self.I[1]])
            # the push turns with yaw and pitch
            J[:3, 3] += np.cross(Z, push) * c * c
            size = np.abs(g / np.array([1, 1, 1, .3, .3])).max()
            if size < 1e-3 + 1e-6 * load:
                break
            d = np.linalg.solve(J, -g)
            lim = np.abs(d * c * c) / np.array([2e-3, 2e-3, 1e-3, 1e-2, 3e-3])
            d /= max(1.0, lim.max())
            a = a + d * (1.0 if it < 12 else 0.5 if it < 25 else 0.2)
        else:
            self.hard += 1
        self.lost += r.info.get("rounds", 0) < 0
        self.core.commit()
        return s, u, a, r

    def run(self, T, dt, settling=1.0):
        """settling 1: height and pitch of the guide are damped, which does nothing once the motion is steady; 0: free."""
        g = GAMMA
        w1, w0 = 1 / (g * (2 - g)), (1 - g) ** 2 / (g * (2 - g))
        self.settling = settling
        for _ in range(round(T / dt)):
            head = np.array([np.cos(self.s[3]), np.sin(self.s[3]), 0])
            self.ff = (self.M + self.ski.mass) * self.u[3] * np.cross(Z, self.u[:3]) * np.array([1, 1, 0])
            c = g * dt / 2
            s1, u1, a1, _ = self.stage(self.s + c * self.u, self.u + c * self.a, c, g * dt, self.a)
            c = (1 - g) / (2 - g) * dt
            self.s, self.u, self.a, r = self.stage(w1 * s1 - w0 * self.s, w1 * u1 - w0 * self.u, c, (1 - g) * dt, a1)
            self.t += dt
            self.log.append(np.r_[self.t, self.s, self.u, self.a, r.snow_force, r.info["depth"], r.info["slip"], r.info["attack"]])
        return np.array(self.log)


def free_carve(mod, edge, load, speed=10.0, cop=0.0, ski=Ski(), snow=SNOWS["recreational"], nodes=81, dt=None, lengths=8.0, terrain=FLAT, start=-1e-3, ramp=0.0, **options):
    """Steady carve reached by the free rig. radius is speed / yaw rate, the radius of the path."""
    dt = dt or (ski.tip - ski.tail) / (nodes - 1) / speed
    rig = Rig(mod.make(ski, snow, terrain, nodes, **options), edge, load, speed, cop, ski, start=start, ramp=ramp)
    T = lengths * (ski.tip - ski.tail) / speed
    rig.run(T * 0.6, dt, 1.0)
    L = rig.run(T * 0.4, dt, 0.0)
    L = L[-max(10, int(0.1 * T / dt)):]
    v = np.hypot(L[:, 6], L[:, 7])
    return dict(path=float((v / abs(L[:, 9])).mean()), depth=float(L[:, 19].mean()), drift=float(L[:, 21].mean()), slip=float(np.abs(L[:, 20]).mean() / speed), wobble=float(np.ptp(L[:, 9]) / abs(L[:, 9]).mean()),
                normal=float((L[:, 16:19] @ Z).mean()), hard=rig.hard, lost=rig.lost, log=np.array(rig.log))
