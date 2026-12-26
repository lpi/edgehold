"""Rung 3: ski bending, turn radius and track depth.

r3a.bend          bench test of one real ski (Thorwartl 2021), five loads. Any linear beam passes, so it can only read WEAK
r3b.radius_skill  measured arcs of P. Federolf's thesis (ETH 2005): one skier, two turns, edge, load and path of both skis
r3b.reid_spread   direction only, against summary numbers of Reid 2020: below 45 deg edge a slalom ski leaves sidecut x cos(edge) far more than above it
r3c.track_depth   no data: predictions are filed in validation/predictions before the first ski day

Protocols, written before the numbers: docs/streams/b1-val-snow.md. `Glider` steps a rigid body on one or more ski cores and is used by rung r4a too."""
from __future__ import annotations

import math
import os
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import least_squares

from ...frames import G, X, Y, Z, qaxis, qmatrix, qmul, qrot
from ...sim.api import CORES, SNOWS, Ski, Snow, Terrain, make_core
from ...sim.guided import GAMMA
from ..api import NotInThisCopy, Result
from .r2_snow import laws, plate_snow, rmse, sha, table

IDS = ("r3a.bend", "r3b.radius_skill", "r3b.reid_spread", "r3c.track_depth")
OFF = 1e12


# ---------------------------------------------------------------- a rigid body on skis


class Glider:
    """A rigid body on ski cores, stepped with TR-BDF2. Coordinates in the snow frame: s = (x, y, z, yaw, pitch, roll); attitude = Rz(yaw) Ry(pitch) Rx(roll).
    boots: list of (core, sole position in the body, edge of that ski in the body). mass at `com`, inertia about it (body axes). free: which coordinates move
    freely; the others keep their speed. pull(s, u) -> load on the six coordinates, its derivative with respect to u and to s; added to gravity and snow.
    a is the acceleration at the start: zero unless the caller sets it."""

    def __init__(self, boots, terrain, mass, com=(0, 0, 0), inertia=(0, 0, 0), free=(1, 1, 1, 1, 1, 1), pull=None):
        self.boots = [(c, np.asarray(r, float), qaxis(X, e)) for c, r, e in boots]
        self.R, self.q_ws = qmatrix(terrain.q_ws), terrain.q_ws
        self.m, self.com, self.I = mass, np.asarray(com, float), np.diag(np.asarray(inertia, float))
        self.free, self.pull = np.flatnonzero(free), pull
        self.g = self.R.T @ np.array([0, 0, -G])
        self.t, self.a, self.hard = 0.0, np.zeros(6), 0

    def _kin(self, s, u, a):
        qz = qaxis(Z, s[3])
        qzy = qmul(qz, qaxis(Y, s[4]))
        q = qmul(qzy, qaxis(X, s[5]))
        e = np.array([Z, qrot(qz, Y), qrot(qzy, X)])
        w = u[3:] @ e
        de = np.array([np.zeros(3), np.cross(u[3] * Z, e[1]), np.cross(u[3] * Z + u[4] * e[1], e[2])])
        return q, w, a[3:] @ e + u[3:] @ de, e

    def _load(self, s, u, a, dt, c):
        """Generalised residual (inertia minus loads) and its derivative with respect to a, for s = .. + c u, u = .. + c a."""
        q, w, dw, e = self._kin(s, u, a)
        Rb, R = qmatrix(q), self.R
        E = np.zeros((6, 6))
        E[:3, :3], E[3:, 3:] = np.eye(3), e.T
        point = lambda r: np.block([[np.eye(3), -skew(r)], [np.zeros((3, 3)), np.eye(3)]])  # (v, w) at the origin -> (v, w) at r

        def at(r):
            return s[:3] + r, u[:3] + np.cross(w, r), a[:3] + np.cross(dw, r) + np.cross(w, np.cross(w, r))

        res, K = np.zeros(6), np.zeros((6, 6))
        r = Rb @ self.com
        Iw = Rb @ self.I @ Rb.T
        B = point(r) @ E
        _, _, ac = at(r)
        M = np.zeros((6, 6))
        M[:3, :3], M[3:, 3:] = self.m * np.eye(3), Iw
        res += B.T @ np.r_[self.m * (ac - self.g), Iw @ dw + np.cross(w, Iw @ w)]
        K += B.T @ M @ B
        if self.pull is not None:
            f, du, ds = self.pull(s, u)
            res -= f
            K -= du * c + ds * c * c
        out = []
        R6 = np.block([[R, np.zeros((3, 3))], [np.zeros((3, 3)), R]])
        for core, rb, qe in self.boots:
            r = Rb @ rb
            p, v, ac = at(r)
            k = core.trial(R @ p, qmul(self.q_ws, qmul(q, qe)), R @ v, R @ w, R @ ac, R @ dw, dt)
            B = R6 @ point(r) @ E
            res -= B.T @ np.r_[k.force, k.moment]
            K -= B.T @ (k.J_pose * c * c + k.J_vel * c + k.J_acc) @ B
            out.append(k)
        return res, K, out

    def _stage(self, sb, ub, c, dt):
        """Solve for a with s = sb + c u, u = ub + c a. Newton with step halving; the residual is measured in the metric of the step."""
        f = self.free
        a = np.zeros(6)
        a[f] = self.a[f]
        put = lambda a: (sb + c * (ub + c * a), ub + c * a)
        r, K, out = self._load(*put(a), a, dt, c)
        size = lambda r: float(np.linalg.norm(r[f] / np.array([1, 1, 1, 0.3, 0.3, 0.3])[f]))
        for it in range(60):
            if size(r) < 1e-3 * (1 + 0.02 * self.m):
                break
            d = np.zeros(6)
            d[f] = -np.linalg.lstsq(K[np.ix_(f, f)], r[f], rcond=None)[0]
            big = np.abs(d * c * c) / np.array([0.003, 0.003, 0.003, 0.02, 0.02, 0.02])
            d /= max(1.0, big.max())
            for h in (1, 0.5, 0.25, 0.1, 0.03, 0.01):
                r1, K1, out1 = self._load(*put(a + h * d), a + h * d, dt, c)
                if size(r1) < (1 - 0.1 * h) * size(r):
                    break
            a, r, K, out = a + h * d, r1, K1, out1
        else:
            self.hard += 1  # not converged; reported by the caller
        self._load(*put(a), a, dt, c)  # the last trial must be the accepted one
        for core, *_ in self.boots:
            core.commit()
        self.a = a
        return (*put(a), out)

    def run(self, s, u, T, dt):
        """March for T seconds. Returns t, s, u, and per step the list of sole reactions."""
        s, u, g = np.array(s, float), np.array(u, float), GAMMA
        ts, ss, us, ks = [], [], [], []
        w1, w0 = 1 / (g * (2 - g)), (1 - g) ** 2 / (g * (2 - g))
        for _ in range(round(T / dt)):
            c = g * dt / 2
            s1, u1, _ = self._stage(s + c * u, u + c * self.a, c, g * dt)
            s, u, k = self._stage(w1 * s1 - w0 * s, w1 * u1 - w0 * u, (1 - g) / (2 - g) * dt, (1 - g) * dt)
            self.t += dt
            ts.append(self.t), ss.append(s), us.append(u), ks.append(k)
        return np.array(ts), np.array(ss), np.array(us), ks


def skew(r):
    return np.array([[0, -r[2], r[1]], [r[2], 0, -r[0]], [-r[1], r[0], 0]])


# ---------------------------------------------------------------- r3b.reid_spread

REID = dict(sidecut=12.5, V=12.0, N=700.0)
LOW, HIGH = (20, 30, 40), (50, 60, 70)
REID_SNOWS = {"race 0.40": SNOWS["race"], "recreational 0.086": SNOWS["recreational"], "recreational 0.04": Snow(S0=0.04e6)}


PLATE_K = {"race_plate": 1.0, "average": 0.27, "hall": 0.068}  # the filed ceiling times the one factor each of Federolf's snows needs (r2_snow.ceiling_table)

STEER, STEER_K = math.radians(4), 6000.0  # the skier turns the ski back when its attack passes 4 deg, 105 N m per further degree


def tow(ski, m, V, steer=True):
    """What acts on a ski carrying a point mass m besides gravity and snow: speed held at V and, with steer, attack held near 4 deg."""

    def pull(s, u):
        """Keeps the speed with a force along the path and the attack near 5 deg or less with a yaw moment. The ski's own weight is taken off, so that the snow carries N."""
        v = np.hypot(u[0], u[1])
        h = u[:2] / v
        k = 30 * m
        f, du, ds = np.zeros(6), np.zeros((6, 6)), np.zeros((6, 6))
        f[:2], f[2] = k * (V - v) * h, ski.mass * G
        du[:2, :2] = -k * np.outer(h, h)
        att = (s[3] - math.atan2(u[1], u[0]) + math.pi) % (2 * math.pi) - math.pi
        if steer and abs(att) > STEER:
            f[3] = -STEER_K * (att - math.copysign(STEER, att))
            ds[3, 3], du[3, :2] = -STEER_K, STEER_K * np.array([-u[1], u[0]]) / v**2
        return f, du, ds

    return pull


def free_ski(core, deg, snow, T=4.0, dt=1 / 416, nodes=41, V=REID["V"], N=REID["N"], ski=None, steer=True):
    """One ski at a held edge under a point mass that is free sideways, held at speed V. Returns the steady state over the last quarter.
    steer=False leaves yaw to the snow alone: a ski that must slip then turns broadside."""
    ski = ski or Ski(sidecut=REID["sidecut"])
    e, m = math.radians(deg), N / G

    pull = tow(ski, m, V, steer)
    b = Glider([(make_core(core, ski, snow, Terrain(), nodes), (0, 0, 0), e)], Terrain(), m, free=(1, 1, 1, 1, 1, 0), pull=pull)
    z0 = ski.half_width(0) * math.sin(e)
    t, s, u, k = b.run([0, 0, z0, 0, 0, 0], [V, 0, 0, 0, 0, 0], T, dt)
    q, r = t > 0.75 * T, (t > 0.5 * T) & (t <= 0.75 * T)
    speed, way = np.hypot(u[:, 0], u[:, 1]), np.unwrap(np.arctan2(u[:, 1], u[:, 0]))
    path = lambda k: float(speed[k].mean() * (t[k][-1] - t[k][0]) / (way[k][0] - way[k][-1]))  # radius of the path as a whole; a slipping ski also bobs at about 8 Hz
    R = path(q)
    info = lambda n: np.array([x[0].info[n] for x in k])
    att, load = np.degrees(info("attack")), np.array([x[0].snow_force[2] for x in k])
    return dict(deg=deg, R=R, drift=abs(path(r) / R - 1), attack=float(att[q].mean()), depth=float(info("depth")[q].mean()), slip=float(info("slip")[q].mean()),
                load=float(load[q].mean()), bob=float(load[q].std() / load[q].mean()), speed=float(speed[q].mean()), hard=b.hard, steady=bool(b.hard <= 0.01 * len(t) and abs(path(r) / R - 1) < 0.05))


def cpu_cost(core, T=0.12):
    """CPU seconds per simulated second of one gliding ski, after a warm-up. The runs here need 72 s and 150 s of simulated ski time."""
    free_ski(core, 60, SNOWS["race"], T=0.01)
    t = time.process_time()
    free_ski(core, 60, SNOWS["race"], T=T)
    return (time.process_time() - t) / T


TOO_SLOW = 60  # CPU s per simulated s


def spread_ratio(R):
    """R: dict edge -> radius. RMS departure from sidecut x cos(edge), low edges over high edges."""
    d = lambda E: rmse([R[e] - REID["sidecut"] * math.cos(math.radians(e)) for e in E])
    lo, hi = d(LOW), d(HIGH)
    return (99.0 if hi < 1e-9 else min(99.0, lo / hi)), lo, hi


def point_mass(deg, V=REID["V"], R0=REID["sidecut"]):
    e = math.radians(deg)
    return max(R0 * math.cos(e), V * V / (G * math.tan(e)))


def reid(core):
    dumb = {"slipping point mass": spread_ratio({e: point_mass(e) for e in LOW + HIGH})[0], "sidecut x cos(edge)": 99.0}
    if not core:
        return Result("r3b.reid_spread", None, note="no core with trial() yet")
    if (cost := cpu_cost(core)) > TOO_SLOW:
        return Result("r3b.reid_spread", None, "none", [], dumb, core=core, note=f"trial() of this core takes {cost:.0f} CPU s per simulated second and slows down along the track; 72 s are needed")
    snows = {n: {e: s for e in LOW + HIGH} for n, s in REID_SNOWS.items()} | {f"NOT SCORED {n}": {e: plate_snow(math.radians(e), k) for e in LOW + HIGH} for n, k in PLATE_K.items() if n != "hall"} | {"NOT SCORED no ceiling": {e: Snow(S0=OFF) for e in LOW + HIGH}}
    with ProcessPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
        jobs = {(n, e): ex.submit(free_ski, core, e, s) for n, q in snows.items() for e, s in q.items()}
        cases = {n: [jobs[n, e].result() for e in LOW + HIGH] for n in snows}
    out, say = {}, []
    for name in snows:
        c = cases[name]
        bad = [x["deg"] for x in c if not x["steady"]]
        turned = [x["deg"] for x in c if abs(x["attack"]) >= 5]
        ratio, lo, hi = spread_ratio({x["deg"]: x["R"] for x in c})
        if name in REID_SNOWS:
            out[name] = ratio
        say.append(f"{name}: {ratio:.1f} ({lo:.1f} / {hi:.1f} m), R " + " ".join(f"{x['R']:.1f}" for x in c) + ", depth mm " + " ".join(f"{1e3 * x['depth']:.1f}" for x in c) + (f", not steady at {bad}" if bad else "") + (f", attack 5 deg or more at {turned}" if turned else ""))
    return Result("r3b.reid_spread", min(out.values()), "Reid 2020 (PMC7739813), published errors 42 and 71.5 m below 45 deg, 2.5 and 6.4 m above", [], dumb, core=core,
                  blind_to="the snow law", note="S0 in MPa. " + "; ".join(say) + ". Can break a law, cannot support one")


# ---------------------------------------------------------------- r3b.radius_skill

FED_SKI = Ski(sidecut=14.5, waist=0.067)
FED_SNOW = Snow(S0=0.065e6)
WINDOW = 20  # samples of 20 ms


def circle(x, y):
    """Radius of the least-squares circle: distances to the circle itself. The quick algebraic fit reads a third low on these short noisy arcs."""
    A = np.c_[2 * x, 2 * y, np.ones(len(x))]
    c = np.linalg.lstsq(A, x * x + y * y, rcond=None)[0]
    q = least_squares(lambda q: np.hypot(x - q[0], y - q[1]) - q[2], [c[0], c[1], math.sqrt(c[2] + c[0] ** 2 + c[1] ** 2)])
    return float(q.x[2])


def arcs():
    """Non-overlapping 0.40 s windows with one edge in the snow at 15 deg or more, per ski and turn, starting at the first such sample."""
    T = {k: np.array([float(r[k]) for r in table("federolf2005_run.csv")]) for k in table("federolf2005_run.csv")[0]}
    if not (0.015 < np.median(np.diff(T["t_s"])) < 0.025 and 30 < np.ptp(T["x_right_m"]) < 45 and 45 < np.abs(T["edge_right_deg"]).max() < 80 and 1000 < T["fz_left_N"].max() < 2500):
        raise ValueError("federolf2005_run.csv is not in s, m, degrees and N")
    out = []
    for side in ("right", "left"):
        e, x, y, F, M = (T[f"{k}_{side}_{u}"] for k, u in (("edge", "deg"), ("x", "m"), ("y", "m"), ("fz", "N"), ("my", "Nm")))
        for turn in (1, -1):
            ok = e * turn >= 15
            i = int(np.argmax(ok))
            while i + WINDOW <= len(e) and ok[i : i + WINDOW].all():
                k = slice(i, i + WINDOW)
                tt = T["t_s"][k]
                v = math.hypot(np.polyfit(tt, x[k], 1)[0], np.polyfit(tt, y[k], 1)[0])
                out.append(dict(heading=heading(tt, x[k], y[k]), side=side, turn=turn, t=float(tt.mean()), edge=float(np.abs(e[k]).mean()), load=float(F[k].mean()), cop=float(np.clip(M[k].sum() / F[k].sum(), -0.3, 0.3)),
                                speed=v, R=circle(x[k], y[k]), outer=(side == "right") == (turn == 1)))
                i += WINDOW
    return out


def heading(t, x, y):
    """Direction of travel at both ends of a window, from a parabola through it (rad)."""
    vx, vy = np.polyder(np.polyfit(t - t[0], x, 2)), np.polyder(np.polyfit(t - t[0], y, 2))
    return tuple(math.atan2(np.polyval(vy, s), np.polyval(vx, s)) for s in (0, t[-1] - t[0]))


def turned(A, R):
    """Per ski and turn: change of heading over its windows in degrees, measured and from the radii R."""
    out = []
    for key in dict.fromkeys((x["side"], x["turn"]) for x in A):
        k = [i for i, x in enumerate(A) if (x["side"], x["turn"]) == key]
        real = abs(A[k[-1]]["heading"][1] - A[k[0]]["heading"][0])
        out.append((*key, math.degrees(real), math.degrees(sum(A[i]["speed"] * (WINDOW * 0.02) / R[i] for i in k))))
    return out


def skill(model, dumb, real, edge):
    """1 - RMSE(model) / RMSE(dumb), at 45 deg or more and below it."""
    out = {}
    for name, k in (("high", edge >= 45), ("low", edge < 45)):
        out[name] = 1 - rmse(model[k] - real[k]) / rmse(dumb[k] - real[k]) if k.any() else math.nan
    return out


def carve_radii(law, A, snow=FED_SNOW, ski=FED_SKI, de=0.0):
    """snow: one Snow for all arcs, or a function of the edge angle in rad."""
    r = []
    for x in A:
        try:
            a = math.radians(x["edge"] + de)
            r.append(float(law.steady_carve(a, x["load"], x["speed"], x["cop"], ski, snow(a) if callable(snow) else snow, 41)["radius"]))
        except Exception:  # a case the core cannot carry; it must show, not vanish
            r.append(math.nan)
    return np.array(r)


def radius_skill(core, law):
    A = arcs()
    edge, real, load = (np.array([x[k] for x in A]) for k in ("edge", "R", "load"))
    howe = FED_SKI.sidecut * np.cos(np.radians(edge))
    worst = lambda m: min(skill(m, howe, real, edge).values())
    mean = np.array([(real.sum() - r) / (len(real) - 1) for r in real])
    slip = np.maximum(howe, [x["speed"] ** 2 / (G * math.tan(math.radians(x["edge"]))) for x in A])
    dumb = {"sidecut x cos(edge)": 0.0, "one constant radius": worst(mean), "slipping point mass": worst(slip)}
    n = f"{len(A)} arcs, {int((edge >= 45).sum())} at 45 deg or more"
    if not hasattr(law, "steady_carve"):
        return Result("r3b.radius_skill", None, sha("federolf2005_run.csv"), [], dumb, note="no core with steady_carve() yet; " + n)
    R = carve_radii(law, A)
    s = skill(R, howe, real, edge)
    o = np.array([x["outer"] for x in A])
    so = skill(R[o], howe[o], real[o], edge[o])
    beside = {k: skill(carve_radii(law, A, q), howe, real, edge) for k, q in (("filed ceiling x 0.068", lambda a: plate_snow(a, PLATE_K["hall"])), ("no ceiling", Snow(S0=OFF)))}
    note = ("".join(f"NOT SCORED, {k}: skill {q['high']:.2f} above and {q['low']:.2f} below 45 deg. " for k, q in beside.items()) + f"{n}. Skill {s['high']:.2f} above and {s['low']:.2f} below 45 deg; loaded outside ski only {so['high']:.2f} and {so['low']:.2f}. RMSE model {rmse(R - real):.1f} m, sidecut x cos(edge) {rmse(howe - real):.1f} m. "
            + "Heading change per ski and turn, measured / core / sidecut x cos(edge), deg: " + ", ".join(f"{a[2]:.0f} / {a[3]:.0f} / {b[3]:.0f}" for a, b in zip(turned(A, R), turned(A, howe))) + ". "
            "criteria.json calls this row no_data; the data were found on 25 December 2026")
    return Result("r3b.radius_skill", None if not np.isfinite(R).all() else min(s.values()), sha("federolf2005_run.csv"), [], dumb, spread="one skier, one run, one snow", blind_to="grip: steady_carve cannot slip", note=note, core=core)


def run(ids):
    out = [Result("r3c.track_depth", None, "none", note="first ski day; predictions are in validation/predictions")] if "r3c.track_depth" in ids else []
    if "r3a.bend" in ids:
        out.append(bend())
    for core, law in laws().items():
        if "r3b.radius_skill" in ids:
            try:
                out.append(radius_skill(core, law))
            except NotInThisCopy as e:  # the other rows do not need that table
                out.append(Result("r3b.radius_skill", None, note=str(e), core=core))
        if "r3b.reid_spread" in ids:
            out.append(reid(core))
    return out


# ---------------------------------------------------------------- Reid's own points and bending on snow, not criteria


def reid_medians():
    """Median measured radius per 10 deg of edge on the 10 m and the 13 m course: rows (edge, 10 m, 13 m)."""
    p = [(r["course_m"], float(r["edge_deg"]), float(r["radius_m"])) for r in table("reid2020_fig6.csv")]
    return [(lo + 5, *(float(np.median([q[2] for q in p if q[0] == c and lo <= q[1] < lo + 10])) for c in ("10", "13"))) for lo in (10, 20, 30, 40)]


def reid_direct(core=None):
    """Free ski, sidecut 14 m, 700 N, against those medians. Returns rows of radii and the mean absolute error of log radius per course."""
    M = np.array(reid_medians())
    rows = {"14 m x cos(edge)": 14 * np.cos(np.radians(M[:, 0]))}
    for V in (12.0, 10.0):
        rows[f"slipping point mass, {V:.0f} m/s"] = np.array([point_mass(e, V, 14.0) for e in M[:, 0]])
        if core:
            rows[f"core {core}, {V:.0f} m/s"] = np.array([free_ski(core, e, SNOWS["recreational"], V=V, ski=Ski(sidecut=14.0))["R"] for e in M[:, 0]])
    err = lambda r, j: float(np.exp(np.mean(np.abs(np.log(np.abs(r) / M[:, j])))) - 1)
    return M, {n: (r, err(r, 1), err(r, 2)) for n, r in rows.items()}



# ---------------------------------------------------------------- r3a.bend: the bench test of an Atomic Redster G7 with its binding, Thorwartl 2021

SPAN, PRESS_AT = 1.65, 0.725  # m: supports apart, force from the rear support (middle of the binding)


def bench(what):
    return np.array([(float(r["load_N"]), float(r["x_mm"] or "nan") * 1e-3, float(r["value"])) for r in table("thorwartl2021_bench.csv") if r["what"] == what])


def bench_moment(x):
    """Bending moment per newton at x from the rear support."""
    return np.where(x < PRESS_AT, x * (SPAN - PRESS_AT), PRESS_AT * (SPAN - x)) / SPAN


def bench_stiffness():
    """x from the middle of the binding and EI = change of moment / change of curvature between 100 and 230 N, which removes the rest shape. The point next to each support is left out: the laser did not reach it."""
    q = bench("curvature")
    hi, lo = (q[q[:, 0] == f][:, 1:] for f in (230, 100))
    return hi[1:-1, 0] - PRESS_AT, (130 * bench_moment(hi[:, 0]) / (hi[:, 1] - lo[:, 1]))[1:-1]


def peak_deflection(EI):
    """Largest deflection per newton on the bench, m; EI as a function of x from the middle of the binding."""
    x = np.linspace(0, SPAN, 1651)
    k = bench_moment(x) / EI(x - PRESS_AT)
    w = np.cumsum(np.cumsum(k)) * (x[1] - x[0]) ** 2
    return float((x / SPAN * w[-1] - w).max())


@dataclass(frozen=True)
class BenchSki(Ski):
    """The G7 with its measured stiffness, 60 N m^2 assumed at both ends, and its ends where the bench test shows them."""
    tail: float = -0.741
    tip: float = 1.079
    sidecut: float = 19.6

    def EI(self, x):
        xs, EI = bench_stiffness()
        return np.interp(np.asarray(x, float), np.r_[self.tail, xs, self.tip], np.r_[60.0, EI, 60.0])


def bend():
    q = bench("peak")
    F, d = q[:, 0], q[:, 2] * 1e-3
    ours = peak_deflection(G7.EI)
    worst = lambda per_N: max(abs(per_N[i] * F[j] / d[j] - 1) for i in range(len(F)) for j in range(len(F)) if i != j)
    fit = d / F  # one number: a factor on our whole stiffness, so that the load it is fitted on is met exactly
    xs, EI = bench_stiffness()
    return Result("r3a.bend", worst(fit), sha("thorwartl2021_bench.csv"), ["one factor on EI(x) from one load; the worst choice of that load counts"], {"deflection in proportion to the load, no ski in it": worst(fit)},
                  spread="read off a figure, 0.3 mm of 26 to 58", blind_to="the shape of EI(x): any linear beam passes",
                  note=f"Atomic Redster G7 with binding, 100 to 230 N. Seen data: our EI was fitted to three numbers of this test. Without the factor our ski, at this ski's length, sags {1e3 * ours * 230:.0f} mm at 230 N, measured {1e3 * d[-1]:.0f}. Measured EI in the middle {EI[np.abs(xs) < 0.1].mean():.0f} N m^2, ours {Ski().EI_mid:.0f}. "
                       "criteria.json calls this row no_data; the paper's figures were read on 26 December 2026")


# ---------------------------------------------------------------- why the real ski bends more: causes one at a time, not a criterion. Protocol: docs/streams/b2-val-snow.md, section 2

G7 = Ski(tail=-0.85, tip=0.97, sidecut=19.6)
SKETCH = np.array([-0.56, -0.44, -0.32, 0.32, 0.44, 0.56])  # sensor places of round 1, from a cartoon in the snow paper
PLACES = np.array([0.072, 0.192, 0.311, 1.178, 1.298, 1.418]) - PRESS_AT  # the same foils on the scale of the bench paper
STATES = {"outer": (56.0, 1340.0), "inner": (53.0, 647.0), "steered": (42.0, 831.0)}


def bend_snow(name, deg):
    """recreational | average (filed ceiling x 0.27) | weak F: every strength of recreational snow times F | none"""
    if name.startswith("weak"):
        f, s = float(name.split()[1]), SNOWS["recreational"]
        return replace(s, S0=f * s.S0, S90=f * s.S90)
    return {"recreational": SNOWS["recreational"], "average": plate_snow(math.radians(deg), PLATE_K["average"]), "none": Snow(S0=OFF)}[name]


def measured_bending():
    out = {r["state"].split("_")[1] if r["state"] != "inner_carve" else "inner": np.array([float(r[f"L{i}"]) for i in range(1, 7)]) for r in table("thorwartl2023_states.csv")}
    return {"outer": np.array([float(q["curvature_per_m"]) for q in table("thorwartl2023_curvature.csv")])} | out


def sensor_curvature(x, w, places):
    """Mean bending curvature over each 100 mm sensor."""
    slope = lambda s: np.interp(s, (x[1:] + x[:-1]) / 2, np.diff(w) / np.diff(x))
    return (slope(places + 0.05) - slope(places - 0.05)) / 0.10


def bending(law, snow, ski=G7, load=1340.0, deg=56.0, attack=0.0, places=SKETCH):
    """load: along the base normal. attack (deg): a ski that slips, 0 for a clean carve. Returns curvatures and depth under the boot."""
    if attack:
        d = max(np.interp(deg, *np.transpose(snow.tilt_deg)) * math.pi / 180, math.atan(snow.mu))
        r = law.steady_skid(math.radians(deg), -math.radians(attack), load * math.cos(math.radians(deg) + d) / math.cos(d), 10.0, ski, snow, 81)
    else:
        r = law.steady_carve(math.radians(deg), load, 10.0, 0.0, ski, snow, 81)
    return sensor_curvature(np.asarray(r["x"], float), np.asarray(r["w"], float), places), float(r["depth"])


def bumps(rms, seed, waves=60):
    """Rough piste: plane waves 0.15 to 2 m long in all directions, slope alike at all lengths."""
    g = np.random.default_rng(seed)
    k, way, ph = 2 * math.pi / np.exp(g.uniform(math.log(0.15), math.log(2), waves)), g.uniform(-math.pi, math.pi, waves), g.uniform(0, 2 * math.pi, waves)
    A = (1 / k) * rms / math.sqrt((1 / k**2).sum() / 2)

    def height(x, y):
        x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float))
        return (A * np.cos(x[..., None] * k * np.cos(way) + y[..., None] * k * np.sin(way) + ph)).sum(-1)

    return height


def bending_moving(snow, ski=G7, places=SKETCH, rate=0, rms=0.0, seed=0, load=1340.0, deg=56.0, V=10.0, dt=1 / 832):
    """Core A only: curvature while the edge rolls through `deg` at `rate` deg/s (from 30 deg, or 75 if falling; 190 starts on the other edge), or the mean over 1.5 s on bumps."""
    e0 = math.radians(deg if not rate else {190: -deg}.get(rate, 30.0 if rate > 0 else 75.0))
    ter, m = Terrain(bump=bumps(rms, seed) if rms else None), load * math.cos(math.radians(deg)) / G
    core = make_core("a", ski, snow, ter, 81)
    b = Glider([(core, (0, 0, 0), 0.0)], ter, m, free=(1, 1, 1, 1, 1, 0), pull=tow(ski, m, V))
    _, s, u, _ = b.run([0, 0, ski.half_width(0) * abs(math.sin(e0)) + 3 * rms, 0, 0, e0], [V, 0, 0, 0, 0, 0], 0.5 if rms else 1.0, dt)
    s, u, got = s[-1], u[-1].copy(), []
    u[5] = math.radians(rate)
    x = np.linspace(ski.tail, ski.tip, 81)
    for _ in range(round((1.5 if not rate else abs(math.radians(deg) + math.copysign(0.06, rate) - e0) / abs(u[5])) / dt)):
        _, S, U, _ = b.run(s, u, dt, dt)
        s, u = S[-1], U[-1]
        if not rate or abs(math.degrees(s[5]) - deg) < 3:
            got.append(sensor_curvature(x, core.d[0::3].copy(), places))
    return np.mean(got, 0), math.nan


def even_load(ski, load, places):
    """Bending if the snow pressed evenly along the ski, one level behind the boot and one in front, so that the load balances at the boot."""
    b, f = -ski.tail, ski.tip - ski.shovel
    back = load / (b + b * b / f)
    M = np.where(places < 0, back * (places + b) ** 2 / 2, back * (b / f) ** 2 * (f - places) ** 2 / 2)
    return M / ski.EI(places)


def bending_cases():
    """name -> (state, factor on the measured values, function name, keywords)"""
    soft, shift = BenchSki(tail=G7.tail, tip=G7.tip), replace(G7, tail=-0.741, tip=1.079)
    real = dict(ski=BenchSki(), places=PLACES)
    out = {}
    for s in ("recreational", "average"):
        q = dict(snow=s)
        out |= {f"0 round 1 case, {s}": ("outer", 1, q), f"1 sole 0.05 m, {s}": ("outer", 1, q | dict(ski=replace(G7, sole=0.05))), f"4 measured x 0.78, {s}": ("outer", 0.78, q),
                f"5 bench stiffness, {s}": ("outer", 1, q | dict(ski=soft)), f"6 bench places, {s}": ("outer", 1, q | dict(ski=shift, places=PLACES)), f"7 edge 66 deg, {s}": ("outer", 1, q | dict(deg=66.0)),
                f"10 load x 1.5, {s}": ("outer", 1, q | dict(load=2010.0))}
        out |= {f"2 attack {a} deg, {s}": ("outer", 1, q | dict(attack=a)) for a in (2, 4, 8, 15)}
        out |= {f"3 edge rolling {r} deg/s, {s}": ("outer", 1, q | dict(rate=r)) for r in (100, 200, -100, -200, 190)}
        out |= {f"9 bumps {1e3 * b:.0f} mm, {s}": ("outer", 1, q | dict(rms=b, seed=1)) for b in (0.003, 0.006)}
        out |= {f"5+6, attack {a} deg, {s}, {n}": (n, 1, q | real | dict(attack=a)) for n in STATES for a in (0, 4, 8, 15)}
    out |= {f"0 round 1 case, attack {a} deg, no ceiling": ("outer", 1, dict(snow="none", attack=a)) for a in (0, 8)}
    out |= {f"8 strengths x {f}, attack {a} deg": ("outer", 1, dict(snow=f"weak {f}", attack=a)) for f in (0.5, 0.25) for a in (0, 8)}
    out |= {f"5+6+8 x {f}, attack {a} deg, measured x {c}, {n}": (n, c, real | dict(snow=f"weak {f}", attack=a)) for f in (0.5, 0.25) for a in (0, 8) for c in (1, 0.78) for n in STATES}
    return out


def _bend(job):
    import importlib

    core, (state, factor, q) = job
    deg, load = STATES[state]
    q = dict(q)
    d = q.get("deg", deg)
    q |= dict(snow=bend_snow(q["snow"], d), deg=d, load=q.get("load", load))
    try:
        if "rate" in q or "rms" in q:
            return bending_moving(**q)
        return bending(importlib.import_module(CORES[core]), **q)
    except Exception as e:  # a state the core cannot find; it must show
        return np.full(6, math.nan), f"{type(e).__name__}: {e}"


def bending_table(core="a"):
    """Rows name -> (curvatures, error relative to the RMS measured value, depth under the boot in m)."""
    real, cases = measured_bending(), bending_cases()
    if core != "a":  # core B: only clean carves of a plain Ski. It has the stiffness formula of sim.api compiled in and silently ignores a measured EI(x)
        cases = {n: c for n, c in cases.items() if not c[2].get("attack") and "rate" not in c[2] and "rms" not in c[2] and not isinstance(c[2].get("ski"), BenchSki)}
    err = lambda k, m: rmse(k - m) / rmse(m)
    out = {f"measured, {n}": (k, 0.0, math.nan) for n, k in real.items()}
    out |= {f"no snow: {t}, {n}": (k, err(k, real[n]), math.nan) for n, (deg, N) in STATES.items() for t, k in (("tan(edge) / sidecut", np.full(6, math.tan(math.radians(deg)) / 19.6)), ("evenly loaded ski", even_load(BenchSki(), N, PLACES)))}
    with ProcessPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
        for (n, c), (k, d) in zip(cases.items(), ex.map(_bend, [(core, c) for c in cases.values()])):
            out[n] = (k, err(k, c[1] * real[c[0]]), d)
    return out


if __name__ == "__main__":
    import sys

    for core, law in laws().items():
        if not core:
            continue
        if "bending" not in sys.argv:
            M, rows = reid_direct(core)
            print("Reid 2020, median radius at", *M[:, 0], "deg:", "10 m course", M[:, 1], " 13 m course", M[:, 2])
            for n, (r, a, b) in rows.items():
                print(f"  {n:32s} {np.round(r, 1)}  off by {100 * a:.0f} % and {100 * b:.0f} %")
        print(f"core {core}: bending on snow, 1/m at L1 to L6, RMS error / RMS measured, depth under the boot")
        for n, (k, e, d) in bending_table(core).items():
            print(f"  {n:64s} {np.round(k, 3)}  {100 * e:4.0f} %  {d if isinstance(d, str) else f'{1e3 * d:.1f} mm'}", flush=True)
