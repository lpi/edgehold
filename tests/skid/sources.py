"""Test motions and a small sensor model for tests/skid. Two unrelated sources: `draw` (kinematics made up here) and `edit` (real skiers' path and edge, drawn slip).
The full sensor model is edgehold.sim.render; this one is fast enough for sweeps and exists so that the tests do not wait for it."""
import json
import pathlib

import numpy as np

from edgehold.analysis.types import Attitude, ClockFit, TurnSeg
from edgehold.frames import G, X, Y, Z, qaxis, qconj, qexp, qmul, qnormalise, qrot, slope_quat
from edgehold.grades import GRADES
from edgehold.motion import HINGE_IN_SKI, IMU_IN_CUFF, Motion
from edgehold.recording import ImuStream, Recording, stream_head

deg, rad = np.degrees, np.radians
FINE = 1664.0


def smooth(x, fs, s):
    """Gaussian smoothing, s seconds, ends held."""
    n = int(4 * s * fs)
    k = np.exp(-0.5 * (np.arange(-n, n + 1) / (s * fs))**2)
    return np.convolve(np.pad(x, n, mode="edge"), k / k.sum(), "valid")


def assemble(t, chi, V, psi, th, qws, stance=0.35, turns=(), meta=None, keep=4, origin=None):
    """Motion from path heading, speed, and heading and edge of each ski, all in the plane of the slope. psi, th: (T, 2)."""
    dt = t[1] - t[0]
    d = lambda y: np.gradient(y, dt, axis=0, edge_order=2)
    c, s, o = np.cos(chi), np.sin(chi), 0 * chi
    S = lambda v: qrot(qws, v)
    left = np.stack([-s, c, o], -1)
    vel = np.stack([V * c, V * s, o], -1)
    mid = np.vstack([np.zeros(3), np.cumsum((vel[1:] + vel[:-1]) / 2 * dt, 0)])
    out = {k: [] for k in "pqvwa"} | {"dw": []}
    for i, sg in enumerate((1, -1)):
        sole = mid + sg * stance / 2 * left
        qk = qmul(qaxis(Z, psi[:, i]), qaxis(X, th[:, i]))
        dps, dth = d(psi[:, i]), d(th[:, i])
        wS = np.stack([o, o, dps], -1) + dth[:, None] * np.stack([np.cos(psi[:, i]), np.sin(psi[:, i]), o], -1)
        p = sole + qrot(qk, np.broadcast_to(HINGE_IN_SKI, (len(t), 3)))
        v = d(p)
        for k, x in zip(("p", "v", "a", "w", "dw"), (p, v, d(v), wS, d(wS))):
            out[k].append(S(x)[8:-8:keep])
        out["q"].append(qmul(np.broadcast_to(qws, (len(t), 4)), qk)[8:-8:keep])
    m = {k: np.stack(v, 1) for k, v in out.items()}
    T = len(m["p"])
    com = (mid + 0.9 * Z)[8:-8:keep]
    return Motion(t[8:-8:keep] - t[8], n=np.broadcast_to(S(Z), (T, 2, 3)).copy(), com=S(com), turns=[dict(x, t0=x["t0"] - t[8], t1=x["t1"] - t[8]) for x in turns],
                  meta=dict(kind="analytic", mass_kg=75.0, **(meta or {})), **m)


SLIP = dict(carve=(0, 1.5), mixed=(6, 11), skid=(14, 38))


def draw(style, rng, n_turns=8, speed=None, sidecut=None, amp=None, beta=None, toe=None, close=0.0, period=None, slip_sd=0.12, wash=0.0):
    """Linked turns of one style. Carves follow sidecut x cos(edge) and end when the wanted heading is reached; skids follow a drawn arc with the skis turned in by beta;
    a wedge has the skis toe degrees apart, less a share `close` that is gone by the end of each turn. wash: the tails let go in the second half and swing out by up to
    that many degrees, on the same path (what skiers call washing out; a real one also drifts wide). Edges come from balance plus some angulation."""
    U = rng.uniform
    wedge = style == "wedge"
    v0 = speed or (U(3.5, 7) if wedge else U(6, 16))
    Rs = sidecut or U(11, 24)
    A = rad(amp or U(25, 50))
    b0 = 0.0 if wedge else rad(beta if beta is not None else U(*SLIP[style]))
    g0 = rad(toe if toe is not None else U(18, 35)) / 2 if wedge else rad(toe or 0) / 2
    T0 = period or (U(3, 5.5) if wedge else np.clip(U(0.8, 1.6) * 2 * A * U(9, 20) / v0, 1.2, 5))
    dt = 1 / FINE
    sg = rng.choice([-1, 1])
    chi, th, be, ga, turns, t, V, h = [], [], [], [], [], 0.0, v0, 0.0
    peak = U(0.35, 0.65)  # where in the turn the slip is largest
    ang = rad(U(0, 8))
    loss = {"carve": 0.09, "mixed": 0.16, "skid": 0.25, "wedge": 0.18}[style]
    slope = np.arcsin(np.clip(loss * 1.25 + 0.0018 * v0**2 / 9.81 + U(-0.03, 0.03), 0.06, 0.45))
    target = -sg * A / 2
    h = target
    for j in range(n_turns):
        new = sg * A * U(0.85, 1.15) / 1.0
        total = abs(new - h)
        if style == "carve":
            E = np.arcsin(np.clip(V**2 / (Rs * G * np.cos(slope)), 0.12, 0.9))
            rate = V / (Rs * np.cos(0.8 * E))
            T = max(0.7, total / (0.86 * rate))
            u = np.arange(0, 1, dt / T)
            e = E * np.sin(np.pi * u)**0.7
            r = V / (Rs * np.cos(e)) * np.tanh(e / rad(8))
            r *= total / (r.sum() * dt)  # a few per cent: what bending of the ski and the snow leave open
        else:
            T = T0 * rng.normal(1, 0.08)
            u = np.arange(0, 1, dt / T)
            r = total * np.pi / 2 / T * np.sin(np.pi * u)
            e = np.arctan(V * r / (G * np.cos(slope))) + ang * u
            e *= np.sin(np.pi * u)**0.3
        b = max(0.0, b0 * rng.normal(1, slip_sd))
        w = u**(np.log(0.5) / np.log(peak))
        turns.append(dict(t0=t, t1=t + len(u) * dt, dir="left" if sg > 0 else "right", style=style, fault=None))
        chi.append(h + sg * np.cumsum(r) * dt)
        th.append(-sg * e)
        be.append(sg * (b * np.sin(np.pi * w)**0.8 + rad(wash) * np.sin(2 * np.pi * np.clip(u - 0.5, 0, 0.5))**2))
        ga.append(g0 * (1 - close * np.clip(1.6 * u - 0.3, 0, 1)))
        h, t, sg = new, t + len(u) * dt, -sg
        V *= 1 + U(-0.03, 0.03)
    chi, th, be, ga = map(np.concatenate, (chi, th, be, ga))
    t = np.arange(len(chi)) * dt
    chi, th, be, ga = smooth(chi, FINE, .06), smooth(th, FINE, .06), smooth(be, FINE, .06), smooth(ga, FINE, .06)
    # Speed: gravity along the path, air, glide and skid braking N tan(edge) sin(slip), roughly
    acc = G * np.sin(slope) * np.cos(chi) - G * loss
    V = smooth(np.clip(v0 + np.cumsum(acc - np.mean(acc) * U(0.3, 1)) * dt, 0.6 * v0, 1.6 * v0), FINE, .1)
    psi = np.stack([chi + be - ga, chi + be + ga], 1)
    if wedge:
        base = rad(U(10, 20))
        edge = np.stack([base + 0.6 * th, -base + 0.6 * th], 1)
    else:
        edge = np.stack([th, th], 1)
    m = assemble(t, chi, V, psi, edge, slope_quat(slope, rad(U(-4, 4))), turns=turns[1:-1],
                 meta=dict(source="drawn", style=style, sidecut=Rs, slope_deg=float(deg(slope))))
    return m


def truth(m, turn):
    """Slip angle (mean over the middle half, turned-in positive, both skis) and angle between the skis (mean over the turn), degrees, from the motion itself."""
    a, b = turn["t0"], turn["t1"]
    mid = (m.t > a + (b - a) / 4) & (m.t < b - (b - a) / 4)
    s = 1 if turn["dir"] == "left" else -1
    at = m.attack
    x = qrot(m.q, np.broadcast_to(X, m.p.shape))
    k = (m.t >= a) & (m.t <= b)
    toe = np.arcsin(np.clip((np.cross(x[:, 0], x[:, 1]) * m.n[:, 0]).sum(-1), -1, 1))
    o = 1 if s > 0 else 0  # outside boot
    late, early = k & (m.t > (a + b) / 2), k & (m.t <= (a + b) / 2)
    return dict(growth=float(deg(s * (at[late].mean() - at[early].mean()))), slip=float(deg(s * at[mid].mean())), slip_out=float(deg(s * at[mid, o].mean())), toe=float(deg(toe[k].mean())), speed=float(np.linalg.norm(m.v[k, 0], axis=-1).mean()))


def sense(m, grade, rng, red=False, axis_err_deg=2.0, bias_err_dps=0.05, gnss=True, desync=0.0, twist_deg=0.0, lag_s=0.0, roll_mount=None):
    """Motion -> (Recording, clocks, attitude, turns) as the real chain would deliver them, with the errors of attitude.py drawn: long axis off by axis_err_deg (1 sigma),
    left-over gyro bias. twist_deg: cuff turned about the leg in step with edge, at 50 degrees of edge. lag_s: gyro later than accelerometer."""
    g = GRADES[grade] if isinstance(grade, str) else grade
    fs = 1 / (m.t[1] - m.t[0])
    streams, clocks, atts = [], [], {}
    edge, period = m.edge, 2 * np.median([x["t1"] - x["t0"] for x in m.turns] or [2.0])
    gain = 1 + rng.normal(0, g.gyro_scale_err) + (0.10 * rng.choice([-1, 1]) if red else 0)
    phase = rng.choice([0, 30, 60, 90]) if red else 0
    for i, side in enumerate(("left", "right")):
        ph, la = m.phi[:, i].copy(), m.lam[:, i].copy()
        if red:
            ph += rad(4.6) * np.interp(m.t - phase / 360 * period, m.t, np.sin(edge[:, i])) / 0.7
            la += rad(3) * np.sin(edge[:, i]) / np.sin(rad(45)) * (1 if i == 0 else 0.7)
        tw = rad(twist_deg) * np.sin(edge[:, i]) / np.sin(rad(50))
        q = qmul(qmul(m.q[:, i], qaxis(Y, ph)), qmul(qaxis(X, la), qaxis(Z, tw)))
        p = m.p[:, i] + qrot(q, np.broadcast_to(IMU_IN_CUFF, (len(m.t), 3)))
        a = np.gradient(np.gradient(p - m.p[0, i], 1 / fs, axis=0), 1 / fs, axis=0) + G * Z
        dq = qmul(qconj(q[:-1]), q[1:])
        dq *= np.sign(dq[:, :1])
        ang = 2 * np.arctan2(np.linalg.norm(dq[:, 1:], axis=1), dq[:, 0])
        w = dq[:, 1:] * (ang / np.maximum(np.linalg.norm(dq[:, 1:], axis=1), 1e-12))[:, None] * fs
        w = np.vstack([w[:1], (w[1:] + w[:-1]) / 2, w[-1:]])
        mount = qexp(rng.normal(0, 1.5, 3)) if roll_mount is None else qaxis(X, rad(roll_mount[i]))
        q_ic = qconj(mount)
        acc, gyr = qrot(q_ic, qrot(qconj(q), a)), qrot(q_ic, w)
        rate = g.rate_hz * (1 + rng.uniform(-g.rate_err, g.rate_err))
        cut = min(0.4 * g.rate_hz, 0.4 * fs)
        s = 0.19 / cut
        acc, gyr = (np.stack([smooth(c, fs, s) for c in y.T], 1) for y in (acc, gyr))
        ts = np.arange(m.t[2], m.t[-3], 1 / rate)
        at = lambda y, u: np.stack([np.interp(u, m.t, c) for c in y.T], 1)
        acc, gyr = at(acc, ts), at(gyr, ts - lag_s)
        bw = np.sqrt(cut)
        acc += rng.normal(0, g.acc_bias_mg * 1e-3 * G / 2, 3) + rng.normal(0, g.acc_noise_ug * 1e-6 * G * bw, acc.shape)  # half of the bias is left after a still moment
        gyr = gain * gyr + rad(rng.normal(0, bias_err_dps, 3)) + rng.normal(0, rad(g.gyro_noise_mdps * 1e-3) * bw, gyr.shape)
        lim, liw = g.acc_range_g * G, rad(g.gyro_range_dps or 1)
        clipped = (np.abs(acc) >= lim).any(1)
        acc, gyr = np.clip(acc, -lim, lim), np.clip(gyr, -liw, liw)
        block = max(1, int(0.12 * g.rate_hz))
        lost = np.repeat(rng.uniform(size=len(ts) // block + 1) < g.loss, block)[:len(ts)]
        idx = np.arange(len(ts))[~lost]
        seg = np.r_[0, np.cumsum(np.diff(idx) != 1)]
        tt = ts[~lost] + (desync if i else 0)
        head = stream_head(i, side, g.rate_hz, gyro_range_dps=g.gyro_range_dps)
        streams.append(ImuStream(head, tt, tt, acc[~lost], gyr[~lost] if g.gyro_range_dps else None, idx, np.ones(len(tt), int), seg, clipped[~lost],
                                 np.full(len(tt), np.nan), np.empty((0, 3))))
        clocks.append(ClockFit(side, 1, 0.0, 1.0, 0.01))
        axis = qrot(q_ic, qrot(qexp(rad(rng.normal(0, axis_err_deg, 3))), X))
        z = np.full(3, np.nan)
        atts[side] = Attitude(side, z, z, z, np.zeros(3, int), axis, "boot", np.zeros(3))
    gn = np.empty((0, 9))
    if gnss:
        tg = np.arange(0.3, m.t[-1], 1.0)
        c = m.com if m.com is not None else m.p.mean(1)
        sp = np.linalg.norm(np.gradient(c, 1 / fs, axis=0), axis=1)
        gn = np.full((len(tg), 9), np.nan)
        gn[:, 0], gn[:, 4] = tg, np.interp(tg - 0.3, m.t, sp) + rng.normal(0, 0.77, len(tg))
    turns = [TurnSeg(x["t0"] + rng.normal(0, .04), x["t1"] + rng.normal(0, .04), x["dir"], 0.9) for x in m.turns]
    return Recording(dict(streams=[s.head for s in streams]), streams, gn, np.empty((0, 3))), clocks, atts, turns
