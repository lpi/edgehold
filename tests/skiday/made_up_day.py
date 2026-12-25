"""A made-up ski day with known truth, for testing the checker and rung r5d. Drawn motion with rough guesses for stomps and chatter: it tests code, not skiing."""
import csv
import pathlib

import numpy as np

from edgehold.data.skiday import SHEETS, new_day
from edgehold.frames import G, X, Y, Z, qaxis, qconj, qmul, qrot, slope_quat
from edgehold.recording import SkrWriter, stream_head

FS = 416.0
UNITS = (("right", "ski"), ("right", "cuff"), ("left", "cuff"))


def _smooth(rng, n, sd, hz):
    k = max(1, int(FS / hz / 2))
    x = rng.normal(size=n + 4 * k)
    for _ in range(4):  # smooth enough to be differentiated twice
        x = np.convolve(x, np.ones(k) / k, "same")
    x = x[2 * k:-2 * k]
    return x / x.std() * sd


def draw_run(rng, turns=16, period=3.6, edge=40.0, flex=0.10, slip_deg=0.0, missing=(), units=UNITS, end=True, before=False):
    """Returns (unit -> (specific force, rate) in the unit's own box frame before mounting, truth). flex: sideways cuff bend as a share of the ski's edge."""
    T_run = turns * period / 2
    marks = dict(start=dict(still=(4.0, 15.0)), end=dict(still=(15 + 34 + T_run + 6, 15 + 34 + T_run + 17)))
    if not end:
        del marks["end"]
    total = 15 + 34 + T_run + (17 + 38 if end else 6)
    t = np.arange(int(total * FS)) / FS
    n = len(t)
    go = 15 + 30.0
    u = np.clip((t - go) / 3, 0, 1) * np.clip((go + 4 + T_run - t) / 3, 0, 1)
    env = u * u * (3 - 2 * u)
    k = 2 * np.pi / period
    size = 1 + np.interp(t, np.arange(0, total + period, period / 2), rng.normal(0, 0.08, len(np.arange(0, total + period, period / 2))))
    psi = env * np.radians(30) * np.sin(k * (t - go))
    th = -env * np.radians(edge) * size * np.cos(k * (t - go))
    v = 9 * env
    qws = slope_quat(np.radians(8))
    bend = np.zeros(n)
    stomps = {}
    for which, m in marks.items():
        a = m["still"][1]
        left, right = a + 2 + np.arange(3) * 1.1 + rng.normal(0, 0.05, 3), a + 7.5 + np.arange(3) * 1.1 + rng.normal(0, 0.05, 3)
        stomps[which] = dict(left=left, right=right)
        for j in range(3):
            s = t - (a + 12.5 + 2.2 * j)
            bend += np.where((s > 0) & (s < 2), np.radians(20) * (1 - np.cos(np.pi * s)) / 2, 0)
    out = {}
    for sd, place in units:
        sway = lambda amp: _smooth(rng, n, np.radians(amp), 0.5)
        q = qmul(qmul(np.broadcast_to(qws, (n, 4)), qaxis(Z, psi)), qaxis(X, th))
        r = np.array([0.18, 0, 0.03])
        if place == "cuff":
            phase = np.radians(4) * env * np.sin(k * (t - go) - 0.5)
            q = qmul(qmul(q, qaxis(Y, np.radians(12) + bend + phase + sway(0.3))), qaxis(X, flex * th + sway(0.2)))
            slip = np.radians(slip_deg) * np.clip((t - go - T_run / 2) / 0.5, 0, 1) if sd == "right" else 0 * t
            q = qmul(q, qaxis(Z, slip))
            r = np.array([-0.06, 0, 0.39])
        vel = qrot(qws, np.stack([v * np.cos(psi), v * np.sin(psi), 0 * t], -1))
        p = np.cumsum(vel, 0) / FS + qrot(q, np.broadcast_to(r, (n, 3)))
        acc = np.gradient(np.gradient(p, 1 / FS, axis=0), 1 / FS, axis=0) + G * Z
        up = qrot(qws, Z)
        for which, feet in stomps.items():
            for foot, tt in feet.items():
                for j, s in enumerate(tt):
                    if (which, foot, j) in missing:
                        continue
                    amp, lag = {True: dict(ski=(90, 0.0), cuff=(45, 0.003))[place], False: (6, 0.006)}[foot == sd]
                    amp *= rng.uniform(0.75, 1.3)
                    x = (t - s - lag) / 0.014
                    acc += np.where((x > 0) & (x < 1), amp * np.sin(np.pi * np.clip(x, 0, 1)), 0)[:, None] * up
        dq = qmul(qconj(q[:-1]), q[1:])
        w = np.vstack([2 * dq[:, 1:] * np.sign(dq[:, :1]), np.zeros(3)]) * FS
        f = qrot(qconj(q), acc)
        rough = 5.0 if place == "ski" else 2.0
        f += (rng.normal(0, 0.05, (n, 3)) + env[:, None] * rng.normal(0, rough, (n, 3)))
        w += rng.normal(0, np.radians(0.3), (n, 3)) + env[:, None] * rng.normal(0, np.radians(15), (n, 3))
        out[sd, place] = (f, w)
    if before:  # the turn-around on the spot, a failed set of two stomps, and a ride on a lift, all in the same file
        m = int(100 * FS)
        tp = np.arange(m) / FS
        for (sd, place), (f, w) in out.items():
            fp, wp = f[:400].mean(0) + rng.normal(0, 0.05, (m, 3)), rng.normal(0, np.radians(0.3), (m, 3))
            n0 = f[:400].mean(0) / G
            for s in (12.0, 13.1, 14.3, 15.2, 16.4, 38.0, 39.1):
                fp += np.where((tp > s) & (tp < s + 0.014), 40 * np.sin(np.pi * (tp - s) / 0.014), 0)[:, None] * n0
            wp += np.where((tp > 11.5) & (tp < 17), np.radians(35), 0)[:, None] * n0
            ride = (tp > 55) & (tp < 90)
            fp += ride[:, None] * rng.normal(0, 0.8, (m, 3))
            wp += ride[:, None] * np.radians(8) * np.sin(2 * np.pi * tp / 5)[:, None] * n0
            out[sd, place] = np.vstack([fp, f]), np.vstack([wp, w])
        t, go = np.arange(n + m) / FS, go + m / FS
        th = np.r_[np.zeros(m), th]
        stomps = {k: {a: b + m / FS for a, b in v.items()} for k, v in stomps.items()}
    sw = go + period / 4 + np.arange(turns) * period / 2
    sw = sw[(sw > go + 3) & (sw < go + 1 + T_run)]
    return t, out, dict(stomps=stomps, switches=sw, dirs=["right" if np.interp(s + period / 4, t, th) > 0 else "left" for s in sw], edge=th, span=(go, go + 4 + T_run))


def mountings(rng):
    m = {}
    for u in UNITS:
        r = rng.normal(size=3)
        m[u] = qaxis(r / np.linalg.norm(r), rng.uniform(0.3, 2.5))
    return m


def write(path, t, signals, mount, rng, rate=104.0, clock_factor=1.0, relabel=None, acc_range=16.0, gap=None, late=None, gain=None, phone_clock=True, bias=None):
    """clock_factor: the sensor really samples at rate * clock_factor while its stamps claim rate. relabel: unit -> name written in the file."""
    names = {u: (relabel or {}).get(u, u) for u in signals}
    heads = [stream_head(i, names[u][0], rate, names[u][1], device="made up", acc_range_g=acc_range, **({"x_m": 0.18} if names[u][1] == "ski" else {})) for i, u in enumerate(signals)]
    with SkrWriter(path, dict(format="SKR1", session=pathlib.Path(path).stem, created_utc="2027-01-02T09:00:00Z", source="made up", app="tests", streams=heads, notes="")) as f:
        for i, u in enumerate(signals):
            x = np.hstack([qrot(qconj(mount[u]), s) for s in signals[u]])
            x[:, :3] *= (gain or {}).get(u, 1.0)
            x[:, 3:] += np.radians((bias or {}).get(u, 0.5))
            k = max(1, round(FS / rate / 2))
            x = np.stack([np.convolve(c, np.ones(k) / k, "same") for c in x.T], 1)  # the chip's own smoothing
            ts = np.arange(0, t[-1], 1 / (rate * clock_factor))
            x = np.stack([np.interp(ts, t, c) for c in x.T], 1)
            c = np.clip(np.rint(x / np.r_[[heads[i]["acc"]["scale"]] * 3, [heads[i]["gyro"]["scale"]] * 3]), -32768, 32767)
            d0 = 10**9 * (i + 1) * 7
            for a in range(0, len(c), 26):
                if gap and gap[0] == u and gap[1] < ts[a] < gap[2]:
                    continue
                e = min(a + 26, len(c))
                host = ts[e - 1] + 0.004 + rng.exponential(0.015) + (late or {}).get(u, 0)
                f.imu(i, d0 + round(a / rate * 1e9), 1e9 / rate, c[a:e], a, epoch=1, t_host_ns=round(host * 1e9) if phone_clock else None)
        for s in np.arange(1, t[-1]):
            f.gnss(round(s * 1e9), 46.0, 8.0, speed=8.0, speed_acc=0.5)


def reclips(rng, path, mount, n=5, spread_deg=3.0):
    """Clip on, 10 s still, three knee bends, n times, with a new small mounting error each time."""
    parts, axes = [], []
    for _ in range(n):
        T = int(22 * FS)
        t = np.arange(T) / FS
        b = sum(np.where((t > 13 + 2.2 * j) & (t < 15 + 2.2 * j), np.radians(20) * (1 - np.cos(np.pi * (t - 13 - 2.2 * j))) / 2, 0) for j in range(3))
        e = rng.normal(0, np.radians(spread_deg), 3)
        qe = qaxis(e / np.linalg.norm(e), np.linalg.norm(e))
        q = qmul(qaxis(Y, np.radians(12) + b), np.broadcast_to(qe, (T, 4)))
        dq = qmul(qconj(q[:-1]), q[1:])
        w = np.vstack([2 * dq[:, 1:], np.zeros(3)]) * FS + rng.normal(0, np.radians(0.3), (T, 3))
        f = qrot(qconj(q), G * Z) + rng.normal(0, 0.05, (T, 3))
        shake = t < 2
        parts.append((f + shake[:, None] * rng.normal(0, 4, (T, 3)), w + shake[:, None] * rng.normal(0, 1, (T, 3))))
        axes.append(qrot(qconj(qmul(qe, mount["right", "cuff"])), Y))
    f, w = (np.vstack(x) for x in zip(*parts))
    write(path, np.arange(len(f)) / FS, {("right", "cuff"): (f, w)}, mount, rng)
    m = np.mean(axes, 0)
    return float(np.sqrt(np.sum([np.degrees(np.arccos(np.clip(a @ m / np.linalg.norm(m), -1, 1))) ** 2 for a in axes]) / (n - 1)))


def make_day(d, seed=0, runs=2, day_number=1, video_fps=240.0, wrong_fps=None, units=UNITS, faults=None, flex=0.10, **draw):
    """faults: run number -> dict(draw=..., write=...). Returns the truth."""
    rng = np.random.default_rng(seed)
    d = new_day(d)
    mount, truth, faults = mountings(rng), {}, faults or {}
    info = dict(date="2027-01-02", day_number=day_number, skier="made-up", mass_with_gear_kg=82, ski_sidecut_m=15, ski_contact_mm=1400, snow="ordinary", slope_deg=8)
    rows = {k: [] for k in SHEETS}
    rows["day.csv"] = [[k, v] for k, v in info.items()]
    for i in range(1, runs + 1):
        q = faults.get(i, {})
        t, sig, tr = draw_run(rng, **{**dict(units=units, flex=flex), **draw, **q.get("draw", {})})
        write(d / f"run{i}.skr", t, sig, mount, rng, **q.get("write", {}))
        truth[i] = tr
        rows["runs.csv"].append([i, f"run{i}.skr", "", "", 1, "same", "clean", len(tr["switches"]), ""])
        off = 100.0 + 7 * i  # film time of host zero
        for which, feet in tr["stomps"].items():
            for foot, s in feet.items():
                fr = np.floor((s + off) * video_fps + rng.uniform(0, 1, 3)).astype(int)
                rows["video.csv"].append([f"film{i}", i, which, foot, wrong_fps or video_fps, *fr])
        tr["film_offset"] = off
        for j, (s, dr) in enumerate(zip(tr["switches"], tr["dirs"])):
            rows["labels.csv"].append([f"film{i}", i, 1 + j // 10, j + 1, int((s + off) * video_fps), dr, "clean", *(("right", int((s + 1 + off) * video_fps)) if j == 3 else ("none", "")), "helper", "no"])
    rows["bands.csv"] = [[1, 3, "left", 290, 295, ""], [1, 4, "right", 40, 45, ""]]
    truth["reclip_rms_deg"] = reclips(rng, d / "clips1.skr", mount)
    rows["clips.csv"] = [["clips1.skr", "right", 5, "hut", ""]]
    from edgehold.data.skiday import depth_of
    for j, (kind, load, length, a) in enumerate([("plate", F, 100, 45) for F in (50, 100, 200, 400)] + [("print", N, 1300, a) for N in (400, 800) for a in (15, 25, 40)]):
        e = 1e3 * depth_of(load / length * 1e3 * np.sin(np.radians(a)), "ceiling", 0.16e9, 0.086e6)
        rows["tracks.csv"].append([j + 1, kind, "", round(load), length, a, 0, round(e + rng.normal(0, 0.2), 1), round(e + rng.normal(0, 0.2), 1), round(2 * e / np.sin(np.radians(2 * a)), 1), "", ""])
    for name, head in SHEETS.items():
        with open(d / name, "w", newline="") as f:
            csv.writer(f).writerows([head.split(","), *rows[name]])
    return truth
