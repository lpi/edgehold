"""Own simple edge law behind the SkiCore interface, for work before the real cores exist and as a comparison with them. NOT core A or B.

One ski with sidecut and one bending shape, cut into strips. Each strip carries the load of SPEC 4.2 for its depth (damped, no memory) and pushes sideways
against its slip with at most: outward, load x tan(edge + tilt table); inward, friction plus the strength of the trench wall. There is no trench, no twist,
no bending inertia, and a held edge creeps at a few cm/s instead of standing still."""
import math

import numpy as np
from numba import njit

from ...frames import G, Z
from ..api import SoleReaction

V0 = 0.05


@njit(cache=True)
def rotmat(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


@njit(cache=True)
def cross(a, b):
    return np.array([a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]])


@njit(cache=True)
def _I(z, H, S):
    if z <= 0:
        return 0.0
    c = S / H
    return H * z * z / 2 if z < c else S * (z - c / 2)


@njit(cache=True)
def _press(e, sa, H, S, W):
    """Base force per metre and its slope with depth."""
    if e <= 0:
        return 0.0, 0.0
    sa = max(sa, 1e-3)
    zt = max(0.0, e - W * sa)
    return (_I(e, H, S) - _I(zt, H, S)) / sa, (min(H * e, S) - min(H * zt, S)) / sa


@njit(cache=True)
def load(p, R, v, w, n, x, hw, W, Rs, EI, H, S0, mu, tx, ty, damp, side, k0=0.0):
    """Snow on one ski: force, moment about the sole origin, and (depth, attack, slip, load tilt, cut W, glide W, pack W, bend 1/m). k0: first guess of the bend."""
    xk, yk, zk = R[:, 0].copy(), R[:, 1].copy(), R[:, 2].copy()
    ds = x[1] - x[0]
    ny = min(1.0, max(-1.0, yk @ n))
    a = min(abs(math.asin(ny)), 1.4)
    sa, ca = math.sin(a), math.cos(a)
    sg = math.tanh(ny / 0.03)
    nz, nx = zk @ n, xk @ n
    h0 = -(p @ n)
    L = ds * len(x)
    k, lo, hi = k0, 0.0, np.inf
    for it in range(150):  # bending: stiffness against the snow load, one shape. More bend always means less load, so every trial narrows a bracket
        r, d = EI * L * k, EI * L
        for j in range(len(x)):
            b = 0.5 * x[j] * x[j] * nz
            f, df = _press(h0 - x[j] * nx - k * b + sg * hw[j] * ny, sa, H, S0, W)
            r -= ds * f * ca * b
            d += ds * df * ca * b * b
        if r > 0:
            hi = min(hi, k)
        else:
            lo = max(lo, k)
            hi = min(hi, k - r / (EI * L))
        new = k - r / d
        if not lo <= new <= hi or it > 6 and it % 2:
            new = (lo + hi) / 2
        dk, k = new - k, new
        if abs(dk) < 1e-12:
            break
    F, M = np.zeros(3), np.zeros(3)
    out = np.zeros(8)
    out[7] = k
    d0 = math.atan(mu)
    dl = max(np.interp(a, tx, ty), d0)
    fs = ws = 0.0
    for j in range(len(x)):
        rho = x[j] * xk + 0.5 * k * x[j] * x[j] * zk - sg * hw[j] * yk
        e = h0 - rho @ n
        fb, _ = _press(e, sa, H, S0, W)
        if fb <= 0:
            continue
        u = v + cross(w, rho)
        un = u @ n
        f = fb * ca * min(3.0, max(0.0, 1 - damp * un))
        wet = min(1.0, e / max(sa, 1e-3) / W)
        t = xk + k * x[j] * zk - sg * min(1.0, 4 * (1 - wet)) * x[j] / Rs * yk
        t = t - (t @ n) * n
        t /= math.sqrt(t @ t)
        l = cross(n, t)
        vl = u @ l
        sat = math.tanh(vl / V0)
        if vl * ny > 0:
            cap = math.tan(min(a + d0 + (dl - d0) * abs(sat), 1.45))
        else:
            cap = mu + min(1.0, S0 * min(side, e / ca) / max(fb * ca, 1.0)) * math.tanh(a / 0.05)
        q = -f * cap * sat
        g = -mu * math.sqrt(f * f + q * q) * math.tanh((u @ t) / V0)
        dF = ds * (f * n + q * l + g * t)
        F += dF
        M += cross(rho, dF)
        out[4] -= ds * q * vl
        out[5] -= ds * g * (u @ t)
        out[6] -= ds * f * un
        if x[j] < x[0] / 3:
            ws += f
            fs += f * vl * (1.0 if ny >= 0 else -1.0)
    out[0] = h0 + sg * hw[len(x) // 2] * ny
    xp = xk - nx * n
    vp = v - (v @ n) * n
    out[1] = math.atan2(cross(vp, xp) @ n, vp @ xp)
    out[2] = fs / ws if ws > 0 else 0.0
    l = cross(n, xp)
    out[3] = math.atan2(-(F @ l) * (1.0 if ny >= 0 else -1.0), F @ n) if F @ n > 1 else np.nan
    return F, M, out


@njit(cache=True)
def _qshift(q, d):
    """Small world rotation d applied on the left of q."""
    w, x, y, z = q
    a, b, c = 0.5 * d[0], 0.5 * d[1], 0.5 * d[2]
    r = np.array([w - a * x - b * y - c * z, x + a * w + b * z - c * y, y + b * w + c * x - a * z, z + c * w + a * y - b * x])
    return r / math.sqrt(r @ r)


@njit(cache=True)
def tangent(p, q, v, w, n, x, hw, W, Rs, EI, H, S0, mu, tx, ty, damp, side):
    R = rotmat(q)
    F, M, out = load(p, R, v, w, n, x, hw, W, Rs, EI, H, S0, mu, tx, ty, damp, side)
    Jp, Jv = np.zeros((6, 6)), np.zeros((6, 6))
    h, hv, k0 = 1e-7, 1e-6, out[7]
    for k in range(6):
        d = np.zeros(3)
        d[k % 3] = 1.0
        if k < 3:
            f1, m1, _ = load(p + h * d, R, v, w, n, x, hw, W, Rs, EI, H, S0, mu, tx, ty, damp, side, k0)
            f2, m2, _ = load(p, R, v + hv * d, w, n, x, hw, W, Rs, EI, H, S0, mu, tx, ty, damp, side, k0)
        else:
            f1, m1, _ = load(p, rotmat(_qshift(q, h * d)), v, w, n, x, hw, W, Rs, EI, H, S0, mu, tx, ty, damp, side, k0)
            f2, m2, _ = load(p, R, v, w + hv * d, n, x, hw, W, Rs, EI, H, S0, mu, tx, ty, damp, side, k0)
        Jp[:3, k], Jp[3:, k] = (f1 - F) / h, (m1 - M) / h
        Jv[:3, k], Jv[3:, k] = (f2 - F) / hv, (m2 - M) / hv
    return F, M, out, Jp, Jv


class EdgeLaw:
    def __init__(self, ski, snow, terrain, nodes=21, damp=3.0, EI=300.0):
        edges = np.linspace(ski.tail, ski.tip - ski.shovel, nodes + 1)
        x = (edges[1:] + edges[:-1]) / 2
        tx, ty = np.radians(np.transpose(snow.tilt_deg).astype(float))
        self.args = (np.ascontiguousarray(terrain.normal), x, ski.half_width(x), ski.waist, ski.sidecut, EI, snow.H, snow.S0, snow.mu, tx, ty, damp, ski.sidewall)
        self.m, self.I = ski.mass, ski.mass * (ski.tip - ski.tail) ** 2 / 12
        self._t = None

    def trial(self, p, q, v, w, a, dw, dt):
        c = lambda z: np.ascontiguousarray(z, dtype=float)
        F, M, out, Jp, Jv = tangent(c(p), c(q), c(v), c(w), *self.args)
        r = self.reaction(F, M, out, c(q), np.concatenate([a, dw]), dt)
        r.J_pose, r.J_vel, r.J_acc = Jp, Jv, np.diag([-self.m] * 3 + [-self.I] * 3)
        return r

    def reaction(self, F, M, out, q, acc, dt):
        info = dict(depth=out[0], attack=out[1], slip=out[2], grip_margin=abs(math.asin(max(-1, min(1, rotmat(q)[:, 1] @ self.args[0])))) - out[3],
                    cut_J=out[4] * dt, pack_J=out[6] * dt, glide_J=out[5] * dt, stored_J=0.0)
        return SoleReaction(F - self.m * (acc[:3] + G * Z), M - self.I * acc[3:], None, None, None, F, info)

    def commit(self):
        pass


def make(ski, snow, terrain, nodes=21, memory=True, **options):
    return EdgeLaw(ski, snow, terrain, min(nodes, 31), **options)
