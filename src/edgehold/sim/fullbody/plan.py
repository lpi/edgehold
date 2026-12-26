"""What the skier intends: a balanced motion that fits the boots.

The suit gives heading and edge of both boots. A point mass is carried by two such boots over the snow (outward slip loads an edge up to edge + cutting tilt, an
edge that is pushed inward holds). That yields a path, a speed and the force tilt at every instant. For balance the body must stand where that force passes
through its mass centre, so the offset foot -> body follows from the force, and its rate changes the speed of the feet and with it their slip. Both are solved
together by repetition. Inputs are those the criteria allow: slope, mass, start state, suit pose. The measured path is not used.
The plan is only a target: the simulated body has to reach it with its joints, on the real snow model."""
import functools

import numpy as np
from numba import njit
from scipy.signal import butter, sosfilt_zi

from ...frames import G, qmatrix

TILT_X, TILT_Y = np.radians([0.0, 15, 45, 63, 90]), np.radians([3.0, 9, 6, 3, 3])  # the skier's feel for the snow


@functools.lru_cache
def _sos(fc):
    sos = butter(2, fc, fs=240.0, output="sos")
    return np.ascontiguousarray(sos[0]), np.ascontiguousarray(sosfilt_zi(sos)[0])


@njit(cache=True)
def _low(x, b, zi, pad):
    """data.gs.lowpass (second order, forward and backward, odd padding) for the columns of x, without scipy's overhead. tests/fullbody compares the two."""
    T, n = x.shape
    pad = min(T - 1, pad)
    out = np.empty((T, n))
    y = np.empty(T + 2 * pad)
    for c in range(n):
        for i in range(pad):
            y[i] = 2 * x[0, c] - x[pad - i, c]
            y[T + pad + i] = 2 * x[T - 1, c] - x[T - 2 - i, c]
        for i in range(T):
            y[pad + i] = x[i, c]
        for way in range(2):
            z0, z1 = zi[0] * y[0], zi[1] * y[0]
            for i in range(len(y)):
                v = y[i]
                w = b[0] * v + z0
                z0 = b[1] * v - b[4] * w + z1
                z1 = b[2] * v - b[5] * w
                y[i] = w
            y = y[::-1].copy()
        out[:, c] = y[pad:pad + T]
    return out


@njit(cache=True)
def _slide(v0, psi, e, share, dd, gx, gn, drag, mu, wall, tx, ty, dt, sub, kd):
    """Plane coordinates: x down the fall line, y left. dd: rate of the offset body minus foot per boot (T,2,2). Returns velocity and snow force per mass."""
    T = len(psi)
    V, F, S = np.zeros((T, 2)), np.zeros((T, 2)), np.zeros((T, 2))
    vx, vy = v0[0], v0[1]
    d0 = np.arctan(mu)
    h = dt / sub
    N, c, s, tan0, tan1, sign, stop = np.zeros(2), np.zeros(2), np.zeros(2), np.zeros(2), np.zeros(2), np.zeros(2), np.zeros(2)
    for i in range(T):
        for k in range(2):
            N[k] = gn[i] * (share[i] if k == 0 else 1 - share[i])
            c[k], s[k] = np.cos(psi[i, k]), np.sin(psi[i, k])
            a = min(abs(e[i, k]), 1.3)
            tan0[k], tan1[k] = a + d0, kd * (max(np.interp(a, tx, ty), d0) - d0)
            sign[k], stop[k] = e[i, k], mu + wall * np.tanh(a / 0.05)
        for _ in range(sub):
            fx = fy = 0.0
            for k in range(2):
                ux, uy = vx - dd[i, k, 0], vy - dd[i, k, 1]
                left = -s[k] * ux + c[k] * uy
                along = c[k] * ux + s[k] * uy
                sat = np.tanh(left / 0.05)
                cap = np.tan(min(tan0[k] + tan1[k] * abs(sat), 1.4)) if left * sign[k] > 0 else stop[k]
                q = -N[k] * cap * sat
                g = -mu * np.sqrt(N[k] * N[k] + q * q) * np.tanh(along / 0.05)
                fx += -s[k] * q + c[k] * g
                fy += c[k] * q + s[k] * g
                S[i, k] = left * (1.0 if e[i, k] >= 0 else -1.0)
            sp = np.sqrt(vx * vx + vy * vy)
            vx, vy = vx + h * (fx + gx - drag * sp * vx), vy + h * (fy - drag * sp * vy)
            F[i, 0] += fx / sub
            F[i, 1] += fy / sub
        V[i, 0], V[i, 1] = vx, vy
    return V, F, S


def make(t, heading, edge, d, lift, v0, slope, drag, share=0.7, mu=0.054, cut=3.5, rounds=200, relax=0.05, kd=1.0, wall=1.0, first=None):
    """d (T,2,3): suit's offset ankle -> body, used for height, stance and lead only. Returns dict: d (T,2,3), v (T,2), share (T,), slip (T,2)."""
    dt = t[1] - t[0]
    sos = _sos(cut)
    low = lambda x: _low(x, *sos, 240)
    w = 0.5 + (share - 0.5) * np.tanh(edge.mean(1) / 0.15)  # share on the left ski: outside in a right turn (edge > 0)
    W = np.stack([w, 1 - w], 1)[..., None]
    mean = (W * d).sum(1)
    apart = d - mean[:, None]
    gn = np.maximum(2.0, G * np.cos(slope) + lift)
    off = mean[:, :2].copy() if first is None else first.copy()
    for k in range(rounds):
        full = off[:, None] + apart[..., :2]
        dd = np.gradient(full, dt, axis=0)
        V, F, S = _slide(np.asarray(v0, float), heading, edge, w, dd, G * np.sin(slope), gn, drag, mu, wall, TILT_X, TILT_Y, dt, 6, kd)
        want = low(mean[:, 2:3] * F / gn[:, None])
        step = np.sqrt(((want - off) ** 2).mean())
        off = off + relax * (want - off)
    out = d.copy()
    out[..., :2] = off[:, None] + apart[..., :2]
    return dict(d=out, v=V, share=w, slip=S, residual=float(step), force=F, gn=gn, off=off)


class Skier:
    """Holds the plan of a Targets piece and renews it from the skier's own present motion, as a skier does. Changes T.d, T.course and T.share in place."""

    def __init__(self, T, params):
        self.T, self.suit, self.S = T, T.d.copy(), qmatrix(T.terrain.q_ws).T.copy()
        self.drag = 0.5 * params.rho_air * params.CdA / T.mass
        self.share0, self.every, self.ahead, self.back = params.share, int(params.replan * 240), int(2.5 * 240), 60
        p = make(T.t, T.heading, T.edge, self.suit, T.lift, self._plane(T.v0), T.terrain.slope, self.drag, self.share0)
        T.d, T.course, T.share, self.off = p["d"].copy(), np.arctan2(p["v"][:, 1], p["v"][:, 0]), p["share"], p["off"]
        T.derive()
        self.seen = np.full((len(T.t), 2), np.nan)
        self.next = self.every

    def _plane(self, v):
        return (self.S @ v)[:2]

    def renew(self, k, v):
        """k: present sample of the pose, v: present velocity of the body, world."""
        T = self.T
        self.seen[k] = self._plane(v)
        if self.every <= 0 or k < self.next:
            return
        self.next = k + self.every
        old = np.flatnonzero(~np.isnan(self.seen[:max(1, k - self.back + 1), 0]))
        a = int(old[-1]) if len(old) else k
        w = slice(a, min(len(T.t), k + self.ahead))
        if w.stop - k < 60:
            return
        p = make(T.t[w], T.heading[w], T.edge[w], self.suit[w], T.lift[w], self.seen[a], T.terrain.slope, self.drag, self.share0, rounds=25, relax=0.08, first=self.off[w])
        n = slice(k, w.stop)
        self.off[n] = p["off"][k - a:]
        T.d[n], T.course[n] = p["d"][k - a:], np.arctan2(p["v"][k - a:, 1], p["v"][k - a:, 0])
        T.d1["d"][w] = np.gradient(T.d[w], T.t[1] - T.t[0], axis=0)
