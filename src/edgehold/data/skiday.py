"""Check a ski day's files within minutes, while the slope is still there. Protocol and sheets: docs/first-ski-day.md.

  python -m edgehold.data.skiday new DIR      empty sheets to fill in
  python -m edgehold.data.skiday check DIR    what is wrong, and what to do about it
  python -m edgehold.data.skiday power        how many turns, runs and spots each question needs

A day is a folder: recordings (.skr) and small CSV sheets. Only numpy and the standard library, so it can run on a phone later.
The opening and closing routine of every run is: 10 s still, LEFT foot three stomps, RIGHT foot three stomps, three slow knee bends.
The checker looks at rates, gaps and labels only. It never prints edge travel, so checking the locked third day does not open it.
"""
from __future__ import annotations

import csv
import pathlib
import sys
from dataclasses import dataclass, replace

import numpy as np

from ..recording import read_skr

SHEETS = {
    "day.csv": "key,value",
    "runs.csv": "run,file,from_s,to_s,mount,intent,style,turns,notes",
    "video.csv": "clip,run,set,foot,fps,frame1,frame2,frame3",
    "clips.csv": "file,side,reclips,where,notes",
    "tracks.csv": "spot,kind,foot,load_n,length_mm,edge_deg,along_cm,depth_mm,depth_again_mm,width_mm,run,notes",
    "labels.csv": "clip,run,block,turn,frame,dir,label,washout,washout_frame,labeller,saw_data",
    "bands.csv": "run,turn,ski,band_mm,band_again_mm,notes",
    "arcs.csv": "arc,run,edge_deg,chord_m,sagitta_m,sagitta_again_m,notes",
    "bend.csv": "ski,support_mm,at_mm,load_kg,sag_mm,sag_again_mm,notes",
}
DAY_KEYS = ("date", "day_number", "skier", "mass_with_gear_kg", "ski_sidecut_m", "ski_length_cm", "ski_waist_mm", "ski_contact_mm", "sole_length_mm", "hinge_height_mm",
            "ski_unit_from_boot_centre_cm", "cuff_unit_above_hinge_cm", "snow", "snow_temp_c", "slope_deg", "place")
NEEDED = ("date", "day_number", "skier", "mass_with_gear_kg", "ski_sidecut_m", "snow", "slope_deg")

STILL_S, STOMPS = 7.0, 3  # 10 s are asked for; 7 undisturbed ones are enough
HIT = 7.0  # m/s^2 above or below gravity that counts as a stomp. Assumed: no stomp has been recorded yet
FAINT = 0.15  # inside one set of stomps, anything weaker than this share of the strongest is not a stomp. Assumed
PAUSE_S = 2.6  # a longer pause than this separates the left foot's stomps from the right foot's
SLIP_DEG = 8.0  # turn of the knee-bend axis in the sensor between start and end that counts as a slipped strap. Assumed; the re-clips replace it
VIDEO_SYS_S = 0.008  # contact as seen on film against the first rise in the signal. Assumed
G0 = 9.81


@dataclass
class Finding:
    level: str  # "REDO": repeat it before you leave. "FIX": the data are good, a label or a sheet is not. "NOTE"
    code: str
    where: str
    text: str


@dataclass
class Routine:
    """One opening or closing routine, host seconds."""
    still: tuple  # start and end of the quiet time
    stomps: dict  # side -> times of the stomps of that foot, as seen by the sensors on that leg
    up: dict  # (side, place) -> mean specific force while still, sensor axes
    bend: dict  # (side, place) -> (unit axis of the knee bends in sensor axes, how clearly one axis dominates, peak rate rad/s)
    bias: dict  # (side, place) -> mean gyro while still
    felt: dict  # (side, place) -> the foot whose stomps this sensor felt, going by left first, right second; None if only one foot was felt by any sensor
    end: float = 0.0


@dataclass
class VideoFit:
    """host time = offset + rate * (frame / fps)"""
    clip: str
    fps: float
    offset: float
    rate: float
    err_s: float  # honest 95 % bound, systematic part included
    n: int

    def host(self, frame):
        return self.offset + self.rate * np.asarray(frame, float) / self.fps


# ---------------------------------------------------------------- reading

def _num(s, default=np.nan):
    try:
        return float(str(s).replace(",", ".").strip())
    except ValueError:
        return default


def read_sheets(d):
    out = {}
    for name in SHEETS:
        p = pathlib.Path(d) / name
        rows = []
        if p.exists():
            with open(p, newline="", encoding="utf-8-sig") as f:  # spreadsheets add a mark at the start and may use semicolons
                text = f.read()
            sep = ";" if text.split("\n", 1)[0].count(";") > text.split("\n", 1)[0].count(",") else ","
            rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if not isinstance(v, list)} for r in csv.DictReader(text.splitlines(), delimiter=sep)]
        out[name] = [r for r in rows if any(r.values())]
    return out


def host_clock(s):
    """Host time of every sample, and the rate of the host clock against the sensor's. Arrival is late, never early, so the line runs along the earliest
    arrivals. Without arrival times the device clock is returned and rate is nan."""
    t, rate = s.t.copy(), np.nan
    for ep in np.unique(s.epoch):
        k, p = s.epoch == ep, s.host_pairs[s.host_pairs[:, 0] == ep, 1:] if len(s.host_pairs) else np.empty((0, 2))
        if len(p) < 4 or np.ptp(p[:, 0]) < 20:
            if len(p):
                t[k] += (p[:, 1] - p[:, 0]).min()
            continue
        x, late = p[:, 0] - p[0, 0], p[:, 1] - p[:, 0]
        b = np.minimum((x / x.max() * 12).astype(int), 11)
        q = np.array([[x[b == i][np.argmin(late[b == i])], late[b == i].min()] for i in np.unique(b)])
        slope = np.median([(q[j, 1] - q[i, 1]) / (q[j, 0] - q[i, 0]) for i in range(len(q)) for j in range(i + 1, len(q)) if q[j, 0] > q[i, 0]]) if len(q) > 1 else 0.0
        t[k] = s.t[k] + (late - slope * x).min() + slope * (s.t[k] - p[0, 0])
        rate = 1 + slope
    return t, rate


# ---------------------------------------------------------------- finding the routine

def _cells(t, x, edges):
    """Mean and variance of x (n x 3) in time cells. Empty cells are nan."""
    i = np.searchsorted(edges, t, "right") - 1
    ok = (i >= 0) & (i < len(edges) - 1)
    n = np.bincount(i[ok], minlength=len(edges) - 1).astype(float)
    n[n == 0] = np.nan
    m = np.stack([np.bincount(i[ok], c[ok], len(edges) - 1) / n for c in x.T], 1)
    v = np.stack([np.bincount(i[ok], c[ok] ** 2, len(edges) - 1) / n for c in x.T], 1) - m**2
    return m, v


def _hits(t, acc, a, b):
    """Stomps between a and b: (time of the first rise, size). The size is the largest departure from 1 g."""
    k = np.flatnonzero((t >= a) & (t <= b))
    if len(k) < 5:
        return []
    x, tt = np.abs(np.linalg.norm(acc[k], axis=1) - G0), t[k]
    out = []
    for i in np.argsort(-x):
        if x[i] < HIT:
            break
        if all(abs(tt[i] - u) > 0.35 for u, _ in out):
            j = i
            while j > 0 and x[j] > 0.3 * x[i] and tt[i] - tt[j] < 0.06:
                j -= 1
            u = tt[j] + (tt[j + 1] - tt[j]) * np.clip((0.3 * x[i] - x[j]) / max(x[j + 1] - x[j], 1e-9), 0, 1) if j < i else tt[i]
            out.append((float(u), float(x[i])))
    return sorted(out)


def _still_blocks(S, t0, t1):
    """Stretches of at least STILL_S in which every sensor is quiet."""
    edges = np.arange(t0, t1 + 0.5, 0.5)
    if len(edges) < 3:
        return []
    quiet = np.ones(len(edges) - 1, bool)
    for t, s in S.values():
        m, v = _cells(t, s.acc, edges)
        q = (np.sqrt(v.sum(1)) < 0.6) & (np.abs(np.linalg.norm(m, axis=1) - G0) < 1.0)
        if s.gyro is not None:
            m, v = _cells(t, s.gyro, edges)
            q &= (np.sqrt(v.sum(1)) < np.radians(6)) & (np.linalg.norm(m, axis=1) < np.radians(12))
        quiet &= q
    c = np.flatnonzero(np.diff(np.r_[0, quiet.astype(int), 0]))
    return [(edges[a], edges[b]) for a, b in zip(c[::2], c[1::2]) if edges[b] - edges[a] >= STILL_S]


def _bend(t, s, a, b, bias, others):
    """Axis of the knee bends between a and b in sensor axes, pointing left like the ski's y axis: a bend starts forwards."""
    if s.gyro is None:
        return None
    k = (t >= a) & (t <= b)
    for t2, s2 in others:  # stop as soon as a ski starts to move
        m = np.flatnonzero((t2 >= a) & (t2 <= b) & (np.linalg.norm(s2.gyro if s2.gyro is not None else np.zeros((len(t2), 3)), axis=1) > np.radians(40)))
        if len(m):
            k &= t < t2[m[0]] - 0.3
    if k.sum() < 20:
        return None
    # keep the movement from its first moment until 1.5 s of rest, or until the sensor is handled or the skier leaves
    edges = np.arange(a, t[k][-1] + 0.25, 0.25)
    m, v = _cells(t[k], s.gyro[k] - bias, edges)
    size = np.degrees(np.sqrt((m**2 + v).sum(1)))
    go = np.flatnonzero(size > 8)
    if len(go) == 0:
        return None
    rest = [i for i in range(go[0], len(size) - 5) if (size[i:i + 6] < 5).all()]
    wild = np.flatnonzero(size[go[0]:] > 150) + go[0]
    k &= (t >= edges[go[0]]) & (t < edges[min(rest[:1] + wild[:1].tolist() + [len(edges) - 1])])
    w = s.gyro[k] - bias
    if k.sum() < 20:
        return None
    dt = np.gradient(t[k])
    u, d, v = np.linalg.svd(w * np.sqrt(np.maximum(dt, 0))[:, None], full_matrices=False)
    ang = np.cumsum(w @ v[0] * dt)
    ax = v[0] * (1 if ang.mean() >= 0 else -1)
    return ax, float(d[0] / max(d[1], 1e-9)), float(np.percentile(np.abs(w @ v[0]), 95))


def routines(S):
    """All routines in a set of streams {(side, place): (host time, stream)}. A quiet stretch counts when stomps follow it."""
    if not S or any(len(t) == 0 for t, _ in S.values()):
        return []
    t0, t1 = max(t[0] for t, _ in S.values()), min(t[-1] for t, _ in S.values())
    sides = sorted({k[0] for k in S})
    out = []
    for a, b in _still_blocks(S, t0, t1):
        hits = {key: _hits(t, s.acc, b - 0.5, b + 32) for key, (t, s) in S.items()}
        chain = np.array(sorted(u for h in hits.values() for u, _ in h))
        if len(chain) == 0 or chain[0] > b + 18:
            continue
        cut = np.flatnonzero(np.diff(chain) > 7)  # the bends (7 s and more without a hit) end the chain
        chain = chain[:cut[0] + 1] if len(cut) else chain
        last = chain[-1]
        if last - chain[0] > 16 or 1 + np.sum(np.diff(chain) > 0.2) > 9:  # somebody stood still and then set off: that is skiing, not stomping
            continue
        split = np.flatnonzero(np.diff(chain) > PAUSE_S)
        mid = (chain[split[0]] + chain[split[0] + 1]) / 2 if len(split) else np.inf
        st, felt = {}, {}
        for key, h in hits.items():
            h = [x for x in h if x[0] <= last + 0.02]
            g = [[x for x in h if x[0] < mid], [x for x in h if x[0] >= mid]]
            size = [np.median([z for _, z in x]) if x else 0.0 for x in g]
            i = int(size[1] > size[0])
            felt[key] = ("left", "right")[i]
            st[key] = [u for u, z in g[i] if z >= FAINT * max(size)]
        foot = lambda key: felt[key]
        if len(set(felt.values())) == 1:  # one leg, or one foot only: the order says nothing, so the labels have to be believed
            felt = dict.fromkeys(felt)
            foot = lambda key: key[0]
        by_foot = {sd: [] for sd in sides}
        for p in ("ski", "shell", "cuff", "leg"):  # a stomp counts if any sensor on that leg felt it; the time comes from the one nearest to the snow
            for key in (k for k in S if k[1] == p and foot(k) in by_foot):
                by_foot[foot(key)] += [u for u in st[key] if all(abs(u - x) > 0.3 for x in by_foot[foot(key)])]
        st = {sd: sorted(v) for sd, v in by_foot.items()}
        if sum(map(len, st.values())) < 2:
            continue
        if out and abs(out[-1].end - last - 10) < 0.5:  # the quiet stretch was broken in two: the later part is the one before the stomps
            out.pop()
        up, bias, bend = {}, {}, {}
        for key, (t, s) in S.items():
            k = (t >= a + 0.5) & (t <= b - 0.5)
            up[key] = s.acc[k].mean(0) if k.any() else np.full(3, np.nan)
            bias[key] = s.gyro[k].mean(0) if s.gyro is not None and k.any() else np.zeros(3)
        skis = [v for k, v in S.items() if k[1] == "ski"]
        for key, (t, s) in S.items():
            r = _bend(t, s, last + 0.8, last + 14, bias[key], skis)
            if r:
                bend[key] = r
        out.append(Routine((float(a), float(b)), st, up, bend, bias, felt, last + 10.0))
    return out


def mount_change(a, b, key):
    """Degrees the sensor turned on the boot between two routines: (turn or tip of the knee-bend axis, change of pitch about it). The second also holds posture."""
    if a is None or b is None or key not in a.bend or key not in b.bend or min(a.bend[key][1], b.bend[key][1]) < 2.5:
        return None
    x, y = a.bend[key][0], b.bend[key][0]
    turn = np.degrees(np.arccos(np.clip(x @ y, -1, 1)))
    f = lambda ax, up: np.arctan2(np.cross(ax, [1.0, 0, 0]) @ up, np.cross(np.cross(ax, [1.0, 0, 0]), ax) @ up * -1)
    return float(turn), float(np.degrees(np.angle(np.exp(1j * (f(x, a.up[key]) - f(y, b.up[key]))))))


# ---------------------------------------------------------------- video

def fit_video(rows, stomps):
    """rows of video.csv for one clip; stomps(run, set, foot) -> sensor times. Returns VideoFit or a text saying why not."""
    fps = {_num(r["fps"]) for r in rows}
    if len(fps) != 1 or not next(iter(fps)) > 0:
        return "the frame rate is missing, or not the same in every row"
    fps = fps.pop()
    tv, th = [], []
    for r in rows:
        f = np.array([_num(r.get(f"frame{i}")) for i in (1, 2, 3)])
        s = np.asarray(stomps(r["run"], r["set"], r["foot"]), float)
        if np.isnan(f).any() or len(s) != 3:
            continue
        if len(s) == 3 and (ratio := np.ptp(s) / max(np.ptp(f) / fps, 1e-9)) and not 0.9 < ratio < 1.1:
            true = min((24, 25, 30, 50, 60, 100, 120, 200, 240), key=lambda x: abs(np.log(x * ratio / fps)))
            return f"stomps are {np.ptp(s):.2f} s apart on the sensor and {np.ptp(f) / fps:.2f} s on film: the camera's true frame rate is probably {true}, not {fps:g}"
        tv += list(f / fps)
        th += list(s)
    if len(tv) < 3:
        return "no set of three stomps is known both on film and on the sensor"
    tv, th = np.array(tv), np.array(th)
    long = np.ptp(tv) > 20
    rate, off = np.polyfit(tv, th, 1) if long else (1.0, np.mean(th - tv))
    r = th - off - rate * tv
    n, dof = len(tv), len(tv) - (2 if long else 1)
    s = max(np.sqrt((r**2).sum() / dof), 1 / fps / np.sqrt(12))
    tq = {1: 12.7, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31, 9: 2.26, 10: 2.23}.get(dof, 2.0 if dof > 30 else 2.2)
    if s > 0.04:
        return f"film and sensor disagree by {1e3 * s:.0f} ms from stomp to stomp: check the frame numbers, and that left and right are not mixed up"
    return VideoFit(rows[0]["clip"], fps, float(off), float(rate), float(tq * s / np.sqrt(n) * (2 if long else 1) + VIDEO_SYS_S), n)


def lateness(switch_times, label_times, err_s, window=0.6):
    """Saboteur S6. How late our turn switches are against the filmed ones: (median s, 95 % bound, n). The bound holds the spread and the film's own error."""
    e, l = np.asarray(switch_times, float), np.asarray(label_times, float)
    d = np.array([e[np.argmin(abs(e - x))] - x for x in l]) if len(e) else np.empty(0)
    d = d[np.abs(d) < window]
    if len(d) < 5:
        return np.nan, np.nan, len(d)
    return float(np.median(d)), float(1.96 * 1.253 * d.std(ddof=1) / np.sqrt(len(d)) + err_s), len(d)


# ---------------------------------------------------------------- the check

def _name(key):
    return f"{key[0]} {key[1]}"


def check_streams(name, S, rates, span, add):
    for key, (t, s) in S.items():
        w = f"{name}, {_name(key)}"
        if len(t) < 50:
            add("REDO", "empty", w, "There are almost no samples.")
            continue
        seg = [q for q in s.segments() if q.stop - q.start > 50]
        dev = np.median([(s.index[q.stop - 1] - s.index[q.start]) / (s.t[q.stop - 1] - s.t[q.start]) for q in seg]) if seg else np.nan
        said, r = s.head["rate_hz"], rates[key]
        if np.isfinite(r) and abs(r - 1) > 0.002:
            add("FIX", "rate", w, f"The sensor's clock runs {100 * (1 / r - 1):+.1f} % against the phone: it says {dev:.1f} samples a second, the phone counts {dev / r:.1f}. Use phone time, never the sensor's own.")
        elif abs(dev / said - 1) > 0.02:
            add("FIX", "rate", w, f"The file says {said:g} samples a second, the time stamps say {dev:.1f}. Use the time stamps.")
        if np.isnan(r):
            add("NOTE", "no_phone_clock", w, "No phone times in this file, so the sensor's clock cannot be checked. Only the stomps tie it to the others.")
        a, b = span or (t[0], t[-1])
        k = (t >= a) & (t <= b)
        step = 1 / (dev if np.isfinite(dev) else said)
        gaps = np.diff(np.r_[a, t[k], b]) - step if k.any() else np.array([b - a])
        gaps = gaps[gaps > 3 * step]
        lost, worst = gaps.sum() / max(b - a, 1e-9), gaps.max(initial=0)
        if lost > 0.05 or worst > 1.0:
            add("REDO", "gap", w, f"{100 * lost:.1f} % of the skiing is missing, longest hole {worst:.1f} s.")
        elif lost > 0.01 or worst > 0.3:
            add("NOTE", "gap", w, f"{100 * lost:.1f} % of the skiing is missing, longest hole {worst:.1f} s. Those turns will be left out.")
        c = s.clipped[k].mean() if k.any() else 0
        if c > 0.001:
            add("REDO" if c > 0.01 else "NOTE", "clip", w, f"{100 * c:.2f} % of samples while skiing are at the end of the range. Choose a larger range ({s.head['acc']['range_g']:g} g now).")
        if said < 50:
            add("NOTE", "slow", w, f"{said:g} samples a second is too slow to time a stomp well.")


def check_routines(name, run, add):
    S = {k: v for k, v in run["S"].items()}
    sides = sorted({k[0] for k in S})
    for which, r in (("start", run["start"]), ("end", run["stop"])):
        w = f"{name}, {which}"
        if r is None:
            add("REDO", "routine", w, "No 10 s still followed by stomps was found here. Without it, film and sensors cannot be put on one clock at this end.")
            continue
        for sd in sides:
            n = len(r.stomps[sd])
            if n != STOMPS:
                add("REDO", "stomp", f"{w}, {sd} foot", f"{n} stomps found instead of {STOMPS}. Look at the film: was one too soft, or not done?")
        wrong = [k for k, f in r.felt.items() if f and f != k[0]]
        if wrong and len(wrong) == len(r.felt):
            add("FIX", "swapped", w, "Every sensor felt the stomps of the other foot. Either left and right are swapped on all of them, or the right foot went first. The film or the photo decides.")
        elif wrong:
            add("FIX", "swapped", w, f"Labelled wrongly: {', '.join(map(_name, wrong))}. Each felt the stomps of the other foot. Correct the side in the file's header, not in the sheet.")
        for key, (t, s) in S.items():
            g = np.linalg.norm(r.up[key])
            if abs(g / G0 - 1) > 0.03:
                add("FIX", "gravity", f"{w}, {_name(key)}", f"Standing still it reads {g:.2f} instead of 9.81 m/s². Do the six-sides test at home and correct the scale.")
            b = np.degrees(np.linalg.norm(r.bias[key]))
            if b > 5:
                add("NOTE", "gyro_zero", f"{w}, {_name(key)}", f"The gyro reads {b:.1f} °/s while still. Fine if it is steady, but allow the sensor to cool down before the next run.")
        for sd in sides:
            c, k = r.bend.get((sd, "cuff")), r.bend.get((sd, "ski"))
            if (sd, "ski") in S and k and k[2] > np.radians(10) and (c is None or k[2] > 2 * c[2]):
                add("FIX", "place", f"{w}, {sd}", "The sensor called 'ski' tipped during the knee bends and the one called 'cuff' did not. Their labels are swapped.")
            if (sd, "cuff") in S and S[sd, "cuff"][1].gyro is not None and (c is None or max(c[2], k[2] if k else 0) < np.radians(10)):
                add("NOTE", "bend", f"{w}, {sd}", "The three knee bends were not found, so a slipped strap cannot be seen here.")
    if run["start"] and run["stop"]:
        for key in S:
            if key[1] == "cuff" and (m := mount_change(run["start"], run["stop"], key)) and m[0] > SLIP_DEG:
                add("REDO", "slipped", f"{name}, {_name(key)}", f"The sensor turned about {m[0]:.0f}° on the boot during the run. Tighten the strap, mark its place with tape and repeat.")
    if (len(S) > 1) and run["start"] and run["stop"]:
        for sd in sides:
            both = [k for k in S if k[0] == sd]
            if len(both) == 2:
                d = [offset_between(S, both, r) for r in (run["start"], run["stop"])]
                if all(x is not None for x in d) and max(map(abs, d)) > 0.03:
                    add("FIX", "clock", f"{name}, {sd}", f"The same stomps come {1e3 * d[0]:+.0f} ms (start) and {1e3 * d[1]:+.0f} ms (end) later in '{both[1][1]}' than in '{both[0][1]}'. Shift by the stomps before comparing.")


def offset_between(S, keys, r):
    """How much later the second sensor of a leg feels the same stomps, s."""
    out = []
    for u in r.stomps[keys[0][0]]:
        h = [_hits(S[k][0], S[k][1].acc, u - 0.3, u + 0.3) for k in keys]
        if all(h):
            out.append(max(h[1], key=lambda z: z[1])[0] - max(h[0], key=lambda z: z[1])[0])
    return float(np.median(out)) if len(out) >= 2 else None


def load_run(path, row):
    rec = read_skr(path)
    S, rates = {}, {}
    a, b = _num(row.get("from_s")), _num(row.get("to_s"))
    for s in rec.streams:
        t, r = host_clock(s)
        key = (s.side, s.head["place"])
        if key[0] == "none" or key in S and abs(s.head.get("x_m", 0)) >= abs(S[key][1].head.get("x_m", 0)):
            continue
        S[key], rates[key] = (t, s), r
    if S and (np.isfinite(a) or np.isfinite(b)):  # several runs in one file: seconds from the start of the file
        z = min(t[0] for t, _ in S.values() if len(t))
        for key, (t, s) in list(S.items()):
            k = (t >= z + (a if np.isfinite(a) else -1)) & (t <= z + (b if np.isfinite(b) else np.inf))
            S[key] = (t[k], _cut(s, k))
    _tie(S, rates)
    R = routines(S)
    start, stop = _which(S, R)
    return dict(row=row, rec=rec, S=S, rates=rates, start=start, stop=stop, span=(start.end, stop.still[0]) if start and stop and stop.still[0] > start.end else None)


def _moving(S, a, b):
    """Seconds between a and b in which a sensor turns and shakes the way it does in skiing, not on a lift."""
    t, s = max(S.values(), key=lambda x: x[1].gyro is not None)
    x, least = (s.gyro, np.radians(25)) if s.gyro is not None else (s.acc, 2.5)
    if b - a < 1:
        return 0.0
    m, v = _cells(t, x, np.arange(a, b, 0.5))
    return 0.5 * float(np.sum(np.sqrt((v + (m**2 if s.gyro is not None else 0)).sum(1)) > least))


def _which(S, R):
    """(opening, closing) routine of the run. The run lies where the most skiing is, so a failed set that was repeated, or steps on the spot before the
    lift, are passed over. Of several sets on one side the complete one nearest to the run is taken."""
    if not R:
        return None, None
    ends = [max(t[0] for t, _ in S.values()), *[r.end for r in R]], [*[r.still[0] for r in R], min(t[-1] for t, _ in S.values())]
    ski = [_moving(S, a, b) for a, b in zip(*ends)]
    i = int(np.argmax(ski))
    full = lambda r: all(len(v) == STOMPS for v in r.stomps.values())
    before = [R[j] for j in range(i - 1, -1, -1) if sum(ski[j + 1:i]) < 10]
    after = [R[j] for j in range(i, len(R)) if sum(ski[i + 1:j + 1]) < 10]
    return tuple(next((r for r in x if full(r)), x[0] if x else None) for x in (before, after))


def _tie(S, rates):
    """Loggers without phone times each run on their own clock. Line them up by how much they shake: first to 0.1 s over the whole file, then to 0.01 s."""
    ref = next((k for k in S if np.isfinite(rates[k])), next(iter(S), None))
    for key in S:
        if key == ref or np.isfinite(rates[key]) or min(len(S[key][0]), len(S[ref][0])) < 100:
            continue
        t, s = S[key]
        t = t - t[0] + S[ref][0][0]
        for cell, reach in ((0.1, np.inf), (0.01, 0.2)):
            shake = []
            for x, u in ((S[ref][0], S[ref][1]), (t, s)):
                y = np.minimum(np.abs(np.linalg.norm(u.acc, axis=1) - G0), 20)
                i = ((x - S[ref][0][0]) / cell).astype(int) + 1
                z = np.zeros(max(i.max(), 0) + 2)
                np.maximum.at(z, np.maximum(i, 0), y)
                shake.append(z - z.mean())
            n = 2 ** int(np.ceil(np.log2(sum(map(len, shake)))))
            c = np.fft.irfft(np.fft.rfft(shake[0], n) * np.conj(np.fft.rfft(shake[1], n)), n)
            lag = np.where(np.arange(n) > n // 2, np.arange(n) - n, np.arange(n)) * cell
            t = t + lag[np.argmax(np.where(np.abs(lag) <= reach, c, -np.inf))]
        S[key] = (t, s)


def _cut(s, k):
    return replace(s, t=s.t[k], t_raw=s.t_raw[k], acc=s.acc[k], gyro=None if s.gyro is None else s.gyro[k], index=s.index[k], epoch=s.epoch[k], segment=s.segment[k],
                   clipped=s.clipped[k], temp_c=s.temp_c[k])


def check_day(d):
    d = pathlib.Path(d)
    sheets, F = read_sheets(d), []
    add = lambda *a: F.append(Finding(*a))
    info = {r.get("key", ""): r.get("value", "") for r in sheets["day.csv"]}
    if miss := [k for k in NEEDED if not info.get(k)]:
        add("FIX", "sheet", "day.csv", "Still empty: " + ", ".join(miss) + ".")
    runs = {}
    if not sheets["runs.csv"]:
        add("REDO", "sheet", "runs.csv", "No runs are listed.")
    for row in sheets["runs.csv"]:
        name = "run " + row.get("run", "?")
        p = d / row.get("file", "")
        if not p.is_file():
            add("REDO", "file", name, f"The file '{row.get('file', '')}' is not here. Copy it from the phone or the sensor before you leave.")
            continue
        try:
            run = load_run(p, row)
        except Exception as e:  # any unreadable file must be reported, not stop the check of the others
            add("REDO", "file", name, f"'{p.name}' cannot be read: {e}.")
            continue
        runs[row.get("run", "?")] = run
        if run["rec"].bad_bytes:
            add("NOTE", "file", name, f"{run['rec'].bad_bytes} damaged bytes were skipped.")
        if not run["S"]:
            add("REDO", "file", name, "No boot or ski sensor is in this file.")
            continue
        if not any(k[1] == "ski" for k in run["S"]) or not any(k[1] == "cuff" for k in run["S"]):
            add("NOTE", "one_place", name, "Only one place is recorded. Cuff against ski needs both on the same leg.")
        check_streams(name, run["S"], run["rates"], run["span"], add)
        check_routines(name, run, add)
        g = run["rec"].gnss
        if len(g) < 10:
            add("NOTE", "speed", name, "No phone speed in this file. Radius and load then come from the cord and the scales only.")
    videos = _check_video(sheets["video.csv"], runs, add)
    _check_labels(sheets["labels.csv"], videos, runs, add)
    _check_tracks(sheets["tracks.csv"], add, info)
    _check_bands(sheets["bands.csv"], info, add)
    reclips = _check_reclips(d, sheets["clips.csv"], add)
    return dict(path=d, info=info, sheets=sheets, runs=runs, videos=videos, reclips=reclips, findings=F)


def _check_video(rows, runs, add):
    out = {}
    if not rows:
        add("NOTE", "video", "video.csv", "No filmed stomps are entered yet. Keep the clips. Without them a constant delay of our turn times cannot be seen.")

    def stomps(run, which, foot):
        r = runs.get(run, {}).get("start" if which == "start" else "stop")
        return r.stomps.get(foot, []) if r else []

    for clip in dict.fromkeys(r["clip"] for r in rows):
        f = fit_video([r for r in rows if r["clip"] == clip], stomps)
        if isinstance(f, str):
            add("FIX", "video", clip, f[0].upper() + f[1:] + ".")
        else:
            out[clip] = f
            if f.err_s > 0.03:
                add("NOTE", "video", clip, f"Film and sensors are tied to within {1e3 * f.err_s:.0f} ms only. Film at 120 or 240 frames a second.")
    return out


LABELS = ("clean", "partly", "skidded", "wedge", "unsure")
WASHOUT = ("none", "left", "right", "both", "unsure")  # the ski whose tail let go in a turn that started clean


def _check_labels(rows, videos, runs, add):
    if not rows:
        return
    if bad := sorted({r["label"] for r in rows} - set(LABELS)):
        add("FIX", "label", "labels.csv", f"Unknown words: {', '.join(bad)}. Use {', '.join(LABELS)}.")
    if bad := sorted({r.get("washout", "") for r in rows} - {"", *WASHOUT}):
        add("FIX", "label", "labels.csv", f"Unknown words under washout: {', '.join(bad)}. Use {', '.join(WASHOUT)}.")
    for x, y in zip(rows, [*rows[1:], {}]):
        f, a, b = _num(x.get("washout_frame")), _num(x.get("frame")), _num(y.get("frame")) if y.get("clip") == x["clip"] else np.inf
        if x.get("washout") in ("left", "right", "both") and np.isnan(f):
            add("FIX", "label", f"{x['clip']}, turn {x.get('turn')}", "A tail washed out, but the frame in which it let go is missing.")
        elif np.isfinite(f) and not a <= f <= b:
            add("FIX", "label", f"{x['clip']}, turn {x.get('turn')}", "The tail is said to let go outside this turn. Check the frame numbers.")
    if any(r.get("saw_data", "").lower() not in ("no", "n") for r in rows):
        add("FIX", "blind", "labels.csv", "Some labels are not marked saw_data = no. Labels by a person who has seen the sensor data do not count as a test.")
    for clip in dict.fromkeys(r["clip"] for r in rows):
        q = sorted((r for r in rows if r["clip"] == clip), key=lambda r: _num(r["frame"]))
        if any(x["dir"] == y["dir"] for x, y in zip(q[:-1], q[1:])):
            add("FIX", "label", clip, "Two turns in a row have the same direction. One was missed or a direction is wrong.")
        if clip in videos and (sp := runs.get(q[0]["run"], {}).get("span")):
            t = videos[clip].host([_num(r["frame"]) for r in q])
            if t.min() < sp[0] - 5 or t.max() > sp[1] + 5:
                add("FIX", "label", clip, "Some labelled turns fall outside the skiing on the sensor clock. Check the run number and the frame numbers.")


def host_labels(day):
    """Labelled turns on the phone clock: run -> list of {t, dir, label, washout, t_washout, err_s}. t is the switch into the turn; t_washout is None if no tail let go."""
    out = {}
    for r in day["sheets"]["labels.csv"]:
        if f := day["videos"].get(r["clip"]):
            w = _num(r.get("washout_frame"))
            out.setdefault(r["run"], []).append(dict(t=float(f.host(_num(r["frame"]))), dir=r["dir"], label=r["label"], washout=r.get("washout") or None,
                                                     t_washout=float(f.host(w)) if np.isfinite(w) else None, err_s=f.err_s))
    return {k: sorted(v, key=lambda x: x["t"]) for k, v in out.items()}


def slip_from_band(band_mm, contact_mm=1400.0):
    """Slip angle in rad of a ski that brushed a band this wide, square to its travel: sin(angle) = width / contact length (b1-skid's proposal). A clean groove
    is a few cm wide by itself, so below about 2 deg this says nothing."""
    return np.arcsin(np.clip(np.asarray(band_mm, float) / contact_mm, 0, 1))


def host_bands(day):
    """Measured slip per turn: run -> list of {turn, ski, slip (rad)}. The turn number is the one in labels.csv."""
    L = _num(day["info"].get("ski_contact_mm"))
    out = {}
    for r in day["sheets"]["bands.csv"]:
        w = np.array([_num(r.get(k)) for k in ("band_mm", "band_again_mm")])
        if np.isfinite(w).any():
            out.setdefault(r["run"], []).append(dict(turn=r.get("turn"), ski=r.get("ski"), slip=float(slip_from_band(np.nanmean(w), L if np.isfinite(L) else 1400.0))))
    return out


def _check_bands(rows, info, add):
    if rows and not np.isfinite(_num(info.get("ski_contact_mm"))):
        add("FIX", "sheet", "day.csv", "Track bands need the ski's contact length: ski_contact_mm is empty.")
    for r in rows:
        w = _num(r.get("band_mm"))
        if not 5 <= w <= 1500 or r.get("ski") not in ("left", "right") or not r.get("turn"):
            add("FIX", "band", f"run {r.get('run')}, turn {r.get('turn')}", "A band needs its turn, its ski (left or right) and a width in millimetres.")


def reading_error(rows, a, b):
    """SD of one reading from pairs read twice, and the number of pairs."""
    d = np.array([_num(r.get(a)) - _num(r.get(b)) for r in rows])
    d = d[np.isfinite(d)]
    return (float(np.sqrt((d**2).mean() / 2)) if len(d) else np.nan), len(d)


def _check_tracks(rows, add, info=None):
    if not rows:
        return
    for r in rows:
        w, e, b, a = f"spot {r.get('spot')}", _num(r.get("depth_mm")), _num(r.get("width_mm")), _num(r.get("edge_deg"))
        if np.isnan(e) or np.isnan(a) or r.get("kind") != "groove" and not len(track_loads([r], info)[0]):
            add("FIX", "track", w, "Depth, edge, length and load (or 'one' or 'two' feet) are all needed. One without the others tests nothing.")
            continue
        if e < 0.3 or e > 60:
            add("FIX", "track", w, f"A depth of {e:g} mm is unlikely. Is it in millimetres?")
        elif np.isfinite(b) and b > 0 and 8 < a < 80 and abs(b * np.sin(2 * np.radians(a)) / 2 - e) > max(1.5, 0.5 * e):  # base and sidewall leave a square corner
            add("FIX", "track", w, f"A clean {a:.0f}° groove {b:g} mm wide is {b * np.sin(2 * np.radians(a)) / 2:.1f} mm deep, not {e:g}. One of the three is wrong, or the ski skidded.")
    sd, n = reading_error(rows, "depth_mm", "depth_again_mm")
    if n < 5:
        add("NOTE", "track", "tracks.csv", f"Only {n} spots were read twice. The reading error is subtracted later, so it has to be known: read at least 5 twice.")
    q = track_loads(rows, info)[0]
    if len(q) and q.max() < 3 * q.min():
        add("REDO", "track", "tracks.csv", "Load and edge hardly vary. Press the plate lightly and hard, or how pressure grows with depth stays undecided.")


def track_loads(rows, info=None):
    """(q in N/m, depth in m) of every complete row, q = base force per metre x sin(edge). load_n is the force along the base's own normal. Where it is empty and
    somebody stood on 'one' or 'two' feet across the slope, it is their weight x cos(edge - slope). Grooves need a load worked out later from speed and radius."""
    info, out = info or {}, []
    for r in rows:
        F, L, a, e = (_num(r.get(k)) for k in ("load_n", "length_mm", "edge_deg", "depth_mm"))
        if np.isnan(F) and r.get("foot") in ("one", "two"):
            F = _num(info.get("mass_with_gear_kg")) * G0 * np.cos(np.radians(a - _num(info.get("slope_deg")))) / (1 if r["foot"] == "one" else 2)
        if np.isfinite([F, L, a, e]).all() and L > 0:
            out.append((F / (L * 1e-3) * np.sin(np.radians(a)), e * 1e-3))
    v = np.array(out, float).reshape(-1, 2)
    return v[:, 0], v[:, 1]


def _check_reclips(d, rows, add):
    """Knee-bend axis and up direction of every re-clip. The spread is the mounting error a user makes every morning."""
    out = []
    for r in rows:
        p = d / r.get("file", "")
        if not p.is_file():
            add("REDO", "file", "re-clips", f"The file '{r.get('file', '')}' is not here.")
            continue
        try:
            s = read_skr(p).stream(r.get("side", "right"), "cuff")
        except (KeyError, ValueError) as e:
            add("REDO", "file", "re-clips", f"'{p.name}' cannot be used: {e}.")
            continue
        got, want = reclip_axes(s), int(_num(r.get("reclips"), 5))
        if len(got) != want:
            add("REDO", "reclip", p.name, f"{len(got)} re-clips with still time and knee bends found, {want} written down.")
        if len(got) > 2:
            m = np.mean([a for a, _ in got], 0)
            ang = [np.degrees(np.arccos(np.clip(a @ m / np.linalg.norm(m), -1, 1))) for a, _ in got]
            out.append(dict(file=p.name, n=len(got), rms_deg=float(np.sqrt(np.sum(np.square(ang)) / (len(ang) - 1))), worst_deg=float(max(ang))))
    return out


def reclip_axes(s):
    """(knee-bend axis, up) for every '10 s still, then three knee bends' in a cuff stream."""
    if s.gyro is None or len(s.t) < 100:
        return []
    S, out = {("x", "cuff"): (s.t, s)}, []
    blocks = _still_blocks(S, s.t[0], s.t[-1])
    for i, (a, b) in enumerate(blocks):
        k = (s.t >= a + 0.5) & (s.t <= b - 0.5)
        end = min(b + 12, blocks[i + 1][0] if i + 1 < len(blocks) else np.inf)
        r = _bend(s.t, s, b - 0.5, end, s.gyro[k].mean(0), [])
        if r and r[1] > 2.5 and r[2] > np.radians(10):
            out.append((r[0], s.acc[k].mean(0)))
    return out


# ---------------------------------------------------------------- how much is enough

LAWS = ("no ceiling", "ceiling", "sum")


def depth_of(q, law, H, S=0.0):
    """Edge depth (m) on fresh snow for q = base force per metre x sin(edge), N/m, while the wetted width is less than the ski's. The pressure at depth z is
    H z ("no ceiling"), min(H z, S) ("ceiling", SPEC.md 4.2) or S + H z ("sum", how Federolf wrote his plate tests, ETH thesis 2005)."""
    q = np.asarray(q, float)
    if law == "ceiling":
        return np.where(q <= S * S / (2 * H), np.sqrt(2 * q / H), q / S + S / (2 * H))
    return (np.sqrt(S * S + 2 * H * q) - S) / H if law == "sum" else np.sqrt(2 * q / H)


def pressure_law(q, e, read_err=0.5e-3, scatter=0.15):
    """Which of the three laws do measured depths e (m) at loads q follow? H and S free. Returns ({law: (misfit, H, S)}, verdict, S_min).
    Verdict: the law that beats both others by 2 in log-likelihood; "bends" when pressure does not simply grow with depth but two laws explain it alike; or
    "none needed", which does not prove that there is no ceiling, only that any ceiling lies above S_min (Pa)."""
    q, e = np.asarray(q, float), np.asarray(e, float)
    H, S = np.geomspace(2e6, 1e10, 61), np.geomspace(5e3, 3e6, 56)
    h, s = H[:, None, None], S[None, :, None]
    fit, cut = {}, {}
    for law in LAWS:
        m = depth_of(q, law, h, s if law != "no ceiling" else np.zeros((1, 1, 1)))
        v = read_err**2 + (scatter * m) ** 2
        c = ((e - m) ** 2 / v + np.log(v)).sum(-1) / 2
        i = np.unravel_index(np.argmin(c), c.shape)
        fit[law], cut[law] = (float(c[i]), float(H[i[0]]), float(S[i[1]]) if law != "no ceiling" else 0.0), c.min(0)
    base = fit["no ceiling"][0]
    order = sorted(LAWS, key=lambda k: fit[k][0])
    best = fit[order[0]][0]
    verdict = "none needed" if best > base - 2 else order[0] if best < fit[order[1]][0] - 2 else "bends"
    ok = np.flatnonzero(cut["ceiling"] < base + 2)
    return fit, verdict, float(S[ok[0]]) if len(ok) else float(S[-1])  


# spreads already measured, with their source
SPREAD = dict(
    travel_run_sd=0.96,  # deg, run means of edge travel, one skier, 9 runs, ski sensors: est-b real_plane.txt
    travel_turn_sd=3.6,  # deg, turn to turn inside a run, same source
    shin_leg_sd=3.8,  # deg, shin minus foot travel, per run and leg, suit data: est-b travel_real.txt
    lag_run_sd=(0.028, 0.059),  # s, boot lag: est-b real_left_right, skier-b real_repeat
    speed_sd=0.77,  # m/s, phone speed (median error 0.52): PMC12349078
    ratio_sd=0.11,  # sidecut ratio at 30 deg edge: est-b followup.txt
    slip_block_sd=5.0, slip_turn_sd=10.0, slip_apart=14.0,  # deg, phone recordings with hand labels: b1-skid
)


def power(rng=None, trials=100):
    """Rows (question, design, what it can show). Simulated where no formula exists; inputs are SPREAD and stated assumptions."""
    rng = rng or np.random.default_rng(1)
    chi = lambda dof: rng.chisquare(dof, 200000) / dof
    out = []
    # 1 track depth. Plate: 100 mm long, 45 deg, pushed along its own normal. Prints: standing on one or two skis on a 12 deg slope. Grooves: carved
    plate = lambda n: np.array([F / 0.10 * np.sin(np.pi / 4) for F in (50, 100, 200, 400) for _ in range(n)])
    prints = lambda n: np.array([N * np.cos(np.radians(a - 12)) * np.sin(np.radians(a)) for N in (300, 600) for a in (15, 25, 40) for _ in range(n)])
    grooves = lambda n: np.array([N / np.cos(np.radians(a)) * np.sin(np.radians(a)) for N, a in ((700, 30), (900, 40)) for _ in range(n)])
    snows = (("ceiling", 0.16e9, 0.086e6), ("ceiling", 0.16e9, 0.30e6), ("ceiling", 1.1e9, 1.3e6), ("sum", 0.026e9, 0.058e6), ("no ceiling", 0.16e9, 0.0))
    for name, q in (("6 prints x 3", prints(3)), ("plate, 4 loads x 3", plate(3)), ("plate 4 x 3 + 6 prints x 3 + 2 grooves x 5", np.r_[plate(3), prints(3), grooves(5)])):
        for law, H, S in snows:
            got = [pressure_law(q, depth_of(q, law, H, S) * np.exp(rng.normal(0, 0.15, len(q))) + rng.normal(0, 0.5e-3, len(q)))[1:] for _ in range(trials)]
            v, low = [g[0] for g in got], np.array([g[1] for g in got])
            seen = f"seen {100 * np.mean([x != 'none needed' for x in v]):.0f} %, named {100 * np.mean([x == law for x in v]):.0f} %" if S else f"false alarm {100 * np.mean([x != 'none needed' for x in v]):.0f} %"
            out.append((f"r3c: how pressure grows with depth: {name}", f"{law}, H {H / 1e9:g} N/mm3" + (f", S {S / 1e3:.0f} kPa" if S else ""),
                        f"{seen}; ceilings below {np.median(low) / 1e3:.0f} kPa ruled out" + (f" (wrongly {100 * np.mean(low > 1.09 * S):.0f} %)" if law == "ceiling" else "")))
    # 2 cuff travel and its steadiness
    sp = SPREAD
    for runs, turns in ((2, 15), (6, 20), (12, 20)):
        se = 1.253 * np.sqrt(sp["travel_run_sd"] ** 2 / runs + sp["travel_turn_sd"] ** 2 / (runs * turns))
        out.append(("r5d.cuff_travel", f"{runs} runs of {turns} turns", f"median known to +-{1.96 * se:.1f} deg for this skier and boot; another boot may differ by {sp['shin_leg_sd']} deg (SD)"))
    for runs in (2, 5, 6, 10):
        c = chi(runs - 1)
        out.append(("r5d.cuff_steady", f"{runs} runs", f"passes {100 * np.mean(np.sqrt(c) <= 2):.0f} % if the true SD is 1 deg, {100 * np.mean(4 * np.sqrt(c) <= 2):.0f} % if it is 4"))
    # 3 null test
    need = 4 / (1.96 * np.sqrt(2))
    for runs in (2, 6, 9, 18):
        c = np.percentile(chi(runs - 1), 5)
        out.append(("null test, 95 % of pairs within 4 deg", f"{runs} runs, same intent", f"95 % sure if run SD measured below {need * np.sqrt(c):.2f} deg (one skier on skis: {sp['travel_run_sd']})"))
    # 4 lateness
    for turns in (20, 60, 120):
        out.append(("S6: constant delay", f"{turns} filmed switches", f"+-{1e3 * 1.96 * 1.253 * 0.1 / np.sqrt(turns):.0f} ms from the labels if one label scatters by 100 ms (assumed), plus about 15 ms from film and stomps"))
    # 5 boot lag
    for sd in sp["lag_run_sd"]:
        n = int(np.ceil(2 * (1.96 + 0.84) ** 2 * sd**2 / 0.06**2))
        out.append(("boot lag, 60 ms change", f"run SD {1e3 * sd:.0f} ms", f"{max(n, 2)} runs each way for 80 % power"))
    # 6 labelled styles
    for n, t in ((3, 2.78), (6, 2.23), (12, 2.07)):
        out.append(("carved against skidded, slip angle", f"{n} blocks of 8 to 12 turns each", f"difference known to +-{t * sp['slip_block_sd'] * np.sqrt(2 / n):.1f} deg; {sp['slip_apart']:g} deg apart in public data"))
    for n in (20, 40):
        out.append(("scale of our slip angle against the track", f"{n} bands", f"+-{1.96 * sp['slip_turn_sd'] / (30 / np.sqrt(12) * np.sqrt(n)):.2f}, turns spread evenly over 0 to 30 deg"))
    for turns in (40, 80, 160):
        out.append(("tail wash-out, share found", f"{turns} steeper turns, 1 in 5 washes out (assumed)", f"about {turns // 5} wash-outs: +-{100 * 1.96 * np.sqrt(0.8 * 0.2 / (turns / 5)):.0f} points at 80 % found"))
    # 7 radius
    for err in (0.03, 0.05, 0.11):
        out.append(("r3b: does the model beat sidecut x cos(edge)", f"radius and edge good to {100 * err:.0f} %", f"{int(np.ceil((2 * 1.28 * err / 0.04) ** 2))} arcs for 90 % power if the model is right and the two differ by 4 %"))
    # 8 re-clips
    for n in (5, 10):
        lo, hi = np.sqrt((n - 1) / np.percentile(chi(n - 1) * (n - 1), [97.5, 2.5]))
        out.append(("mounting error of one re-clip", f"{n} re-clips", f"true SD between {lo:.2f} and {hi:.2f} times the measured one"))
    return out


# ---------------------------------------------------------------- command line

def new_day(d):
    d = pathlib.Path(d)
    d.mkdir(parents=True, exist_ok=True)
    for name, head in SHEETS.items():
        if not (d / name).exists():
            (d / name).write_text(head + "\n" + ("".join(f"{k},\n" for k in DAY_KEYS) if name == "day.csv" else ""))
    return d


def snow_line(day):
    """What the plate and the prints say about the snow, in one line. This is snow, not skiing, so it may be shown on a locked day too."""
    rows = day["sheets"]["tracks.csv"]
    sd, n = reading_error(rows, "depth_mm", "depth_again_mm")
    q, e = track_loads([r for r in rows if r.get("kind") in ("plate", "print")], day["info"])
    if len(q) < 6:
        return ""
    fit, verdict, low = pressure_law(q, e, max(1e-3 * sd, 1e-4) if n >= 5 else 0.5e-3)
    text = {"ceiling": f"the pressure levels off near {fit['ceiling'][2] / 1e3:.0f} kPa", "sum": "the pressure starts high and keeps growing", "bends": "the pressure does not simply grow with depth",
            "none needed": f"no sign of a ceiling; if there is one it lies above {low / 1e3:.0f} kPa"}[verdict]
    return f"snow  {len(q)} plate and print readings: {text}" + (f". One depth reading is good to {sd:.1f} mm" if n else "")


def show(day, out=sys.stdout):
    F = sorted(day["findings"], key=lambda f: ("REDO", "FIX", "NOTE").index(f.level))
    n = {k: sum(f.level == k for f in F) for k in ("REDO", "FIX", "NOTE")}
    print(f"{len(day['runs'])} runs read. " + ("Nothing needs repeating." if not n["REDO"] else f"{n['REDO']} things to repeat before you leave."), file=out)
    for f in F:
        print(f"{f.level:5s} {f.where}: {f.text}", file=out)
    for v in day["videos"].values():
        print(f"film  {v.clip}: tied to the sensors within {1e3 * v.err_s:.0f} ms, from {v.n} stomps", file=out)
    for r in day["reclips"]:
        print(f"clips {r['file']}: {r['n']} re-clips, one is off by {r['rms_deg']:.1f}° (RMS), worst {r['worst_deg']:.1f}°", file=out)
    if line := snow_line(day):
        print(line, file=out)


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) == 2 and a[0] == "new":
        print("empty sheets in", new_day(a[1]))
        return 0
    if len(a) == 2 and a[0] == "check":
        day = check_day(a[1])
        show(day)
        return int(any(f.level == "REDO" for f in day["findings"]))
    if a == ["power"]:
        last = ""
        for q, d, r in power():
            print(("" if q == last else f"{q}\n") + f"    {d:42s} {r}")
            last = q
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
