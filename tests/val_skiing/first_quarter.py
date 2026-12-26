"""The first-quarter puzzle of docs/streams/b2-val-skiing.md: is the brake along the measured ski direction a wrong heading of the suit, or real?

    python tests/val_skiing/first_quarter.py split      loss along and across the ski by quarter, all skiers
    ... phases     forces and headings against the share of the turn
    ... numbers    N1 and N2, real skiers beside made-up skiers with a planted fault (N7)
    ... sensors    N3 to N5: each foot and shank by itself, yaw rate, left against right turns
    ... assumed    what gear, body pitch, arm length, antenna, clock and air can move
    ... clocks     the suit's clock from the snow surface and from bobbing outside the turns, no force in either
    ... clocked    the split again with gear and the smooth-snow clock
    ... pivot      N6: a ski of core A at the measured pose and load

Nothing here changes a heading. D and E are opened as seen data."""
import dataclasses
import functools
import sys

import numba
import numpy as np

from edgehold.data import gs
from edgehold.frames import G, X, Y, Z, qaxis, qmul, qrot
from edgehold.validate.rungs import r4b_skiing as R

FS = gs.FS
RUNS = ("A1", "A2", "A3", "B1", "B2", "C1", "D1", "E1", "E2", "E3")
BINS = 20  # of a turn
MASS = gs.MASS


def signals(m, headings=None, area=None):
    """Everything per sample, in the snow plane. f: snow force per weight (air removed). headings: name -> unit vectors along the ski, in the snow. area: drag area over its mean, per sample."""
    b = R.book(m)
    com_v, speed = b["v"], b["speed"]
    f = (b["f"] + 0.5 * R.RHO * R.CDA / m.meta["mass_kg"] * ((1.0 if area is None else area) * speed)[:, None] * com_v) / G
    vf = gs.derivatives(gs.lowpass(m.p.mean(1), gs.FC_TRACK) if m.meta.get("track_lowpass_hz") != gs.FC_TRACK else m.p.mean(1))[1]
    n = gs.unit(m.n.mean(1))
    flat = lambda x: gs.unit(x - (x * n).sum(1, keepdims=True) * n)
    x = [flat(qrot(m.q[:, i], np.broadcast_to(X, n.shape))) for i in (0, 1)]
    h = {"left foot": x[0], "right foot": x[1], "both feet": gs.unit(x[0] + x[1])} | {k: flat(v) for k, v in (headings or {}).items()}
    along = flat(vf)
    side = np.cross(n, along)
    load = np.linalg.norm(f, axis=1)
    dot = lambda a, c: (a * c).sum(1)
    out = dict(t=m.t, fs=b["fs"], f=f, vf=vf, n=n, load=load, speed=np.linalg.norm(vf, axis=1), side=side, travel=along, fside=dot(f, side), loss=-dot(f, vf) / load / np.linalg.norm(vf, axis=1), h=h, side_acc=b["side_acc"])
    course = np.unwrap(np.arctan2(along[:, 1], along[:, 0]))
    out["course"], out["course_rate"] = course, np.gradient(course) * b["fs"]
    return out


def split(s, x):
    """Loss of each sample along the ski x, across it and in height, as coefficients (parts of -f.v / (load speed))."""
    y = np.cross(s["n"], x)
    d = lambda a, c: (a * c).sum(1)
    k = s["load"] * s["speed"]
    return tuple(-d(s["f"], u) * d(s["vf"], u) / k for u in (x, y, s["n"]))


def quarters(s, values, windows):
    """Force- and distance-weighted mean of a coefficient in each quarter, pooled over turns, and the same turn by turn (T,4) as numerator and weight."""
    w = s["load"] * s["speed"]
    A, B = [], []
    for a, b, *_ in windows:
        e = np.linspace(a, b, 5)
        i = [slice(int(np.searchsorted(s["t"], p)), int(np.searchsorted(s["t"], q))) for p, q in zip(e[:-1], e[1:])]
        A.append([(values[j] * w[j]).sum() for j in i]), B.append([w[j].sum() for j in i])
    return np.array(A), np.array(B)


@functools.lru_cache(maxsize=16)
def load(run):
    m = gs.load_run(run, seen=True)
    p = gs.pose(run)
    q = lambda k: p["quat"][:, p["names"].index(k)]
    fore = lambda k: qrot(q(k), np.broadcast_to(X, (len(p["t"]), 3)))
    return m, signals(m, {k: fore(k) for k in ("LeftLowerLeg", "RightLowerLeg", "LeftToe", "RightToe", "Pelvis")}), R.real_windows(m)


def attack(s, x):
    """Ski direction against travel, positive when the tip is turned INTO the turn (sign of the course rate of the turn), rad."""
    return np.arctan2((np.cross(s["travel"], x) * s["n"]).sum(1), (s["travel"] * x).sum(1))


def table(runs=RUNS):
    print("run   turns |  along Q1..Q4            |  across Q1..Q4           |  height Q1..Q4           | attack of the ski into the turn, deg")
    for r in runs:
        m, s, W = load(r)
        x = s["h"]["left foot" if r in gs.NO_RIGHT_LEG else "both feet"]
        rows = []
        for v in split(s, x):
            a, b = quarters(s, v, W)
            rows.append(a.sum(0) / b.sum(0))
        sg = np.zeros(len(s["t"]))
        for a, b, d in W:
            sg[(s["t"] >= a) & (s["t"] < b)] = 1 if d == "left" else -1
        a, b = quarters(s, attack(s, x) * sg, W)
        print(f"{r}    {len(W):3d}    | " + " | ".join(" ".join(f"{q:6.3f}" for q in z) for z in rows) + " | " + " ".join(f"{np.degrees(q):5.1f}" for q in a.sum(0) / b.sum(0)))


def phase_mean(s, value, windows, sign=True, bins=BINS, ends=0.0):
    """Mean over turns of a signal against the share of the turn, from -ends to 1 + ends. sign: flip right turns, so that positive is into the turn. Returns (turns, bins)."""
    g = np.linspace(-ends, 1 + ends, bins + 1)
    g = (g[1:] + g[:-1]) / 2
    return np.array([(1 if d == "left" or not sign else -1) * np.interp(a + g * (b - a), s["t"], value) for a, b, d in windows])


def needed(s, x, mu=R.MU):
    """Angle by which the ski direction x would have to be turned, positive into the turn on the right-hand rule, so that the force along it is just friction. nan where the side force is too small to tell."""
    y = np.cross(s["n"], x)
    d = lambda a, c: (a * c).sum(1)
    fx, fy = d(s["f"], x), d(s["f"], y)
    flat = np.hypot(fx, fy)
    out = np.full(len(fx), np.nan)
    ok = flat > 0.15 * s["load"]
    # want f.x' = -mu load with x' = x cos a + y sin a, on the branch where the push stays on the same side
    base = np.arctan2(fx, fy)  # f.x' = flat sin(base + a) for fy > 0
    sg = np.sign(fy)
    base = np.arctan2(fx, np.abs(fy))
    out[ok] = (sg * (np.arcsin(np.clip(-mu * s["load"] / np.maximum(flat, 1e-9), -1, 1)) - base))[ok]
    return out


def phases(runs=RUNS):
    for r in runs:
        m, s, W = load(r)
        x = s["h"]["left foot" if r in gs.NO_RIGHT_LEG else "both feet"]
        al, ac, he = split(s, x)
        P = lambda v, sign=True: np.nanmean(phase_mean(s, v, W, sign, 16, 0.125), 0)
        line = lambda name, v, f="6.3f": print(f"  {name:26s}" + " ".join(format(q, f) for q in v))
        print(r, "bins of 1/12.8 turn from -0.125 to 1.125")
        line("share of turn", np.linspace(-.125, 1.125, 17)[:-1] + 1.25 / 32, "6.2f")
        line("side force / load", P(s["fside"] / s["load"]))
        line("load, g", P(s["load"], False))
        line("loss, no heading in it", P(s["loss"], False))
        line("along", P(al, False))
        line("across", P(ac, False))
        line("course rate, deg/s", P(np.degrees(s["course_rate"])), "6.0f")
        for k in ("left foot", "right foot", "LeftLowerLeg", "RightLowerLeg", "Pelvis"):
            line("into turn: " + k, P(np.degrees(attack(s, s["h"][k]))), "6.1f")
        line("needed turn of heading", np.nanmean(np.degrees(phase_mean(s, needed(s, x), W, True, 16, 0.125)), 0), "6.1f")


# ---------------------------------------------------------------- the made-up runs of N7

def bump(p, a, b, w=0.05):
    """1 between the shares a and b of a turn, 0 elsewhere, with soft edges of half-width w. p runs over any number of turns."""
    p = p % 1.0
    s = lambda x: 0.5 * (1 + np.tanh(x / (w / 2)))
    return sum(s(p + k - a) - s(p + k - b) for k in (-1, 0, 1))


@numba.njit  # no cache: it would remember under which module name pytest or a script had loaded this file
def _ride(v0, T, N, dpsi, darm, ddarm, g, cd, mu, tan_att, extra):
    """The centre of mass of everything follows the course; the feet hang below it on the snow. Speed follows from the ordered loss at the feet. Returns speed and snow force per kg."""
    n = len(T)
    v, F = np.empty(n), np.empty((n, 3))
    v[0], vd = v0, 0.0
    for i in range(n):
        a, b = v[i] * T[i, 0] - darm[i, 0], v[i] * T[i, 1] - darm[i, 1]
        k = np.sqrt(a * a + b * b)
        a, b = a / k, b / k
        for _ in range(8):
            f = vd * T[i] + v[i] * dpsi[i] * N[i] - g + cd[i] * v[i] ** 2 * T[i]
            f[2] += ddarm[i, 2]
            load = np.sqrt((f * f).sum())
            vd += -(f[0] * a + f[1] * b) - (mu + abs(f[1] * a - f[0] * b) / load * tan_att[i] + extra[i]) * load
        F[i] = f
        if i + 1 < n:
            v[i + 1] = max(v[i] + vd / FS, 2.0)
    return v, F


@functools.lru_cache(maxsize=8)
def profile(skier):
    """Averages of one skier over the turn, with the gear in the mass centre: what a made-up skier of the same style is drawn from. No loss is in it."""
    g = np.linspace(0, 1, 33)
    acc, n = {}, 0
    for r in RUNS:
        if r[0] != skier:
            continue
        m, s, W = load(r)
        m = R.with_gear(m)
        com, v, _ = gs.derivatives(m.com)
        course = np.unwrap(np.arctan2(v[:, 1], v[:, 0]))
        arm = com - m.p.mean(1)
        x = s["h"]["left foot" if r in gs.NO_RIGHT_LEG else "both feet"]
        dot = lambda a, c: (a * c).sum(1)
        share = 1 + m.meta["gear_kg"] / MASS[skier]  # back from the mass centre of everything to that of the body
        sig = dict(turn=(np.gradient(course) * FS, 1), att=(attack(s, x), 1), height=(share * dot(arm, s["n"]), 0), fore=(share * dot(arm, s["travel"]), 0), speed=(np.linalg.norm(v, axis=1), 0))
        for k, (y, sg) in sig.items():
            acc.setdefault(k, []).extend((1 if d == "left" or not sg else -1) * np.interp(a + g * (b - a), s["t"], y) for a, b, d in W)
        acc.setdefault("T", []).extend(b - a for a, b, _ in W)
        i, j = (int(q * FS) for q in m.meta["skiing"])
        acc.setdefault("slope", []).append(np.arccos(s["n"][i:j, 2]).mean())
    return dict(g=g, kg=MASS[skier]) | {k: np.mean(v, 0) for k, v in acc.items()}


def made_up(kind, skier="A", seconds=31.0, gear=0.0, lag=30, suit_yaw=np.radians(6), noise=0.0, seed=0, delta=np.radians(16), brake=0.10, air_pose=False):
    """Raw tables, as gs._raw gives them, of a skier whose losses are known. The skier follows a drawn line; speed comes out of the losses.
    kind: 'plain' friction plus side force x tan(attack), the suit is right. 'heading' the skis are turned `delta` further into the turn than the suit says, in the first quarter.
          'brake' an extra force along the ski of `brake` x load in the first quarter, the suit is right.
    gear: kg of skis and boots at the ankles, which the suit's mass centre leaves out."""
    P = profile(skier)
    T, kg, v0, slope = P["T"], P["kg"], P["speed"].mean(), P["slope"]
    t = np.arange(int(seconds * FS)) / FS
    on = np.clip((t - 3.0) / 1.5, 0, 1)  # a straight run first
    ph = np.maximum(t - 3.0, 0) / T
    d = np.where(np.floor(ph) % 2 == 0, 1.0, -1.0)
    p = ph % 1.0
    at = lambda k: np.interp(p, P["g"], P[k])
    turn = P["turn"] - (P["turn"][0] + P["turn"][-1]) / 2 * np.interp(P["g"], [0, .1, .9, 1], [1, 0, 0, 1])  # left and right turns must join
    dpsi = gs.lowpass(np.interp(p, P["g"], turn) * d * on, 6.0)
    psi = np.cumsum(dpsi) / FS
    psi -= psi[int(3.0 * FS) + 1:].mean()
    att = at("att") * on
    wrong = delta * bump(ph, 0.0, 0.27) * on if kind == "heading" else 0 * t
    extra = brake * bump(ph, 0.0, 0.27) * on if kind == "brake" else 0 * t
    ride = lambda y: gs.lowpass(at(y) * on + P[y].mean() * (1 - on), 6.0)
    height, fore = ride("height"), ride("fore")
    tilt = 0.8 * np.sin(np.pi * ph) * on  # first guess
    M = kg + gear
    frame = lambda a, b, c: np.stack([a * np.cos(psi) - b * np.sin(psi), a * np.sin(psi) + b * np.cos(psi), c], -1)  # along the travel, to its left, along the snow normal
    Tt, Nn = frame(1 + 0 * t, 0 * t, 0 * t), frame(0 * t, 1 + 0 * t, 0 * t)
    up, flat = np.array([0, 0, 1.0]), np.array([1.0, 1.0, 0])
    g = np.array([G * np.sin(slope), 0, -G * np.cos(slope)])
    cd = 0.5 * R.RHO * R.CDA / M * ((height / height.mean()) if air_pose else 1.0) * np.ones(len(t))
    for _ in range(4):  # the body leans the way the force on it points, which is known only after the run: repeat
        arm = gs.lowpass(frame(fore, height * np.tan(tilt), height), 8.0)  # from the ankles to the centre of mass of the body
        _, darm, ddarm = gs.derivatives(arm * kg / M)
        v, F = _ride(v0, Tt, Nn, dpsi, darm, ddarm, g, cd, R.MU, np.tan(att + wrong), extra)
        tilt = np.clip(np.arctan2((F * Nn).sum(1), F[:, 2]), -1, 1) * on
        tilt = gs.lowpass(tilt, 4.0)
    qs = qaxis(Y, slope)
    rot = lambda x: qrot(np.broadcast_to(qs, (len(x), 4)), x)
    total = np.cumsum(v[:, None] * Tt, 0) / FS + (arm[:, 2:] * kg / M) * up
    maj = rot(total - arm * kg / M)
    com = maj + rot(arm)
    travel = gs.unit((v[:, None] * Tt - darm) * flat)
    psi = np.unwrap(np.arctan2(travel[:, 1], travel[:, 0]))  # from here on: course of the feet
    head = com + rot(frame(0.15 + 0 * t, 0.6 * np.sin(tilt), 0.6 * np.cos(tilt)))
    e = 1.1 * tilt
    qk = qmul(np.broadcast_to(qs, (len(t), 4)), qmul(qaxis(Z, psi + d * att), qaxis(X, -e)))
    late = lambda x: gs._shift(x, -lag)
    w = lambda x: qrot(np.broadcast_to(qaxis(Z, -suit_yaw), (len(t), 4)), late(x))
    q = qmul(np.broadcast_to(qaxis(Z, -suit_yaw), (len(t), 4)), late(qk))
    a = w(head - maj)
    ant = head + noise * gs.lowpass(np.random.default_rng(seed).normal(size=head.shape), 5.0) / np.sqrt(5.0 / (FS / 2)) if noise else head
    f0 = ant - a
    lat = w(rot(frame(-0.2 * np.sin(d * att), 0.2 * np.cos(d * att), 0 * t)))
    one = np.broadcast_to([1.0, 0, 0, 0], q.shape)
    raw = dict(n=len(t), maj=f0, com=f0 + w(com - maj), pos=dict(Head=f0 + a, LeftFoot=f0 + lat, RightFoot=f0 - lat), att=dict(Head=one, LeftFoot=q, RightFoot=q, LeftLowerLeg=q, RightLowerLeg=q))
    truth = dict(t=t, speed=v, ph=ph)
    return raw, truth


class planted:
    """The loader reads these raw tables instead of the files."""
    def __init__(self, raw):
        self.raw = raw

    def _clear(self):
        gs.alignment.cache_clear(), gs._world.cache_clear(), gs.snow_clock.cache_clear()

    def __enter__(self):
        self.old = gs._raw, gs.ANTENNA
        gs._raw, gs.ANTENNA = (lambda run: self.raw), np.zeros(3)
        self._clear()

    def __exit__(self, *a):
        gs._raw, gs.ANTENNA = self.old
        self._clear()


def made_up_run(**k):
    raw, truth = made_up(**k)
    with planted(raw):
        m = gs.build("A1")
    return m, signals(m), R.real_windows(m)


# ---------------------------------------------------------------- N1 and N2

def edge_change(s, windows, half=0.05):
    """N1. Loss coefficient within `half` seconds of the moment when the net side force is zero, at the start of each turn. No heading enters."""
    out = []
    z = np.flatnonzero(np.diff(np.sign(s["fside"])) != 0)
    for a, b, *_ in windows:
        c = [i for i in z if abs(s["t"][i] - a) < 0.3]
        if c:
            i = min(c, key=lambda i: abs(s["t"][i] - a))
            j = slice(max(0, i - int(half * s["fs"])), i + int(half * s["fs"]) + 1)
            out.append(((s["loss"][j] * s["load"][j]).sum(), s["load"][j].sum()))
    return np.array(out)


def line(s, x, windows, k=6):
    """N2. Samples of along x load, load and |f.y| over the first quarter: (turns, k, 3)."""
    al = split(s, x)[0]
    y = np.cross(s["n"], x)
    fy = np.abs((s["f"] * y).sum(1))
    out = []
    for a, b, *_ in windows:
        g = a + (np.arange(k) + 0.5) / k * (b - a) / 4
        at = lambda v: np.interp(g, s["t"], v)
        out.append(np.stack([at(al * s["load"]), at(s["load"]), at(fy)], -1))
    return np.array(out)


def fit(rows):
    r = rows.reshape(-1, 3)
    return np.linalg.lstsq(r[:, 1:], r[:, 0], rcond=None)[0]  # b0, b1


def boot(f, *parts, n=400, seed=0):
    """Value and standard error over turns of f(list of turn arrays)."""
    rng = np.random.default_rng(seed)
    allt = np.concatenate(parts)
    return f(allt), np.std([f(allt[rng.integers(0, len(allt), len(allt))]) for _ in range(n)], axis=0)


ratio = lambda a: a[:, 0].sum() / a[:, 1].sum()


def pooled(sets):
    """Along-ski loss in the first quarter, N1, and b0, b1 of N2, each with its standard error over turns. sets: [(signals, ski direction, turns)]."""
    q = [quarters(s, split(s, x)[0], W) for s, x, W in sets]
    rows = np.concatenate([np.stack([a[:, 0], b[:, 0]], 1) for a, b in q])
    return dict(along=boot(ratio, rows), n1=boot(ratio, *[edge_change(s, W) for s, x, W in sets]), n2=boot(fit, *[line(s, x, W) for s, x, W in sets]))


def real_sets(skier, gear=True):
    out = []
    for r in RUNS:
        if r[0] == skier:
            m, s, W = load(r)
            s = signals(R.with_gear(m)) if gear else s
            out.append((s, s["h"]["left foot" if r in gs.NO_RIGHT_LEG else "both feet"], W))
    return out


def world(skier, kind, size=0.0, seeds=(0, 1), **k):
    out = []
    for seed in seeds:
        _, s, W = made_up_run(kind=kind, skier=skier, noise=0.004, seed=seed, delta=size, brake=size, **k)
        out.append((s, s["h"]["both feet"], W))
    return out


def tuned_world(skier, kind, target):
    """The size of the planted fault that gives the made-up run the real skier's along-ski loss in the first quarter."""
    f = lambda z: pooled(world(skier, kind, z, seeds=(0,)))["along"][0] - target
    a, b = 0.0, 0.12
    fa, fb = f(a), f(b)
    for _ in range(3):
        c = a - fa * (b - a) / (fb - fa)
        a, fa, b, fb = b, fb, c, f(c)
        if abs(fb) < 0.002:
            break
    return b


def show(name, p):
    print(f"{name:46s} along Q1 {p['along'][0]:.3f} +- {p['along'][1]:.3f}   N1 {p['n1'][0]:.3f} +- {p['n1'][1]:.3f}   b0 {p['n2'][0][0]:6.3f} +- {p['n2'][1][0]:.3f}   b1 {p['n2'][0][1]:6.3f} +- {p['n2'][1][1]:.3f}", flush=True)


def numbers(skiers="ACDEB"):
    """N1 and N2, real skier beside made-up skiers with the same average motion and, in two of them, a planted fault of the size that gives the same loss along the ski."""
    for k in skiers:
        show(f"{k} real, mass centre as in the files", pooled(real_sets(k, False)))
        real = pooled(real_sets(k))
        show(f"{k} real, gear added", real)
        show(f"{k} made up, no fault", pooled(world(k, "plain")))
        show(f"{k} made up, no fault, gear left out", pooled(world(k, "plain", gear=2 * 2.18 * 1.85 + 0.058 * MASS[k])))
        if real["along"][0] > 0.065:
            z = tuned_world(k, "heading", real["along"][0])
            show(f"{k} made up, heading wrong by {np.degrees(z):.0f} deg", pooled(world(k, "heading", z)))
            z = tuned_world(k, "brake", real["along"][0])
            show(f"{k} made up, brake of {z:.3f}", pooled(world(k, "brake", z)))


# ---------------------------------------------------------------- what else could make a brake at the edge change

BONES = [("Pelvis", "Neck", .15), ("LeftUpperArm", "RightUpperArm", .09), ("Neck", "Head", .11), ("Head", None, .13)] + [
    (side + a, side + b, r) for side in ("Left", "Right") for a, b, r in (("UpperArm", "ForeArm", .055), ("ForeArm", "Hand", .045), ("UpperLeg", "LowerLeg", .085), ("LowerLeg", "Foot", .075), ("Foot", "Toe", .06))]


def frontal_area(run, step=24, cell=0.02):
    """Area of the body seen from in front, m2, from the suit's joints with a round limb of assumed thickness on each bone. (time, area)"""
    m, p = load(run)[0], gs.pose(run)
    v = gs.unit(gs.derivatives(m.p.mean(1))[1])
    at = {k: p["pos"][:, i] for i, k in enumerate(p["names"])}
    idx = np.arange(0, len(m.t), step)
    out = []
    for i in idx:
        u = np.cross(Z, v[i])
        u /= np.linalg.norm(u)
        w = np.cross(v[i], u)
        c = m.com[i]
        g = np.arange(-1.3, 1.3, cell)
        A, B = np.meshgrid(g, g)
        hit = np.zeros(A.shape, bool)
        for a, b, r in BONES:
            P = np.array([(at[a][i] - c) @ u, (at[a][i] - c) @ w])
            Q = P if b is None else np.array([(at[b][i] - c) @ u, (at[b][i] - c) @ w])
            d = Q - P
            h = np.clip(((A - P[0]) * d[0] + (B - P[1]) * d[1]) / max(d @ d, 1e-9), 0, 1)
            hit |= (A - P[0] - h * d[0]) ** 2 + (B - P[1] - h * d[1]) ** 2 < r * r
        out.append(hit.sum() * cell * cell)
    return m.t[idx], np.array(out)


def variant(run, pitch=0.0, arm=1.0, antenna=0.0, lag=0.0, **gear):
    """The run with the suit read differently. pitch: whole body turned nose-down by so many degrees; arm: length of everything between antenna and ankles; antenna: m further up the head; lag: ms added to the suit clock."""
    m = load(run)[0]
    if lag or antenna:
        old = gs.ANTENNA
        gs.ANTENNA = old + np.array([0, 0, antenna])
        gs._world.cache_clear()
        try:
            m = gs.build(run, lag=m.meta["pose_lag_ms"] + lag, yaw=m.meta["suit_yaw_deg"])
        finally:
            gs.ANTENNA = old
            gs._world.cache_clear()
    if pitch or arm != 1.0:
        w = gs._world(run)
        c = slice(int(round(m.meta["file_time_of_t0"] * FS)), None)
        ant = np.broadcast_to(gs.ANTENNA, (w["n"].shape[0], 3))
        head = (w["pos"]("Head") + qrot(w["att"]("Head"), ant) - (w["pos"]("LeftFoot") + w["pos"]("RightFoot")) / 2)[c][:len(m.t)]
        body = w["body"][c][:len(m.t)]
        side = gs.unit(np.cross(m.n[:, 0], gs.derivatives(m.p.mean(1))[1]))
        half = np.radians(pitch) / 2
        turn = np.concatenate([np.full((len(side), 1), np.cos(half)), np.sin(half) * side], 1)
        new = lambda x: arm * qrot(turn, x)
        lp = lambda x: gs.lowpass(x, gs.FC_TRACK)
        shift = lp(head - new(head))  # the antenna stays where the satellites saw it
        m = dataclasses.replace(m, p=m.p + shift[:, None], com=m.p.mean(1) + shift + lp(new(body)))
    return R.with_gear(m, **gear)


def assumed(skiers="ACDEB"):
    """How far the along-ski loss of the first quarter, N1, and the loss by quarter move with everything that is assumed about body and air."""
    cases = {"gear added": {}, "8 kg of gear": dict(kg=8.0), "16 kg of gear": dict(kg=16.0), "body pitched +5 deg": dict(pitch=5.0), "body pitched -5 deg": dict(pitch=-5.0), "arms 10 % longer": dict(arm=1.1), "arms 10 % shorter": dict(arm=0.9),
             "antenna 0.1 m higher": dict(antenna=0.1), "suit read 50 ms later": dict(lag=50.0), "suit read 50 ms earlier": dict(lag=-50.0)}
    print("skier case                       along Q1..Q4               N1      loss Q1..Q4")
    for k in skiers:
        runs = [r for r in RUNS if r[0] == k]
        for name, c in [*cases.items(), ("air by frontal area", None)]:
            sets = []
            for r in runs:
                m = variant(r, **(c or {}))
                area = None
                if c is None:
                    t, a = frontal_area(r)
                    i, j = m.meta["skiing"]
                    area = np.interp(m.t, t, a / a[(t > i) & (t < j)].mean())
                s = signals(m, area=area)
                sets.append((s, s["h"]["left foot" if r in gs.NO_RIGHT_LEG else "both feet"], load(r)[2]))
            q = [[quarters(s, split(s, x)[0] if along else s["loss"], W) for s, x, W in sets] for along in (True, False)]
            al, lo = (sum(a.sum(0) for a, _ in z) / sum(b.sum(0) for _, b in z) for z in q)
            print(f"  {k}   {name:26s} " + " ".join(f"{v:6.3f}" for v in al) + f"   {ratio(np.concatenate([edge_change(s, W) for s, x, W in sets])):.3f}   " + " ".join(f"{v:.3f}" for v in lo), flush=True)
        t, a = frontal_area(runs[0])
        s, W = load(runs[0])[1:]
        print("      frontal area / its mean by phase:", np.round(np.mean(phase_mean(s, np.interp(s["t"], t, a / a.mean()), W, False, 10), 0), 2))


def sensors(skiers="ACDEB"):
    """N3 to N5, gear added, clock of the loader. Each sensor's heading gets one constant turn, so that its mean attack mirrors between left and right turns; nothing else."""
    turned = lambda x, n, a: x * np.cos(a) + np.cross(n, x) * np.sin(a)
    for k in skiers:
        per, slopes, sides = {}, [], {1: [], -1: []}
        for r in RUNS:
            if r[0] != k:
                continue
            m0, s0, W = load(r)
            s = signals(R.with_gear(m0))
            s["h"] = s0["h"]
            for name in ("left foot", "right foot", "LeftLowerLeg", "RightLowerLeg"):
                if r in gs.NO_RIGHT_LEG and name.lower().startswith("right"):
                    continue
                x = s["h"][name]
                P = phase_mean(s, attack(s, x), W, False, 16).mean(1)
                side = np.array([d == "left" for *_, d in W])
                x = turned(x, s["n"], -(P[side].mean() + P[~side].mean()) / 2)
                per.setdefault(name, []).append((quarters(s, split(s, x)[0], W), phase_mean(s, attack(s, x), W, True, 4)))
            x = s["h"]["left foot" if r in gs.NO_RIGHT_LEG else "both feet"]
            need, rate = (phase_mean(s, v, W, True, 16) for v in (needed(s, x), s["course_rate"]))
            slopes.append((need, rate))
            a, b = quarters(s, split(s, x)[0], W)
            for i, (*_, d) in enumerate(W):
                sides[1 if d == "left" else -1].append((a[i, 0], b[i, 0]))
        print(f"{k}  along the ski, Q1, and attack into the turn, Q1 to Q4 in deg:")
        for name, v in per.items():
            print(f"     {name:14s} {sum(q[0][:, 0].sum() for q, _ in v) / sum(q[1][:, 0].sum() for q, _ in v):.3f}   " + " ".join(f"{z:5.1f}" for z in np.degrees(np.concatenate([a for _, a in v]).mean(0))))
        need, rate = (np.concatenate([z[j] for z in slopes]) for j in (0, 1))
        q1, rest = np.nanmedian(need[:, :4], 0), np.nanmedian(need[:, 4:], 0)
        ok = np.isfinite(need[:, 4:])
        c = np.polyfit(rate[:, 4:][ok], need[:, 4:][ok], 1)
        print(f"     N4 turn of heading needed, medians over Q1: {np.degrees(q1).round(0)} deg, over Q2 to Q4: {np.degrees(rest).round(0)} deg; slope against yaw rate after Q1: {1000 * c[0]:.0f} ms")
        for n, z in sides.items():
            z = np.array(z)
            v, e = boot(ratio, z)
            print(f"     N5 {'left ' if n == 1 else 'right'} turns: along the ski, Q1 {v:.3f} +- {e:.3f}")


# ---------------------------------------------------------------- the suit's clock without any force in it

def bob_clock(run, band=(0.8, 4.0)):
    """The same from the skier's bobbing before the first and after the last turn (slower than 8 m/s): height of the antenna against height of the head over the feet. (shift, standard error, correlation)"""
    raw = gs._raw(run)
    s, _ = gs.alignment(run)
    feet = (raw["pos"]["LeftFoot"] + raw["pos"]["RightFoot"]) / 2
    arm = raw["pos"]["Head"] + qrot(raw["att"]["Head"], np.broadcast_to(gs.ANTENNA, feet.shape)) - feet
    ant = raw["maj"] + arm
    bp = lambda x: gs.lowpass(x, band[1]) - gs.lowpass(x, band[0])
    i0, i1 = gs.skiing(gs.derivatives(gs.lowpass(ant, gs.FC_TRACK))[1])
    idx = np.r_[max(0, i0 - 10 * int(FS)):i0, i1:min(len(ant), i1 + 12 * int(FS))]
    a = bp(ant[:, 2])[idx]
    B = np.array([bp(gs._shift(arm[:, 2], s + q * FS / 1000))[idx] for q in gs.SHIFTS])
    scale = (B * a).sum(1) / (B * B).sum(1)
    E = (a - scale[:, None] * B) ** 2
    return gs.least_shift(E), gs.shift_error(E, len(idx) // 360), float(np.sqrt(max(0, 1 - E.sum(1).min() / (a * a).sum())))


def clocks():
    for seed in (0, 1):
        with planted(made_up("plain", "A", noise=0.004, seed=seed)[0]):
            print(f"made up: suit 125 ms late, lean says {gs.alignment('A1')[0] / FS * 1000:.0f}, smooth snow adds %.0f +- %.0f ms" % gs.snow_clock("A1")[:2])
    for r in RUNS:
        m = load(r)[0]
        print(f"{r}: lean {m.meta['pose_lag_ms']:5.0f} ms | smooth snow adds %4.0f +- %2.0f, rms %.3f m | bobbing outside the turns adds %4.0f +- %3.0f, r %.2f" % (*gs.snow_clock(r), *bob_clock(r)), flush=True)


@functools.lru_cache(maxsize=16)
def by_snow_clock(run):
    """The run with gear and with the suit read by the smooth-snow clock."""
    load(run)
    return variant(run, lag=float(gs.snow_clock(run)[0]))


def clocked():
    """Loss by quarter, along the ski, N1 and N2 after both repairs."""
    for k in "ACDEB":
        S = []
        for r in RUNS:
            if r[0] == k:
                m = by_snow_clock(r)
                s = signals(m)
                S.append((s, s["h"]["left foot" if r in gs.NO_RIGHT_LEG else "both feet"], R.real_windows(m)))
        q = [[quarters(s, s["loss"] if c == 3 else split(s, x)[c], W) for s, x, W in S] for c in (3, 0, 1)]
        q = [sum(a.sum(0) for a, _ in z) / sum(b.sum(0) for _, b in z) for z in q]
        print(k, "loss", " ".join(f"{v:.3f}" for v in q[0]), "| along", " ".join(f"{v:.3f}" for v in q[1]), "| across", " ".join(f"{v:.3f}" for v in q[2]))
        show(f"{k} real, gear and smooth-snow clock", pooled(S))


# ---------------------------------------------------------------- N6: one ski of core A at the measured pose and load

def ride_core(skier="A", snow="race", cop=0.0, dt=1 / 416, turns=2, skip=1.0, core="a", nodes=41, edge_gain=1.0, lead=0.0, **options):
    """One ski is carried along the average path of a skier with the average heading and edge of the suit and half the average load. Height and pitch are free, the load acts `cop` metres in front of the boot centre.
    lead: the edge changes that share of a turn later than the suit says. Returns dict of arrays over the last turns: share of the turn, along (force against the ski's own direction / load, friction 0.054 still in it), lat, load, loss."""
    from edgehold.sim.api import SNOWS, SNOWS_SWEEP, Ski, make_core
    from edgehold.sim.guided import GAMMA
    P = profile(skier)
    T = P["T"]
    edges, loads, atts, crs = [], [], [], []
    for r in RUNS:
        if r[0] == skier:
            m, _, W = load(r)
            s = signals(R.with_gear(m))
            legs = [0] if r in gs.NO_RIGHT_LEG else [0, 1]
            edges.append(phase_mean(s, -m.edge[:, legs].mean(1), W, True, 33)), loads.append(phase_mean(s, s["load"], W, False, 33))
            atts.append(phase_mean(s, attack(s, s["h"]["left foot" if len(legs) == 1 else "both feet"]), W, True, 33)), crs.append(phase_mean(s, s["course_rate"], W, True, 33))
    g = (np.arange(33) + 0.5) / 33
    mean = {k: np.concatenate(v).mean(0) for k, v in dict(edge=edges, load=loads, att=atts, turn=crs).items()}
    fs = 2000
    t = np.arange(int((turns + 0.5) * T * fs)) / fs
    ph = t / T + 0.5  # begins in the middle of a turn, on edge
    sg = np.where(np.floor(ph) % 2 == 0, 1.0, -1.0)

    def signal(k, signed, shift=0.0):
        q = ph - shift
        d = np.where(np.floor(q) % 2 == 0, 1.0, -1.0)
        ends = (mean[k][0] - mean[k][-1]) / 2 if signed else (mean[k][0] + mean[k][-1]) / 2  # value on both sides of the switch
        y = np.interp(q % 1.0, np.r_[0, g, 1], np.r_[ends, mean[k], -ends if signed else ends])
        return gs.lowpass(y * (d if signed else 1), 6.0, fs)
    course = np.cumsum(signal("turn", True)) / fs
    course -= course.mean()
    att, edge, mass = signal("att", True), -edge_gain * signal("edge", True, lead), P["kg"] + 12.4
    push = signal("load", False) * mass * G / 2  # whole snow force on one ski
    lat_share = np.sin(np.arctan(np.abs(np.tan(np.clip(edge, -1.2, 1.2))) * 0.9))
    down = push * np.sqrt(1 - lat_share ** 2)  # its part along the snow normal: the load is taken to lean a little less than the edge
    V = P["speed"].mean()
    vel = V * np.stack([np.cos(course), np.sin(course)], -1)
    pos = np.cumsum(vel, 0) / fs
    from scipy.interpolate import make_interp_spline
    path, head, roll, press = (make_interp_spline(t, y, k=3) for y in (pos, course + att, edge, down))
    ski = Ski()
    c = make_core(core, ski, {**SNOWS, **SNOWS_SWEEP}[snow], nodes=nodes, **options)
    me, I = 4.0, 0.35  # boot, foot and binding, kg, and their pitching inertia, kg m2

    def sole(tt, h, u, a, th, om, al):
        """World pose, velocity and acceleration of the sole for the free height h and pitch th (positive: tip down)."""
        def q_at(x, dth):
            return qmul(qaxis(Z, float(head(x))), qmul(qaxis(Y, th + dth), qaxis(X, float(roll(x)))))
        e = 1e-4
        q0, qp, qm = q_at(tt, 0), q_at(tt + e, om * e + al * e * e / 2), q_at(tt - e, -om * e + al * e * e / 2)
        conj = q0 * np.array([1, -1, -1, -1])
        dq = lambda a: 2 * qmul(a, conj)[1:]
        w, dw = dq((qp - qm) / (2 * e)), dq((qp - 2 * q0 + qm) / e ** 2)
        xy, v, acc = path(tt), path(tt, 1), path(tt, 2)
        return np.r_[xy, h], q0, np.r_[v, u], w, np.r_[acc, a], dw

    y, z = np.array([0.034 * abs(np.sin(float(roll(0)))) - 0.002, 0.0]), np.zeros(2)  # height, pitch and their rates; begins with the edge just in the snow
    a = np.zeros(2)
    M = np.array([me, I])
    rows = []

    def stage(t1, step, yb, zb, k):
        nonlocal a
        yl = np.array([-np.sin(float(head(t1))), np.cos(float(head(t1))), 0])  # pitch axis
        x = np.array([np.cos(float(head(t1))), np.sin(float(head(t1))), 0])
        for it in range(60):
            z1 = zb + k * a
            y1 = yb + k * z1
            r = c.trial(*sole(t1, y1[0], z1[0], a[0], y1[1], z1[1], a[1]), step)
            N = float(press(t1))
            res = M * a - np.array([r.force[2] - N, r.moment @ yl + cop * N])
            J = k * k * r.J_pose + k * r.J_vel + r.J_acc
            j = np.array([[J[2, 2], J[2, 3:] @ yl], [yl @ J[3:, 2], yl @ J[3:, 3:] @ yl]])
            da = np.linalg.solve(np.diag(M) - j, -res)
            f = min(1.0, 0.004 / max(1e-12, k * k * abs(da[0])), 0.02 / max(1e-12, k * k * abs(da[1])))
            a = a + f * da
            if f == 1.0 and (np.abs(res) < (0.5, 0.05)).all():
                break
        c.commit()
        return y1, z1, r, x, yl, it

    tt = 0.0
    for i in range(int((t[-1] - 0.05) / dt)):
        a0 = a.copy()
        k = GAMMA * dt / 2
        yg, zg, *_ = stage(tt + GAMMA * dt, GAMMA * dt, y + k * z, z + k * a0, k)
        w1, w0 = 1 / (GAMMA * (2 - GAMMA)), (1 - GAMMA) ** 2 / (GAMMA * (2 - GAMMA))
        tt += dt
        y, z, r, x, yl, it = stage(tt, (1 - GAMMA) * dt, w1 * yg - w0 * y, w1 * zg - w0 * z, (1 - GAMMA) / (2 - GAMMA) * dt)
        F = r.snow_force
        v = np.r_[path(tt, 1), 0]
        rows.append((tt / T + 0.5, -F @ x, F @ yl, np.linalg.norm(F), -F @ v / V, y[0], y[1], it))
    rows = np.array(rows)
    keep = rows[:, 0] > skip
    return dict(zip(("ph", "along", "side", "load", "loss", "height", "pitch", "rounds"), rows[keep].T)) | dict(att=np.interp(rows[keep, 0], ph, np.abs(att)), edge=np.interp(rows[keep, 0], ph, edge))


def by_phase(d, k, bins=16):
    i = ((d["ph"] % 1.0) * bins).astype(int)
    return np.array([d[k][i == j].sum() / d["load"][i == j].sum() if k != "load" else d[k][i == j].mean() for j in range(bins)])


def pivot(skiers="AC"):
    print("share of turn                              " + " ".join(f"{(i + .5) / 16:6.2f}" for i in range(16)) + "   Q1 along  Q1 loss")
    for k in skiers:
        for name, o in {"race": {}, "race, load 0.1 m ahead": dict(cop=0.1), "race, load 0.1 m behind": dict(cop=-0.1), "race, edge change 5 % of a turn late": dict(lead=0.05), "recreational": dict(snow="recreational"), "race, half the step": dict(dt=1 / 832)}.items():
            d = ride_core(k, **o)
            q = d["ph"] % 1 < 0.25
            print(f"{k} {name:38s}  " + " ".join(f"{v:6.3f}" for v in by_phase(d, "along")) + f"   {d['along'][q].sum() / d['load'][q].sum():.3f}     {d['loss'][q].sum() / d['load'][q].sum():.3f}   rounds {d['rounds'].max():.0f}", flush=True)
            if not o:
                print("     side / load                          " + " ".join(f"{abs(v):6.2f}" for v in by_phase(d | dict(side=np.abs(d["side"])), "side")))
                print("     load, N                              " + " ".join(f"{v:6.0f}" for v in by_phase(d, "load")))


if __name__ == "__main__":
    globals()[{"split": "table"}.get(sys.argv[1], sys.argv[1])]()
