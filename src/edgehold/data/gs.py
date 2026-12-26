"""Real giant slalom: five instructors, 12 runs, suit pose (240 Hz) and satellite track. Hladnik et al., Zenodo 18468439 and 22125670, CC BY 4.0.
Paper: PLOS ONE, doi 10.1371/journal.pone.0347192.

    from edgehold.data import gs
    m = gs.load_run("A1")        # Motion: feet as skis, shins as cuffs. Written once to derived/gs/A1.motion.npz by `python -m edgehold.data.gs`
    pose = gs.pose("A1")         # 23 body segments on the same clock and in the same world frame
    ter = gs.terrain("A1", t0, t1)   # smooth snow surface under the track, as sim.api.Terrain

What is done to the files, in this order:
1. The pose file is turned +90 deg about the vertical against the track file (data-a; checked in all runs).
2. The suit was synchronised with the track by hand. `lag_ms` is the shift that best lines up the body axis (ankles to centre of mass) with the force the track
   needs. The antenna sat on the helmet, and ankles and centre of mass were hung below it with the late pose, so both are rebuilt with the shifted pose.
3. The suit's north is a few degrees off as well (`suit_yaw_deg`, one constant per run, mean of what both feet ask for in step 5). The whole pose is turned back by it.
4. Low-pass, zero phase: track 2.04 Hz (0.017 of Nyquist, the authors' value), pose 12 Hz.
5. Constant rotations per foot, because the suit's idea of "foot" is not the ski. Four conditions fix four angles: the long axis lies in the snow in left turns and in
   right turns (this gives pitch and yaw on the foot), and mean heading and mean roll mirror each other between left and right turns (suit yaw, and roll on the foot).
World frame: z up, x horizontal along the mean direction of the run, origin on the snow where skiing starts.

Steps 2, 3 and 5 are FITTED to the whole satellite track of the run, on the locked skiers too. The clock error is -191 to +71 ms on A to C and up to +259 ms on E3 (r-data's review).
The total energy loss hardly feels it; the first quarter of a turn moves by up to 0.11 in one run, so quarters are only as good as this repair. MASS is the listed body mass:
the paper adds skis, boots, poles, suit and clothes, roughly 12 kg (its text gives the rules, not the sum).

NOT truth: absolute edge (offsets were removed by the symmetry rule, so a steady wedge and a true left/right difference are gone, and the inside and the outside ski have
the same mean edge by construction), attack (50 ms of remaining sync error looks like about 3 deg), the snow normal (local direction of travel, no cross-fall).
Skiers D and E were the locked set `gs`. The lock was opened once, on 25 December 2026, so they are SEEN data and can never again count as held out. They stay closed by default,
so that nobody tunes on them by accident: `load_run("D1", seen=True)` opens a run for this process and stamps meta["seen_data"]. Estimators and coach have not used them (CRITERIA.md section 8)."""
from __future__ import annotations

import functools
import hashlib
import json
import pathlib
import sys

import numpy as np
from scipy.interpolate import make_interp_spline
from scipy.optimize import least_squares, minimize_scalar
from scipy.signal import butter, sosfiltfilt

from ..frames import G, X, Y, Z, qaxis, qconj, qmul, qnormalise, qrot, slope_quat
from ..motion import HINGE_IN_SKI, Motion
from . import DATA

TRACK, POSE = DATA / "zenodo-18468439", DATA / "zenodo-22125670"
OUT = DATA / "derived/gs"
MD5 = {TRACK / "dl/Biomechanics_AllRuns.xlsx": "afde48109aeec15daef3c090199cfc6a", POSE / "dl/FullBody_Kinematics_All_runs_raw.xlsx": "350f594c07388545cf7c0c223b3a90fe"}
FS, FC_TRACK, FC_POSE = 240.0, 2.04, 12.0
MASS = dict(A=67.0, B=87.0, C=83.0, D=75.0, E=56.0)  # as listed in the file, very likely without gear
HEIGHT = dict(A=1.75, B=1.80, C=1.778, D=1.78, E=1.67)
DEV = ("A1", "A2", "A3", "B1", "B2", "C1")
LOCKED = ("D1", "D2", "D3", "E1", "E2", "E3")
NO_RIGHT_LEG = ("D2", "D3")  # right foot and shin roll with opposite signs
SPEED_MIN = 8.0  # m/s: skiing lasts from the first to the last sample faster than this
SIDES = ("Left", "Right")
ANTENNA = np.array([0.0, 0.0, 0.2])  # m above the origin of the head segment. ASSUMED; it only matters through the lag correction


def lowpass(x, fc, fs=FS):
    """Second order Butterworth, forward and backward, the filter of the paper. Odd padding of 1 s."""
    return sosfiltfilt(butter(2, fc, fs=fs, output="sos"), x, axis=0, padlen=min(len(x) - 1, int(fs)))


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


_SEEN = set()  # runs of D and E that this process has opened on purpose, as seen data


def _guard(run, seen=False):
    if run in LOCKED and seen:
        _SEEN.add(run)
    if run in _SEEN:
        return
    if run in LOCKED:
        from ..validate.api import require_unlocked
        require_unlocked("gs")
    elif run not in DEV:
        raise ValueError(f"no run called {run}; there are {DEV} and, locked, {LOCKED}")


def _table(folder, name):
    import pandas as pd
    d = pd.read_pickle(folder / "cache" / f"{name}.pkl")  # raw cells of the spreadsheet, first row = column names
    x = d.iloc[1:].to_numpy(float)
    return x, {c: i for i, c in enumerate(d.iloc[0])}


@functools.lru_cache(maxsize=4)
def _raw(run):
    """Files of one run in the track's frame (x east, y north, z up), unfiltered."""
    _guard(run)
    maj, com = _table(TRACK, f"{run}_MAJ")[0], _table(TRACK, f"{run}_COM")[0]
    p, pc = _table(POSE, f"{run}_POS_RAW")
    q, qc = _table(POSE, f"{run}_ORI_RAW")
    n = min(map(len, (maj, com, p, q)))
    names = [c[:-2] for c in pc if c.endswith("_X")]
    pos = {k: np.stack([-p[:n, pc[k + "_Y"]], p[:n, pc[k + "_X"]], p[:n, pc[k + "_Z"]]], -1) for k in names}  # +90 deg
    att = {}
    for k in names:
        a = q[:n][:, [qc[f"{k}_q{c}"] for c in "WXYZ"]].copy()
        a[1:] *= np.cumprod(np.where((a[1:] * a[:-1]).sum(1) < 0, -1, 1))[:, None]
        att[k] = qmul(np.broadcast_to(qaxis(Z, np.pi / 2), a.shape), a)
    return dict(n=n, maj=maj[:n], com=com[:n], pos=pos, att=att)


def _shift(x, samples):
    """x at time t + samples / FS, held at the ends."""
    n = len(x)
    i = np.clip(np.arange(n) + samples, 0, n - 1)
    j = np.minimum(i.astype(int) + 1, n - 1)
    f = (i - i.astype(int)).reshape((-1,) + (1,) * (x.ndim - 1))
    return x[i.astype(int)] * (1 - f) + x[j] * f


def _turned(x, yaw):
    return qrot(np.broadcast_to(qaxis(Z, yaw), (len(x), 4)), x)


def _tracks(raw, samples, yaw=0.0):
    """Ankle midpoint and centre of mass, rebuilt from the antenna with the pose shifted by a time and turned by an angle, unfiltered."""
    feet = (raw["pos"]["LeftFoot"] + raw["pos"]["RightFoot"]) / 2
    arm = raw["pos"]["Head"] + qrot(raw["att"]["Head"], np.broadcast_to(ANTENNA, feet.shape)) - feet
    maj = raw["maj"] + arm - _turned(_shift(arm, samples), yaw)
    return maj, maj + _turned(_shift(raw["com"] - raw["maj"], samples), yaw)


def derivatives(x, fs=FS):
    """Value, first and second derivative of the quintic spline through the samples: exact derivatives of one another."""
    t = np.arange(len(x)) / fs
    s = make_interp_spline(t, x, k=5)
    return x, s.derivative(1)(t), s.derivative(2)(t)


def skiing(v):
    fast = np.flatnonzero(np.linalg.norm(v, axis=1) > SPEED_MIN)
    return int(fast[0]), int(fast[-1])


def snow_normal(p, i0, i1, fs=FS, window=4.0):
    """Fall line = direction of travel over 4 s, about two turns; the snow is taken as level across it. Held constant outside skiing."""
    h, i = int(window * fs) // 2, np.arange(len(p))
    d = unit(p[np.clip(i + h, i0, i1)] - p[np.clip(i - h, i0, i1)])
    d = d[np.clip(i, i0 + 10, i1 - 10)]
    return np.cross(d, unit(np.cross(Z, d)))


def _lean_match(raw, samples, yaw=0.0):
    """Correlation of the across-slope lean of the body with that of the force."""
    maj, com = (lowpass(x, FC_TRACK) for x in _tracks(raw, samples, yaw))
    _, v, _ = derivatives(maj)
    i0, i1 = skiing(v)
    side = unit(np.cross(Z, maj[i1] - maj[i0]))
    f = unit(derivatives(com)[2] + G * Z) @ side
    b = unit(com - maj) @ side
    s = slice(i0 + 60, i1 - 60)
    return np.corrcoef(f[s], b[s])[0, 1]


def _best_lag(raw, yaw):
    grid = np.arange(-84, 85, 12)
    k = grid[int(np.argmax([_lean_match(raw, s, yaw) for s in grid]))]
    return float(minimize_scalar(lambda s: -_lean_match(raw, s, yaw), bounds=(k - 12, k + 12), method="bounded", options=dict(xatol=0.25)).x)


@functools.lru_cache(maxsize=16)
def alignment(run):
    """(samples, yaw): how late the pose is against the track in samples of 1/240 s (positive: the pose comes later), and the turn about the vertical it needs, rad."""
    raw, yaw = _raw(run), 0.0
    for _ in range(2):
        s = _best_lag(raw, yaw)
        p = lowpass(_tracks(raw, s, yaw)[0], FC_TRACK)
        v = derivatives(p)[1]
        i0, i1 = skiing(v)
        n = snow_normal(p, i0, i1)
        spans = _spans(p, n, i0, i1)
        legs = SIDES[:1] if run in NO_RIGHT_LEG else SIDES
        yaw = float(np.mean([_fit_mount(qnormalise(lowpass(_shift(raw["att"][k + "Foot"], s), FC_POSE)), n, v, spans)[3] for k in legs]))
    return s, yaw


def _spans(p, n, i0, i1):
    return [(slice(a, b), d) for a, b, d in path_turns(p, n, FS, i0, i1) if 1.2 < (b - a) / FS < 2.8]


def switches(side_acc, fs=FS, min_s=0.4):
    """Samples where the path changes from one turn to the next. side_acc > 0: accelerating to the left. Swings shorter than min_s do not count."""
    z = [int(i) for i in np.flatnonzero(np.diff(np.sign(side_acc)) != 0)]
    while len(z) > 1:
        d = np.diff(z)
        k = int(np.argmin(d))
        if d[k] >= min_s * fs:
            break
        del z[k:k + 2]  # both ends of the short swing, so that left and right keep alternating
    return z


def ski_angles(q, n, v):
    """Heading against travel (positive anticlockwise), nose-up pitch and roll (positive on the right edge) of a foot against the snow, rad."""
    x, y = qrot(q, np.broadcast_to(X, n.shape)), qrot(q, np.broadcast_to(Y, n.shape))
    t = unit(v - (v * n).sum(1, keepdims=True) * n)
    return np.arctan2((np.cross(t, x) * n).sum(1), (t * x).sum(1)), np.arcsin((x * n).sum(1)), np.arcsin((y * n).sum(1))


def _fit_mount(q, n, v, spans):
    """[yaw, pitch, roll on the foot, yaw of the suit], rad, after which the foot behaves like a ski (step 5 above). spans: [(slice, +1 left / -1 right)]."""
    def miss(p):
        h, pitch, roll = ski_angles(_mounted(q, p), n, v)
        side = lambda a, k: np.median([a[s].mean() for s, d in spans if d == k])
        return [side(h, 1) + side(h, -1), side(roll, 1) + side(roll, -1), side(pitch, 1), side(pitch, -1)]
    return least_squares(miss, np.zeros(4)).x


def _mounted(q, p):
    return qmul(np.broadcast_to(qaxis(Z, p[3]), q.shape), qmul(q, np.broadcast_to(_mount(p), q.shape)))


def _mount(ang):
    return qmul(qmul(qaxis(Z, ang[0]), qaxis(Y, ang[1])), qaxis(X, ang[2]))


def _flex(q_foot, q_shin):
    """phi, lam and the twist left over, from R_BC = Ry(phi) Rx(lam) Rz(rest)."""
    q = qmul(qconj(q_foot), q_shin)
    z = qrot(q, np.broadcast_to(Z, q.shape[:-1] + (3,)))
    phi, lam = np.arctan2(z[:, 0], z[:, 2]), -np.arcsin(np.clip(z[:, 1], -1, 1))
    r = qmul(qconj(qmul(qaxis(Y, phi), qaxis(X, lam))), q)
    return phi, lam, 2 * np.arctan2(r[:, 3], r[:, 0])


def _spin(q, fs=FS):
    """Unit quaternion, angular velocity and acceleration in world components, from splines through the components."""
    q, q1, q2 = derivatives(qnormalise(q), fs)
    n1 = (q * q1).sum(1, keepdims=True)  # the spline leaves the unit sphere a little between samples; take that part out
    q1 = q1 - n1 * q
    n2 = (q * q2).sum(1, keepdims=True) + (q1 * q1).sum(1, keepdims=True)
    q2 = q2 - n2 * q
    return q, 2 * qmul(q1, qconj(q))[:, 1:], 2 * qmul(q2, qconj(q))[:, 1:]


@functools.lru_cache(maxsize=8)
def _world(run, lag=True, yaw=True):
    """Filtered tracks and pose in the world frame of the module text."""
    raw = _raw(run)
    s = alignment(run)[0] if lag is True else float(lag) * FS / 1000
    suit = alignment(run)[1] if yaw is True else np.radians(float(yaw))
    maj, com = (lowpass(x, FC_TRACK) for x in _tracks(raw, s, suit))
    i0, i1 = skiing(derivatives(maj)[1])
    d = maj[i1] - maj[i0]
    course = -np.arctan2(d[1], d[0])
    qw = np.broadcast_to(qaxis(Z, course + suit), (raw["n"], 4))
    maj, com = _turned(maj, course), _turned(com, course)
    n = snow_normal(maj, i0, i1)
    o = maj[i0] - HINGE_IN_SKI[2] * n[i0]
    feet = (raw["pos"]["LeftFoot"] + raw["pos"]["RightFoot"]) / 2
    pos = lambda k: maj - o + qrot(qw, lowpass(_shift(raw["pos"][k] - feet, s), FC_POSE))
    att = lambda k: qmul(qw, qnormalise(lowpass(_shift(raw["att"][k], s), FC_POSE)))
    body = qrot(qw, lowpass(_shift(raw["com"] - raw["maj"], s), FC_POSE))  # ankle midpoint to centre of mass: suit only, no satellite track in it
    return dict(run=run, n=n, body=body, maj=maj - o, com=com - o, i0=i0, i1=i1, pos=pos, att=att, lag=1000 * s / FS, suit=suit, course=course, names=list(raw["pos"]))


SHIFTS = np.arange(-220, 221, 20.0)  # ms


def least_shift(E):
    """Shift with the smallest sum of squares, by a parabola. E: (shifts, samples)."""
    e = E.sum(1)
    i = int(np.clip(e.argmin(), 1, len(SHIFTS) - 2))
    a = np.polyfit(SHIFTS[i - 1:i + 2], e[i - 1:i + 2], 2)
    return -a[1] / 2 / a[0]


def shift_error(E, n, seed=0, draws=200):
    """Standard error of least_shift over n blocks of neighbouring samples."""
    parts = np.array_split(np.arange(E.shape[1]), max(3, n))
    rng = np.random.default_rng(seed)
    return np.std([least_shift(E[:, np.concatenate([parts[i] for i in rng.integers(0, len(parts), len(parts))])]) for _ in range(draws)])


@functools.lru_cache(maxsize=16)
def snow_clock(run, knot=30.0, cross=60.0):
    """How much later than the lean of the body says the suit should be read, ms, so that the ankles, hung below the antenna with the suit, run on a smooth snow surface. (shift, standard error over 4 s blocks, rms in m)
    The surface: cubic spline along the course with a knot every `knot` m, plus a cross-slope that changes every `cross` m. No force, no speed, no loss and no foot heading in it. Weak spot: ruts that sit at the same place in every turn.
    build(run, lag="snow") uses it. It moves skiers B and E by -55 to -77 ms and agrees with the skier's bobbing before and after the turns (docs/streams/b2-val-skiing.md)."""
    from scipy.interpolate import BSpline

    def basis(x, step):
        k = np.linspace(x.min(), x.max(), max(2, int(np.ptp(x) / step)) + 1)
        return BSpline.design_matrix(np.clip(x, k[0], k[-1] - 1e-9), np.r_[[k[0]] * 3, k, [k[-1]] * 3], 3).toarray()
    raw = _raw(run)
    s, yaw = alignment(run)
    out = []
    for q in SHIFTS:
        maj = lowpass(_tracks(raw, s + q * FS / 1000, yaw)[0], FC_TRACK)
        i0, i1 = skiing(derivatives(maj)[1])
        d = maj[i1] - maj[i0]
        p = _turned(maj, -np.arctan2(d[1], d[0]))
        y = p[:, 1] - lowpass(p[:, 1], 0.12)
        c = slice(i0 + 120, i1 - 120, 6)
        A = np.hstack([basis(p[c, 0], knot), basis(p[c, 0], cross) * y[c, None]])
        out.append(p[c, 2] - A @ np.linalg.lstsq(A, p[c, 2], rcond=None)[0])
    n = min(map(len, out))
    E = np.array([o[:n] ** 2 for o in out])
    return least_shift(E), shift_error(E, n // 160), np.sqrt(E.mean(1).min())


def path_turns(p, n, fs, i0, i1):
    """Turns of the ankle path between samples i0 and i1, by the sign of its sideways acceleration."""
    _, v, a = derivatives(p, fs)
    side = unit(np.cross(n, v))
    acc = (a * side).sum(1)
    z = [i for i in switches(acc, fs) if i0 < i < i1]
    return [(a_, b_, 1 if acc[a_:b_].mean() > 0 else -1) for a_, b_ in zip(z[:-1], z[1:])]


def build(run, lag=True, yaw=True, mount=True, margin=10.0, seen=False):
    """Motion of one run. lag: True (estimated from the lean of the body), "snow" (snow_clock) or milliseconds. yaw: True (estimated) or degrees. mount=False keeps the suit's own foot axes. margin: seconds kept before and after skiing."""
    _guard(run, seen)
    if isinstance(lag, str):  # "snow"
        lag = 1000 * alignment(run)[0] / FS + snow_clock(run)[0]
    w = _world(run, lag, yaw)
    i0, i1, n = w["i0"], w["i1"], w["n"]
    turns = path_turns(w["maj"], n, FS, i0, i1)
    v, spans = derivatives(w["maj"])[1], _spans(w["maj"], n, i0, i1)
    c = slice(max(0, i0 - int(margin * FS)), min(len(n), i1 + 1 + int(margin * FS)))
    q, om, dom, phi, lam, P = [], [], [], [], [], []
    info = {}
    for side in SIDES:
        f, s = w["att"](side + "Foot"), w["att"](side + "LowerLeg")
        ang = _fit_mount(f, n, v, spans) if mount else np.zeros(4)
        x = _spin(_mounted(f, ang))
        s = qmul(np.broadcast_to(qaxis(Z, ang[3]), s.shape), s)
        ph, la, tw = _flex(x[0], s)
        ski = slice(i0, i1)
        lean, l0 = (np.percentile(ph[ski], 5), np.median(la[ski])) if mount else (0.0, 0.0)  # fixed forward lean and shaft angle belong to the mounting
        q.append(x[0]), om.append(x[1]), dom.append(x[2]), phi.append(ph - lean), lam.append(la - l0), P.append(derivatives(w["pos"](side + "Foot")))
        info[side.lower()] = dict(mount_yaw_pitch_roll_deg=np.degrees(ang[:3]).round(2).tolist(), extra_suit_yaw_deg=round(float(np.degrees(ang[3])), 2), forward_lean_deg=round(float(np.degrees(lean)), 2),
                                  shaft_angle_deg=round(float(np.degrees(l0)), 2), twist_not_kept_sd_deg=round(float(np.degrees(tw[ski].std())), 2))
    st = lambda x: np.stack(x, 1)[c]
    T0 = c.start
    meta = dict(kind="measured", source="Hladnik et al., Zenodo 18468439 + 22125670, CC BY 4.0", run=run, skier=run[0], mass_kg=MASS[run[0]], height_m=HEIGHT[run[0]],
                skiing=[(i0 - T0) / FS, (i1 - T0) / FS], pose_lag_ms=round(w["lag"], 1), suit_yaw_deg=round(float(np.degrees(w["suit"])), 1), course_yaw_deg=round(float(np.degrees(w["course"])), 3), file_time_of_t0=T0 / FS,
                com_lowpass_hz=FC_TRACK, track_lowpass_hz=FC_TRACK, pose_lowpass_hz=FC_POSE, feet=info,
                usable_boots=["left"] if run in NO_RIGHT_LEG else ["left", "right"],
                assumed=["ankle = boot hinge, 0.14 m above the snow", "snow level across the direction of travel", "suit foot = ski after constant rotations set by left/right symmetry and by a ski that lies in the snow",
                         "shin = cuff; forward flex counted from its 5th percentile, sideways flex from its median", "listed mass used as total mass",
                         "antenna 0.2 m above the head segment origin"],
                **(dict(seen_data=True) if run in LOCKED else {}),
                not_truth=["absolute edge", "attack", "wedge", "left/right edge difference", "mean inside/outside edge ratio"])
    tl = [dict(t0=(a - T0) / FS, t1=(b - T0) / FS, dir="left" if d > 0 else "right", style="mixed", fault=None) for a, b, d in turns]
    p, v2, a2 = (np.stack([P[0][j], P[1][j]], 1)[c] for j in range(3))
    return Motion(np.arange(c.stop - T0) / FS, p, st(q), v2, st(om), a2, st(dom), np.repeat(n[c][:, None], 2, 1), st(phi), st(lam), com=w["com"][c], turns=tl, meta=meta)


def path_of(run):
    return OUT / ("locked" if run in LOCKED else "") / f"{run}.motion.npz"


def load_run(run, seen=False):
    """The exported file if it is there, else built from the raw tables. Skiers D and E need seen=True, which also opens pose() and terrain() for that run in this process. Never call their numbers held out."""
    _guard(run, seen)
    f = path_of(run)
    return Motion.load(f) if f.exists() else build(run)


def pose(run, margin=10.0):
    """dict(t, names, pos (T,23,3), quat (T,23,4) world from segment, com, foot_to_com (T,3) from the suit alone): clock, frame, lag and suit yaw of load_run; the axes of each segment are the suit's own.
    Segment origins are the upper joints: LeftUpperLeg = hip, LeftLowerLeg = knee, LeftFoot = ankle, LeftToe = ball of the foot."""
    w = _world(run)
    c = slice(max(0, w["i0"] - int(margin * FS)), min(len(w["n"]), w["i1"] + 1 + int(margin * FS)))
    return dict(t=np.arange(c.stop - c.start) / FS, names=w["names"], com=w["com"][c], foot_to_com=w["body"][c],
                pos=np.stack([w["pos"](k)[c] for k in w["names"]], 1), quat=np.stack([w["att"](k)[c] for k in w["names"]], 1))


def surface(m, t0, t1, knot=25.0):
    """Snow height as a smooth function of distance along world x between two times: cubic spline with a knot about every 25 m through the ankle path minus 0.14 m."""
    from scipy.interpolate import LSQUnivariateSpline
    s = (m.t >= t0) & (m.t <= t1)
    h = m.p[s].mean(1) - HINGE_IN_SKI[2] * m.n[s, 0]
    o = np.argsort(h[:, 0])
    x, z = h[o, 0], h[o, 2]
    keep = np.r_[True, np.diff(np.maximum.accumulate(x)) > 1e-6]
    x, z = x[keep], z[keep]
    k = np.linspace(x[0], x[-1], max(2, int(np.ptp(x) / knot)) + 1)[1:-1]
    return LSQUnivariateSpline(x, z, k)


def terrain(run, t0, t1):
    """sim.api.Terrain under part of a run. The plane passes through the WORLD ORIGIN shifted by meta `origin`: subtract it from world positions.
    Returns (Terrain, origin). Beyond the ends the surface goes on with constant slope."""
    from ..sim.api import Terrain
    m = load_run(run) if isinstance(run, str) else run
    f = surface(m, t0, t1)
    a, b = f.get_knots()[[0, -1]]
    d = f.derivative()
    z = lambda x: np.where(x < a, f(a) + d(a) * (x - a), np.where(x > b, f(b) + d(b) * (x - b), f(np.clip(x, a, b))))
    slope = float(-np.arctan((f(b) - f(a)) / (b - a)))
    o = np.array([a, 0.0, float(f(a))])
    cs, sn = np.cos(slope), np.sin(slope)

    def bump(xs, ys):
        xs = np.asarray(xs, float)
        h = np.zeros_like(xs)
        for _ in range(4):  # height along the plane normal: world x = a + xs cos + h sin
            h = (z(a + xs * cs + h * sn) - o[2] + xs * sn) / cs
        return h
    return Terrain(slope=slope, bump=bump), o


def export(runs=DEV):
    man = {}
    for r in runs:
        m, f = build(r), path_of(r)
        f.parent.mkdir(parents=True, exist_ok=True)
        m.save(f)
        man[r] = dict(file=f.name, sha256=hashlib.sha256(f.read_bytes()).hexdigest(), seconds=round(float(m.t[-1]), 1), turns=len(m.turns), pose_lag_ms=m.meta["pose_lag_ms"], suit_yaw_deg=m.meta["suit_yaw_deg"], feet=m.meta["feet"])
        print(r, json.dumps(man[r]))
    (path_of(runs[0]).parent / "manifest.json").write_text(json.dumps(dict(source="Zenodo 18468439 + 22125670, CC BY 4.0", made_by="python -m edgehold.data.gs", runs=man), indent=1))


def check_files():
    """MD5 of both spreadsheets against the Zenodo records."""
    return {str(p): hashlib.md5(p.read_bytes()).hexdigest() == h for p, h in MD5.items()}


if __name__ == "__main__":
    export(sys.argv[1:] or DEV)
