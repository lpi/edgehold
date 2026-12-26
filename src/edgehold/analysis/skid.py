"""Did the skis carve, skid or run in a wedge? One answer per turn, with a confidence, from boot sensors. Research only: see docs/streams/b1-skid.md.

Idea. A carving ski travels along its own long axis. A skidding ski is turned into the turn by some angle, the slip angle, and that angle changes sign
with the direction of the turn. So, in a window of about three turns and for each boot by itself:

  1. turn the accelerometer readings into one fixed frame with the gyro and add them up: that is velocity, apart from the start velocity and gravity;
  2. find the start velocity, gravity and one slip angle per turn that together make the ski stay on the snow and move along its axis, slip apart;
  3. small errors of the sensor are unknowns too, each with an honest size, so that they widen the error of the answer.

No roll zero, sidecut or vibration is needed. Comparing the two boots' velocity changes gives the angle between the skis, again without a zero.
What moves the answer: forward bend of the cuff that grows with load reads as slip out of the turn, about bend x sin(edge), so slip reads 3 to 6 degrees too
low; an error of the long axis does the same. What it cannot see at all: a cuff that twists about the leg in step with edge.
On real labelled turns (one calf, 10 Hz) it missed its goal: AUC 0.73 on data it had not seen. Do not show it to a skier.

Needs a gyro. It never reports a fault: a skidded turn can be exactly what the skier wanted.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .align import pieces, to_host

G = 9.81
CLASSES = ("carved", "mixed", "skidded", "wedge", "unknown")

# Limits of the classes, degrees. Set on drawn runs only (docs/streams/b1-skid.md), then left alone.
CARVE_MAX, SKID_MIN = 4.0, 8.0  # slip angle of the skis as READ, mean over the middle half of the turn. Cuff bend makes it read 4 to 6 too low
WEDGE_MIN = 18.0  # angle between the skis, tips together, mean over the turn. Parallel skis read up to 12 on real boots and -15 on real skis
SD_MAX, WEDGE_SD_MAX = 10.0, 6.0  # above this the evidence is too thin to say anything
CONF_MIN = 0.7  # a class needs at least this much of the probability
MIN_SPEED, MIN_HEADING = 2.5, 15.0  # m/s; degrees of heading change in the turn

# One-sigma sizes of what the sensor may get wrong. Assumed, from the grades and docs/background.md.
PRIOR = dict(acc_bias=0.3, gyro_bias=np.radians(0.15), gyro_gain=0.03, axis_yaw=np.radians(8), height=0.10, slip=np.radians(40), skew=np.radians(12), flat=np.radians(8), fine=np.radians(10),
             wander=1.0, gap_v=2.0, gap_att=np.radians(4))
SENSOR_HEIGHT = 0.39  # m above the running surface, assumed
SIGMA_SIDE, SIGMA_UP, SIGMA_GNSS = 0.6, 0.5, 0.7  # m/s: real skis do not follow the simple slip shape; terrain rolls; phone speed
CORR_S = 1.0  # s: errors closer together than this are not independent evidence
MAX_BRIDGE = 0.5  # s: a longer gap ends the window. A shorter one is crossed with unknown velocity and attitude steps, never by trusting made-up data
ROW_HZ = 20.0
THIN_HZ = 50.0
FINE_S = 0.4  # s between the knots of the finer slip curve
MIN_TURNS = 5  # for a statement about a run
SIN_EDGE = 0.6  # sine of a usual edge angle, for the effect of a wrong long axis
RUN_SD = 3.0  # degrees that do not average out over a run: mounting, cuff twist, clock
WANDER_S = 1.0  # s between the knots of a slow, unknown force error
NEIGHBOURS = 1  # turns before and after that help to find gravity and the start velocity


@dataclass
class SkidTurn:
    cls: str  # one of CLASSES
    confidence: float  # 0 to 1; 0 for unknown
    index: float = float("nan")  # share of the speed that goes sideways across the skis: 0 clean, about 0.35 for a 20 degree skid
    index_sd: float = float("nan")
    reason: str = ""  # why it is unknown, in words a skier understands
    signals: dict = field(default_factory=dict)  # numbers behind it, degrees in names ending in _deg


def _qmul(a, b):
    aw, ax, ay, az = np.moveaxis(a, -1, 0)
    bw, bx, by, bz = np.moveaxis(b, -1, 0)
    return np.stack([aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw], -1)


def _attitude(gyro, dt):
    """Rotation matrices from the first sample to every sample: columns are the sensor axes seen in the frame of sample 0."""
    r = (gyro[1:] + gyro[:-1]) / 2 * dt[:, None]
    a = np.linalg.norm(r, axis=1, keepdims=True)
    q = np.vstack([[1.0, 0, 0, 0], np.hstack([np.cos(a / 2), 0.5 * np.sinc(a / (2 * np.pi)) * r])])
    s = 1
    while s < len(q):  # running product, doubling the reach each time
        q[s:] = _qmul(q[:-s], q[s:])
        s *= 2
    w, x, y, z = (q / np.linalg.norm(q, axis=1, keepdims=True)).T
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y), 2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                     2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1).reshape(-1, 3, 3)


def _cum(y, dt):
    return np.concatenate([np.zeros((1,) + y.shape[1:]), np.cumsum((y[1:] + y[:-1]) / 2 * dt.reshape((-1,) + (1,) * (y.ndim - 1)), 0)])


def _unit(v):
    return v / np.linalg.norm(v)


def host_time(stream, clocks):
    """Sample times on the host clock, NaN where a clock could not be tied."""
    return to_host(clocks, stream)[0]


def _yaw_switches(tr, head, turns):
    """When the skis start and stop swinging into each turn: the extremes of heading between the middles of neighbouring turns. In a skidded turn this comes
    0.6 to 1 s before the boot tips over (b1-turns, #406), and the slip goes with the swing."""
    mid = np.array([(a + b) / 2 for a, b, _ in turns])
    lo, hi = np.r_[max(tr[0], turns[0][0] - 1.2), mid], np.r_[mid, min(tr[-1], turns[-1][1] + 0.3)]
    at = []
    for i, (a, b) in enumerate(zip(lo, hi)):
        s = turns[i][2] if i < len(turns) else -turns[-1][2]
        k = np.flatnonzero((tr >= a) & (tr <= b))
        at.append(tr[k[np.argmin(s * head[k])]] if len(k) else (a + b) / 2)
    out = []
    for i, (a, b, s) in enumerate(turns):
        linked = i + 1 < len(turns) and turns[i + 1][2] == -s
        end = at[i + 1] if linked or i + 1 == len(turns) else b
        out.append((at[i], end, s) if end - at[i] > 0.3 else (a, b, s))
    return out


def _window(t, seg, t0, t1, want0, want1):
    """Indices of the longest stretch around [t0, t1], at most [want0, want1], in which every gap is short. None if the turn itself has a long gap."""
    k = np.flatnonzero((t >= want0) & (t <= want1))
    if len(k) < 8 or not np.any((t[k] > t0) & (t[k] < t1)):
        return None
    gap = np.flatnonzero(np.diff(t[k]) > MAX_BRIDGE)
    lo, hi = np.r_[0, gap + 1], np.r_[gap, len(k) - 1]
    for a, b in zip(lo, hi):
        if t[k[a]] <= t0 + 0.15 and t[k[b]] >= t1 - 0.15:
            return k[a:b + 1]
    return None


def _cross(a, b):
    """np.cross for last axis 3, several times faster on small arrays."""
    ax, ay, az, bx, by, bz = a[..., 0], a[..., 1], a[..., 2], b[..., 0], b[..., 1], b[..., 2]
    return np.stack([ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx], -1)


def fit_window(t, acc, gyro, seg, axis, turns, speed=None, focus=0):
    """One boot, one window. turns: list of (t0, t1, sign), sign +1 for a left turn. speed: (times, m/s) or None. focus: the turn that is asked about; it gets a finer slip
    curve, so that a tail that lets go late shows. Returns the slip of that turn and the path of the ski.

    Every unknown is a column of a linear least squares problem. The slip columns need the forward speed, so each fit is solved four times."""
    dt = np.diff(t)
    R = _attitude(gyro, dt)
    f = np.einsum("tij,tj->ti", R, acc)
    rate = np.einsum("tij,tj->ti", R, gyro)
    k_s = acc.mean(0) - (acc.mean(0) @ axis) * axis  # up the leg, roughly: the way the load points on average, square to the ski
    lever = _cross(rate, R @ _unit(k_s))  # sensor speed over ski speed, per metre of height
    S = _cum(f, dt) - SENSOR_HEIGHT * lever
    gain = _cum(rate, dt)
    up = _unit(f.mean(0))
    gaps = t[np.flatnonzero(np.diff(seg))]
    thin = np.arange(0, len(t), max(1, int(1 / THIN_HZ / np.median(dt))))  # the sums above used every sample; the error columns are smooth
    t, R, f, S, gain, lever = t[thin], R[thin], f[thin], S[thin], gain[thin], lever[thin]
    dt, tau, x = np.diff(t), t - t[0], R @ axis

    m = _unit(x.mean(0))
    n_prior = _unit(up - (up @ m) * m)
    M = (x.T @ x) / len(x) / 0.05**2 + (np.eye(3) - np.outer(n_prior, n_prior)) / 0.12**2
    n = np.linalg.eigh(M)[1][:, 0]
    n *= np.sign(n @ up)
    side = _cross(n, x)  # to the left of the ski, in the snow
    rows = np.unique(np.searchsorted(t, np.arange(t[0], t[-1], 1 / ROW_HZ)).clip(0, len(t) - 1))
    tr, xr, lr = t[rows], x[rows], side[rows]

    # Unknowns that change the velocity: (T, unknowns, 3) and one-sigma sizes
    eye = np.broadcast_to(np.eye(3), (len(tr), 3, 3))
    knots = np.arange(0, tau[-1] + WANDER_S, WANDER_S)  # slow errors of the measured force that no other column explains
    bump = _cum(np.maximum(0, 1 - np.abs(tau[:, None] - knots) / WANDER_S), dt)[rows]
    after = (tr[:, None] > gaps).astype(float)
    dv = [eye, tau[rows, None, None] * eye, _cum(R, dt)[rows].transpose(0, 2, 1), -lever[rows, None]]  # start velocity, gravity, accelerometer bias, height
    dv += [(w[:, :, None, None] * np.eye(3)).reshape(len(tr), -1, 3) for w in (bump, after)]
    sig = [30.0] * 3 + [2.0] * 3 + [PRIOR["acc_bias"]] * 3 + [PRIOR["height"]] + [PRIOR["wander"]] * 3 * len(knots) + [PRIOR["gap_v"]] * 3 * len(gaps)
    # Unknowns that turn the frame: gyro bias, gyro gain, attitude lost in a gap
    phi = [_cum(R, dt).transpose(0, 2, 1), gain[:, None], ((t[:, None] > gaps)[:, :, None, None] * np.eye(3)).reshape(len(t), -1, 3)]
    phi = np.concatenate(phi, 1)
    sig += [PRIOR["gyro_bias"]] * 3 + [PRIOR["gyro_gain"]] + [PRIOR["gap_att"]] * 3 * len(gaps)
    turned = _cross(phi[rows], xr[:, None])
    D = np.concatenate(dv + [_cum(_cross(phi, f[:, None]), dt)[rows]], 1)
    plain = D.shape[1] - phi.shape[1]

    base = S[rows] - G * up * tau[rows, None]
    e1 = _unit(m - (m @ n) * n)
    t0, t1, s0 = turns[focus]
    first, nt = D.shape[1] + 1, len(turns)
    fine = np.arange(t0, t1 + 0.6 * FINE_S, FINE_S)
    sig = np.array(sig + [PRIOR["axis_yaw"]] + [PRIOR["slip"]] * nt + [PRIOR["skew"]] * nt + [PRIOR["flat"]] * nt + [PRIOR["fine"]] * len(fine))

    def slip_shapes(turns):
        """Columns: axis yaw; per turn slip, early against late, flat or peaked; finer curve of the turn in focus."""
        a, b, s = np.array(turns).T
        u = np.clip((tr[:, None] - a) / (b - a), 0, 1)
        return np.concatenate([np.ones((len(tr), 1))] + [s * np.sin(k * np.pi * u) for k in (1, 2, 3)] + [s0 * np.maximum(0, 1 - np.abs(tr[:, None] - fine) / FINE_S)], 1)

    swing = _yaw_switches(tr, np.arctan2(xr @ np.cross(n, e1), xr @ e1), turns)
    vg = np.full(len(tr), np.nan)
    if speed is not None and len(speed[0]):
        near = np.abs(speed[0][:, None] - tr).min(0) < 1.2
        vg[near] = np.interp(tr[near], speed[0], speed[1])
    ok = np.isfinite(vg)
    v = np.where(ok, vg, np.nanmean(vg) if ok.any() else 10.0)[:, None] * xr

    w_row = np.sqrt(1 / ROW_HZ / CORR_S)
    w_gnss = np.where(ok, np.sqrt(CORR_S) / SIGMA_GNSS, 0) * w_row
    T, nd = len(tr), D.shape[1]
    A = np.zeros((3 * T + 1 + len(sig), len(sig)))
    A[T:2 * T, :nd] = D @ n * (w_row / SIGMA_UP)
    A[3 * T, 3:6] = -up / 0.15  # gravity keeps its size
    A[3 * T + 1:] = np.diag(1 / sig)
    side_d, along_d = np.einsum("tkj,tj->tk", D, lr), np.einsum("tkj,tj->tk", D, xr)
    y = np.zeros(len(A))
    y[:T], y[T:2 * T] = -(base * lr).sum(1) * w_row / SIGMA_SIDE, -base @ n * w_row / SIGMA_UP
    y[2 * T:3 * T] = -((base * xr).sum(1) - np.where(ok, vg, 0)) * w_gnss
    v0 = v

    def solve(when):
        shape, v = slip_shapes(when), v0
        for _ in range(4):
            V = np.clip((v * xr).sum(1), 1.0, 45.0)
            lat, along = side_d.copy(), along_d.copy()
            lat[:, plain:] += np.einsum("tkj,tj->tk", turned, _cross(v, np.broadcast_to(n, v.shape)))  # v . (n x d) = d . (v x n)
            along[:, plain:] += np.einsum("tkj,tj->tk", turned, v)
            A[:T, :nd], A[:T, first - 1:] = lat * (w_row / SIGMA_SIDE), shape * V[:, None] * (w_row / SIGMA_SIDE)
            A[2 * T:3 * T, :nd] = along * w_gnss[:, None]
            B = A * sig
            P = np.linalg.inv(B.T @ B)
            z = P @ (B.T @ y)
            c = z * sig
            v = base + np.einsum("tkj,k->tj", D, c[:nd])
        rest = y - B @ z
        chi = np.sqrt(np.mean(rest[:T]**2) / w_row**2)  # sideways misfit in units of SIGMA_SIDE
        return dict(cost=float((rest**2).sum()), H=shape[:, 1:] * s0, c=c, C=P * np.outer(sig, sig) * max(1.0, chi)**2, chi=chi, V=V, v=v)

    main = solve(swing)
    # A tail that lets go also moves the end of the swing. So how slip GROWS is read with the timing, swing or change of edge, that explains the data better.
    moved = max(abs(p[0] - q[0]) + abs(p[1] - q[1]) for p, q in zip(swing, turns)) > 0.1
    late = min([main] + ([solve(turns)] if moved else []), key=lambda r: r["cost"])
    ya, yb, _ = swing[focus]
    half = (t0 + t1) / 2

    def of(r, *spans):
        masks = [(tr >= p) & (tr <= q) for p, q in spans]
        if not all(mask.any() for mask in masks):
            return np.nan, np.nan
        w = [r["H"][mask].mean(0) for mask in masks]
        w = w[0] if len(w) == 1 else w[0] - w[1]
        return float(r["c"][first:] @ w), float(np.sqrt(w @ r["C"][first:, first:] @ w))

    slip, sd = of(main, ((3 * ya + yb) / 4, (ya + 3 * yb) / 4))
    growth, growth_sd = of(late, (half, t1), (t0, half))
    return dict(slip=slip, sd=sd, growth=growth, growth_sd=growth_sd, curve=late["H"] @ late["c"][first:], V=main["V"], t=tr, v=main["v"], x=xr, n=n, up=-_unit(-G * up + main["c"][3:6]),
                chi=main["chi"], S=S[rows], yaw=float(main["c"][first - 1]))


def _level(vec, up, ref):
    """Horizontal part of vectors as complex numbers, for a frame with this up and a reference direction."""
    e = _unit(ref - (ref @ up) * up)
    return vec @ e + 1j * (vec @ np.cross(up, e))


def toe_in(a, b):
    """Angle between the skis over time, positive with the tips together, from two fitted windows (left, right) on the same clock. Radians, and its error.
    Both feet have the same velocity changes, so turning one boot's into the other's gives the unknown angle between the two boots' frames."""
    t = a["t"][(a["t"] >= b["t"][0]) & (a["t"] <= b["t"][-1])]
    if len(t) < 2 * ROW_HZ:
        return None
    z, h = [], []
    for w in (a, b):
        ref = w["x"].mean(0)
        s, d = _level(w["S"], w["up"], ref), _level(w["x"], w["up"], ref)
        s = np.interp(t, w["t"], s.real) + 1j * np.interp(t, w["t"], s.imag)
        B = np.stack([np.ones(len(t)), t - t.mean()], 1)
        z.append(s - B @ np.linalg.lstsq(B.astype(complex), s, rcond=None)[0])
        h.append(np.interp(t, w["t"], np.unwrap(np.angle(d))))
    c = np.vdot(z[0], z[1])
    turn = np.angle(c)
    left = z[1] - z[0] * np.exp(1j * turn)
    size = np.sqrt((abs(z[0])**2).mean())
    neff = max(1.0, (t[-1] - t[0]) / 1.0)
    sd = np.sqrt((abs(left)**2).mean() / 2 / neff + 0.05**2) / max(size, 1e-6)
    d = h[1] - turn - h[0]
    return t, d - 2 * np.pi * np.round(d.mean() / (2 * np.pi)), float(np.hypot(sd, np.radians(2)))


def _phi(x):
    """Normal distribution function, good to 1e-7 (Abramowitz and Stegun 26.2.17)."""
    a = abs(x)
    k = 1 / (1 + 0.2316419 * a)
    q = np.exp(-a * a / 2) / 2.5066282746 * k * (0.319381530 + k * (-0.356563782 + k * (1.781477937 + k * (-1.821255978 + k * 1.330274429))))
    return 1 - q if x >= 0 else q


def classify(slip_deg, sd_deg, toe_deg=np.nan, toe_sd_deg=np.nan):
    """The whole rule. Skis far enough apart in angle: wedge. Otherwise the slip angle decides. Returns class, confidence and reason."""
    p_wedge = 0.0
    if np.isfinite(toe_deg) and toe_sd_deg <= WEDGE_SD_MAX:
        p_wedge = _phi((toe_deg - WEDGE_MIN) / toe_sd_deg)
    if p_wedge >= CONF_MIN:
        return "wedge", p_wedge, ""
    if not np.isfinite(slip_deg) or sd_deg > max(SD_MAX, slip_deg / 3) or slip_deg < -2 * sd_deg:  # a ski cannot be turned out of its turn: far below zero means a bad fit
        return "unknown", 0.0, "The sensors could not tell in this turn"
    a, b = _phi((CARVE_MAX - slip_deg) / sd_deg), _phi((slip_deg - SKID_MIN) / sd_deg)
    p = {"carved": a, "skidded": b, "mixed": 1 - a - b}
    cls = max(p, key=p.get)
    conf = p[cls] * (1 - p_wedge)
    if conf < CONF_MIN:
        return "unknown", 0.0, "This turn was too close to call"
    return cls, conf, ""


def run_level(turns):
    """One SkidTurn for a whole run, from the list skid() returned. Single turns scatter by 10 to 20 degrees on real data at 10 Hz, runs by about 5,
    so this is the number to trust. The class says what most of the run was like; it is not a count of turns."""
    ok = [r.signals for r in turns if np.isfinite(r.signals.get("slip_deg", np.nan)) and r.signals["speed_mps"] >= MIN_SPEED]
    if len(ok) < MIN_TURNS:
        return SkidTurn("unknown", 0.0, reason="Too few turns to tell")
    s, e, axis = (np.array([x[k] for x in ok]) for k in ("slip_deg", "slip_sd_deg", "slip_axis_sd_deg"))
    e = np.sqrt(np.maximum(e**2 - axis**2, 1.0))
    w = 1 / (e**2 + 5.0**2)  # turns really differ, by about 5 degrees
    slip = float((w * s).sum() / w.sum())
    spread = np.sqrt((w * (s - slip)**2).sum() / w.sum())
    sd = float(np.hypot(max(np.sqrt(1 / w.sum()), spread / np.sqrt(len(ok))), np.hypot(RUN_SD, np.median(axis))))
    t = [(x["toe_in_deg"], x["toe_in_sd_deg"]) for x in ok if "toe_in_deg" in x]
    toe, toe_sd = (float(np.median([a for a, _ in t])), float(np.hypot(np.median([b for _, b in t]) / np.sqrt(len(t)), RUN_SD))) if len(t) >= MIN_TURNS else (np.nan, np.nan)
    cls, conf, why = classify(slip, sd, toe, toe_sd)
    r = np.radians(slip)
    return SkidTurn(cls, float(conf), float(np.sin(r)), float(np.cos(r) * np.radians(sd)), why.replace("turn", "run"),
                    dict(slip_deg=slip, slip_sd_deg=sd, toe_in_deg=toe, toe_in_sd_deg=toe_sd, turns=len(ok), index_sd=float(np.sin(np.radians(s)).std(ddof=1))))


def _speed(recording, speed):
    if speed is not None:
        return np.asarray(speed[0], float), np.asarray(speed[1], float)
    g = recording.gnss
    k = np.isfinite(g[:, 4]) if len(g) else np.zeros(0, bool)
    return (g[k, 0], g[k, 4]) if k.any() else None


def skid(recording, clocks, attitude, turns, speed=None):
    """One SkidTurn per TurnSeg, in order. attitude: dict side -> Attitude (or a list of them). speed: (host times, m/s), by default the phone's in the recording."""
    att = attitude if isinstance(attitude, dict) else {a.side: a for a in attitude}
    speed = _speed(recording, speed)
    boots = {}
    for side in ("left", "right"):
        try:
            s = recording.stream(side)
        except KeyError:
            continue
        if s.gyro is None or side not in att or not np.all(np.isfinite(att[side].axis)) or len(s.t) < 20:
            continue
        t, seg = to_host(clocks, s)[0], np.zeros(len(s.t), int)
        for i, q in enumerate(pieces(clocks, s)):  # a clock step is a break just as a hole is
            seg[q] = i + 1
        k = np.isfinite(t)
        if k.sum() >= 20:
            bias = np.nan_to_num(np.asarray(att[side].bias, float))
            err = att[side].quality.get("axis_err_deg", 2.0)
            boots[side] = (t[k], s.acc[k], s.gyro[k] - bias, seg[k], _unit(np.asarray(att[side].axis, float)), err if np.isfinite(err) else 10.0)
    if not boots:
        why = "Needs a sensor with a gyro" if all(s.gyro is None for s in recording.streams) else "The boot sensors were not ready"
        return [SkidTurn("unknown", 0.0, reason=why) for _ in turns]
    return [_one(boots, turns, i, speed) for i in range(len(turns))]


def _one(boots, turns, i, speed):
    T = turns[i]
    if T.excluded in ("gap", "slow"):
        return SkidTurn("unknown", 0.0, reason="Part of this turn is missing" if T.excluded == "gap" else "Too slow to tell")
    near = [T]
    for step in (-1, 1):  # neighbours only when linked: a traverse in between has no slip shape to fit
        last = T
        for j in range(i + step, i + step * (NEIGHBOURS + 1), step):
            if not 0 <= j < len(turns) or abs((turns[j].t1 - last.t0) if step < 0 else (turns[j].t0 - last.t1)) > 0.6 or turns[j].t1 - turns[j].t0 < 0.4:
                break
            last = turns[j]
            near.append(last)
    near.sort(key=lambda x: x.t0)
    k = near.index(T)
    want = near[0].t0 - 1.0, near[-1].t1 + 0.25
    fits = {}
    for side, (t, acc, gyro, seg, axis, _) in boots.items():
        w = _window(t, seg, T.t0, T.t1, *want)
        if w is None or np.any(np.diff(t[w]) <= 0):
            continue
        fits[side] = fit_window(t[w], acc[w], gyro[w], seg[w], axis, [(x.t0, x.t1, 1.0 if x.dir == "left" else -1.0) for x in near], speed, k)
    if not fits:
        return SkidTurn("unknown", 0.0, reason="Part of this turn is missing")
    deg = np.degrees
    sig = {}
    out = "right" if T.dir == "left" else "left"
    for side, w in fits.items():
        name = "outside" if side == out else "inside"
        inside = (w["t"] >= T.t0) & (w["t"] <= T.t1)
        if inside.sum() < 5 or not np.isfinite([w["slip"], w["growth"]]).all():
            return SkidTurn("unknown", 0.0, reason="Part of this turn is missing")
        h = np.unwrap(np.angle(_level(w["x"][inside], w["up"], w["x"].mean(0))))
        sig.update({f"slip_{name}_deg": float(deg(w["slip"])), f"slip_{name}_sd_deg": float(deg(w["sd"])), f"slip_growth_{name}_deg": float(deg(w["growth"])),
                    f"slip_growth_{name}_sd_deg": float(deg(w["growth_sd"])), f"misfit_{name}": float(w["chi"]),
                    "speed_mps": float(np.mean(w["V"][inside])), "heading_change_deg": float(deg(np.ptp(h)))})
    s = np.array([sig.get(f"slip_{q}_deg", np.nan) for q in ("outside", "inside")])
    e = np.array([sig.get(f"slip_{q}_sd_deg", np.nan) for q in ("outside", "inside")])
    g = np.isfinite(s)
    weight = np.where(g, 1 / np.where(g, e, 1)**2, 0) * np.array([2.0, 1.0])  # the outside ski carries most of the load
    slip = float((weight * np.nan_to_num(s)).sum() / weight.sum())
    sd = float(np.sqrt((weight**2 * np.nan_to_num(e)**2).sum()) / weight.sum())
    # A wrong long axis: seen on edge, an axis that is off in pitch reads as slip, by error x sin(edge). It is the same in every turn, so it never averages out.
    axis = float((weight * np.array([boots[side][5] if side in fits else 0.0 for side in (out, "left" if out == "right" else "right")])).sum() / weight.sum()) * SIN_EDGE
    sd = float(np.hypot(np.hypot(sd, axis), 1.0))
    toe, toe_sd = np.nan, np.nan
    if len(fits) == 2 and (q := toe_in(fits["left"], fits["right"])) is not None:
        in_turn = (q[0] >= T.t0) & (q[0] <= T.t1)
        if in_turn.sum() > 4:
            d = deg(q[1][in_turn])
            third = max(1, len(d) // 3)
            toe, toe_sd = float(d.mean()), float(deg(q[2]))
            sig.update(toe_in_deg=toe, toe_in_sd_deg=toe_sd, toe_closing_deg=float(d[:third].mean() - d[-third:].mean()))
    sig.update(slip_deg=slip, slip_sd_deg=sd, slip_axis_sd_deg=axis)
    if sig["speed_mps"] < MIN_SPEED:
        return SkidTurn("unknown", 0.0, reason="Too slow to tell", signals=sig)
    if sig["heading_change_deg"] < MIN_HEADING:
        return SkidTurn("unknown", 0.0, reason="Too small a turn to tell", signals=sig)
    cls, conf, why = classify(slip, sd, toe, toe_sd)
    r = np.radians(slip)
    return SkidTurn(cls, float(conf), float(np.sin(r)), float(np.cos(r) * np.radians(sd)), why, sig)
