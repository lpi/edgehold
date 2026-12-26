"""Things that happen to a recording outside a clean run (from review/r-est): a sensor clipped on again, waits, lifts, walks. Drawn motion through the band model. Not a pytest file."""
import json
import struct
import zlib

import numpy as np

from edgehold.recording import F_TIMES, IMU_HDR, MAGIC, NO_HOST
from edgehold.sim.render import render
from edgehold.sim.scenarios.draw_cases import finish, params, plan, rng_for, skier
from edgehold.sim.scenarios.drawn import D, Track
from edgehold.sim.scenarios.jets import Jet, step


def edit(skr, imu=None, head=None, keep=None):
    """Rewrite a .skr. imu(side, t_host, counts n x 6) -> counts; head(dict) -> dict; keep(chunk type, side) -> bool."""
    out, i, sides = [MAGIC], len(MAGIC), {}
    while i < len(skr):
        kind, m = skr[i:i + 4], struct.unpack_from("<I", skr, i + 4)[0]
        p = skr[i + 8:i + 8 + m]
        i += 12 + m
        side = ""
        if kind == b"HEAD":
            h = json.loads(p)
            sides = {s["id"]: s["side"] for s in h["streams"]}
            p = json.dumps(head(h) if head else h, sort_keys=True, separators=(",", ":")).encode()
        elif kind == b"IMU_":
            v = IMU_HDR.unpack_from(p)
            side, t = sides[v[0]], (v[5] if v[9] == NO_HOST else v[9]) * 1e-9
            if imu:
                o = IMU_HDR.size + (4 * v[2] if v[1] & F_TIMES else 0)
                c = np.frombuffer(p, "<i2", v[2] * 6, o).reshape(-1, 6).astype(float)
                p = p[:o] + np.clip(np.rint(imu(side, t, c)), -32768, 32767).astype("<i2").tobytes()
        if keep and not keep(kind, side):
            continue
        b = kind + struct.pack("<I", len(p)) + p
        out.append(b + struct.pack("<I", zlib.crc32(b)))
    return b"".join(out)


def rolled(r, side, deg):
    """The recording of a sensor that was turned by deg about the boot's forward axis."""
    w, x, y, z = r.truth["boots"][side]["q_ci"]
    C = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    R = C.T @ np.array([[1, 0, 0], [0, c, -s], [0, s, c]]) @ C
    return edit(r.skr, lambda sd, t, v: np.hstack([v[:, :3] @ R, v[:, 3:] @ R]) if sd == side else v)


def track(seed, T, slope):
    s = skier(seed, "normal")
    return Track(T, 104.0, rng_for(9, seed, int(T)), slope, s["slope_top"], 6.0, s["stance"], s["sidecut"], s["mass"], s["wobble"])


def walk(tk, t0, T, seed):
    """Walking in ski boots without skis: each boot rocks to and fro once a stride and lifts; a corner every 6 to 12 s."""
    r = rng_for(11, seed, int(t0))
    on = step(tk.t, t0, 2.0) - step(tk.t, t0 + T - 2, 2.0)
    ph = Jet(tk.t * 2 * np.pi / 1.15, 2 * np.pi / 1.15)
    tk.speed(t0, 2, .9)
    for b, sg in ((0, 1), (1, -1)):
        tk.pitch[b] = tk.pitch[b] + on * ph.sin() * 22 * D * sg
        tk.lift[b] = tk.lift[b] + on * ((ph.cos() * sg + 1) * .5) ** 2 * .07
        tk.edge[b] = tk.edge[b] + on * (ph.cos() * sg) * 3 * D
    t, all_ = t0 + 3, 0.0
    while t < t0 + T - 9:
        a = float(r.choice([-1, 1])) * 60 * D * r.uniform(.5, 1.5)
        tk.head(t, 2.5, a)
        all_ += a
        t += r.uniform(6, 12)
    tk.head(t0 + T - 4, 3.0, -((all_ + np.pi) % (2 * np.pi) - np.pi))
    tk.speed(t0 + T - 2, 2, -.9)


def pieces(seed, n=3, wait=70, lag=0.0, lift=False):
    """n sets of 12 turns with a wait of `wait` s between them, or a chair ride in it."""
    p = params(seed, 1, "healthy", .5, "normal", 12)
    T = p["T"] * n * 14 * 1.15 + n * 14 + (n - 1) * wait + 20
    tk, t = track(seed, T, p["slope"]), 4.0
    for k in range(n):
        q = dict(params(seed, 1 + k, "healthy", .5, "normal", 12), lag=lag)
        q = plan(dict(q, V=p["V"])) if p["kind"] != "carve" else q
        tk.speed(t, 4, p["V"])
        t = tk.turn_block(t + 5, q)
        tk.speed(t, 4, -p["V"])
        t += 5
        if k < n - 1:
            if lift:
                tk.up = tk.up + (step(tk.t, t + 5, 2) - step(tk.t, t + wait - 15, 2)) * 2.0
            t += wait
    return finish(tk.motion(dict(source="days")), dict(conditions="normal"), p["sidecut"], "healthy")


def walk_only(seed, T=100):
    p = params(seed, 1, "healthy", .5, "normal", 12)
    tk = track(seed, T + 8, 1 * D)
    walk(tk, 3, T, seed)
    return finish(tk.motion(dict(source="days")), dict(conditions="normal"), p["sidecut"], "healthy")


def walk_and_run(seed, T=120, after=False):
    """A walk in the same file as a run of 12 turns, before it or after it."""
    p = params(seed, 1, "healthy", .5, "normal", 12)
    tk, t = track(seed, T + p["T"] * 14 * 1.15 + 36, p["slope"]), 4.0
    if not after:
        walk(tk, t, T, seed)
        t += T + 3
    tk.speed(t, 4, p["V"])
    t = tk.turn_block(t + 5, dict(p))
    tk.speed(t, 4, -p["V"])
    if after:
        walk(tk, t + 6, T, seed)
    return finish(tk.motion(dict(source="days")), dict(conditions="normal"), p["sidecut"], "healthy")


def band(m, seed, **kw):
    return render(m, "band", seed=seed, chatter=0.5, session="day", **kw)
