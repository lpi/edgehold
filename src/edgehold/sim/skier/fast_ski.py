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
    """ski: sidecut, mu, weight N, K N/m, C N s/m, unused, bend, grip factor, height of the snow m, grip factor of the rear third. out: 0:6 load, 6: attack weighted tail slip, 7: edge, 8: cut W, 9: glide W, 10: lateral N"""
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
    cap_out, cap_in = np.tan(min(a + delta, 1.35)) * ski[7], 0.054
    k0, c0 = ski[3] / len(xs), ski[4] / len(xs)
    Rc = ski[0] * ski[6] * max(np.cos(a), 0.25)
    drop = 0.034 * np.sqrt(sth * sth + 1e-4) - 0.034e-2
    side = np.tanh(th / 0.02)  # +1: the right edge is loaded
    hgt = (p * n).sum() - ski[8]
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
        lat = -N * g * (cap_in + (cap_out - cap_in) * wgt) * (ski[9] if x < -0.25 else 1.0)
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
def full(p, q, v, w, a, dw, u, P, c, n, ski, xs, info, want):
    res, J = assemble(p, q, v, w, a, dw, u, P, c, want)
    o, o1 = np.empty(11), np.empty(11)
    m = ski[0, 2] / 9.81
    I = np.array([0.003, 0.32, 0.32])
    for i in range(2):
        k = 6 + 6 * i
        ski_load(p[1 + i], q[1 + i], v[1 + i], w[1 + i], n, ski[i], xs, o)
        info[i] = o
        info[i, 2] += ski[i, 2]
        res[k:k + 6] -= o[:6]
        res[k:k + 3] += m * a[1 + i]
        R = rot(q[1 + i])
        Iw = R @ np.diag(I) @ R.T
        res[k + 3:k + 6] += Iw @ dw[1 + i]
        if not want:
            continue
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
            ski_load(p1, q1, v1, w1, n, ski[i], xs, o1)
            J[k:k + 6, k + j] -= (o1[:6] - o[:6]) / eps * c
    return res, J


@njit(cache=True)
def stage(q0, pb, thb, vb, wb, a, dw, c, u, P, n, ski, xs, scale, info, Ji, have):
    """Newton with the inverse derivative Ji of an earlier stage as long as that converges; have = False asks for a new one at once."""
    p, q, v, w = pb.copy(), q0.copy(), vb.copy(), wb.copy()

    def upd(a, dw, p, q, v, w):
        v[:] = vb + c * a
        w[:] = wb + c * dw
        p[:] = pb + c * v
        for i in range(3):
            q[i] = rotq(thb[i] + c * w[i], q0[i])

    upd(a, dw, p, q, v, w)
    res, J = full(p, q, v, w, a, dw, u, P, c, n, ski, xs, info, not have)
    err = np.sqrt(((res / scale) ** 2).mean())
    fresh = not have
    if fresh:
        Ji = np.linalg.inv(J)
    rounds = 0
    for it in range(40):
        if err < 1e-4:
            break
        rounds += 1
        d = -Ji @ res
        fac, e = 1.0, 1e9
        a1, dw1, res1 = a, dw, res
        for _ in range(8 if fresh else 1):
            a1, dw1 = a.copy(), dw.copy()
            for b in range(3):
                a1[b] += fac * d[6 * b:6 * b + 3]
                dw1[b] += fac * d[6 * b + 3:6 * b + 6]
            upd(a1, dw1, p, q, v, w)
            res1, _ = full(p, q, v, w, a1, dw1, u, P, c, n, ski, xs, info, False)
            e = np.sqrt(((res1 / scale) ** 2).mean())
            if e < (1 - 0.1 * fac) * err:
                break
            fac *= 0.4
        if fresh or e < err:
            a, dw, res = a1, dw1, res1
            slow, err = e > 0.3 * err, e
        else:
            slow = True
        fresh = False
        if slow and err >= 1e-4:
            upd(a, dw, p, q, v, w)
            res, J = full(p, q, v, w, a, dw, u, P, c, n, ski, xs, info, True)
            Ji, fresh = np.linalg.inv(J), True
    return p, q, v, w, a, dw, err, rounds, Ji


class FastBody(Body):
    def __init__(self, terrain, ski, snow, P, p, q, v, w, bend=0.95, rough=0.0, seed=0, patch=None):
        """rough: 1 = grip that varies by 25 % and snow height by 1.5 mm, each ski on its own, over about 30 ms. A real core flickers like that; gains found on smooth springs fail there.
        patch = (start s, length s, grip factor): the rear third of both skis loses grip, so the tails go."""
        super().__init__([], P, p, q, v, w)
        self.n = terrain.normal
        self.skip = np.array([ski.sidecut, snow.mu, ski.mass * G, 1.5e5, 0.0, 0.0, bend, 1.0, 0.0, 1.0]) * np.ones((2, 1))
        self.patch = patch
        self.rough, self.rng, self.flick = rough, np.random.default_rng([seed, 5]), np.zeros((2, 2))
        self.info, self.Ji, self.have = np.zeros((2, 11)), np.eye(18), False

    def step(self, dt, u):
        p0, v0, w0, a0, dw0 = self.p, self.v, self.w, self.a, self.dw
        if self.rough:
            k = dt / 0.03
            self.flick += -k * self.flick + np.sqrt(2 * k) * self.rng.standard_normal((2, 2))
            self.skip[:, 7] = np.clip(1 + 0.25 * self.rough * self.flick[:, 0], 0.4, 1.6)
            self.skip[:, 8] = 0.0015 * self.rough * self.flick[:, 1]
        if self.patch:
            on = self.patch[0] <= self.t < self.patch[0] + self.patch[1]
            self.skip[:, 9] = self.patch[2] if on else 1.0
        c = GAMMA * dt / 2
        args = (u, self.P, self.n, self.skip, XS, SCALE, self.info)
        pg, _, vg, wg, a, dw, e1, r1, self.Ji = stage(self.q, p0 + c * v0, c * w0, v0 + c * a0, w0 + c * dw0, a0, dw0, c, *args, self.Ji, self.have)
        self.have = True  # both stages use the same c, so one derivative serves until it no longer helps
        thg = c * (w0 + wg)
        c = (1 - GAMMA) / (2 - GAMMA) * dt
        self.p, q, self.v, self.w, self.a, self.dw, e2, r2, self.Ji = stage(self.q, W1 * pg - W0 * p0, W1 * thg, W1 * vg - W0 * v0, W1 * wg - W0 * w0, a, dw, c, *args, self.Ji, True)
        self.q = q / np.linalg.norm(q, axis=1, keepdims=True)
        self.t += dt
        self.work += dt * np.stack([self.info[:, 8], 0 * self.info[:, 8], self.info[:, 9]], 1)
        self.legs(u)
        self.rounds += r1 + r2
        self.worst = max(self.worst, e1, e2)
        self.fails += max(e1, e2) > 0.05
