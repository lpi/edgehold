"""Sketch ski for designing the controller: about a hundred times cheaper than a real core because skier and skis are solved together in compiled code.

It is a rigid ski on a soft spring bed. Eleven strips each lie on the arc that a carving ski would cut, radius `bend` x sidecut x cos(edge), and each strip
can push sideways by at most load x tan(edge + tilt) outward and load x tan(tilt at 0 deg) the other way. It has no beam, no depth law and no trench.
It exists to try ideas quickly. Every result that is reported comes from a core."""
import numpy as np
from numba import njit

from ...frames import G, Z
from ..guided import GAMMA
from .body import SCALE, W0, W1, Body, assemble, cross, rot, rotq

XS = np.linspace(-0.70, 0.70, 11)
V0 = 0.05


@njit(cache=True)
def ski_load(p, q, v, w, n, ski, xs, out):
    """ski: sidecut, mu, weight N, K N/m, C N s/m, tilt deg x3 (0, 15, 45, 63 -> rad), bend. out: 0:6 load, 6: attack weighted tail slip, 7: edge, 8: cut W, 9: glide W, 10: lateral N"""
    R = rot(q)
    xk, yk = R[:, 0], R[:, 1]
    out[:] = 0.0
    sth = min(max((n * yk).sum(), -0.999), 0.999)
    th = np.arcsin(sth)
    a = abs(th)
    xt = xk - (xk * n).sum() * n
    xt = xt / np.sqrt((xt * xt).sum())
    yt = cross(n, xt)
    delta = np.interp(a, np.array([0.0, 0.2618, 0.7854, 1.0996]), np.array([0.054, 0.157, 0.105, 0.054]))
    cap_out, cap_in = np.tan(min(a + delta, 1.35)), 0.054
    k0, c0 = ski[3] / len(xs), ski[4] / len(xs)
    Rc = ski[0] * ski[6] * max(np.cos(a), 0.25)
    drop = 0.034 * np.sqrt(sth * sth + 1e-4) - 0.034e-2
    side = np.tanh(th / 0.02)  # +1: the right edge is loaded
    hgt = (p * n).sum()
    edge_y = -0.034 * side
    tail = 0.0
    for j in range(len(xs)):
        x = xs[j]
        r = x * xk + edge_y * yk
        u = v + cross(w, r)
        d = -(hgt + x * (xk * n).sum()) + drop
        if d <= 0:
            continue
        N = k0 * d * min(1.5, max(0.0, 1 - (u * n).sum() / 0.3))
        b = -side * x / Rc  # the right edge carries the ski round to the right
        cb, sb = np.cos(b), np.sin(b)
        t, m = cb * xt + sb * yt, cb * yt - sb * xt
        vm, vt = (u * m).sum(), (u * t).sum()
        g = np.tanh(vm / V0)
        # moving left (vm > 0) is outward when the right edge is loaded
        wgt = 0.5 * (1 + np.tanh(th * (1 if g >= 0 else -1) / 0.02))
        lat = -N * g * (cap_in + (cap_out - cap_in) * wgt)
        fr = -N * ski[1] * np.tanh(vt / V0)
        f = N * n + lat * m + fr * t
        out[0:3] += f
        out[3:6] += cross(r, f)
        out[8] += max(0.0, -lat * vm)
        out[9] += -fr * vt
        if x < -0.25:
            out[6] += N * vm * side
            tail += N
    if tail > 0:
        out[6] /= tail
    out[7] = th
    out[2] -= ski[2]


@njit(cache=True)
def full(p, q, v, w, a, dw, u, P, c, n, ski, xs, info):
    res, J = assemble(p, q, v, w, a, dw, u, P, c)
    o, o1 = np.empty(11), np.empty(11)
    m = ski[2] / 9.81
    I = np.array([0.003, 0.32, 0.32])
    for i in range(2):
        k = 6 + 6 * i
        ski_load(p[1 + i], q[1 + i], v[1 + i], w[1 + i], n, ski, xs, o)
        info[i] = o
        info[i, 2] += ski[2]
        res[k:k + 6] -= o[:6]
        res[k:k + 3] += m * a[1 + i]
        R = rot(q[1 + i])
        Iw = R @ np.diag(I) @ R.T
        res[k + 3:k + 6] += Iw @ dw[1 + i]
        for j in range(3):
            J[k + j, k + j] += m
        J[k + 3:k + 6, k + 3:k + 6] += Iw
        eps = 1e-6
        for j in range(6):
            p1, q1, v1, w1 = p[1 + i].copy(), q[1 + i], v[1 + i].copy(), w[1 + i].copy()
            if j < 3:
                p1[j] += c * eps
                v1[j] += eps
            else:
                d = np.zeros(3)
                d[j - 3] = c * eps
                q1 = rotq(d, q1)
                w1[j - 3] += eps
            ski_load(p1, q1, v1, w1, n, ski, xs, o1)
            J[k:k + 6, k + j] -= (o1[:6] - o[:6]) / eps * c
    return res, J


@njit(cache=True)
def stage(q0, pb, thb, vb, wb, a, dw, c, u, P, n, ski, xs, scale, info):
    def_err = 1e9
    p, q, v, w = pb.copy(), q0.copy(), vb.copy(), wb.copy()

    def upd(a, dw, p, q, v, w):
        v[:] = vb + c * a
        w[:] = wb + c * dw
        p[:] = pb + c * v
        for i in range(3):
            q[i] = rotq(thb[i] + c * w[i], q0[i])

    upd(a, dw, p, q, v, w)
    res, J = full(p, q, v, w, a, dw, u, P, c, n, ski, xs, info)
    err = np.sqrt(((res / scale) ** 2).mean())
    rounds = 0
    for it in range(30):
        if err < 1e-4:
            break
        rounds += 1
        d = -np.linalg.solve(J, res)
        fac, e = 1.0, def_err
        for _ in range(8):
            a1, dw1 = a.copy(), dw.copy()
            for b in range(3):
                a1[b] += fac * d[6 * b:6 * b + 3]
                dw1[b] += fac * d[6 * b + 3:6 * b + 6]
            upd(a1, dw1, p, q, v, w)
            res1, J1 = full(p, q, v, w, a1, dw1, u, P, c, n, ski, xs, info)
            e = np.sqrt(((res1 / scale) ** 2).mean())
            if e < (1 - 0.1 * fac) * err:
                break
            fac *= 0.4
        a, dw, res, J, err = a1, dw1, res1, J1, e
    return p, q, v, w, a, dw, err, rounds


class FastBody(Body):
    def __init__(self, terrain, ski, snow, P, p, q, v, w, bend=0.95):
        super().__init__([], P, p, q, v, w)
        self.n = terrain.normal
        self.skip = np.array([ski.sidecut, snow.mu, ski.mass * G, 1.5e5, 0.0, 0.0, bend])
        self.info = np.zeros((2, 11))

    def step(self, dt, u):
        p0, v0, w0, a0, dw0 = self.p, self.v, self.w, self.a, self.dw
        c = GAMMA * dt / 2
        args = (u, self.P, self.n, self.skip, XS, SCALE, self.info)
        pg, _, vg, wg, a, dw, e1, r1 = stage(self.q, p0 + c * v0, c * w0, v0 + c * a0, w0 + c * dw0, a0, dw0, c, *args)
        thg = c * (w0 + wg)
        c = (1 - GAMMA) / (2 - GAMMA) * dt
        self.p, q, self.v, self.w, self.a, self.dw, e2, r2 = stage(self.q, W1 * pg - W0 * p0, W1 * thg, W1 * vg - W0 * v0, W1 * wg - W0 * w0, a, dw, c, *args)
        self.q = q / np.linalg.norm(q, axis=1, keepdims=True)
        self.t += dt
        self.work += dt * np.stack([self.info[:, 8], 0 * self.info[:, 8], self.info[:, 9]], 1)
        self.legs(u)
        self.rounds += r1 + r2
        self.worst = max(self.worst, e1, e2)
        self.fails += max(e1, e2) > 0.05
