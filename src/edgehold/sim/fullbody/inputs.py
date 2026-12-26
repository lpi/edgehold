"""What the simulated skier is told about a real run: slope, body mass, start state and body pose (from edgehold.data.gs). Skiers D and E stay behind its lock.

The controller is told, all the way through the run: heading and edge of both boots, the vector from each ankle to the body's mass centre, and the pelvis attitude.
From the satellite track it gets the slope and the state at the first instant. The rest of the track reaches it INDIRECTLY: edgehold.data.gs fits the suit's clock, its
north and three angles per foot to the whole track of each run (r-circular, finding 5), and the measured heading follows the real course closely (r = 0.96 to 0.99).
So the timing of the turns, and much of whether a turn is finished, is given and not predicted. Speed, path, load, slip and falls are results."""
from dataclasses import dataclass, field

import numpy as np

from ...data import gs
from ...frames import X, Y, qconj, qmul, qnormalise, qrot, slope_quat
from ..api import Terrain

# Male segments of de Leva 1996 (J. Biomech. 29:1223, doi 10.1016/0021-9290(95)00178-6), read from the copy in github.com/BMClab/BMC, data/BSPmale_ZdeLeva.txt;
# the paper itself could not be opened, so its page is not checked. Mass / body mass, start and end joint, mass centre as a share of the way from start to end.
LIMB = {"UpperArm": (.0271, "ForeArm", .5772), "ForeArm": (.0162, "Hand", .4574), "UpperLeg": (.1416, "LowerLeg", .4095), "LowerLeg": (.0433, "Foot", .4395)}
TRUNK, HEAD, HAND, FOOT = (.4346, .431), .0694, .0061, .0137  # trunk: from mid-shoulder to mid-hip


@dataclass
class Targets:
    """Sampled at 240 Hz in the frame of a plane slope: x down the fall line, y left, z normal. Boot 0 left, 1 right."""
    run: str
    mass: float
    height: float
    t: np.ndarray
    heading: np.ndarray  # (T,2)
    edge: np.ndarray  # (T,2)
    d: np.ndarray  # (T,2,3) ankle -> mass centre of the body without its feet
    q_trunk: np.ndarray  # (T,4) plane frame from pelvis
    lever: np.ndarray  # (T,2) distance of the knee from the line hip-ankle, m: turns leg force into knee torque
    lift: np.ndarray  # (T,) second derivative of the body's height over the feet, m/s2
    terrain: Terrain
    origin: np.ndarray  # world point where the plane passes
    p0: np.ndarray  # start: ankles' midpoint, world
    v0: np.ndarray  # start: velocity of the body's mass centre, world
    meta: dict = field(default_factory=dict)
    course: np.ndarray = None  # (T,) direction of travel in the skier's plan, rad; None = no plan
    share: np.ndarray = None  # (T,) planned share of the load on the left ski
    d1: dict = field(default_factory=dict)  # first derivatives of heading, edge, d, q_trunk (as angular velocity, plane frame)

    def __post_init__(self):
        self.derive()

    def derive(self):
        dt = self.t[1] - self.t[0]
        g = lambda x: np.gradient(x, dt, axis=0)
        w = 2 * qmul(g(self.q_trunk), qconj(self.q_trunk))[:, 1:]
        self.d1 = dict(heading=g(self.heading), edge=g(self.edge), d=g(self.d), w=w)


def body_com(ps):
    """Mass centre of head, trunk, arms, thighs and shanks. Feet are separate bodies in the model."""
    at = {k: ps["pos"][:, i] for i, k in enumerate(ps["names"])}
    mid = lambda k: (at["Left" + k] + at["Right" + k]) / 2
    c = TRUNK[0] * (mid("UpperArm") + TRUNK[1] * (mid("UpperLeg") - mid("UpperArm")))
    c = c + HEAD * (at["Neck"] + 0.12 * gs.unit(at["Head"] - at["Neck"]))  # half of the 0.24 m from C7 to the crown
    m = TRUNK[0] + HEAD
    for side in ("Left", "Right"):
        for k, (w, end, f) in LIMB.items():
            c, m = c + w * (at[side + k] + f * (at[side + end] - at[side + k])), m + w
        c, m = c + HAND * (at[side + "Hand"] + 0.07 * gs.unit(at[side + "Hand"] - at[side + "ForeArm"])), m + HAND  # 0.36 of a hand of 0.19 m
    return c / m


_cache = {}


def _load(run):
    if run not in _cache:
        m, ps = gs.load_run(run), gs.pose(run)
        n = min(len(m.t), len(ps["t"]))
        _cache[run] = m, ps, body_com(ps)[:n], n
    return _cache[run]


def _fore_gap(run):
    """How much further forward of the left ankle than of the right one the body sits on average, along the skis, m."""
    m, ps, com, n = _load(run)
    i, j = (int(x / (m.t[1] - m.t[0])) for x in m.meta["skiing"])
    fore = [((com[i:j] - ps["pos"][i:j, ps["names"].index(side + "Foot")]) * qrot(m.q[i:j, b], np.broadcast_to(X, (j - i, 3)))).sum(1).mean() for b, side in enumerate(("Left", "Right"))]
    return fore[0] - fore[1]


def targets(run, t0, t1, cut=6.0, shift=0.0, yaw=0.0, edge_offset=(0.0, 0.0), heading_offset=(0.0, 0.0), edge_gain=1.0, lean_from_edge=0.0, share=0.7, tilt=1.0):
    """Targets from t0 to t1 (s, clock of the gs Motion). Error studies: shift = suit read that many seconds later, yaw = whole suit turned (rad), and per-leg offsets (rad).
    lean_from_edge: 0 keeps the suit's foot-to-body line; 1 turns it about the skis until its sideways lean equals what a sliding edge carries: boot edge
    (load-weighted) plus `tilt` times the force tilt of cutting. The suit's own line leans 5 to 7 degrees less than the force the real path needs at mid-turn."""
    m, ps, com, n = _load(run)
    ter, o = gs.terrain(m, t0, t1)
    ter = Terrain(slope=ter.slope)
    dt = m.t[1] - m.t[0]
    pad = 120
    i0, i1 = int(round(t0 / dt)), int(round(t1 / dt))
    k = np.clip(np.arange(i0 - pad, i1 + pad) + int(round(shift / dt)), 0, n - 1)
    turn = lambda q: qmul(np.array([np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)]), q)
    # the snow falls along world x only; the local slope is that of the smooth surface, so edge and heading are measured on the snow really skied
    slope = np.arctan2(m.n[k, 0, 0], m.n[k, 0, 2])
    from scipy.ndimage import gaussian_filter1d
    q_loc = qconj(slope_quat(gaussian_filter1d(slope, 240)))
    low = lambda x: gs.lowpass(x, cut)
    H, E, D = [], [], []
    for i in range(2):
        q = qmul(q_loc, turn(m.q[k, i]))
        x, y = qrot(q, np.broadcast_to(X, (len(k), 3))), qrot(q, np.broadcast_to(Y, (len(k), 3)))
        H.append(low(np.unwrap(np.arctan2(x[:, 1], x[:, 0]))) + heading_offset[i])
        E.append(low(edge_gain * np.arcsin(np.clip(y[:, 2], -1, 1))) + edge_offset[i])
        side = ("Left", "Right")[i]
        ank = ps["pos"][k, ps["names"].index(side + "Foot")]
        D.append(low(qrot(q_loc, qrot(np.array([np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)]), com[k] - ank))))
    if lean_from_edge:
        w = 0.5 - (share - 0.5) * np.tanh((D[0][:, 1] + D[1][:, 1]) / 0.3)
        hm = w * H[0] + (1 - w) * H[1]
        yl = np.stack([-np.sin(hm), np.cos(hm)], -1)
        side = [(d[:, :2] * yl).sum(1) for d in D]
        lean = -np.arctan2(w * side[0] + (1 - w) * side[1], w * D[0][:, 2] + (1 - w) * D[1][:, 2])
        e = w * E[0] + (1 - w) * E[1]
        carry = e + tilt * np.tanh(e / 0.15) * np.interp(np.abs(e), np.radians([0.0, 15, 45, 63]), np.radians([3.0, 9, 6, 3]))
        turn_by = low(lean_from_edge * (carry - lean))
        axis = np.stack([np.cos(hm), np.sin(hm), 0 * hm], -1)
        tilt = np.concatenate([np.cos(turn_by / 2)[:, None], np.sin(turn_by / 2)[:, None] * axis], 1)
        D = [qrot(tilt, d) for d in D]
    qp = ps["quat"][k, ps["names"].index("Pelvis")]
    qp = qnormalise(low(qmul(q_loc, turn(qp))))
    # Left and right turns alternate, so over a run neither foot may lead on average; the suit has one foot up to 0.2 m ahead (C1)
    gap = _fore_gap(run)
    for d, h, s in zip(D, H, (-0.5, 0.5)):
        d[:, :2] += s * gap * np.stack([np.cos(h), np.sin(h)], -1)
    lever = []
    for side in ("Left", "Right"):
        hip, knee, ank = (ps["pos"][k, ps["names"].index(side + j)] for j in ("UpperLeg", "LowerLeg", "Foot"))
        u = gs.unit(ank - hip)
        r = knee - hip
        lever.append(low(np.linalg.norm(r - (r * u).sum(1, keepdims=True) * u, axis=1)))
    height = [gs.lowpass(d[:, 2], 2.5) for d in D]  # the body's height carries the load: quick changes of it in the suit are not followed
    for d, h in zip(D, height):
        d[:, 2] = h
    lift = np.gradient(np.gradient((height[0] + height[1]) / 2, dt), dt)
    c = slice(pad, len(k) - pad)
    v = np.gradient(m.com, dt, axis=0)
    st = lambda z: np.stack(z, 1)[c]
    return Targets(run, m.meta["mass_kg"], m.meta["height_m"], np.arange(i1 - i0) * dt, st(H), st(E), st(D), qp[c], np.maximum(0.03, st(lever)), lift[c], ter, o,
                   m.p[i0].mean(0), v[i0], dict(t0=i0 * dt, t1=i1 * dt, run=run))
