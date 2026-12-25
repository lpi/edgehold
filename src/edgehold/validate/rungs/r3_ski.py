"""Rung 3: ski bending, turn radius and track depth.

r3a.bend          no data: needs a bend test of a real ski
r3b.radius_skill  measured arcs of P. Federolf's thesis (ETH 2005): one skier, two turns, edge, load and path of both skis
r3b.reid_spread   direction only, against summary numbers of Reid 2020: below 45 deg edge a slalom ski leaves sidecut x cos(edge) far more than above it
r3c.track_depth   no data: predictions are filed in validation/predictions before the first ski day

Protocols, written before the numbers: docs/streams/b1-val-snow.md. `Glider` steps a rigid body on one or more ski cores and is used by rung r4a too."""
from __future__ import annotations

import math
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy.optimize import least_squares

from ...frames import G, X, Y, Z, qaxis, qmatrix, qmul, qrot
from ...sim.api import SNOWS, Ski, Snow, Terrain, make_core
from ...sim.guided import GAMMA
from ..api import NotInThisCopy, Result
from .r2_snow import laws, rmse, sha, table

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


STEER, STEER_K = math.radians(4), 6000.0  # the skier turns the ski back when its attack passes 4 deg, 105 N m per further degree


def free_ski(core, deg, snow, T=4.0, dt=1 / 416, nodes=41, V=REID["V"], N=REID["N"], ski=None, steer=True):
    """One ski at a held edge under a point mass that is free sideways, held at speed V. Returns the steady state over the last quarter.
    steer=False leaves yaw to the snow alone: a ski that must slip then turns broadside."""
    ski = ski or Ski(sidecut=REID["sidecut"])
    e, m = math.radians(deg), N / G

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
    with ProcessPoolExecutor(4) as ex:
        jobs = {(n, e): ex.submit(free_ski, core, e, s) for n, s in REID_SNOWS.items() for e in LOW + HIGH}
        cases = {n: [jobs[n, e].result() for e in LOW + HIGH] for n in REID_SNOWS}
    out, say = {}, []
    for name in REID_SNOWS:
        c = cases[name]
        bad = [x["deg"] for x in c if not x["steady"]]
        turned = [x["deg"] for x in c if abs(x["attack"]) >= 5]
        ratio, lo, hi = spread_ratio({x["deg"]: x["R"] for x in c})
        out[name] = ratio
        say.append(f"{name}: {ratio:.1f} ({lo:.1f} / {hi:.1f} m), R " + " ".join(f"{x['R']:.1f}" for x in c) + (f", not steady at {bad}" if bad else "") + (f", attack 5 deg or more at {turned}" if turned else ""))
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
    r = []
    for x in A:
        try:
            r.append(float(law.steady_carve(math.radians(x["edge"] + de), x["load"], x["speed"], x["cop"], ski, snow, 41)["radius"]))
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
    note = (f"{n}. Skill {s['high']:.2f} above and {s['low']:.2f} below 45 deg; loaded outside ski only {so['high']:.2f} and {so['low']:.2f}. RMSE model {rmse(R - real):.1f} m, sidecut x cos(edge) {rmse(howe - real):.1f} m. "
            + "Heading change per ski and turn, measured / core / sidecut x cos(edge), deg: " + ", ".join(f"{a[2]:.0f} / {a[3]:.0f} / {b[3]:.0f}" for a, b in zip(turned(A, R), turned(A, howe))) + ". "
            "criteria.json calls this row no_data; the data were found on 25 December 2026")
    return Result("r3b.radius_skill", None if not np.isfinite(R).all() else min(s.values()), sha("federolf2005_run.csv"), [], dumb, spread="one skier, one run, one snow", blind_to="grip: steady_carve cannot slip", note=note, core=core)


def run(ids):
    out = [Result(i, None, "none", note=n) for i, n in (("r3a.bend", "no bend test of a real ski"), ("r3c.track_depth", "first ski day; predictions are in validation/predictions")) if i in ids]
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



G7 = Ski(tail=-0.85, tip=0.97, sidecut=19.6)
BEND_SNOWS = {"ceiling 0.086 MPa": SNOWS["recreational"], "ceiling 0.30 MPa": Snow(S0=0.30e6), "no ceiling": Snow(S0=OFF)}


def bending(law, snow, ski=G7, load=1340.0, deg=56.0, attack=0.0):
    """Mean bending curvature over each 100 mm sensor of Thorwartl 2023, from the shape a core returns. attack (deg, negative on the right edge): a ski that slips a little."""
    if attack:
        d = math.degrees(max(np.interp(deg, *np.transpose(snow.tilt_deg)) * math.pi / 180, math.atan(snow.mu)))
        r = law.steady_skid(math.radians(deg), math.radians(attack), load * math.cos(math.radians(deg + d)) / math.cos(math.radians(d)), 10.0, ski, snow, 81)
    else:
        r = law.steady_carve(math.radians(deg), load, 10.0, 0.0, ski, snow, 81)
    x, w = np.asarray(r["x"], float), np.asarray(r["w"], float)
    slope = lambda s: np.interp(s, (x[1:] + x[:-1]) / 2, np.diff(w) / np.diff(x))
    c = np.array([float(q["x_m"]) for q in table("thorwartl2023_curvature.csv")])
    return (slope(c + 0.05) - slope(c - 0.05)) / 0.10


def bending_table(law):
    real = np.array([float(q["curvature_per_m"]) for q in table("thorwartl2023_curvature.csv")])
    err = lambda k: rmse(k - real) / rmse(real)
    soft, stiff = (Ski(tail=G7.tail, tip=G7.tip, sidecut=G7.sidecut, EI_mid=G7.EI_mid * f, EI_end=G7.EI_end * f) for f in (0.5, 2.0))
    out = {"measured": (real, 0.0), "tan(edge) / sidecut": (np.full(6, math.tan(math.radians(56)) / 19.6), None)}
    for n, s in BEND_SNOWS.items():
        out[n] = (bending(law, s), None)
    mid = BEND_SNOWS["ceiling 0.30 MPa"]
    out |= {"0.30, load x1.2": (bending(law, mid, load=1.2 * 1340), None), "0.30, stiffness x0.5": (bending(law, mid, soft), None), "0.30, stiffness x2": (bending(law, mid, stiff), None)}
    out |= {f"{n}, attack 4 deg": (bending(law, s, attack=-4.0), None) for n, s in BEND_SNOWS.items()}  # added after seeing that a clean carve bends far too little
    return {n: (k, err(k)) for n, (k, _) in out.items()}


if __name__ == "__main__":
    for core, law in laws().items():
        M, rows = reid_direct(core)
        print("Reid 2020, median radius at", *M[:, 0], "deg:", "10 m course", M[:, 1], " 13 m course", M[:, 2])
        for n, (r, a, b) in rows.items():
            print(f"  {n:32s} {np.round(r, 1)}  off by {100 * a:.0f} % and {100 * b:.0f} %")
        if core:
            print(f"core {core}: bending on snow, 1/m at L1 to L6, RMS error / RMS measured")
            for n, (k, e) in bending_table(law).items():
                print(f"  {n:24s} {np.round(k, 3)}  {100 * e:.0f} %")
