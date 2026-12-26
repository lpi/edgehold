"""Rung 1 for core A: mathematics and numerics. Verification only. The cases are fixed here; the limits are in validation/criteria.json."""
import dataclasses
import json
import math

import numpy as np

from ...frames import G, X, Y, Z, qaxis, qexp, qmatrix, qmul, qrot
from ...sim import core_a
from ...sim.api import SNOWS, Ski, Snow, Terrain
from ...sim.core_a.beam import free_frequencies, make_beam, solve_many, factor
from ...sim.core_a.contact import MV, NO, ends, face_force, snow_params, update_profile
from ...sim.guided import guided, pose, retreat
from ..api import ROOT, Result

IDS = ["r1.beam_static", "r1.beam_mode", "r1.strip_vectors", "r1.trench_vectors", "r1.no_suction", "r1.side_cap", "r1.passive", "r1.energy_balance", "r1.plough", "r1.flat_unload",
       "r1.landing", "r1.stiff_radius", "r1.carve_clean", "r1.mirror", "r1.tangent", "r1.converge_radius", "r1.converge_low", "r1.converge_vib"]
FLAT, REC, O3 = Terrain(), SNOWS["recreational"], np.zeros(3)
GUIDE = 1.4  # kg, with the 1.6 kg ski 3 kg in all


class Watch:
    """Looks at every strip of every accepted step: smallest normal forces and largest share of the side cap."""

    def __init__(self):
        self.low, self.cap, self.steps, self.failed = np.inf, 0.0, 0, 0

    def __call__(self, core):
        g = core.strips()
        g = g[(g[:, 14] > 0) & (g[:, 9] > 0)]
        self.steps += 1
        self.failed += core.rounds < 0
        if not len(g):
            return
        Fb, Fw, T, a = g[:, 0], g[:, 1], g[:, 2], np.abs(g[:, 11])
        self.low = min(self.low, Fb.min(), Fw.min())
        t = np.radians(np.array(core.snow.tilt_deg, float))
        tilt = np.maximum(np.interp(a, t[:, 0], t[:, 1]), math.atan(core.snow.mu))
        N, side = Fb * np.cos(a) + Fw * np.sin(a) - T * np.sin(a), Fb * np.sin(a) - Fw * np.cos(a) + T * np.cos(a)
        ok = (N > 1) & (a + tilt < math.radians(85))
        if ok.any():
            self.cap = max(self.cap, (side[ok] / (N[ok] * np.tan(a + tilt)[ok])).max())


# ---- beam

def beam_static():
    ski = Ski(EI_mid=300.0, EI_end=300.0)
    b, L, F = make_beam(ski, 41), 1.24, 500.0
    x = np.linspace(ski.tail, ski.tip, 41)
    i, j = 4, 36  # supports, 32 elements apart
    L = x[j] - x[i]
    A = b.K + 0
    k = np.arange(3 * 41)
    for n in (i, j):  # hold two nodes; hold twist at one end
        A[3 * n, 5] += 1e14
    A[2, 5] += 1e6
    f = np.zeros((len(k), 1))
    f[3 * 20, 0] = -F
    factor(A)
    solve_many(A, f)
    return abs(-f[60, 0] / (F * L**3 / (48 * 300.0)) - 1)


def beam_mode():
    ski = Ski(EI_mid=300.0, EI_end=300.0)
    L = ski.tip - ski.tail
    return abs(free_frequencies(make_beam(ski, 41))[0] / (4.7300407449**2 * math.sqrt(300.0 / ski.rho) / L**2) - 1)


# ---- strips

def strip_vectors():
    v = json.loads((ROOT / "validation/vectors/strip.json").read_text())
    worst = 0.0
    for c in v["cases"]:
        e, s = core_a.strip(math.radians(c["edge_deg"]), c["load_per_m"], c["v_cross"], v["waist"], SNOWS[c["snow"]])
        worst = max(worst, abs(e / c["depth"] - 1), abs(s - c["side_per_m"]) / max(c["side_per_m"], 1))
    return worst


def dense(points, n):
    P = np.array(points, float)
    return np.vstack([P[:1]] + [a + (b - a) * np.arange(1, n + 1)[:, None] / n for a, b in zip(P, P[1:])])


def trench_vectors():
    v = json.loads((ROOT / "validation/vectors/trench.json").read_text())
    worst = 0.0
    for c in v["cases"]:
        p = dense(c["points"], v["substeps"])
        got = np.stack(core_a.strip_path(np.radians(p[:, 0]), p[:, 1], p[:, 2], v["waist"], SNOWS[c["snow"]]), 1)[:: v["substeps"], :2]
        want = np.array(c["base_wall_moment"])[:, :2]
        worst = max(worst, (np.abs(got - want).max(0) / want.max()).max())
    return worst


def passive():
    """Closed laps of one strip, three laps each: the two cycles of validation/check_law.py. Created: work the snow gives back over a whole lap. Beside it, not scored,
    the same cycles only as deep as 700 N/m needs. Also four laps of a whole ski, friction included, and a ski that leaves its trench inward and upward (guided.retreat).
    Every lap starts in the air: until round 2 the pressing laps started at their deepest point, so the first lap took no work and the row could not fail on them."""

    def created(s, deg, points):
        p = dense([(deg, *x) for _ in range(3) for x in points] + [(deg, *points[0])], 3000)
        a = np.radians(p[:, 0])
        Fb, Fw, _ = core_a.strip_path(a, p[:, 1], p[:, 2], 0.068, s)
        up, out = Fb * np.cos(a) + Fw * np.sin(a), Fw * np.cos(a) - Fb * np.sin(a)
        W = ((up[1:] + up[:-1]) / 2 * np.diff(p[:, 1]) - (out[1:] + out[:-1]) / 2 * np.diff(p[:, 2])).reshape(3, -1).sum(1)
        return max(0.0, -W[1:].min()) / W[0]

    slide = lambda d, deg: [(-d / 5, 0), (d, 0), (3 * d, -2 * d / math.tan(math.radians(deg))), (-d / 5, -2 * d / math.tan(math.radians(deg)))]
    hard, scored, beside = Snow(H=90e9, S0=0.4e6), [], []
    for name, s in dict(SNOWS, hard=hard).items():
        for deg in (20, 45, 65):
            if name != "hard":
                scored += [(created(s, deg, slide(5e-3, deg)), f"{name} {deg} deg slide"), (created(s, deg, [(-1e-3, 0), (8e-3, 0)]), f"{name} {deg} deg press")]
            d = core_a.strip(math.radians(deg), 700, 0.0, 0.068, s)[0]
            if math.isfinite(d):
                beside.append((created(s, deg, slide(d, deg)), f"{name} {deg} deg slide, {d*1e3:.2f} mm"))
    scored.append((created(hard, 0.057, [(-1e-6, 0), (4e-6, 0)]), "hard flat press"))
    worst, tag = max(scored)
    note = f"worst strip lap: {tag} {worst:.2%}. Beside it, laps only as deep as 700 N/m needs: {max(beside)[0]:.2%} ({max(beside)[1]}), elastic energy at the ends of the contact"
    # whole ski, four closed laps in place: press, swing sideways, lift
    c, dt, T = core_a.make(ski=dataclasses.replace(Ski(), damping=0.0)), 1 / 1664, 0.5
    E, old = [], None
    f = 2 * np.pi / T
    for i in range(int(4 * T / dt)):
        t = (i + 1) * dt
        z, vz, az = -0.004 + 0.018 * np.cos(f * t), -0.018 * f * np.sin(f * t), -0.018 * f * f * np.cos(f * t)
        y, vy, ay = 0.004 * np.sin(f * t), 0.004 * f * np.cos(f * t), -0.004 * f * f * np.sin(f * t)
        p, q = pose(FLAT, 0.6, z + 0.0192)
        v = np.array([0, vy, vz])
        r = c.trial(p + [0, y, 0], q, v, O3, np.array([0, ay, az]), O3, dt)
        P = -(r.snow_force @ v)
        c.commit()
        E.append((r.info["cut_J"] + r.info["pack_J"] + r.info["glide_J"]))
    E = np.array(E).reshape(4, -1).sum(1)
    share = max(0.0, -np.minimum(E, 0).sum()) / E[E > 0].sum()
    # inward and upward out of the trench: r-physics finding 2
    ref = json.loads((ROOT / "validation/vectors/steps.json").read_text())["retreat"]
    kinds, back, notes = dict(prism=dataclasses.replace(Ski(), **ref["prism"]), default=Ski()), 0.0, []
    for name in ("recreational", "race"):
        for kind, ski in kinds.items():
            W = {rate: retreat(core_a.make, SNOWS[name], rate, ski, FLAT) for rate in (416, 832, 1664)}
            back = max([back] + [-np.minimum(w, 0).sum() / w.sum() for w in W.values()])
            notes.append(f"{name} {kind} " + " / ".join(f"{w.sum():.1f}" for w in W.values()) + (f" (endless steps {1.55 * ref['converged_J_per_m'][name]:.1f})" if kind == "prism" else ""))
    return max(worst, share, back), (f"{note}; whole ski, four laps: {E.round(2)} J lost, created {share:.2%}; retreat, J taken by the snow at 416 / 832 / 1664 steps/s: {', '.join(notes)}, "
                                     f"created at most {back:.2%}")


def energy_balance():
    """10 s of prescribed gliding: 8 m/s, 30 deg edge, pressed 2 mm up and down at 1.3 Hz (it lands first), half of the time at 8 deg attack, turning between."""
    c, dt = core_a.make(), 1 / 1664
    n = round(10 / dt)
    beam = c.beam
    from ...sim.core_a.beam import dense as full

    K, V = full(beam.K), 8.0
    ed, f, w1 = math.radians(30), 2 * np.pi * 1.3, 2 * np.pi / 5
    P0 = E = heat = 0.0
    start = None
    x = np.zeros(2)
    Q0 = H0 = 0.0
    for i in range(n):
        t = (i + 1) * dt
        yaw, r1, r2 = -math.radians(4) * (1 - np.cos(w1 * t)), -math.radians(4) * w1 * np.sin(w1 * t), -math.radians(4) * w1**2 * np.cos(w1 * t)
        ramp = math.exp(-t / 0.05)
        z, vz, az = 0.011 + 0.002 * np.sin(f * t) + 0.012 * ramp, 0.002 * f * np.cos(f * t) - 0.012 * ramp / 0.05, -0.002 * f * f * np.sin(f * t) + 0.012 * ramp / 0.05**2
        p, q = pose(FLAT, ed, z, V * t, yaw)
        v, w, a, dw = np.array([V, 0, vz]), r1 * Z, az * Z, r2 * Z
        r = c.trial(p, q, v, w, a, dw, dt)
        com = p + qrot(q, np.array([beam.m[1], 0, beam.m[3] + beam.I0 @ c.last[2]]) / beam.m[0])
        P = -(r.force @ v + r.moment @ w)
        D = beam.beta * c.last[3] @ K @ c.last[3]
        if i == 0:
            start = (r.info["stored_J"], com[2])
        else:
            E += dt * (P + P0) / 2
            heat += dt * (D + H0) / 2
        P0, H0 = P, D
        c.commit()
        if i == 0:
            c.book[:] = 0
    kept = r.info["stored_J"] - start[0]
    rise = beam.m[0] * G * (com[2] - start[1])
    out = kept + rise + heat + c.book.sum()
    snow = c.left[:3] / max(c.left[3], 1e-9) * V * 10
    return abs(E - out) / abs(E), (f"in {E:.1f} J; kinetic and elastic {kept:.2f}, height {rise:.2f}, ski damping {heat:.2f}, cutting strips {c.book[0]:.1f}, compaction without cutting {c.book[1]:.1f}, "
                                   f"friction along {c.book[2]:.1f} J. Booked in the snow instead: base compaction at rest strength {snow[0]:.0f}, wall {snow[1]:.0f}, friction across {snow[2]:.0f} J")


# ---- whole ski

def plough():
    out, notes = [], []
    for memory in (True, False):
        for name in ("recreational", "race"):
            s = dataclasses.replace(SNOWS[name], mu=0.0)
            a = core_a.steady_skid(0.0, 0.0, 700, 8.0, Ski(), s, 81, travel=4.0, step=0.001, spacing=0.005, memory=memory)
            b = core_a.steady_carve(math.radians(45), 1000, 10.0, 0.0, Ski(), s, 81, travel=6.0, spacing=0.005, memory=memory)
            c = core_a.steady_skid(math.radians(10), 0.0, 700, 8.0, Ski(), s, 81, travel=5.0, spacing=0.005, memory=memory)
            for tag, r in (("flat glide", a), ("glide on a 10 deg edge", c), ("45 deg carve", b)):
                err = r["work"] / r["left"].sum() - 1
                notes.append(f"{'' if memory else 'memory OFF, '}{name} {tag}: {r['work']:.2f} J/m in, {r['left'].sum():.2f} left ({err:+.1%})")
                if memory:
                    out.append(abs(err))
    return max(out), "; ".join(notes)


def _rigid(load, T, dt, z0, u0, W=0.068, L=1.55, edge=0.0, m=3.0, explicit=True):
    """The dumb model of S4: a rigid ski, contact force taken from the start of the step. Returns snow impulse and final depth of the track."""
    sn = snow_params(REC)
    o, vy, vz, ty, tz = np.zeros(NO), np.zeros((1, MV)), np.zeros((1, MV)), np.zeros(4 * MV), np.zeros(4 * MV)
    old, new, n, z, u, J = np.zeros(4), np.zeros(4), 0, z0, u0, 0.0
    for i in range(round(T / dt)):
        face_force(False, n, vy, vz, 0, 0.0, 1, z, math.sin(edge), W, math.cos(edge), sn[0], sn[1], sn[1], sn[4], 0.0, z, i > 0, old, o, np.zeros(6))
        F = o[0] * L * math.cos(edge)
        ends(0.0, 1, z, math.sin(edge), W, math.cos(edge), new)
        n = update_profile(n, vy[0], vz[0], old, new, i > 0, ty, tz, 1e-9, 1)
        old[:] = new
        J += F * dt
        u += dt * (load(i * dt) + m * G - F) / m
        z += dt * u
    return J, vz[0, :max(n, 1)].max()


def flat_unload():
    t0, ramp = 0.6, 0.15
    load = lambda t: 700.0 * min(1.0, max(0.0, 1 - (t - t0) / ramp))
    want = 700 * ramp / 2 + 3 * G * ramp

    def impulse(t, F):
        t, F = np.r_[0, t], np.r_[0, F]
        k = np.linspace(t0, t0 + ramp, 4001)
        return np.trapezoid(np.interp(k, t, F), k)

    got = {}
    for dt in (1 / 416, 1 / 1664):
        t, h, u, F, _ = guided(core_a.make(), FLAT, 0.0, load, t0 + ramp + 0.02, dt, GUIDE, 0.0, speed=5.0, drag=20.0)
        got[dt] = impulse(t, F), np.interp(t0 + ramp, t, u) - np.interp(t0, t, u)
    J0, _ = _rigid(lambda t: 700.0 * max(0.0, 1 - t / ramp), ramp, 1 / 416, 700 / (0.068 * 1.55 * REC.H), 0.0)
    J, du = got[1 / 416]
    return abs(J / want - 1), {"explicit contact, rigid ski": abs(J0 / want - 1)}, f"{J:.2f} N s against {want:.2f}; at 1664 steps/s {got[1/1664][0]:.2f}. The guide's speed changed by {du:+.4f} m/s, which is {3*du:+.2f} N s"


def track_depth(core):
    """Depth of the track left by a landing: mean over the ski's length of the deepest point at each station."""
    n = len(core.sp.n)
    d = [core.sp.z[k % n, : core.sp.n[k % n]].max(initial=0.0) for k in range(core.lo, core.hi)]
    return np.mean(d)


def _guided_be(core, edge, T, dt, height, sink):
    """The dumb stepping rule: plain backward Euler for the guide."""
    n, h, u, a, t = Z, height, -sink, 0.0, 0.0
    for _ in range(round(T / dt)):
        lo, hi = -np.inf, np.inf
        for _ in range(60):
            u1 = u + dt * a
            h1 = h + dt * u1
            p, q = pose(FLAT, edge, h1)
            r = core.trial(p, q, u1 * n, O3, a * n, O3, dt)
            res = GUIDE * (a + G) - r.force[2]
            slope = GUIDE - (r.J_pose[2, 2] * dt * dt + r.J_vel[2, 2] * dt + r.J_acc[2, 2])
            lo, hi = (lo, a) if res > 0 else (a, hi)
            new = a - np.clip(res / slope, -0.5 / dt, 0.5 / dt)
            if not lo < new < hi:
                new = (lo + hi) / 2 if np.isfinite(lo + hi) else a - np.sign(res) * 0.5 / dt
            if abs(new - a) * dt < 1e-9:
                break
            a = new
        core.commit()
        h, u = h1, u1


def landing():
    T = 0.12

    def run(edge, dt, rule=guided):
        c = core_a.make()
        h0 = abs(math.sin(edge)) * Ski().waist / 2 + 0.0065 * math.cos(edge) + 0.0005
        if rule is guided:
            guided(c, FLAT, edge, lambda t: 0.0, T, dt, GUIDE, h0, sink=0.3, speed=0.0)
        else:
            _guided_be(c, edge, T, dt, h0, 0.3)
        return track_depth(c)

    a45 = math.radians(45)
    e45, e0 = run(a45, 1 / 832), run(0.0, 1 / 1664)
    f45, f0 = run(a45, 1 / (40 * 832)), run(0.0, 1 / (40 * 1664))
    c45 = run(a45, 1 / 416)
    b45, b0 = run(a45, 1 / 416, None), run(0.0, 1 / 1664, None)
    err = lambda a, b: abs(a / b - 1)
    ref45 = _rigid(lambda t: 0.0, T, 1 / (40 * 832), 0.0, 0.3, edge=a45)[1]
    return (max(err(e45, f45), err(e0, f0)), {"backward Euler (45 deg at 416 steps/s, flat at 1664)": max(err(b45, f45), err(b0, f0)),
            "explicit contact, rigid ski, 45 deg at 416": err(_rigid(lambda t: 0.0, T, 1 / 416, 0.0, 0.3, edge=a45)[1], ref45)},
            f"mean track depth, mm: 45 deg {e45*1e3:.4f} at 832 steps/s, {f45*1e3:.4f} at 33280 ({e45/f45-1:+.2%}); flat {e0*1e3:.5f} at 1664, {f0*1e3:.5f} at 66560 ({e0/f0-1:+.2%}). "
            f"Beside it, no limit: 45 deg at 416 steps/s {c45/f45-1:+.2%}; backward Euler there {b45/f45-1:+.2%}")


_soft = {}


def soft_carves():
    """Soft ski on stiff snow: bending stiffness x 0.05, no twist, no camber, no shovel, 1000 N, snow 20 times harder than a piste."""
    if not _soft:
        ski, snow = dataclasses.replace(Ski(), EI_mid=41.0, EI_end=3.0, GJ_over_EI=2000.0, camber=0.0, shovel_rise=0.0), Snow(H=3e9, S0=1e9)
        for deg in (20, 40, 60):
            _soft[deg] = core_a.steady_carve(math.radians(deg), 1000, 10.0, 0.0, ski, snow, 81, travel=8.0, spacing=0.0066)
    return _soft


def stiff_radius():
    r = {d: o["radius"] / (15 * math.cos(math.radians(d))) - 1 for d, o in soft_carves().items()}
    return max(map(abs, r.values())), ", ".join(f"{d} deg {v:+.2%}" for d, v in r.items())


def carve_clean():
    r = {d: o["slip"] for d, o in soft_carves().items()}
    return max(map(abs, r.values())), ", ".join(f"{d} deg {v:+.3%}" for d, v in r.items())


def mirror():
    worst, note = 0.0, []

    def add(tag, a, b):
        nonlocal worst
        e = np.abs(np.asarray(a) - np.asarray(b)).max() / np.abs(a).max()
        note.append(f"{tag} {e:.1e}")
        worst = max(worst, e)

    for e in (0.03, 0.3, 0.9):
        a, b = (guided(core_a.make(), FLAT, s * e, lambda t: 700.0 + 200 * math.sin(20 * t), 0.4, 1 / 416, GUIDE, 0.03, speed=10.0, drag=100.0)[-1] for s in (1, -1))
        add(f"glide {math.degrees(e):.0f} deg force", a.force * [1, -1, 1], b.force)
        add("moment", a.moment * [-1, 1, -1], b.moment)
    a, b = (core_a.steady_skid(s * 0.5, -s * 0.3, 700, 8.0, nodes=41, travel=3.0) for s in (1, -1))
    add("skid", [a["side"], a["brake"]], [-b["side"], b["brake"]])
    a, b = (core_a.steady_carve(s * 0.8, 900, 10.0, nodes=41, travel=3.0, spacing=0.0135) for s in (1, -1))
    add("carve radius", [a["radius"]], [b["radius"]])
    r = guided(core_a.make(), FLAT, 0.0, lambda t: 700.0 + 200 * math.sin(20 * t), 0.4, 1 / 416, GUIDE, 0.03, speed=10.0, drag=100.0)[-1]
    note.append(f"beside it, a flat ski under {r.force[2]:.0f} N, its own mirror image, is left with {r.force[1]:.0e} N sideways and {r.moment[0]:.0e} N m of roll")
    return worst, "; ".join(note)


def tangent():
    """Three matrices against central differences in 12 states. An entry is left out as a kink if forward and backward differences part by over 1 % of the largest."""
    rng, worst, kinks, count, notes = np.random.default_rng(1), 0.0, 0, 0, []
    z6 = np.zeros(6)
    for name, edge, attack, V, height in (("recreational", 0.6, 0, 10, 0.012), ("recreational", 0.6, -0.3, 10, 0.010), ("race", -0.9, 0.2, 12, 0.018), ("spring", 0.3, 0, 5, 0.004),
                                          ("recreational", 0.05, -0.1, 10, 0.001), ("race", -0.4, 0.4, 6, 0.008)):
        for terr in (FLAT, Terrain(slope=0.3, cross_fall=0.1)):
            c, dt = core_a.make(snow=SNOWS[name], terrain=terr), 1 / 832
            S = lambda *u: qrot(terr.q_ws, np.array(u, float))
            q0 = qmul(terr.q_ws, qmul(qaxis(Z, attack), qmul(qaxis(Y, 0.002), qaxis(X, edge))))
            for i in range(60):
                p, w = S(V * (i + 1) * dt, 0, height - 5e-6 * i), S(0, 0, -0.3)
                q = qmul(qexp(w * (i + 1) * dt), q0)
                c.trial(p, q, S(V, 0, 0), w, O3, O3, dt)
                c.commit()
            p, q, v, w, a, dw = p + S(V * dt, 0, -3e-5), qmul(qexp(w * dt), q), S(V, 0.01, -0.02), w + S(0.05, 0.1, 0), S(1, 2, 3), S(3, 20, 3)
            r = c.trial(p, q, v, w, a, dw, dt)
            at = lambda P, V_, A: (lambda r: np.r_[r.force, r.moment])(c.trial(p + P[:3], qmul(qexp(P[3:]), q), v + V_[:3], w + V_[3:], a + A[:3], dw + A[3:], dt))
            f0 = np.r_[r.force, r.moment]
            for k, (J, h) in enumerate(((r.J_pose, 3e-9), (r.J_vel, 3e-6), (r.J_acc, 1e-2))):
                put = lambda d: at(*(d if i == k else z6 for i in range(3)))
                up, dn = (np.stack([s * (put(s * h * u) - f0) / h for u in np.eye(6)], 1) for s in (1, -1))
                num = (up + dn) / 2
                top = np.abs(num).max()
                smooth = np.abs(up - dn) < 0.01 * top
                kinks += (~smooth).sum()
                count += smooth.size
                worst = max(worst, np.abs(num - J)[smooth].max() / top)
    return worst, f"12 states, {kinks} of {count} entries left out as kinks"


def rough(rms=4e-4, seed=0):
    """Random bumps along the fall line and across it: the spectrum of board post #186 (amplitude falling as 1/frequency, wavelengths 0.125 to 3.3 m, 0.4 mm rms). An
    assumed surface for convergence tests, not a measured one."""
    rng = np.random.default_rng(seed)
    f = np.geomspace(0.3, 8.0, 40)
    a, th, ph = rng.normal(size=40) / np.sqrt(f), rng.uniform(-0.6, 0.6, 40), rng.uniform(0, 2 * np.pi, 40)
    a *= rms / math.sqrt((a**2).sum() / 2)
    return lambda x, y: (a * np.cos(2 * np.pi * f * (np.asarray(x)[..., None] * np.cos(th) + np.asarray(y)[..., None] * np.sin(th)) + ph)).sum(-1)


class OnAnArc:
    """Lets the guided sled, which only knows a straight line, run along a circle: distance along the line becomes distance along the arc. Right turn, right edge."""

    def __init__(self, core, radius):
        self.core, self.R, self.commit = core, radius, core.commit

    def trial(self, p, q, v, w, a, dw, dt):
        R, V = self.R, v[0]
        yaw = -p[0] / R
        c, s = math.cos(yaw), math.sin(yaw)
        turn = lambda x: np.array([c * x[0] - s * x[1], s * x[0] + c * x[1], x[2]])
        r = self.core.trial(np.array([-R * s, -R * (1 - c), p[2]]), qmul(qaxis(Z, yaw), q), turn(v), np.array([0, 0, -V / R]), turn([0, -V * V / R, a[2]]), O3, dt)
        return r  # the sled uses only forces along the vertical and their derivatives with vertical motion, which turning leaves alone


_arc = []


def boot_acc(rate, nodes, T=2.0, carve=True):
    """Boot acceleration along the normal in the case of board post #186: carve at 45 deg and 12 m/s, 3 kg boot on the sole, 1000 N swinging by 30 % at 1.5 Hz, rough
    snow. carve=False: the same ski forced straight ahead on its edge."""
    c = core_a.make(terrain=Terrain(bump=rough()), nodes=nodes)
    if not _arc:
        _arc.append(core_a.steady_carve(math.pi / 4, 1000, 12.0, nodes=41, spacing=0.0135)["yaw_radius"])
    acc, last, run = [], [0.0], OnAnArc(c, _arc[0]) if carve else c
    trial, commit = run.trial, run.commit

    def tr(p, q, v, w, a, dw, dt):
        last[0] = a[2]
        return trial(p, q, v, w, a, dw, dt)

    def co():
        acc.append(last[0])
        commit()

    run.trial, run.commit = tr, co
    guided(run, FLAT, math.pi / 4, lambda t: 1000.0 * (1 + 0.3 * math.sin(3 * math.pi * t)), T, 1 / rate, 3.0, 0.03, speed=12.0)
    return np.array(acc[1::2])


def low_pass(a, rate, f):
    """Everything above f removed, then sampled at 208 Hz, without the first 0.3 s (the landing) and the last 0.1 s."""
    a = a[round(0.3 * rate) - 1:]
    n = len(a)
    win = np.minimum(1, np.minimum(np.arange(n), np.arange(n)[::-1]) / (0.1 * rate))
    A = np.fft.rfft((a - a.mean()) * win)
    A[np.fft.rfftfreq(n, 1 / rate) > f] = 0
    return np.fft.irfft(A, n)[:: round(rate / 208)]


def _change(rates, nodes, f, carve=True):
    a, b = (low_pass(boot_acc(r, nodes, carve=carve), r, f) for r in rates)
    n = min(len(a), len(b))
    return np.sqrt(np.mean((a[:n] - b[:n]) ** 2) / np.mean(b[:n] ** 2)), np.sqrt(np.mean(b[:n] ** 2))


def converge_radius():
    kw = dict(edge=math.radians(50), load=1000, speed=10.0, travel=8.0)
    f = lambda nodes, step, spacing=0.0135: core_a.steady_carve(kw["edge"], kw["load"], kw["speed"], 0.0, Ski(), REC, nodes, travel=8.0, step=step, spacing=spacing)
    a, b, c, d = f(41, 0.013), f(41, 0.0065), f(81, 0.013), f(41, 0.013, 0.0066)

    def impulse(nodes, rate):
        t, _, _, F, _ = guided(core_a.make(nodes=nodes), FLAT, math.radians(50), lambda t: 700.0 * math.sin(math.pi * min(t / 0.4, 1)), 0.4, 1 / rate, GUIDE, 0.03, speed=10.0)
        return np.trapezoid(np.r_[0, F], np.r_[0, t])

    i, j, k = impulse(41, 416), impulse(41, 832), impulse(81, 416)
    ch = lambda p, q: abs(p / q - 1)
    vals = [ch(a["radius"], b["radius"]), ch(a["radius"], c["radius"]), ch(i, j), ch(i, k)]
    return max(vals), (f"radius {a['radius']:.3f} m; half step {b['radius']:.3f}; 81 nodes {c['radius']:.3f}; impulse {i:.2f} N s, half step {j:.2f}, 81 nodes {k:.2f}. "
                       f"Beside it: half the station spacing {d['radius']:.3f} m; depth {a['depth']*1e3:.2f} mm, half step {b['depth']*1e3:.2f}, 81 nodes {c['depth']*1e3:.2f}, half spacing {d['depth']*1e3:.2f}")


def converge_low():
    e, rms = _change((416, 832), 41, 10)
    e2, rms2 = _change((416, 832), 41, 10, False)
    return e, (f"carve of board post #186, 41 nodes, 416 against 832 steps/s, rough snow 0.4 mm rms (assumed); the signal below 10 Hz is {rms:.2f} m/s2 rms. Beside it, the same ski "
               f"forced straight ahead on its edge: {e2:.3f} of {rms2:.2f} m/s2")


def converge_vib():
    e, rms = _change((1664, 3328), 81, 35)
    return e, f"carve of board post #186, 81 nodes, 1664 against 3328 steps/s, rough snow 0.4 mm rms (assumed); the signal below 35 Hz is {rms:.2f} m/s2 rms"


BLIND = "whether the physics is right"


def run(ids):
    watch, out, ext = Watch(), [], core_a.CoreA
    before, ext.watch = ext.watch, watch
    try:
        for i in ids:
            if i in ("r1.no_suction", "r1.side_cap"):
                continue
            r = globals()[i[3:]]()
            r = r if isinstance(r, tuple) else (r,)
            value, base = float(r[0]), r[1] if len(r) == 3 else {}
            out.append(Result(i, value, data="none", baselines={k: float(v) for k, v in base.items()}, blind_to=BLIND, note=r[-1] if len(r) > 1 else "", core="a"))
        if {"r1.no_suction", "r1.side_cap"} & set(ids):
            for e in (0.0, 0.2, -0.6, 1.0):  # so that these two rows mean something when asked for alone
                guided(core_a.make(), FLAT, e, lambda t: 700.0, 0.2, 1 / 416, GUIDE, 0.03, speed=10.0)
            for e, b in ((15, -10), (30, -25), (45, -25), (-60, 40)):
                core_a.steady_skid(math.radians(e), math.radians(b), 800, 8.0, nodes=41, travel=3.0)
            note = f"{watch.steps} accepted steps of a whole ski, {watch.failed} of them not solved to tolerance"
            for i, v in (("r1.no_suction", watch.low), ("r1.side_cap", watch.cap)):
                if i in ids:
                    out.append(Result(i, float(v), data="none", blind_to=BLIND, note=note, core="a"))
    finally:
        ext.watch = before
    return out
