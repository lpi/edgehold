"""Does one ski really tip further than the other, or does one sensor say so? Four witnesses that fail in different ways.

    python -m edgehold.validate.grades.leftright [OUT.json]       Hrasko, both sessions, and a check on measured giant slalom motion; under a minute

Half the way from the middle of a left turn to the middle of the next right turn, per ski, in degrees, by
  roll    the roll rate alone, summed up. Wrong if the gyro's roll scale is wrong
  pitch   a ski that turns on snow at rate W and is tipped by E pitches at W sin E and yaws at W cos E, so E = atan(pitch rate / yaw rate). Never uses the roll rate
  force   both skis stand under one skier, so the force on them has nearly the same direction. If one is tipped further, the force leans differently in it. This gives only
          the DIFFERENCE between the skis, and uses the gyros only to know when a turn is on
  ours    analysis/attitude.py
`check()` runs the first three on real motion whose left and right edge are known, as it is and with one ski's edge or one gyro's roll scale changed on purpose."""
import json
import pathlib
import sys

import numpy as np

from ...analysis.attitude import attitude, learn_mount, still_moments
from ...analysis.filters import find_peaks, lowpass
from ...data.manifest import load
from ...frames import qconj, qrot

FS, SMOOTH, BELL = 100.0, 1.5, 12.0  # Hz, Hz, s
SURE = np.radians(25)  # rad/s: slower turning says nothing about pitch over yaw
low = lambda x: lowpass(x, FS, SMOOTH)


def flat(x):
    """x without its slow drift."""
    k = int(BELL * FS) // 2 * 2 + 1
    one = np.convolve(np.ones(len(x)), np.hanning(k), "same")
    return x - np.convolve(x, np.hanning(k), "same") / one


def witnesses(w, f, ours=None):
    """w, f: {"left": (T, 3), "right": ...} body rate without bias and specific force, in SKI axes (tip, left, up), 100 a second, same clock. -> dict of numbers in deg.
    Every number is the median, over neighbouring opposite turns, of half the way from one to the other, read in the 0.3 s around the moment of most tilt. The moments are
    taken once for both skis, from the sum of the two roll rates, so that no witness chooses its own."""
    w, f = ({s: low(v) for s, v in x.items()} for x in (w, f))
    roll = {s: np.cumsum(v[:, 0]) / FS for s, v in w.items()}
    both = flat(roll["left"] + roll["right"]) / 2
    top = sorted((int(i), s) for s in (1, -1) for i in find_peaks(s * both, int(0.5 * FS), np.radians(12)))
    pairs = [(i, j, b) for (i, a), (j, b) in zip(top[:-1], top[1:]) if a != b and j - i < 6 * FS]

    def half(x):
        at = lambda i: np.nanmean(x[max(i - 15, 0):i + 16]) if np.isfinite(x[max(i - 15, 0):i + 16]).any() else np.nan
        v = np.array([b * (at(j) - at(i)) / 2 for i, j, b in pairs])
        v = v[np.isfinite(v)]
        return float(np.degrees(np.median(v))) if len(v) >= 3 else np.nan
    out = {}
    for s in w:
        yaw = w[s][:, 2]
        out[s] = dict(roll=half(roll[s]), pitch=half(np.where(np.abs(yaw) > SURE, np.arctan2(w[s][:, 1] * np.sign(yaw), np.abs(yaw)), np.nan)))
        if ours is not None:
            out[s]["ours"] = half(ours[s])
    lean = {s: np.arctan2(f[s][:, 1], f[s][:, 2]) for s in f}
    return dict(left=out["left"], right=out["right"], diff={k: out["left"][k] - out["right"][k] for k in out["left"]} | dict(force=half(lean["left"] - lean["right"])), pairs=len(pairs))


NOMINAL = np.array([-1.0, 0, 0]), np.array([0, 1.0, 0])  # tip and left in the axes of both units. Every estimate of the long axis lies within 2.5 deg of it, and 2 deg matter 0.4 deg


def _at(t, x, u):
    return np.stack([np.interp(u, t, c) for c in np.asarray(x).T], 1)


def hrasko(seen, extra=None):
    """One row per run. extra: {"right": rad/s in sensor axes} is taken off that gyro first."""
    item = load("hrasko", seen=seen)[0]
    from ..rungs.r5c_axis import BEFORE, cut
    T = [q for q, why in zip(item.meta["run_times"], item.meta["not_runs"]) if not why]
    parts = [cut(item.recording, a - BEFORE, b) for a, b in T]
    for p in parts if extra else ():
        for s in p.streams:
            s.gyro = s.gyro - extra.get(s.side, 0.0)
    mount, rows = learn_mount(parts), []
    for p, (a, b) in zip(parts, T):
        att, t, one = attitude(p, None, mount), np.arange(a, b, 1 / FS), {}
        for side in ("left", "right"):
            s = p.stream(side, "ski")
            x, y = NOMINAL
            B = np.stack([x, y, np.cross(x, y)], 1)
            still = still_moments(s.t, s.acc, s.gyro, s.segments())
            bias = np.mean([q[2] for q in still], 0) if still else np.zeros(3)
            ok = np.isfinite(att[side].tilt)
            one[side] = (s.t, (s.gyro - bias) @ B, s.acc @ B, att[side].t[ok], att[side].tilt[ok])
        lags = np.arange(-0.3, 0.301, 0.01)  # the clocks of the two units are not tied: put them together by the yaw rate
        yaw = low(_at(one["right"][0], one["right"][1], t))[:, 2]
        lag = lags[np.argmax([np.corrcoef(low(_at(one["left"][0], one["left"][1], t + q))[:, 2], yaw)[0, 1] for q in lags])]
        at = dict(left=t + lag, right=t)
        w, f = ({s: _at(one[s][0], one[s][k], at[s]) for s in one} for k in (1, 2))
        r = witnesses(w, f, {s: np.interp(at[s], one[s][3], one[s][4]) if len(one[s][3]) else np.full(len(t), np.nan) for s in one})
        rows.append(r | dict(lag=float(lag), mean_dps={s: np.degrees(v.mean(0)).round(2).tolist() for s, v in w.items()}))
    return rows, mount


def check(files, tip=0.0, gain=1.0, noise_lag=0.0, turned=0.0, offset=(0, 0, 0)):
    """Measured motion as two perfect sensors on the skis would feel it. tip: the left ski rolls this share further (true). gain: the left gyro's roll scale (false).
    turned: rad by which the left long axis is wrong, sideways and up (false). offset: rad/s that the left gyro reads too much (false)."""
    from ...frames import X, Y, Z, qaxis, qmul
    from ...motion import G, Motion
    out = []
    for name in files:
        m = Motion.load(name)
        w, f, edge = {}, {}, m.edge.copy()
        t = np.arange(m.t[0], m.t[-1], 1 / FS)
        for k, s in enumerate(("left", "right")):
            q = m.q[:, k]
            wb, fb = qrot(qconj(q), m.w[:, k]), qrot(qconj(q), m.a[:, k] + np.array([0, 0, G]))
            if s == "left" and tip:
                a = tip * edge[:, k]
                r = qconj(qaxis(X, a))
                wb, fb = qrot(r, wb) + np.gradient(a, m.t)[:, None] * X, qrot(r, fb)
                edge[:, k] += a
            if s == "left":
                r = qmul(qaxis(Z, turned), qaxis(Y, turned))
                wb, fb = qrot(r, wb * np.array([gain, 1, 1]) + np.array(offset)), qrot(r, fb)
            w[s], f[s] = _at(m.t, wb, t + (noise_lag if s == "left" else 0)), _at(m.t, fb, t + (noise_lag if s == "left" else 0))
        r = witnesses(w, f, {s: np.interp(t, m.t, edge[:, k]) for k, s in enumerate(w)})
        out.append(r["diff"])
    return out


def main(argv=None):
    from .motions import GS
    out = {}
    names = [GS / f"{n}.motion.npz" for n in ("A1", "A2", "A3", "B1", "B2", "C1")]
    def mean(rows, k):  # over the runs that have a number
        v = np.array([r[k] for r in rows], float)
        v = v[np.isfinite(v)]
        return (float(v.mean()), float(v.std(ddof=1)) if len(v) > 1 else np.nan) if len(v) else (np.nan, np.nan)

    print("check on real motion: left minus right, deg, mean of 6 runs (SD); 'ours' is the truth here")
    for label, kw in (("as measured", {}), ("left ski tips 20 % further", dict(tip=.2)), ("left gyro reads 20 % too much roll", dict(gain=1.2)), ("left clock 0.05 s late", dict(noise_lag=-.05)),
                      ("left long axis 5 deg wrong, twice", dict(turned=np.radians(5))), ("left gyro 3.3 deg/s off in yaw", dict(offset=(0, 0, np.radians(3.3)))), ("same in pitch", dict(offset=(0, np.radians(3.3), 0)))):
        rows = check(names, **kw)
        out["check " + label] = {k: mean(rows, k) for k in ("ours", "roll", "pitch", "force")}
        print(f"{label:36s}", {k: "%.1f (%.1f)" % v for k, v in out["check " + label].items()})
    for seen in (False, True):
        rows, _ = hrasko(seen)
        out["s-izolaciou" if seen else "bez-izolacie"] = rows
        print("session", "s-izolaciou" if seen else "bez-izolacie", "left minus right:", {k: "%.1f (%.1f)" % mean([r["diff"] for r in rows], k) for k in ("ours", "roll", "pitch", "force")},
              "| left", {k: round(mean([r["left"] for r in rows], k)[0], 1) for k in ("ours", "roll", "pitch")}, "right", {k: round(mean([r["right"] for r in rows], k)[0], 1) for k in ("ours", "roll", "pitch")},
              "lag %.3f (%.3f)" % mean(rows, "lag"))
        print("  mean rate L", np.mean([r["mean_dps"]["left"] for r in rows], 0).round(2), "R", np.mean([r["mean_dps"]["right"] for r in rows], 0).round(2))
    path = pathlib.Path((argv or sys.argv[1:] or ["out/leftright.json"])[0])
    path.write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
