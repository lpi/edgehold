"""Frames, rotations and signs (SPEC.md section 3). Quaternions are [w, x, y, z]; q_AB turns vector components in B into components in A.

World W: z up. Snow frame S: x down the fall line, y to the left of it, z = n, out of the snow.
Ski frame K, boot shell B, cuff C: x forward (toe), y to the skier's left, z up. The same for both feet, never mirrored.
Edge angle is positive when the ski is rolled onto its RIGHT edge. A clean right turn has edge > 0 and yaw rate about n < 0.
"""
import numpy as np

G = 9.81
X, Y, Z = np.eye(3)


def _a(x):
    return np.asarray(x, float)


def qmul(a, b):
    a, b = _a(a), _a(b)
    aw, av, bw, bv = a[..., :1], a[..., 1:], b[..., :1], b[..., 1:]
    return np.concatenate([aw * bw - (av * bv).sum(-1, keepdims=True), aw * bv + bw * av + np.cross(av, bv)], -1)


def qconj(q):
    return _a(q) * np.array([1.0, -1, -1, -1])


def qrot(q, v):
    """Components in A of vector v given in B, for q = q_AB."""
    q, v = _a(q), _a(v)
    w, u = q[..., :1], q[..., 1:]
    t = 2 * np.cross(u, v)
    return v + w * t + np.cross(u, t)


def qaxis(axis, angle):
    """Rotation by angle (rad) about a unit axis."""
    h = _a(angle)[..., None] / 2
    return np.concatenate([np.cos(h), np.sin(h) * _a(axis)], -1)


def qexp(rotvec):
    r = _a(rotvec)
    a = np.linalg.norm(r, axis=-1, keepdims=True)
    return np.concatenate([np.cos(a / 2), 0.5 * np.sinc(a / (2 * np.pi)) * r], -1)


def qnormalise(q):
    q = _a(q)
    return q / np.linalg.norm(q, axis=-1, keepdims=True)


def qmatrix(q):
    """Rotation matrix R_AB; its columns are B's axes seen in A."""
    return np.stack([qrot(q, np.broadcast_to(e, _a(q).shape[:-1] + (3,))) for e in np.eye(3)], -1)


def qintegrate(q0, gyro, dt):
    """Attitude at n+1 instants from n body rates (rad/s), each held for dt."""
    out = np.empty((len(gyro) + 1, 4))
    out[0] = q0
    d = qexp(_a(gyro) * np.reshape(dt, (-1, 1)))
    for i in range(len(d)):
        out[i + 1] = qmul(out[i], d[i])
    return qnormalise(out)


def edge_angle(q_wk, n_w):
    """Signed edge angle (rad), asin(n . y): positive = rolled onto the right edge. Forward cuff flex does not change it if n is right."""
    y = qrot(q_wk, np.broadcast_to(Y, _a(q_wk).shape[:-1] + (3,)))
    return np.arcsin(np.clip((y * n_w).sum(-1), -1, 1))


def attack_angle(q_wk, v_w, n_w):
    """Signed angle (rad) in the snow plane from travel direction to ski axis, positive anticlockwise seen from above."""
    x = qrot(q_wk, np.broadcast_to(X, _a(q_wk).shape[:-1] + (3,)))
    n = np.broadcast_to(n_w, x.shape)
    return np.arctan2((np.cross(v_w, x) * n).sum(-1), (v_w * x).sum(-1) - (v_w * n).sum(-1) * (x * n).sum(-1))


def slope_quat(slope, cross_fall=0.0):
    """q_WS for a plane whose fall line runs along world x. cross_fall > 0 lifts the left side."""
    return qmul(qaxis(Y, slope), qaxis(X, cross_fall))
