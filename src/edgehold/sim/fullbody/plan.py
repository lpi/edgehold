"""What the skier intends: a balanced motion that fits the boots.

The suit gives heading and edge of both boots. A point mass is carried by two such boots over the snow (outward slip loads an edge up to edge + cutting tilt, an
edge that is pushed inward holds). That yields a path, a speed and the force tilt at every instant. For balance the body must stand where that force passes
through its mass centre, so the offset foot -> body follows from the force, and its rate changes the speed of the feet and with it their slip. Both are solved
together by repetition. Inputs are those the criteria allow: slope, mass, start state, suit pose. The measured path is not used.
The plan is only a target: the simulated body has to reach it with its joints, on the real snow model."""
import numpy as np
from numba import njit

from ...frames import G

TILT_X, TILT_Y = np.radians([0.0, 15, 45, 63, 90]), np.radians([3.0, 9, 6, 3, 3])  # the skier's feel for the snow


@njit(cache=True)
def _slide(v0, psi, e, share, dd, gx, gn, drag, mu, wall, tx, ty, dt, sub, kd):
    """Plane coordinates: x down the fall line, y left. dd: rate of the offset body minus foot per boot (T,2,2). Returns velocity and snow force per mass."""
    T = len(psi)
    V, F, S = np.zeros((T, 2)), np.zeros((T, 2)), np.zeros((T, 2))
    v = v0.copy()
    d0 = np.arctan(mu)
    h = dt / sub
    for i in range(T):
        for _ in range(sub):
            f = np.zeros(2)
            for k in range(2):
                N = gn[i] * (share[i] if k == 0 else 1 - share[i])
                c, s = np.cos(psi[i, k]), np.sin(psi[i, k])
                ux, uy = v[0] - dd[i, k, 0], v[1] - dd[i, k, 1]
                left = -s * ux + c * uy
                along = c * ux + s * uy
                a = min(abs(e[i, k]), 1.3)
                sat = np.tanh(left / 0.05)
                if left * e[i, k] > 0:
                    cap = np.tan(min(a + d0 + kd * (max(np.interp(a, tx, ty), d0) - d0) * abs(sat), 1.4))
                else:
                    cap = mu + wall * np.tanh(a / 0.05)
                q = -N * cap * sat
                g = -mu * np.sqrt(N * N + q * q) * np.tanh(along / 0.05)
                f[0] += -s * q + c * g
                f[1] += c * q + s * g
                S[i, k] = left * (1.0 if e[i, k] >= 0 else -1.0)
            sp = np.sqrt(v @ v)
            v[0] += h * (f[0] + gx - drag * sp * v[0])
            v[1] += h * (f[1] - drag * sp * v[1])
            F[i] += f / sub
        V[i] = v
    return V, F, S


def make(t, heading, edge, d, lift, v0, slope, drag, share=0.7, mu=0.054, cut=3.5, rounds=200, relax=0.05, kd=1.0, wall=1.0, first=None):
    """d (T,2,3): suit's offset ankle -> body, used for height, stance and lead only. Returns dict: d (T,2,3), v (T,2), share (T,), slip (T,2)."""
    from ...data.gs import lowpass
    dt = t[1] - t[0]
    low = lambda x: lowpass(x, cut)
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
        self.T, self.suit = T, T.d.copy()
        self.drag = 0.5 * params.rho_air * params.CdA / T.mass
        self.share0, self.every, self.ahead, self.back = params.share, int(params.replan * 240), int(2.5 * 240), 60
        p = make(T.t, T.heading, T.edge, self.suit, T.lift, self._plane(T.v0), T.terrain.slope, self.drag, self.share0)
        T.d, T.course, T.share, self.off = p["d"].copy(), np.arctan2(p["v"][:, 1], p["v"][:, 0]), p["share"], p["off"]
        T.derive()
        self.seen = np.full((len(T.t), 2), np.nan)
        self.next = self.every

    def _plane(self, v):
        from ...frames import qmatrix
        return (qmatrix(self.T.terrain.q_ws).T @ v)[:2]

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
