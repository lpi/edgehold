"""Run the reduced skier and record what happens."""
import numpy as np

from ...frames import G, X, Y, Z, qaxis, qmul, qrot
from ..api import SNOWS, Ski, Terrain
from . import own_ski
from .body import BODY, Body, cross, params, rot
from .control import Control, Intent
from .fast_ski import FastBody


def cores(core, ski, snow, terrain, nodes, **options):
    from ..api import make_core
    if core == "own":
        return [own_ski.make(ski, snow, terrain, nodes or 21) for _ in range(2)]
    return [make_core(core, ski, snow, terrain, nodes or 41, **options) for _ in range(2)]


def start(terrain, speed, heading, intent, P, sink=0.0006):
    """Skier gliding straight, upright over the feet."""
    qs = qmul(terrain.q_ws, qaxis(Z, heading))
    fwd, side, n = qrot(qs, X), qrot(qs, Y), terrain.normal
    p, q, v = np.zeros((3, 3)), np.zeros((3, 4)), np.tile(speed * fwd, (3, 1))
    # stand so that gravity's pull along the slope is balanced: perpendicular to the slope when gliding straight, tipped uphill in a traverse
    gt = -G * Z + G * n[2] * n
    lean = np.arctan(-(gt @ side) / (G * n[2])) if intent.plan == "traverse" else 0.0
    p[0] = intent.length * (np.cos(lean) * n + np.sin(lean) * side)
    q[0] = qmul(qs, np.array([1.0, 0, 0, 0]))
    for i, e in enumerate((1, -1)):
        p[1 + i] = e * intent.stance / 2 * side - sink * n
        q[1 + i] = qmul(qs, qaxis(Z, -e * intent.toe))
    return p, q, v, np.zeros((3, 3))


INFO = ("depth", "attack", "slip", "grip_margin", "cut_J", "pack_J", "glide_J")


def record(b, log, n, fast, dt):
    o = dict(t=b.t, p=b.p, q=b.q, v=b.v, w=b.w, a=b.a, dw=b.dw, joint=b.joint, legf=b.f, legm=b.m, log=log, loss=b.work.copy())
    if fast:
        F, x = b.info[:, :3].copy(), [rot(k)[:, 0] for k in b.q[1:]]
        at = [np.arctan2(cross(v, k) @ n, v @ k) for v, k in zip(b.v[1:], x)]
        th = b.info[:, 7]
        tilt = [np.arctan2(-np.sign(e) * f @ cross(n, k), f @ n) for e, f, k in zip(th, F, x)]
        return o | dict(F=F, force=F, moment=b.info[:, 3:6].copy(), info=np.array([[0, at[i], b.info[i, 6], abs(th[i]) - tilt[i], b.info[i, 8] * dt, 0, b.info[i, 9] * dt] for i in range(2)]))
    r = b.r
    return o | dict(F=np.stack([z.snow_force for z in r]), force=np.stack([z.force for z in r]), moment=np.stack([z.moment for z in r]), stored=np.array([z.info["stored_J"] for z in r]), info=np.array([[z.info[k] for k in INFO] for z in r]))


def run(intent, core="fast", speed=7.0, slope=8.0, T=15.0, dt=1 / 416, snow="recreational", ski=Ski(), seed=0, heading=None, P=None, gains=None, nodes=None, **options):
    """Returns (rows dict of arrays, controller, body). Stops at a fall and says why in rows['fall']."""
    terrain = Terrain(np.radians(slope))
    gains = dict(gains or {})
    stiff = {k: gains.pop(k) for k in list(gains) if k in BODY}  # a gain set may carry joint stiffness and damping too
    P = P or params(**stiff)
    snow = SNOWS[snow] if isinstance(snow, str) else snow
    first = start(terrain, speed, (intent.heading if intent.plan == "traverse" else 0.0) if heading is None else heading, intent, P)
    fast = core == "fast"
    b = FastBody(terrain, ski, snow, P, *first, **options) if fast else Body(cores(core, ski, snow, terrain, nodes, **options), P, *first)
    ctl = Control(intent, terrain, ski, snow, P.m_trunk + 2 * P.m_boot + 2 * ski.mass, np.random.default_rng(seed), gains)
    if intent.plan == "traverse":  # already leaning uphill
        r = b.p[0] - (b.p[1] + b.p[2]) / 2
        ctl.ref[0] = np.arctan2(r @ cross(terrain.normal, rot(b.q[0])[:, 0]), r @ terrain.normal)
        ctl.tilt_y = np.tan(ctl.ref[0])
    n, rows, fall = terrain.normal, [], None
    for _ in range(round(T / dt)):
        u = ctl.step(b, dt)
        b.step(dt, u)
        rows.append(record(b, ctl.log, n, fast, dt))
        up = rot(b.q[0])[:, 2]
        h = (b.p[0] - (b.p[1] + b.p[2]) / 2) @ n
        if not np.isfinite(b.p).all():
            fall = "numbers"
        elif h < 0.42:
            fall = "body down"
        elif up @ Z < 0.3:
            fall = "tipped over"
        elif abs((ctl.log["psi"] - ctl.log["chi"] + np.pi) % (2 * np.pi) - np.pi) > 1.6:
            fall = "spun"
        elif max(abs(np.linalg.norm(b.p[1] - b.p[2]) - intent.stance), 0) > 0.6:
            fall = "legs apart"
        if fall or (b.t > 1 and ctl.log["speed"] < 0.8):  # a skier who has come to a stand has not fallen, but there is nothing more to simulate
            break
    out = {k: np.array([z[k] for z in rows]) for k in rows[0] if k != "log"}
    out["log"] = {k: np.array([z["log"][k] for z in rows]) for k in rows[0]["log"]}
    out["loss"] = np.diff(out["loss"], axis=0, prepend=0) / dt  # W per ski: cutting, packing, gliding
    out["fall"], out["n"], out["ski"], out["dt"] = fall, n, ski, dt
    return out, ctl, b
