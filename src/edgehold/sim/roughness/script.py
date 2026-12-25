"""How the skier of Beuken runs 4 and 5 moved, slowly: heading, path and edge below 1 Hz, taken from the underfoot sensor. The simulated ski is led along this script, so
that everything faster has to come out of ski, snow and leg. It also means that the 0.5 to 3 Hz row mostly tests that runs 6 to 10 were skied like 4 and 5: say so.

  python -m edgehold.sim.roughness.script      rebuilds script.npz from the development runs only

Speed is not in the data (no GNSS). The sideways velocity is (the horizontal acceleration, integrated, slow drift removed); the angle of the path to the fall line then needs the
speed V. V is chosen so that path and ski swing equally wide about the slow direction, per run. If the ski swings wider than the path, as in skidded turns, V is too low."""
from __future__ import annotations

import pathlib

import numpy as np
from scipy import signal
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation as R

from ...frames import G
from . import real

FILE = pathlib.Path(__file__).with_name("script.npz")
RATE = 20.0  # Hz of the stored script
CUT = 1.0  # Hz
SLOPE_DEG = 12.0  # easy blue: mean downhill pitch of the ski in runs 4 and 5 is 9 to 13 deg; only cos(slope) and the drift of the path depend on it
DRIFT = 0.08  # Hz, slower than any turn


def attitude(t, gyro, acc, tau=15.0):
    """World (z up) attitude: gyro, pulled to the mean specific force with a time constant long against a turn."""
    h = t[1] - t[0]
    q = R.align_vectors([[0, 0, 1]], [acc[: int(1 / h)].mean(0)])[0]
    out = np.empty((len(t), 4))
    for i in range(len(t)):
        q = q * R.from_rotvec(gyro[i] * h)
        q = R.from_rotvec(np.cross(q.apply(acc[i]), [0, 0, 1.0]) * h / tau) * q
        out[i] = q.as_quat()
    return R.from_quat(out)


def extract(run):
    t, acc, gyro = real.load(run)
    u = np.arange(0, t[-1], 1 / 100)
    sos = signal.butter(4, 15, fs=real.FS, output="sos")
    even = np.arange(0, t[-1], 1 / real.FS)
    to = lambda x: np.stack([np.interp(u, even, signal.sosfiltfilt(sos, np.interp(even, t, x[:, k]))) for k in range(3)], 1)
    A, W = to(acc[:, real.FOOT]) * G, to(gyro[:, real.FOOT])
    still = np.linalg.norm(W[:250], axis=1)
    W = W - np.median(W[:250][still < np.percentile(still, 50)], 0)
    q = attitude(u, W, A / G)
    m = q.as_matrix()
    slow = lambda x, fc: signal.sosfiltfilt(signal.butter(2, fc, fs=100, output="sos"), x, axis=0)
    psi = slow(np.unwrap(np.arctan2(m[:, 1, 0], m[:, 0, 0])), CUT)
    base = slow(psi, DRIFT)
    d, l = np.stack([np.cos(base), np.sin(base)], 1), np.stack([-np.sin(base), np.cos(base)], 1)
    a = q.apply(A)[:, :2]
    vel = np.cumsum(a, 0) / 100
    vel = slow(vel - slow(vel, DRIFT), CUT)
    cross = (vel * l).sum(1)
    n = np.stack([np.sin(np.radians(SLOPE_DEG)) * d[:, 0], np.sin(np.radians(SLOPE_DEG)) * d[:, 1], np.full(len(u), np.cos(np.radians(SLOPE_DEG)))], 1)
    edge = slow(np.arcsin((n * m[:, :, 1]).sum(1)), CUT)
    edge = edge - slow(edge, DRIFT)  # roll of the mounting and cross-fall
    shake = np.sqrt(slow(signal.sosfiltfilt(signal.butter(4, [3, 14], "band", fs=100, output="sos"), A[:, 2] / G) ** 2, 0.5).clip(0))
    on = np.flatnonzero(shake > real.MOVING_G)
    # longest stretch without a pause of more than 3 s
    parts = np.split(on, np.flatnonzero(np.diff(on) > 300) + 1)
    k = max(parts, key=len)
    s = slice(k[0], k[-1])
    swing = psi - base
    V = np.std(cross[s]) / np.std(np.sin(swing[s]))
    path = np.arcsin(np.clip(cross / V, -0.95, 0.95))
    s = slice(s.start, s.stop, round(100 / RATE))
    lag = np.argmax(signal.correlate(path[s], swing[s])) - (len(path[s]) - 1)
    print(f"run {run}: {u[s.start]:.0f} to {u[s.stop]:.0f} s, V {V:.1f} m/s, ski swing sd {np.degrees(np.std(swing[s])):.0f} deg, path behind ski by {lag / RATE:.2f} s, "
          f"attack sd {np.degrees(np.std((swing - path)[s])):.0f} deg, edge sd {np.degrees(np.std(edge[s])):.0f} deg, edge-path curvature cc {np.corrcoef(edge[s], -np.gradient(path[s]))[0, 1]:.2f}")
    return dict(heading=swing[s], path=path[s], edge=edge[s], V=V)


class Script:
    """Smooth functions of time: heading, path angle (rad, from the fall line, left positive), edge (SPEC sign), and the path itself at constant speed."""

    def __init__(self, run=4, t0=0.0, t1=None, speed=None, ramp=1.0, edge_gain=1.0, attack_gain=1.0):
        f = np.load(FILE)
        g = lambda k: f[f"{k}{run}"]
        s = slice(int(t0 * RATE), None if t1 is None else int(t1 * RATE) + 1)
        path, head, edge = g("path")[s], g("heading")[s], g("edge")[s] * edge_gain
        head = path + attack_gain * (head - path)
        t = np.arange(len(path)) / RATE
        self.T, self.V = t[-1], float(speed or f[f"V{run}"])
        self.path, self.heading, self.edge = (CubicSpline(t, x) for x in (path, head, edge))
        fine = np.linspace(0, self.T, 10 * len(t))
        p = self.path(fine)
        self.pos = CubicSpline(fine, np.vstack([[0, 0], np.cumsum(self.V * 0.5 * (np.stack([np.cos(p), np.sin(p)], 1)[1:] + np.stack([np.cos(p), np.sin(p)], 1)[:-1]) * fine[1], 0)]))


class Arc:
    """A steady right turn: constant speed, radius, edge and attack (rad, how far the ski is turned in beyond the path; 0 is the nearest thing to a carve)."""

    def __init__(self, T, speed=8.0, radius=16.0, edge=np.radians(25), attack=0.0):
        t = np.linspace(0, T, int(200 * T) + 1)
        self.T, self.V = T, speed
        a = speed / radius * (T / 2 - t)
        self.path, self.heading, self.edge = CubicSpline(t, a), CubicSpline(t, a - attack), CubicSpline(t, 0 * t + edge)
        self.pos = CubicSpline(t, np.stack([-radius * (np.sin(a) - np.sin(a[0])), radius * (np.cos(a) - np.cos(a[0]))], 1))


if __name__ == "__main__":
    out = {}
    for r in real.DEV:
        out |= {f"{k}{r}": np.asarray(v, np.float32) for k, v in extract(r).items()}
    np.savez_compressed(FILE, **out)
