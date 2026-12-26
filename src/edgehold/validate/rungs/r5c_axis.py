"""r5c: does the attitude estimator repeat itself on real skis? Hrasko, one sensor on each ski, no angle reference, so nothing here is accuracy.

r5c.axis         long axis found from each run on its own; worst run against the mean of the session, worse ski
r5c.null_pairs   same skier, same slope: share of run pairs whose edge travel differs by 4 deg or less, worse ski. Axis pooled over the session, as in use
r5c.travel_gain  the roll rate of one run is multiplied by 1.15: error of the change we then find, worst run and ski. The right answer is 15 % of that run's travel

Scored more strictly since 26 December 2026, limits unchanged. (1) The second session was opened once, on 25 December, and missed all three rows; that stays the held-out result. It is
seen data now, so the development rows take BOTH sessions and the worse one counts. (2) Intervals that the converter marks as no run are left out (data/hrasko.py, not_a_run: GPS track,
raw stillness and the author's own turn count, never our estimates). (3) A run without a value counts as 90 deg off. It used to turn the whole row into "not a number".
"""
from __future__ import annotations

import copy
import itertools
import pathlib
import sys

import numpy as np

from ...analysis.attitude import attitude, learn_mount, solved
from ...analysis.filters import find_peaks, lowpass
from ...data import DATA
from ..api import Result, unlocked

IDS = ["r5c.axis", "r5c.null_pairs", "r5c.travel_gain"]
D = np.pi / 180
BEFORE = 25.0  # s of standing taken along before each run, for the gyro bias
SLOPE = DATA / "ski-ref/slope/python/src"  # github.com/Forestierr/slope, MIT, commit dfdc0c5, used unmodified


def cut(rec, t0, t1):
    """The recording between two times (device time = host time in this set)."""
    r = copy.copy(rec)
    r.streams = []
    for s in rec.streams:
        m = (s.t >= t0) & (s.t <= t1)
        c = copy.copy(s)
        for k in ("t", "t_raw", "acc", "gyro", "index", "epoch", "segment", "clipped", "temp_c"):
            setattr(c, k, getattr(s, k)[m])
        c.host_pairs = s.host_pairs[(s.host_pairs[:, 1] >= t0) & (s.host_pairs[:, 1] <= t1)]
        r.streams.append(c)
    r.gnss = rec.gnss[(rec.gnss[:, 0] >= t0) & (rec.gnss[:, 0] <= t1)]
    r.events = [e for e in rec.events if t0 <= e["t_host_ns"] * 1e-9 <= t1]
    return r


def travel(t, tilt, t0, t1):
    """Edge travel of a run in deg: median over neighbouring opposite peaks of half the way between them."""
    m = (t >= t0) & (t <= t1) & np.isfinite(tilt)
    x, tt = tilt[m], t[m]
    if len(x) < 50:
        return np.nan
    fs = 1 / np.median(np.diff(tt))
    x = lowpass(x, fs, 2.0)
    hi, lo = (find_peaks(s * x, int(0.5 * fs), 12 * D) for s in (1, -1))
    p = sorted([(i, 1) for i in hi] + [(i, -1) for i in lo])
    v = [abs(x[a[0]] - x[b[0]]) / 2 / D for a, b in zip(p[:-1], p[1:]) if a[1] != b[1]]
    return float(np.median(v)) if len(v) >= 3 else np.nan


def complementary(b, left, tau=1.0):
    """The usual filter: up = gyro held to the accelerometer with a 1 s time constant; tilt = asin(up . left). Given OUR axis and zero, which is generous.
    In the frame of the integrated gyro that is a first-order low pass of the force direction."""
    from scipy.signal import lfilter
    f = b.s.acc / np.linalg.norm(b.s.acc, axis=1, keepdims=True)
    out = np.empty(len(b.t))
    for g in b.segs:
        F = np.einsum("nij,nj->ni", b.R[g], f[g])
        k = np.exp(-np.median(np.diff(b.t[g])) / tau) if g.stop - g.start > 1 else 0.0
        u = lfilter([1 - k], [1, -k], F, axis=0, zi=k * F[:1])[0]
        u = np.einsum("nji,nj->ni", b.R[g], u)
        out[g] = np.arcsin(np.clip(u @ left / np.linalg.norm(u, axis=1), -1, 1))
    return out


def slope_tilt(stream, t, gnss):
    """Edge angle as the prior project slope computes it, from its own unmodified code, or None if it is not on this machine. Also its long axis."""
    if not SLOPE.exists():
        return None
    if str(SLOPE) not in sys.path:
        sys.path.append(str(SLOPE))
    from slope.calibration import apply_boot_calibration, calibrate_sensor_to_boot
    from slope.filters import estimate_attitude_mahony, quat_to_rotmat
    from slope.geometry import compute_edge_angle, estimate_slope_normals_from_gps
    from scipy.signal import butter, filtfilt
    b20 = butter(2, 20 / 50)  # as prior-a ran it
    acc, gyro = filtfilt(*b20, stream.acc, axis=0), filtfilt(*b20, stream.gyro, axis=0)
    cal = calibrate_sensor_to_boot(acc, gyro)
    a, w = apply_boot_calibration(acc, gyro, cal)
    g = gnss[np.isfinite(gnss[:, 4])]
    tg, la, lo = g[:, 0], np.radians(g[:, 1]), np.radians(g[:, 2])
    pos = np.stack([(lo - lo[0]) * 6.371e6 * np.cos(la[0]), (la - la[0]) * 6.371e6, g[:, 3]], 1)
    c = np.radians(np.nan_to_num(g[:, 5]))
    vel = np.stack([g[:, 4] * np.sin(c), g[:, 4] * np.cos(c), np.gradient(pos[:, 2], tg)], 1)
    R = quat_to_rotmat(estimate_attitude_mahony(t, a, w, t_gps_s=tg, vel_gps_enu_mps=vel))
    n = estimate_slope_normals_from_gps(tg, pos, window_s=12.0)
    n = np.stack([np.interp(t, tg, k) for k in n.T], 1)
    return np.asarray(compute_edge_angle(R[:, :, 0], R[:, :, 2], n)), cal.r_boot_from_sensor[0]


def roll_further(part, side, att, gain):
    """The same run with a ski that really rolls `gain` further: extra roll a(t) = gain x tilt about the long axis, with every other rate and the force turned to
    match. Unlike scaling one gyro axis, this is a motion that a ski on snow can make. Built from our own tilt, so it checks the estimator's response only."""
    s = copy.copy(part.stream(side, "ski"))
    x = att.axis
    ok = np.isfinite(att.tilt)
    a = np.empty(len(s.t))
    for g in s.segments():
        fs = 1 / np.median(np.diff(s.t[g]))
        a[g] = lowpass(gain * np.interp(s.t[g], s.t[ok], att.tilt[ok]), fs, 5.0)
    c, k = np.cos(a)[:, None], np.sin(a)[:, None]
    back = lambda v: c * v - k * np.cross(x, v) + (1 - c) * (v @ x)[:, None] * x  # components seen from a sensor turned by a about x
    rate = np.concatenate([np.gradient(a[g], s.t[g]) for g in s.segments()])
    b = att.bias
    s.acc, s.gyro = back(s.acc), back(s.gyro - b) + rate[:, None] * x + b
    q = copy.copy(part)
    q.streams = [s]
    return q


FAILED = 90.0  # deg, what a run without a value counts as


def spread_of_axes(X):
    """Angles from the mean axis, deg, whatever the signs. A run without an axis counts as 90."""
    X = np.array(X)
    ok = np.isfinite(X).all(1)
    m = np.linalg.eigh(X[ok].T @ X[ok])[1][:, -1]
    return np.where(ok, np.degrees(np.arccos(np.clip(abs(np.nan_to_num(X) @ m), 0, 1))), FAILED)


def session(rec, times):
    """All numbers for one session: per side and run the axis, the travel by every method, and the travel after the gain test."""
    parts = [cut(rec, a - BEFORE, b) for a, b in times]
    mount = learn_mount(parts)
    out = {}
    for side in ("left", "right"):
        o = out[side] = dict(axis=[], slope_axis=[], sign=[], travel=[], cf=[], slope=[], gain=[], cf_gain=[], slope_gain=[], own=[], real=[])
        none = [np.nan] * len(times)
        if side not in mount:  # the estimator refused to say how this sensor sits, over the whole day. Every number that needs it is missing, and a missing number is a failed one
            o["axis"] = [attitude(p)[side].axis for p in parts]
            for k in ("sign", "travel", "cf", "gain", "cf_gain", "own", "real"):
                o[k] = list(none)
            for p, (t0, t1) in zip(parts, times):
                s = p.stream(side, "ski")
                z = slope_tilt(s, s.t, p.gnss)
                if z:
                    o["slope_axis"].append(z[1])
                    o["slope"].append(travel(s.t, z[0], t0, t1))
                    o["slope_gain"].append(np.nan)
            continue
        x, left = np.array(mount[side]["axis"]), np.array(mount[side]["left"])
        for p, (t0, t1) in zip(parts, times):
            a = attitude(p)[side]
            o["axis"].append(a.axis)
            o["sign"].append(float(a.axis @ x))
            o["own"].append(travel(a.t, a.tilt, t0, t1))
            a = attitude(p, None, mount)[side]
            if np.isfinite(a.tilt).any():
                a = attitude(roll_further(p, side, a, 0.15), None, mount)[side]
            o["real"].append(travel(a.t, a.tilt, t0, t1))
            for key in ("", "_gain"):
                q = p
                if key:
                    q = copy.copy(p)
                    s = copy.copy(p.stream(side, "ski"))
                    s.gyro = s.gyro + 0.15 * (s.gyro @ x)[:, None] * x
                    q.streams = [s]
                b = solved(q, None, mount)[side]
                a = attitude(q, None, mount)[side]
                o["gain" if key else "travel"].append(travel(a.t, a.tilt, t0, t1))
                o["cf" + key].append(travel(b.t, complementary(b, left), t0, t1))
                z = slope_tilt(b.s, b.t, p.gnss)
                if z:
                    o["slope" + key].append(travel(b.t, z[0], t0, t1))
                    if not key:
                        o["slope_axis"].append(z[1])
    return out


def rows(out, split, name, n):
    """The three rows for one session. A pair with a run without travel does not agree, and such a run is FAILED deg off in the gain test."""
    share = lambda v: float(np.mean([abs(a - b) <= 4 for a, b in itertools.combinations(v, 2)]))
    miss = lambda new, old, true: float(np.max(np.nan_to_num(np.abs(np.array(new) - old - 0.15 * np.array(true)), nan=FAILED)))
    worst = lambda f, pick: float(pick([f(o) for o in out.values()]))
    s = list(out.values())
    has = all(len(o["slope"]) == n for o in s)
    base = dict(split=split, data=name)
    fmt = lambda v: " ".join(f"{x:.1f}" if np.isfinite(x) else "none" for x in v)
    detail = "; ".join(f"{k}: {fmt(o['travel'])}" for k, o in out.items())
    return [
        Result("r5c.axis", worst(lambda o: spread_of_axes(o["axis"]).max(), max), spread="; ".join(f"{k}: {fmt(spread_of_axes(o['axis']))}" for k, o in out.items()),
               baselines={"slope": worst(lambda o: spread_of_axes(o["slope_axis"]).max(), max)} if has else {}, blind_to="whether the axis is right; the roll zero; boot cuffs",
               note=f"{n} runs, one skier; toe end the same in {sum(v > 0 for o in s for v in o['sign'])} of {2 * n}", **base),
        Result("r5c.null_pairs", worst(lambda o: share(o["travel"]), min),
               baselines={"always 45 deg": 1.0, "1 s complementary filter": worst(lambda o: share(o["cf"]), min), **({"slope": worst(lambda o: share(o["slope"]), min)} if has else {})},
               spread=detail, blind_to="accuracy; pairs are not independent", note=f"{n * (n - 1) // 2} pairs per ski from {n} runs. Travel deg, {detail}", **base),
        Result("r5c.travel_gain", worst(lambda o: miss(o["gain"], o["travel"], o["travel"]), max),
               baselines={"always 45 deg": worst(lambda o: miss(o["travel"], o["travel"], o["travel"]), max),
                          "1 s complementary filter": worst(lambda o: miss(o["cf_gain"], o["cf"], o["travel"]), max),
                          **({"slope": worst(lambda o: miss(o["slope_gain"], o["slope"], o["travel"]), max)} if has else {})},
               spread="; ".join(f"{k} found {fmt(np.array(o['gain']) - o['travel'])} of {fmt(0.15 * np.array(o['travel']))}" for k, o in out.items()),
               blind_to="a gain error that is always there",
               note=f"always 45 deg = it finds no change at all. Beside it, not scored: a ski that really rolls 15 % further, all rates consistent: worst error {worst(lambda o: miss(o['real'], o['travel'], o['travel']), max):.1f} deg", **base)]


def worse_of(sessions):
    """Rows of several sessions, [(name, rows)], into one set: for every number the worse session counts, for the dumb models too. The note keeps each session's own number."""
    out = []
    for same in zip(*(r for _, r in sessions)):
        pick = min if same[0].id == "r5c.null_pairs" else max
        names = [n for n, _ in sessions]
        r = copy.copy(same[0])
        r.value = pick(q.value for q in same)
        r.baselines = {k: pick(q.baselines[k] for q in same) for k in same[0].baselines if all(k in q.baselines for q in same)}
        r.data = "; ".join(q.data for q in same)
        r.spread = " | ".join(f"{n}: {q.spread}" for n, q in zip(names, same))
        r.note = "worse of two seen sessions, limit unchanged: " + " | ".join(f"{n} {q.value:.3g} ({q.note})" for n, q in zip(names, same))
        out.append(r)
    return out


def score(item, split, all_intervals=False):
    """all_intervals: also those the converter marks as no run, as the one locked run had them."""
    T = [t for t, why in zip(item.meta["run_times"], item.meta["not_runs"]) if all_intervals or not why]
    left_out = [f"{k + 1} ({why})" for k, why in enumerate(item.meta["not_runs"]) if why and not all_intervals]
    out = rows(session(item.recording, T), split, f"hrasko {item.name}" + (f", without interval {', '.join(left_out)}" if left_out else ""), len(T))
    return out


def run(ids):
    from ...data.manifest import load, scored
    if unlocked("hrasko"):
        out = score(load("hrasko", locked=True)[0], "locked")
    else:
        items = load("hrasko") + (load("hrasko", seen=True) if scored("hrasko") else [])
        out = worse_of([(i.name, score(i, "dev")) for i in items])
    return [r for r in out if r.id in ids]
