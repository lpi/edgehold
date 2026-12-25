"""Motion: what really happened (simulated, measured or analytic). Read by the sensor renderer and by scorers, NEVER by an estimator.

Saved as stem.motion.npz next to stem.skr. Boot index 0 = left, 1 = right. World frame, SI units, radians, uniform time step.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, fields

import numpy as np

from .frames import G, X, Y, Z, attack_angle, edge_angle, qaxis, qconj, qmul, qrot, slope_quat

HINGE_IN_SKI = np.array([0.0, 0.0, 0.14])  # boot hinge above the running surface, m. ASSUMED until measured on a real boot
IMU_IN_CUFF = np.array([-0.06, 0.0, 0.25])  # sensor from hinge, rear of cuff, m. ASSUMED


@dataclass
class Motion:
    """Needed arrays, T samples. The shell frame B is parallel to the ski frame K; its origin is the boot hinge."""
    t: np.ndarray  # (T,)
    p: np.ndarray  # (T,2,3) hinge position
    q: np.ndarray  # (T,2,4) q_WB
    v: np.ndarray  # (T,2,3)
    w: np.ndarray  # (T,2,3) angular velocity, world components
    a: np.ndarray  # (T,2,3) coordinate acceleration, gravity NOT included
    dw: np.ndarray  # (T,2,3) angular acceleration, world components
    n: np.ndarray  # (T,2,3) local mean snow normal under each boot
    phi: np.ndarray = None  # (T,2) forward cuff flex about +y, positive = forward; R_BC = Ry(phi) Rx(lam)
    lam: np.ndarray = None  # (T,2) sideways cuff flex about +x: a cuff tipped further into a right turn has lam > 0
    snow_force: np.ndarray = None  # (T,2,3) snow on ski, N
    ski_attack: np.ndarray = None  # (T,2) overrides the value derived from q and v
    slip: np.ndarray = None  # (T,2) load-weighted sideways speed of the tail third across its own edge tangent, m/s, positive outward
    grip_margin: np.ndarray = None  # (T,2) |edge| minus load tilt, rad, as in sim/api.py: above 0 the trench holds
    depth: np.ndarray = None  # (T,2) edge depth under the boot, m
    com: np.ndarray = None  # (T,3); needed by the energy-loss rungs
    boot_moment: np.ndarray = None  # (T,2,3) moment of ski and snow on the boot about the hinge, world components, N m
    cut_W: np.ndarray = None  # (T,2) power lost by cutting, W
    pack_W: np.ndarray = None  # (T,2) by compacting snow
    glide_W: np.ndarray = None  # (T,2) by friction along the ski
    turns: list = field(default_factory=list)  # dicts: t0, t1, dir ("left"/"right"), style ("carve"/"skid"/"wedge"/"mixed"), fault (name or null)
    meta: dict = field(default_factory=dict)  # kind ("simulated"/"measured"/"analytic"), source, params, seed, commit; mass_kg (skier with gear) unless analytic

    def __post_init__(self):
        T = len(self.t)
        for k in ("phi", "lam"):
            if getattr(self, k) is None:
                setattr(self, k, np.zeros((T, 2)))
        for f in fields(self):
            x = getattr(self, f.name)
            if isinstance(x, np.ndarray) and (len(x) != T or (f.name not in ("t", "com") and x.shape[1] != 2)):
                raise ValueError(f"{f.name} has shape {x.shape}, expected T={T} and 2 boots")
        if self.meta.get("kind") in ("simulated", "measured") and not self.meta.get("mass_kg", 0) > 0:
            raise ValueError("simulated and measured motion needs meta['mass_kg']")
        d = np.diff(self.t)
        if T > 2 and np.ptp(d) > 1e-6 * d.mean() + 1e-9:
            raise ValueError("time step must be uniform")

    @property
    def edge(self):
        """True ski edge angle to the snow, rad, positive = right edge."""
        return edge_angle(self.q, self.n)

    @property
    def attack(self):
        if self.ski_attack is not None:
            return self.ski_attack
        r = qrot(self.q, np.broadcast_to(-HINGE_IN_SKI, self.p.shape))
        return attack_angle(self.q, self.v + np.cross(self.w, r), self.n)

    def save(self, path):
        d = {f.name: getattr(self, f.name) for f in fields(self) if isinstance(getattr(self, f.name), np.ndarray)}
        np.savez_compressed(path, json=json.dumps(dict(turns=self.turns, meta=self.meta)), **d)

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=False) as z:
            return cls(**{k: z[k] for k in z.files if k != "json"}, **json.loads(str(z["json"])))


def ideal_imu(m, boot, r_imu=IMU_IN_CUFF, q_ci=(1.0, 0, 0, 0)):
    """Noise-free specific force and body rate of a sensor on a RIGID boot. The full sensor model is edgehold.sim.render."""
    if np.any(m.phi) or np.any(m.lam):
        raise ValueError("ideal_imu is for a rigid boot; use edgehold.sim.render for cuff flex")
    r = qrot(m.q[:, boot], np.broadcast_to(r_imu, (len(m.t), 3)))
    w = m.w[:, boot]
    f = m.a[:, boot] + np.cross(m.dw[:, boot], r) + np.cross(w, np.cross(w, r)) + G * Z
    q = qconj(qmul(m.q[:, boot], np.broadcast_to(q_ci, (len(m.t), 4))))
    return qrot(q, f), qrot(q, w)


def linked_turns(duration=16.0, rate=208.0, speed=10.0, period=4.0, heading=np.radians(35), edge=np.radians(45), slope=np.radians(14),
                 stance=0.3, meta=None):
    """Tier 0: smooth linked turns on a plane, every derivative exact. Drawn, not dynamic; good only for checking code."""
    t = np.arange(round(duration * rate)) / rate
    k = 2 * np.pi / period
    s, c = np.sin(k * t), np.cos(k * t)
    psi, dpsi, ddpsi = heading * s, heading * k * c, -heading * k * k * s
    th, dth, ddth = -edge * c, edge * k * s, edge * k * k * c  # turning left (dpsi > 0) goes with the left edge (th < 0)
    qws = slope_quat(slope)
    qk = qmul(qmul(np.broadcast_to(qws, (len(t), 4)), qaxis(Z, psi)), qaxis(X, th))
    wb = np.stack([dth, dpsi * np.sin(th), dpsi * np.cos(th)], -1)
    dwb = np.stack([ddth, ddpsi * np.sin(th) + dpsi * dth * np.cos(th), ddpsi * np.cos(th) - dpsi * dth * np.sin(th)], -1)
    S = lambda x: qrot(qws, x)
    o = 0 * t
    vk = S(speed * np.stack([np.cos(psi), np.sin(psi), o], -1))
    ak = S(speed * dpsi[:, None] * np.stack([-np.sin(psi), np.cos(psi), o], -1))
    pk = np.vstack([np.zeros(3), np.cumsum((vk[1:] + vk[:-1]) / 2 / rate, 0)])
    w, dw, r = qrot(qk, wb), qrot(qk, dwb), qrot(qk, np.broadcast_to(HINGE_IN_SKI, (len(t), 3)))
    p, v, a = pk + r, vk + np.cross(w, r), ak + np.cross(dw, r) + np.cross(w, np.cross(w, r))
    two = lambda x: np.stack([x, x], 1)
    P = np.stack([p + S(stance / 2 * Y), p - S(stance / 2 * Y)], 1)
    sw = np.arange(period / 4, duration, period / 2)
    turns = [dict(t0=float(x), t1=float(y), dir="right" if np.interp((x + y) / 2, t, th) > 0 else "left", style="carve", fault=None) for x, y in zip(sw[:-1], sw[1:])]
    return Motion(t, P, two(qk), two(v), two(w), two(a), two(dw), np.broadcast_to(S(Z), (len(t), 2, 3)).copy(), turns=turns,
                  meta=dict(kind="analytic", source="edgehold.motion.linked_turns", **(meta or {})))
