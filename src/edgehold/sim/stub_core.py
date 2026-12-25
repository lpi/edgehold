"""Stand-in core for wiring tests ONLY. A rigid ski on a spring with a side-force limit. It has no trench, no beam and no snow physics.
Never use it for a result, a data set or a figure."""
import numpy as np

from ..frames import G, X, Y, Z, edge_angle, qexp, qmul, qrot
from .api import SoleReaction

NAN = float("nan")


class StubCore:
    K, C, V0 = 4e5, 4e3, 0.05

    def __init__(self, ski, snow, terrain):
        self.ski, self.snow, self.terrain, self._t = ski, snow, terrain, None
        self._tilt = np.transpose(snow.tilt_deg)

    def _load(self, p, q, v, w):
        """Rows of poses and velocities in, rows of (force, moment) without inertia out."""
        dot = lambda a, b: (a * b).sum(-1, keepdims=True)
        n, s = np.broadcast_to(self.terrain.normal, p.shape), self.snow
        x, y = qrot(q, np.broadcast_to(X, p.shape)), qrot(q, np.broadcast_to(Y, p.shape))
        th = edge_angle(q, n)[:, None]
        t = x - n * dot(x, n)
        t = t / np.linalg.norm(t, axis=-1, keepdims=True)
        l = np.cross(n, t)
        depth = -dot(p, n) + self.ski.waist / 2 * np.abs(np.sin(th))
        N = np.where(depth > 0, np.maximum(0.0, self.K * depth - self.C * dot(v, n)), 0.0)
        side = np.tanh(dot(v, l) / self.V0)
        cap = np.tan(np.minimum(np.abs(th) + np.radians(np.interp(np.degrees(np.abs(th)), *self._tilt)), 1.4))
        lim = np.where(side * np.sign(th) > 0, cap, np.tan(np.radians(3)))  # sliding left on the right edge, or the reverse: the base pushes back
        f = N * n - N * lim * side * l - s.mu * N * np.tanh(dot(v, t) / self.V0) * t
        yaw = -np.tan(th) / self.ski.sidecut * dot(v, t)  # turn rate a carving ski would have
        m = -(0.2 * N) * np.tanh((dot(w, n) - yaw) / 0.2) * n
        m = m - y * (N * 0.5 * np.tanh(20 * -dot(x, n)) + 0.02 * N * dot(w, y))
        F = np.hstack([f - self.ski.mass * G * Z, m])
        return F, f[0], dict(depth=float(depth[0, 0]), attack=float(np.arctan2(-dot(v, l), dot(v, t))[0, 0]), slip=abs(float(dot(v, l)[0, 0])),
                             grip_margin=NAN, cut_J=NAN, pack_J=NAN, glide_J=NAN, stored_J=NAN)

    def trial(self, p, q, v, w, a, dw, dt):
        h, I, O = 1e-7, np.eye(6), np.zeros((6, 6))
        d = h * np.vstack([np.zeros((1, 6)), I, -I, O, O])  # the point itself, then +- pose, then +- velocity
        dv = h * np.vstack([np.zeros((1, 6)), O, O, I, -I])
        F, f, info = self._load(np.asarray(p, float) + d[:, :3], qmul(qexp(d[:, 3:]), np.broadcast_to(q, (25, 4))), np.asarray(v, float) + dv[:, :3], np.asarray(w, float) + dv[:, 3:])
        Ja = np.zeros((6, 6))
        Ja[:3, :3] = -self.ski.mass * np.eye(3)
        self._t = True
        return SoleReaction(F[0, :3] - self.ski.mass * np.asarray(a, float), F[0, 3:], (F[1:7] - F[7:13]).T / (2 * h), (F[13:19] - F[19:25]).T / (2 * h), Ja, f, info)

    def commit(self):
        if self._t is None:
            raise RuntimeError("commit without a trial")
        self._t = None


def make(ski, snow, terrain, nodes=1, memory=True, **options):
    return StubCore(ski, snow, terrain)
