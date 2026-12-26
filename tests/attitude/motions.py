"""Drawn motions and edits of finished recordings for test_faults.py. The walk, the skidded turns, the stand and the .skr editor come from review/r-est (lib.py, break3.py,
break4.py), where the faults were found. Nobody has a recording of a real walk in ski boots: this one is a guess."""
import json
import struct
import zlib

import numpy as np

from edgehold.frames import qaxis, qrot
from edgehold.recording import F_TIMES, IMU_HDR, MAGIC, NO_HOST
from edgehold.sim.render import render
from edgehold.sim.scenarios.draw_cases import finish, params, plan, rng_for, skier
from edgehold.sim.scenarios.drawn import D, Track
from edgehold.sim.scenarios.jets import Jet, step

NAMES = ("p", "q", "v", "w", "a", "dw", "n", "phi", "lam")


def track(seed, T, slope=None, flat=6.0):
    s = skier(seed, "normal")
    return Track(T, 104.0, rng_for(9, seed, int(T)), s["slope"] if slope is None else slope, s["slope_top"], flat, s["stance"], s["sidecut"], s["mass"], s["wobble"])


def done(tk, sidecut=15.0):
    return finish(tk.motion(dict(source="tests/attitude")), dict(conditions="normal"), sidecut, "healthy")


def walk(tk, t0, T, seed):
    """Each boot rocks by 22 deg forwards and back once a stride of 1.15 s and lifts; a corner of 30 to 90 deg every 6 to 12 s."""
    r = rng_for(11, seed, int(t0))
    on = step(tk.t, t0, 2.0) - step(tk.t, t0 + T - 2, 2.0)
    ph = Jet(tk.t * 2 * np.pi / 1.15, 2 * np.pi / 1.15)
    tk.speed(t0, 2, 1.1)
    for b, sg in ((0, 1), (1, -1)):
        tk.pitch[b] = tk.pitch[b] + on * ph.sin() * 22 * D * sg
        tk.lift[b] = tk.lift[b] + on * ((ph.cos() * sg + 1) * .5) ** 2 * .07
        tk.edge[b] = tk.edge[b] + on * (ph.cos() * sg) * 3 * D
    t, turned = t0 + 3, 0.0
    while t < t0 + T - 9:
        a = float(r.choice([-1, 1])) * 60 * D * r.uniform(.5, 1.5)
        tk.head(t, 2.5, a)
        turned += a
        t += r.uniform(6, 12)
    tk.head(t0 + T - 4, 3.0, -((turned + np.pi) % (2 * np.pi) - np.pi))
    tk.speed(t0 + T - 2, 2, -1.1)
    return t0 + T


def ski(tk, t, p):
    tk.speed(t, 4, p["V"])
    t = tk.turn_block(t + 5, dict(p))
    tk.speed(t, 4, -p["V"])
    return t


def walk_and_ski(seed, seconds, where):
    p = params(seed, 1, "healthy", .5, "normal", 12)
    tk = track(seed, 30 + seconds + p["T"] * 14 * 1.15 + 12, p["slope"])
    t = walk(tk, 4.0, seconds, seed) + 3 if where == "before" else 4.0
    t = ski(tk, t, p)
    if where == "after":
        walk(tk, t + 6, seconds, seed)
    return done(tk, p["sidecut"])


def walk_only(seed, seconds):
    tk = track(seed, seconds + 8, 2 * D)
    walk(tk, 2.0, seconds, seed)
    return done(tk)


def skidded(seed, turns=20):
    r = rng_for(15, seed)
    p = params(seed, 0, "healthy", .5, "normal", turns)
    p.update(kind="skid", V=r.uniform(5, 9), E=r.uniform(16, 26) * D, H=r.uniform(28, 42) * D, attack=20 * D)
    p = plan(p)
    tk = track(seed, p["T"] * (turns + 2) * 1.2 + 40, 14 * D)
    ski(tk, 6.0, p)
    return done(tk, p["sidecut"])


def one_stand(seed, minutes, shuffle=()):
    """A long stand across a 10 deg slope, resting 6 deg on both inside edges, then a run. shuffle: small turns on the spot, deg."""
    p = params(seed, 1, "healthy", .5, "normal", 12)
    W = minutes * 60
    tk = track(seed, W + 20 + p["T"] * 14 * 1.15 + 30, p["slope"])
    tk.slope_top = 10 * D
    still = 1 - step(tk.t, W + 6, 4)
    tk.chi = tk.chi + np.pi / 2 * still
    for k, h in enumerate(shuffle):
        tk.chi = tk.chi + h * D * step(tk.t, W * (k + 1) / (len(shuffle) + 1), 3.0) * still
    for b, sg in ((0, -1), (1, 1)):
        tk.edge[b] = tk.edge[b] + still * (6 * D * sg)
    ski(tk, W + 12, p)
    return done(tk, p["sidecut"])


# ---------------------------------------------------------------- edits of a finished .skr
def _chunks(skr):
    i = len(MAGIC)
    while i < len(skr):
        n = struct.unpack_from("<I", skr, i + 4)[0]
        yield skr[i:i + 4], skr[i + 8:i + 8 + n]
        i += 12 + n


def _pack(kind, p):
    b = kind + struct.pack("<I", len(p)) + p
    return b + struct.pack("<I", zlib.crc32(b))


def turn_sensor(skr, side, R, after):
    """The sensor on one side sits turned by R (in its own axes) from host time `after` on."""
    out = [MAGIC]
    for kind, p in _chunks(skr):
        if kind == b"HEAD":
            sides = {s["id"]: s["side"] for s in json.loads(p)["streams"]}
        elif kind == b"IMU_":
            v = IMU_HDR.unpack_from(p)
            t = (v[5] if v[9] == NO_HOST else v[9]) * 1e-9
            if sides[v[0]] == side and t > after:
                o = IMU_HDR.size + (4 * v[2] if v[1] & F_TIMES else 0)
                c = np.frombuffer(p, "<i2", v[2] * 6, o).reshape(-1, 6).astype(float)
                p = p[:o] + np.clip(np.rint(np.hstack([c[:, :3] @ R, c[:, 3:] @ R])), -32768, 32767).astype("<i2").tobytes()
        out.append(_pack(kind, p))
    return b"".join(out)


def append(first, second, shift):
    """Two recordings of the same sensors in one file, the second `shift` s later on the host clock and as a restart of the sensors."""
    out, n = [first], int(round(shift * 1e9))
    for kind, p in _chunks(second):
        if kind == b"HEAD":
            continue
        if kind == b"IMU_":
            v = list(IMU_HDR.unpack_from(p))
            v[3], v[9] = v[3] ^ 1, v[9] + n
            p = IMU_HDR.pack(*v) + p[IMU_HDR.size:]
        elif kind == b"CLKB":
            s, ep, td, th = struct.unpack("<B3xIqq", p)
            p = struct.pack("<B3xIqq", s, ep ^ 1, td, th + n)
        elif kind == b"GNSS":
            p = struct.pack("<q", struct.unpack_from("<q", p)[0] + n) + p[8:]
        out.append(_pack(kind, p))
    return b"".join(out)


def about(axis, deg):
    """Rotation matrix by deg about axis."""
    return qrot(qaxis(np.asarray(axis, float) / np.linalg.norm(axis), np.radians(deg)), np.eye(3)).T


def band(m, seed, **kw):
    return render(m, "band", seed=seed, session="day", **dict(dict(chatter=0.5), **kw))
