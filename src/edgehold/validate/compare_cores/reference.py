"""My own reference for the two cores: a static, massless ski in steady motion on the plastic snow of SPEC.md 4.2 to 4.4. Written from the SPEC alone; it shares
no code with either core, with validation/law.py or with earlier trials.

How it differs from a time-stepping core. In steady motion every snow point runs through the ski along a circle about the turn centre (or a straight line), so
the trench under a strip is the deepest mark of all strips ahead of it at the same distance from that centre. That turns "march until steady" into ONE set of
equations: beam + sole + rigid motion, solved by Newton with a derivative taken numerically. Nothing depends on a time step.
Snow is stored as columns `dy` wide (default 0.01 mm), so the pressure formulas are used pointwise, not as closed-form integrals.

Coordinates here: x along the heading of the sole in the snow plane, y to its left, z = n. The sole origin is at (0, 0, height)."""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from numba import njit
from scipy.linalg import lu_factor, lu_solve

DZ, ND = 5e-5, 800  # depth step of the wall memory, m, and how many
FAR = 1e9  # "no wall here yet"
JOIN = {"max": 0, "sum": 1, "scale": 2}


@dataclass(frozen=True)
class Law:
    """Switches that are not in api.Snow. K_scale is used to approach hard unloading in steps; a planted error is a deliberate fault for the harness tests."""
    memory: bool = True
    wall: bool = True
    friction: bool = True
    K_scale: float = 1.0
    wall_sign: float = 1.0
    v0: float = 0.05
    wall_by_depth: bool = True  # SPEC 2.3. False: one stored wall point for all depths, as in SPEC 2.2
    path: bool = True  # SPEC 2.3. False: the force sees the trench as it was at the start of the step


@njit(cache=True, error_model="numpy")
def _strength(a, vc, P):
    S0 = P[1]
    if vc <= 0 or a <= 1e-9:
        return S0
    d = _tilt(a, P)
    R = P[2] * (1 + np.pi / 2 - a) * vc ** P[3] / (1 + np.tan(d) / np.tan(a))
    if P[7] == 1:
        return S0 + R
    if P[7] == 2:
        return max(S0, R * S0 / 86e3)
    return max(S0, R)


@njit(cache=True, error_model="numpy")
def _tilt(a, P):
    n = int(P[8])
    return max(np.interp(a, P[9:9 + n], P[9 + n:9 + 2 * n]), np.arctan(P[5]))


def _pack(snow, law):
    t = np.radians(np.array(snow.tilt_deg, float))
    K = max(snow.Ku, 10 * snow.H) * law.K_scale
    return np.r_[snow.H, snow.S0, snow.S90, snow.rate_exp, K, snow.mu if law.friction else 0.0, law.v0, JOIN[snow.join], len(t), t[:, 0], t[:, 1] if law.friction else 0 * t[:, 1]]


@njit(cache=True, error_model="numpy")
def _axes(pitch, edge):
    """Sole axes for heading along x: pitch about the horizontal axis (+ = tip down), then roll so that n . y_K = sin(edge) exactly."""
    cp, sp = np.cos(pitch), np.sin(pitch)
    sr = np.sin(edge) / cp
    cr = np.sqrt(1 - sr * sr)
    return np.array([[cp, 0.0, -sp], [sp * sr, cr, cp * sr], [sp * cr, -sr, cp * cr]])


@njit(cache=True, error_model="numpy")
def _inside(f0, f1, lo, hi):
    """Part of lo..hi (shares of the step) in which a quantity going evenly from f0 to f1 is not negative."""
    if f0 < 0 and f1 < 0:
        return 1.0, 0.0
    if f0 < 0:
        lo = max(lo, f0 / (f0 - f1))
    elif f1 < 0:
        hi = min(hi, f0 / (f0 - f1))
    return lo, hi


@njit(cache=True, error_model="numpy")
def _deepest(Y, g, h):
    """Deepest the base was at outward coordinate Y while its two ends went straight from g to h; g, h = edge coordinate, edge depth, far coordinate, far depth."""
    lo, hi = _inside(Y - g[0], Y - h[0], 0.0, 1.0)
    lo, hi = _inside(g[2] - Y, h[2] - Y, lo, hi)
    if hi < lo:
        return 0.0
    best = 0.0
    for f in (lo, hi):
        y0, e0, y1, e1 = g[0] + f * (h[0] - g[0]), g[1] + f * (h[1] - g[1]), g[2] + f * (h[2] - g[2]), g[3] + f * (h[3] - g[3])
        best = max(best, e0 + (e1 - e0) * (Y - y0) / (y1 - y0))
    return best


@njit(cache=True, error_model="numpy")
def _innermost(Z, g, h):
    """Furthest inward the side of the ski was at depth Z on the same way; g[4], h[4]: how far the side goes outward per metre upward (negative), g[5], h[5]: its height."""
    lo, hi = _inside(g[1] - Z, h[1] - Z, 0.0, 1.0)
    lo, hi = _inside(Z - g[1] + g[5], Z - h[1] + h[5], lo, hi)
    if hi < lo:
        return FAR
    best = FAR
    for f in (lo, hi):
        best = min(best, g[0] + f * (h[0] - g[0]) + (g[1] + f * (h[1] - g[1]) - Z) * (g[4] + f * (h[4] - g[4])))
    return best


@njit(cache=True, error_model="numpy")
def _strip(A, X, w, wp, tau, taup, b, bp, rest, restp, height, side, u0, om, old, rdt, eta_dir, z, top, dy, q0, wall, deep, store, P, sw, o):
    """Force of the snow per metre on one strip (snow frame, heading along x).
    u0, om: velocity of the sole origin and yaw rate; old, rdt: edge point one step ago seen from the sole, and 1/step (0 in steady motion), for the speed of
    bending and pitching. eta_dir: unit vector of growing left coordinate of
    the snow columns z, or zeros: then the direction square to the strip's own motion is used. q0: left coordinate of the loaded edge, or nan: distance from the
    circle of the sole origin. wall = [stored outward coordinate, stored depth, 1 if there is one, side; then where the last strip at this place was: ends of its base, slope and
    height of its side, 1 if there was one, side]. deep: furthest inward coordinate of the side per depth. store: write what this strip leaves behind.
    o = fx, fy, fz, torque about the centre line, moments about the sole origin (3), depth, v_c, edge angle, wetted width, wall force, base force, v_out, x_e, y_e, q (left)"""
    H, S0, K, mu, V0 = P[0], P[1], P[4], P[5], P[6]
    memory, wall_on, wall_sign = sw[0], sw[1], sw[2]
    o[:] = 0.0
    xK, yK, zK = A[0], A[1], A[2]
    ct, st = np.cos(tau), np.sin(tau)
    c0 = yK * ct + zK * st
    s = 1.0 if c0[2] >= 0 else -1.0
    rc = X * xK + (w + rest) * zK
    rc[2] += height
    re = rc - s * b * c0
    e = -re[2]
    o[7], o[14], o[15] = e, re[0], re[1]
    wet = min(1.0, max(0.0, e) / max(abs(c0[2]), 1e-12) / (2 * b))
    kap = min(1.0, 4 * (1 - wet))
    t = xK + (wp + restp) * zK - s * kap * (bp * c0 + b * taup * (-yK * st + zK * ct))
    metres = np.sqrt((t * t).sum())  # of loaded edge per metre of axis
    t = t / metres
    c = c0 - (c0 * t).sum() * t
    c = c / np.sqrt((c * c).sum())
    sina = min(1.0, abs(c[2]))
    a = np.arcsin(sina)
    cosa = np.cos(a)
    o[9] = a
    ux, uy = u0[0] - om * re[1], u0[1] + om * re[0]
    den = np.sqrt(ux * ux + uy * uy)
    eta = np.array([-uy / den, ux / den, 0.0])
    if np.isnan(q0):  # distance from the circle (or line) that the sole origin follows
        V = np.sqrt(u0[0] ** 2 + u0[1] ** 2)
        q = s * (2 * (re[1] * u0[0] - re[0] * u0[1]) - om * (re[0] ** 2 + re[1] ** 2)) / (V + den)
    else:
        eta = eta_dir
        q = s * (q0 + re[0] * eta[0] + re[1] * eta[1])
    o[16] = s * q
    nb = np.array([t[1] * c[2] - t[2] * c[1], t[2] * c[0] - t[0] * c[2], t[0] * c[1] - t[1] * c[0]])
    nw = s * c
    W = 2 * b
    across = nw[0] * eta[0] * s + nw[1] * eta[1] * s  # growth of q per metre along the base away from the edge
    now = np.array([q, e, q + W * across, e - W * sina, s * (nb[0] * eta[0] + nb[1] * eta[1]) / nb[2], side * nb[2]])
    was = wall[4:10].copy() if sw[4] > 0 and wall[10] > 0 and wall[11] == s else now
    if store:
        wall[4:10] = now
        wall[10], wall[11] = 1.0, s
        if memory > 0 and across > 1e-3 and max(e, was[1]) > 0:  # what was passed on the way and is not under the strip now
            for j in range(max(0, int(np.floor(min(q, was[0]) / dy)) + top), min(len(z), int(np.floor(max(now[2], was[2]) / dy)) + top + 1)):
                z[j] = max(z[j], _deepest((j - top + 0.5) * dy, was, now))
            for j in range(max(0, int(min(e - now[5], was[1] - was[5]) / DZ)), min(len(deep), int(max(e, was[1]) / DZ) + 1)):
                deep[j] = min(deep[j], _innermost((j + 0.5) * DZ, was, now))
    if e <= 0:
        if store:
            wall[2] = 0.0
        return
    h = np.sqrt(t[0] ** 2 + t[1] ** 2)
    u = np.array([ux + (re[0] - old[0]) * rdt, uy + (re[1] - old[1]) * rdt, (re[2] - old[2]) * rdt])
    vout, vsink = -s * (u[0] * t[1] - u[1] * t[0]) / h, -u[2]  # m = -s (n x t) / |n x t|
    vc = max(0.0, vout + min(0.0, vsink / np.tan(a))) if a > 1e-4 else 0.0
    o[8], o[13] = vc, vout
    S = _strength(a, vc, P)
    if across < 1e-3:
        return
    F = M = 0.0
    wl = W if sina * W <= e else e / sina
    q1 = q + wl * across
    j0, j1 = int(np.floor(q / dy)) + top, int(np.floor(q1 / dy)) + top
    if j0 < 0 or j1 >= len(z):
        o[0] = np.nan
        return
    for j in range(j0, j1 + 1):
        l, r = max(q, (j - top) * dy), min(q1, (j - top + 1) * dy)
        if r <= l:
            continue
        x = ((l + r) / 2 - q) / across
        d = e - x * sina
        if d <= 0:
            continue
        zm = max(z[j], _deepest((l + r) / 2, was, now)) if memory > 0 else 0.0
        if d >= zm - 1e-11:
            p = min(H * d, S)
            if store:
                z[j] = max(z[j], d)
        else:
            p = max(0.0, min(H * zm, S0) - K * (zm - d))
        F += p * (r - l) / across
        M += p * (r - l) / across * x
    yc = M / F if F > 0 else 0.0
    Fw = rw = 0.0
    if wall_on > 0:
        cn = nb[2]  # height gained per metre up the side of the ski
        l = side if cn * side <= e else e / cn
        zt = e - l * cn  # depth at the upper end of the wetted side
        zb = max(zt, min(S0 / H, e))
        Fw = S0 * (e - zb) / cn
        mw = Fw * (e - zb) / 2 / cn
        if zb > zt:
            Fw += H * (zb ** 2 - zt ** 2) / 2 / cn
            mw += H * (e * (zb ** 2 - zt ** 2) / 2 - (zb ** 3 - zt ** 3) / 3) / cn ** 2
        rw = mw / Fw if Fw > 0 else 0.0
        e2, outer = e - W * sina, 0.0  # far edge buried too: the outer sidewall pushes back
        if e2 > 0:
            zt = max(0.0, e2 - side * cn)
            zb = max(zt, min(S0 / H, e2))
            outer = (S0 * (e2 - zb) + H * (zb ** 2 - zt ** 2) / 2) / cn
        if memory > 0 and sw[3] > 0:  # the side of the ski against the furthest it has been at each depth
            Fw = mw = 0.0
            lo, hi = e - l * cn, e
            for j in range(int(lo / DZ), min(len(deep) - 1, int(hi / DZ)) + 1):
                z0, z1 = max(lo, j * DZ), min(hi, (j + 1) * DZ)
                if z1 <= z0:
                    continue
                zz, zc = (z0 + z1) / 2, (j + 0.5) * DZ
                gap = (q + (e - zc) * now[4] - min(deep[j], _innermost(zc, was, now))) * across
                pr = min(H * zz, S0)
                if gap > 1e-11:
                    pr = max(0.0, pr - K * gap)
                Fw += pr * (z1 - z0) / cn
                mw += pr * (z1 - z0) / cn * (e - zz) / cn
            rw = mw / Fw if Fw > 0 else 0.0
            Fw = max(0.0, Fw - outer)
        elif memory <= 0:
            Fw -= outer
            Fw *= np.tanh(max(0.0, -(u * nw).sum()) / V0)
        elif wall[2] > 0 and wall[3] == s:
            Fw -= outer
            gap = (q - wall[0]) * cosa - (e - wall[1]) * sina
            if gap <= 0:
                if store:
                    wall[0], wall[1] = q, e
            else:
                Fw = max(0.0, Fw - K * l * gap)
        else:
            Fw -= outer
            if store:
                wall[0], wall[1], wall[2], wall[3] = q, e, 1.0, s
    vt = (u * nw).sum()
    T = F * (mu * np.tanh(vt / V0) + (np.tan(_tilt(a, P)) - mu) * np.tanh(min(vc, max(0.0, vt)) / V0))
    fb = F * nb - T * nw - mu * F * np.tanh((u * t).sum() / V0) * t
    fw = wall_sign * Fw * nw
    o[0], o[1], o[2] = fb[0] + fw[0], fb[1] + fw[1], fb[2] + fw[2]
    for f, r in ((fb, re + yc * nw), (fw, re + rw * nb)):
        d = r - rc
        o[3] += (d[1] * f[2] - d[2] * f[1]) * xK[0] + (d[2] * f[0] - d[0] * f[2]) * xK[1] + (d[0] * f[1] - d[1] * f[0]) * xK[2]
        gz = r[2] - height
        o[4] += r[1] * f[2] - gz * f[1]
        o[5] += gz * f[0] - r[0] * f[2]
        o[6] += r[0] * f[1] - r[1] * f[0]
    for j in range(7):
        o[j] *= metres
    o[10], o[11], o[12] = wl, Fw, F


@njit(cache=True, error_model="numpy")
def _snow(X, w, wp, tau, taup, b, bp, rest, restp, side, rig, edge, V, P, sw, z, dy, work, out):
    """All strips of a ski in steady motion, front to back, in the trench they make themselves. rig = height, pitch, drift angle, yaw rate."""
    A = _axes(rig[1], edge)
    u0 = np.array([V * np.cos(rig[2]), V * np.sin(rig[2])])
    no, wall, deep, top = np.zeros(3), np.zeros(12), np.full(ND, FAR), len(z) // 2
    lo, hi = len(z), 0
    for i in range(len(X) - 1, -1, -1):
        o = out[i]
        _strip(A, X[i], w[i], wp[i], tau[i], taup[i], b[i], bp[i], rest[i], restp[i], rig[0], side, u0, rig[3], no, 0.0, no, z, top, dy, np.nan, wall, deep, True, P, sw, o)
        if o[10] > 0:
            q = o[16] * (1.0 if edge >= 0 else -1.0)  # twist never turns a strip onto the other edge unless the ski is nearly flat
            lo, hi = min(lo, int(q / dy) + top - 2), max(hi, int((q + o[10]) / dy) + top + 2)
    work[0] = 0.0
    lo, hi = max(0, lo), min(len(z) - 1, hi)
    for j in range(lo, hi + 1):  # work of compacting the snow that the ski leaves behind, J per metre of track
        d = z[j]
        work[0] += dy * (P[0] * d * d / 2 if P[0] * d < P[1] else P[1] * (d - P[1] / P[0] / 2))
        z[j] = 0.0


@njit(cache=True, error_model="numpy")
def _snow_rows(U, nr, carve, x, h, tr, b, bp, rest, restp, side, rig, edge, V, P, sw, z, dy, out):
    """Snow part of the residual, same rows as Steady.residual."""
    N = len(x)
    w, wp, tau = U[0:3 * N:3], U[1:3 * N:3], U[2:3 * N:3]
    taup = np.empty(N)
    taup[0], taup[-1] = (tau[1] - tau[0]) / h, (tau[-1] - tau[-2]) / h
    taup[1:-1] = (tau[2:] - tau[:-2]) / (2 * h)
    _snow(x, w, wp, tau, taup, b, bp, rest, restp, side, rig, edge, V, P, sw, z, dy, np.zeros(1), out)
    r = np.zeros(3 * N + 3 + nr)
    cp, sp = np.cos(rig[1]), np.sin(rig[1])
    sr = np.sin(edge) / cp
    cr = np.sqrt(1 - sr * sr)
    yK, zK = (sp * sr, cr, cp * sr), (sp * cr, -sr, cp * cr)
    f = np.zeros(7)
    for i in range(N):
        for k in range(7):
            f[k] += out[i, k] * tr[i]
        r[3 * i] = -(out[i, 0] * zK[0] + out[i, 1] * zK[1] + out[i, 2] * zK[2]) * tr[i]
        r[3 * i + 2] = -out[i, 3] * tr[i]
    if carve:
        r[3 * N + 3] = f[0] * zK[0] + f[1] * zK[1] + f[2] * zK[2]
        r[3 * N + 4] = f[4] * yK[0] + f[5] * yK[1] + f[6] * yK[2]
        r[3 * N + 5] = f[0] * yK[0] + f[1] * yK[1] + f[2] * yK[2]
        r[3 * N + 6] = f[4] * zK[0] + f[5] * zK[1] + f[6] * zK[2]
    else:
        r[3 * N + 3] = f[2]
        if nr > 1:
            r[3 * N + 4] = f[5]
    return r


@njit(cache=True, error_model="numpy")
def _snow_jacobian(J, U, nr, carve, x, h, tr, b, bp, rest, restp, side, rig, edge, V, P, sw, z, dy):
    m, out = 3 * len(x), np.zeros((len(x), 17))
    r0 = _snow_rows(U, nr, carve, x, h, tr, b, bp, rest, restp, side, rig, edge, V, P, sw, z, dy, out)
    for k in range(m + nr):
        if k < m:
            st = 1e-9 if k % 3 == 0 else 1e-8
            U1 = U.copy()
            U1[k] += st
            r1 = _snow_rows(U1, nr, carve, x, h, tr, b, bp, rest, restp, side, rig, edge, V, P, sw, z, dy, out)
            J[:, k] += (r1 - r0) / st
        else:
            j = k - m
            st = (1e-9, 1e-8, 1e-9, 1e-7)[j]
            g = rig.copy()
            g[j] += st
            r1 = _snow_rows(U, nr, carve, x, h, tr, b, bp, rest, restp, side, g, edge, V, P, sw, z, dy, out)
            J[:, m + 3 + j] += (r1 - r0) / st * (0.01 if j == 2 else 1.0)


class Beam:
    """Cubic (Hermite) bending elements with the exact mean stiffness of 5 Gauss points, linear twist elements, massless."""

    def __init__(self, ski, nodes):
        self.ski, self.N = ski, nodes
        self.x = x = np.linspace(ski.tail, ski.tip, nodes)
        self.h = h = x[1] - x[0]
        N = nodes
        K = np.zeros((3 * N, 3 * N))
        g, gw = np.polynomial.legendre.leggauss(5)
        for i in range(N - 1):
            xi = (g + 1) / 2
            B = np.stack([(12 * xi - 6) / h**2, (6 * xi - 4) / h, (6 - 12 * xi) / h**2, (6 * xi - 2) / h])
            EI = ski.EI(x[i] + xi * h)
            k = (B * (EI * gw * h / 2)) @ B.T
            d = [3 * i, 3 * i + 1, 3 * i + 3, 3 * i + 4]
            K[np.ix_(d, d)] += k
            GJ = ski.GJ_over_EI * (EI * gw).sum() / 2
            d = [3 * i + 2, 3 * i + 5]
            K[np.ix_(d, d)] += GJ / h * np.array([[1, -1], [-1, 1]])
        self.K = K
        # sole: even force and linearly varying force over the sole length, by fine quadrature of the shape functions
        self.C = np.zeros((3, 3 * N))
        L = ski.sole / 2
        for i in range(N - 1):
            a, b = max(x[i], -L), min(x[i + 1], L)
            if b <= a:
                continue
            s = a + (g + 1) / 2 * (b - a)
            wq = gw * (b - a) / 2
            xi = (s - x[i]) / h
            Sh = np.stack([1 - 3 * xi**2 + 2 * xi**3, h * (xi - 2 * xi**2 + xi**3), 3 * xi**2 - 2 * xi**3, h * (xi**3 - xi**2)])
            d = [3 * i, 3 * i + 1, 3 * i + 3, 3 * i + 4]
            self.C[0, d] += Sh @ wq / ski.sole
            self.C[1, d] += Sh @ (wq * s) / (ski.sole**3 / 12)
        i = min(int((0 - x[0]) / h), N - 2)
        f = (0 - x[i]) / h
        self.C[2, 3 * i + 2], self.C[2, 3 * i + 5] = 1 - f, f  # twist zero at x = 0
        self.tr = np.r_[0.5, np.ones(N - 2), 0.5] * h
        self.b, self.bp = ski.half_width(x), x / ski.sidecut
        e = 1e-6
        self.rest, self.restp = ski.rest_height(x), (ski.rest_height(x + e) - ski.rest_height(x - e)) / (2 * e)


@njit(cache=True, error_model="numpy")
def _shape(U, el, Nw, Nd, Nt, Ng, q):
    """Beam unknowns to strip values: w, slope, twist, twist rate."""
    for j in range(len(el)):
        k = 3 * el[j]
        q[j, 0] = Nw[j, 0] * U[k] + Nw[j, 1] * U[k + 1] + Nw[j, 2] * U[k + 3] + Nw[j, 3] * U[k + 4]
        q[j, 1] = Nd[j, 0] * U[k] + Nd[j, 1] * U[k + 1] + Nd[j, 2] * U[k + 3] + Nd[j, 3] * U[k + 4]
        q[j, 2] = Nt[j, 0] * U[k + 2] + Nt[j, 1] * U[k + 5]
        q[j, 3] = Ng[j, 0] * U[k + 2] + Ng[j, 1] * U[k + 5]


@njit(cache=True, error_model="numpy")
def _march_out(q, rig, base, old, rdt, dt, edge, V, geo, side, sta, Z, Wl, Dp, n, dy, store, P, sw, out):
    """Forces on all strips at the end of one step. q: strip values. rig: height, pitch, 100 x drift, yaw rate. base: x, y, heading at the start of the step."""
    height, pitch, drift, om = rig[0], rig[1], rig[2] * 0.01, rig[3]
    A = _axes(pitch, edge)
    psi = base[2] + om * dt
    mid = base[2] + om * dt / 2 + drift
    px, py = base[0] + dt * V * np.cos(mid), base[1] + dt * V * np.sin(mid)
    cp, sp = np.cos(psi), np.sin(psi)
    u0 = np.array([V * np.cos(drift), V * np.sin(drift)])
    M = len(Z)
    for i in range(len(q)):
        k = (n + i) % M
        ex, ey = sta[k, 2], sta[k, 3]
        eta = np.array([cp * ex + sp * ey, -sp * ex + cp * ey, 0.0])
        q0 = (px - sta[k, 0]) * ex + (py - sta[k, 1]) * ey
        _strip(A, geo[i, 0], q[i, 0], q[i, 1], q[i, 2], q[i, 3], geo[i, 1], geo[i, 2], geo[i, 3], geo[i, 4], height, side, u0, om, old[i], rdt, eta, Z[k], Z.shape[1] // 2, dy, q0, Wl[k], Dp[k], store,
               P, sw, out[i])
    return A, px, py, psi


@njit(cache=True, error_model="numpy")
def _rigid(f, A, g):
    """Snow resultant f (force, -, moment) to: force along z_K, moment about y_K, force along y_K, moment about z_K."""
    y, z = A[1], A[2]
    g[0] = f[0] * z[0] + f[1] * z[1] + f[2] * z[2]
    g[1] = f[4] * y[0] + f[5] * y[1] + f[6] * y[2]
    g[2] = f[0] * y[0] + f[1] * y[1] + f[2] * y[2]
    g[3] = f[4] * z[0] + f[5] * z[1] + f[6] * z[2]


@njit(cache=True, error_model="numpy")
def _march_res(U, out, A, K, C, tr, el, Nw, Nt, load, cop, side_load):
    m = len(K)
    r = np.zeros(m + 7)
    r[:m] = K @ U[:m]
    for q in range(3):
        r[:m] += C[q] * U[m + q] * 1000.0
        r[m + q] = 1e6 * (C[q] * U[:m]).sum()
    f, g = np.zeros(7), np.zeros(4)
    for i in range(len(el)):
        o, k = out[i], 3 * el[i]
        fz, tq = (o[0] * A[2, 0] + o[1] * A[2, 1] + o[2] * A[2, 2]) * tr, o[3] * tr
        r[k] -= Nw[i, 0] * fz
        r[k + 1] -= Nw[i, 1] * fz
        r[k + 3] -= Nw[i, 2] * fz
        r[k + 4] -= Nw[i, 3] * fz
        r[k + 2] -= Nt[i, 0] * tq
        r[k + 5] -= Nt[i, 1] * tq
        for a in range(7):
            f[a] += o[a] * tr
    _rigid(f, A, g)
    r[m + 3:] = g
    r[m + 3] -= load
    r[m + 4] += cop * load
    r[m + 5] += side_load * load
    if side_load > 1e6:  # straight glide at fixed pitch and heading: only the height is free
        for a in range(4, 7):
            r[m + a] = 1e4 * U[m + a]
    return r


@njit(cache=True, error_model="numpy")
def _newton(U, args, P, sw, K, C, tr, shp, load, cop, side_load, tol, out, o1):
    """Newton with step halving for one marching step. Snow derivatives by differences: with the past fixed, a strip only feels its own four values and the sole."""
    el, Nw, Nd, Nt, Ng = shp
    m, n = len(K), len(el)
    q = np.zeros((n, 4))
    _shape(U, el, Nw, Nd, Nt, Ng, q)
    A, _, _, _ = _march_out(q, U[m + 3:], *args, P, sw, out)
    r = _march_res(U, out, A, K, C, tr, el, Nw, Nt, load, cop, side_load)
    nr = np.sqrt((r * r).sum())
    if not np.isfinite(nr):
        return U, 1e300, 0
    its = 0
    g, col, val = np.zeros(4), np.zeros(4, np.int64), np.zeros(4)
    while nr > tol and its < 60:
        its += 1
        J = np.zeros((m + 7, m + 7))
        J[:m, :m] = K
        for a in range(3):
            J[:m, m + a] = C[a] * 1000.0
            J[m + a, :m] = 1e6 * C[a]
        for var in range(4):
            st = (1e-9, 1e-8, 1e-8, 1e-7)[var]
            q[:, var] += st
            _march_out(q, U[m + 3:], *args, P, sw, o1)
            q[:, var] -= st
            for i in range(n):
                k = 3 * el[i]
                nc = 4 if var < 2 else 2
                if var < 2:
                    N = Nw if var == 0 else Nd
                    col[0], col[1], col[2], col[3] = k, k + 1, k + 3, k + 4
                    val[0], val[1], val[2], val[3] = N[i, 0], N[i, 1], N[i, 2], N[i, 3]
                else:
                    N = Nt if var == 2 else Ng
                    col[0], col[1], val[0], val[1] = k + 2, k + 5, N[i, 0], N[i, 1]
                d = (o1[i, :7] - out[i, :7]) / st * tr
                fz, tq = d[0] * A[2, 0] + d[1] * A[2, 1] + d[2] * A[2, 2], d[3]
                _rigid(d, A, g)
                for c in range(nc):
                    v = val[c]
                    J[k, col[c]] -= Nw[i, 0] * fz * v
                    J[k + 1, col[c]] -= Nw[i, 1] * fz * v
                    J[k + 3, col[c]] -= Nw[i, 2] * fz * v
                    J[k + 4, col[c]] -= Nw[i, 3] * fz * v
                    J[k + 2, col[c]] -= Nt[i, 0] * tq * v
                    J[k + 5, col[c]] -= Nt[i, 1] * tq * v
                    for a in range(1 if side_load > 1e6 else 4):
                        J[m + 3 + a, col[c]] += g[a] * v
        for a in range(4):
            st = (1e-9, 1e-8, 1e-7, 1e-7)[a]
            U1 = U.copy()
            U1[m + 3 + a] += st
            A1, _, _, _ = _march_out(q, U1[m + 3:], *args, P, sw, o1)
            J[:, m + 3 + a] = (_march_res(U1, o1, A1, K, C, tr, el, Nw, Nt, load, cop, side_load) - r) / st
        d = np.linalg.solve(J, -r)
        big = abs(d[m + 3])
        for i in range(0, m, 3):
            big = max(big, abs(d[i]))
        f = min(1.0, 3e-3 / max(big, 1e-30))
        f = min(f, 1.0 / max(abs(d[m + 5]), 1e-30), 0.5 / max(abs(d[m + 6]), 1e-30))
        best, bU = 1e300, U
        for ls in range(14):
            U1 = U + f * d
            _shape(U1, el, Nw, Nd, Nt, Ng, q)
            A1, _, _, _ = _march_out(q, U1[m + 3:], *args, P, sw, o1)
            r1 = _march_res(U1, o1, A1, K, C, tr, el, Nw, Nt, load, cop, side_load)
            n1 = np.sqrt((r1 * r1).sum())
            if n1 < best:
                best, bU = n1, U1
            if n1 < (1 - 1e-3 * f) * nr:
                break
            f *= 0.5
        if not best < 1e299:
            return U, nr, its
        U = bU
        _shape(U, el, Nw, Nd, Nt, Ng, q)
        A, _, _, _ = _march_out(q, U[m + 3:], *args, P, sw, out)
        r = _march_res(U, out, A, K, C, tr, el, Nw, Nt, load, cop, side_load)
        nr = np.sqrt((r * r).sum())
    return U, nr, its


@njit(cache=True, error_model="numpy")
def _march(U, base, old, steps, n0, dt, edge, V, loads, cop, side_load, K, C, tr, shp, geo, side, sta, Z, Wl, Dp, dy, P, sw, tol, log):
    """March `steps` steps of one strip spacing each. Returns the unknowns, strip results and the number of steps whose equations were not met;
    gives up after 25 of them."""
    el, Nw, Nd, Nt, Ng = shp
    n, m, M, bad = len(el), len(K), len(Z), 0
    out, o1, q = np.zeros((n, 17)), np.zeros((n, 17)), np.zeros((n, 4))
    for step in range(steps):
        now = n0 + step
        first = now == 0
        for i in range(0 if first else n - 1, n):  # new snow under the tip: its origin is where the tip is about to be
            k = (now + i) % M
            psi = base[2] + U[m + 6] * dt
            lx, ly = geo[i, 0], -(1.0 if edge >= 0 else -1.0) * geo[i, 1] * np.cos(edge)
            sta[k, 0] = base[0] + V * dt * np.cos(psi) + lx * np.cos(psi) - ly * np.sin(psi)
            sta[k, 1] = base[1] + V * dt * np.sin(psi) + lx * np.sin(psi) + ly * np.cos(psi)
            d = psi + (U[m + 6] * lx + V * U[m + 5] * 0.01) / V
            sta[k, 2], sta[k, 3] = -np.sin(d), np.cos(d)
            Z[k] = 0.0
            Wl[k] = 0.0
            Dp[k] = FAR
        rdt = 0.0 if first else 1 / dt
        load = loads[step]
        args = (base, old, rdt, dt, edge, V, geo, side, sta, Z, Wl, Dp, now, dy, False)
        start = U.copy()
        nr, its = 1e300, 0
        for attempt in range(4):  # second to fourth try: blur the friction, more each time, then sharpen it in steps
            U = start.copy()
            for level in range(2 * attempt, -1, -1):
                Pv = P.copy()
                Pv[6] *= 2.0 ** level
                U, nr, k = _newton(U, args, Pv, sw, K, C, tr, shp, load, cop, side_load, tol, out, o1)
                its += k
            if nr <= max(tol, 1e-3 * load):
                break
        if not nr <= max(tol, 1e-3 * load):
            bad += 1
            if bad > 25:  # no steady motion here: the ski runs away
                break
            if not nr < 1e299:
                U = start.copy()
        _shape(U, el, Nw, Nd, Nt, Ng, q)
        A, px, py, psi = _march_out(q, U[m + 3:], base, old, rdt, dt, edge, V, geo, side, sta, Z, Wl, Dp, now, dy, True, P, sw, out)
        for i in range(n):
            old[i, 0], old[i, 1], old[i, 2] = out[i, 14], out[i, 15], -out[i, 7]
        base[0], base[1], base[2] = px, py, psi
        i = 0
        while geo[i + 1, 0] < 0:
            i += 1
        fr = -geo[i, 0] / (geo[i + 1, 0] - geo[i, 0])
        log[step, 0], log[step, 1], log[step, 2], log[step, 3] = nr, U[m + 5] * 0.01, U[m + 6], its
        log[step, 4], log[step, 5], log[step, 6] = U[m + 3], U[m + 4], out[i, 7] * (1 - fr) + out[i + 1, 7] * fr
        for i in range(n):
            log[step, 7] += tr * out[i, 11] * abs(np.sin(out[i, 9]))
    return U, out, bad


class March:
    """The same massless ski, marched one strip spacing at a time through snow that remembers. Steady motion is reached, not assumed, so this also shows whether the
    start matters. sub: snow strips per beam element, at the middle of equal parts, so the snow can be resolved finer than the beam. lean (rad): the load is
    tilted outward from the base normal by this much; the ski then has to hold it sideways.
    glide: straight ahead at zero pitch instead, load along z_K, only the height free."""

    def __init__(self, ski, snow, nodes, edge, load, speed, cop=0.0, law=Law(), dy=2e-5, sub=1, lean=0.0, glide=False):
        self.B = B = Beam(ski, nodes)
        self.snow, self.law, self.edge, self.load, self.speed, self.cop, self.dy = snow, law, float(edge), float(load), float(speed), float(cop), dy
        n = (nodes - 1) * sub
        self.hs = hs = B.h / sub
        self.x = x = ski.tail + (np.arange(n) + 0.5) * hs
        el = np.arange(n) // sub
        xi, h, o = (x - B.x[el]) / B.h, B.h, np.ones(n)
        Nw = np.stack([1 - 3 * xi**2 + 2 * xi**3, h * (xi - 2 * xi**2 + xi**3), 3 * xi**2 - 2 * xi**3, h * (xi**3 - xi**2)], 1)
        Nd = np.stack([(6 * xi**2 - 6 * xi) / h, 1 - 4 * xi + 3 * xi**2, (6 * xi - 6 * xi**2) / h, 3 * xi**2 - 2 * xi], 1)
        self.shp = (el, Nw, Nd, np.stack([1 - xi, xi], 1), np.stack([-o / h, o / h], 1))
        d = 1e-6
        self.geo = np.stack([x, ski.half_width(x), x / ski.sidecut, ski.rest_height(x), (ski.rest_height(x + d) - ski.rest_height(x - d)) / (2 * d)], 1)
        self.Z, self.sta, self.Wl = np.zeros((n + 2, int(0.44 / dy))), np.zeros((n + 2, 4)), np.zeros((n + 2, 12))
        self.Dp = np.full((n + 2, ND if law.wall_by_depth else 1), FAR)
        self.old, self.base, self.n, self.logs = np.zeros((n, 3)), np.zeros(3), 0, []
        self.side = 0.0
        # start: a snow without trench, wall and sharp friction, solved directly; then a real trench without a wall, then the wall
        s = Steady(ski, snow, nodes, edge, load, speed, "glide" if glide else "carve", cop=cop, law=replace(law, memory=False, wall=False, v0=1.0), dy=5e-5)
        self.U = s.solve(tol=1e-2)
        if glide:
            self.U, self.side = np.r_[self.U, 0.0, 0.0, 0.0], 1e9
        self.U[3 * nodes:3 * nodes + 3] *= load / 1000.0
        for v0, wall in ((1.0, 0.0), (0.3, 0.0), (0.1, 0.0), (0.05, 0.0), (0.05, 0.2), (0.05, 0.5)):
            self.law = replace(law, v0=v0, wall_sign=wall * law.wall_sign)
            self.run(0.25)
        self.law = law
        self.side = self.side or float(np.sign(edge) * np.tan(lean))

    def run(self, lengths, load=None, ramp_from=None):
        """Travel this many ski lengths; load constant, or ramped evenly from ramp_from to load."""
        B = self.B
        steps = int(round(lengths * len(self.x)))
        load = self.load if load is None else load
        L = np.linspace(ramp_from, load, steps) if ramp_from is not None else np.full(steps, float(load))
        log = np.zeros((steps, 8))
        P, sw = _pack(self.snow, self.law), np.array([float(self.law.memory), float(self.law.wall), self.law.wall_sign, float(self.law.wall_by_depth), float(self.law.path)])
        self.U, self.out, self.bad = _march(self.U, self.base, self.old, steps, self.n, self.hs / self.speed, self.edge, self.speed, L, self.cop, self.side, B.K, B.C, self.hs, self.shp, self.geo, B.ski.sidewall,
                                            self.sta, self.Z, self.Wl, self.Dp, self.dy, P, sw, 1e-3, log)
        self.n += steps
        self.logs.append(log)
        return log

    def answer(self):
        """Values averaged over the last half ski length (a coarse ski ticks from strip to strip); wobble is the peak-to-peak share of the depth."""
        o, m = self.out, 3 * self.B.N
        back = ((o[:, 11] + o[:, 12]) > 0) & (self.x <= 0)
        z, H, S0 = self.Z[(self.n - 1) % len(self.Z)], self.snow.H, self.snow.S0  # the snow under the tail strip, which nothing will touch again
        work = self.dy * np.where(H * z < S0, H * z * z / 2, S0 * (z - S0 / H / 2)).sum()
        f = o[:, :7].sum(0) * self.hs
        log = self.logs[-1][-(len(self.x) // 2):]
        return dict(res=float(log[:, 0].max()), bad=self.bad, depth=float(log[:, 6].mean()), groove=float(o[:, 7].max()), radius=circle(o[back, 14], o[back, 15]) if back.sum() > 3 else float("nan"), path=float(self.speed / max(abs(log[:, 2].mean()), 1e-12)),
                    drift=float(log[:, 1].mean()), twist_tip=float(self.U[m - 1]), twist_tail=float(self.U[2]), drag=float(-f[:3] @ _axes(self.U[m + 4], self.edge)[0]),
                    work=float(work), wobble=float(np.ptp(log[:, 6]) / max(abs(log[:, 6].mean()), 1e-12)), strips=o.copy(), x=self.x)


def _at0(x, y):
    return float(np.interp(0.0, x, y))


class Steady:
    """Residual of the steady problem. mode 'carve': free height, pitch, drift, yaw rate. mode 'skid': free height and pitch; drift = -attack, no yaw rate.
    mode 'glide': straight ahead, free height only."""

    def __init__(self, ski, snow, nodes, edge, load, speed, mode, cop=0.0, attack=0.0, law=Law(), dy=1e-5):
        self.beam = Beam(ski, nodes)
        self.mode, self.edge, self.load, self.speed, self.cop, self.attack = mode, float(edge), float(load), float(speed), cop, attack
        self.set(snow, law)
        self.grid(dy)
        self.nr = {"carve": 4, "skid": 2, "glide": 1}[mode]
        self.work = np.zeros(1)

    def grid(self, dy):
        self.dy, self.z = dy, np.zeros(int(1.2 / dy))

    def set(self, snow, law):
        self.snow, self.law = snow, law
        self.P = _pack(snow, law)
        self.sw = np.array([float(law.memory), float(law.wall), law.wall_sign, float(law.wall_by_depth), float(law.path)])

    def rig(self, r):
        if self.mode == "carve":
            return np.array([r[0], r[1], r[2] * 0.01, r[3]])
        return np.array([r[0], r[1] if self.nr > 1 else 0.0, -self.attack, 0.0])

    def strips(self, U):
        B, N = self.beam, self.beam.N
        w, wp, tau = U[0:3 * N:3], U[1:3 * N:3], U[2:3 * N:3]
        taup = np.gradient(tau, B.h)
        r = U[3 * N + 3:]
        rig = self.rig(r)
        out = np.zeros((N, 17))
        _snow(B.x, w, wp, tau, taup, B.b, B.bp, B.rest, B.restp, B.ski.sidewall, rig, self.edge, self.speed, self.P, self.sw, self.z, self.dy, self.work, out)
        return out, rig

    def total(self, out):
        return (out[:, :7] * self.beam.tr[:, None]).sum(0)

    def axes(self, pitch):
        cp, sp = np.cos(pitch), np.sin(pitch)
        sr = np.sin(self.edge) / cp
        cr = np.sqrt(1 - sr * sr)
        return np.array([[cp, 0, -sp], [sp * sr, cr, cp * sr], [sp * cr, -sr, cp * cr]])

    def residual(self, U):
        """Everything in newtons or newton metres."""
        B, N = self.beam, self.beam.N
        out, rig = self.strips(U)
        A = self.axes(rig[1])
        lam = U[3 * N:3 * N + 3]
        r = B.K @ U[:3 * N] + B.C.T @ (lam * self.load)
        r[0:3 * N:3] -= out[:, :3] @ A[2] * B.tr
        r[2:3 * N:3] -= out[:, 3] * B.tr
        f = self.total(out)
        F, M = f[:3], f[4:7]
        if self.mode == "carve":
            g = [F @ A[2] - self.load, M @ A[1] + self.cop * self.load, F @ A[1], M @ A[2]]
        else:
            g = [F[2] - self.load, M[1]][:self.nr]
        return np.r_[r, 1e6 * (B.C @ U[:3 * N]), g]

    def jacobian(self, U, r0):
        """Beam part exact, snow part by one-sided differences with steps far below the elastic length of the snow (about 6 micrometres)."""
        n, N, B = len(U), self.beam.N, self.beam
        m = 3 * N
        J = np.zeros((n, n))
        J[:m, :m] = B.K
        J[:m, m:m + 3] = B.C.T * self.load
        J[m:m + 3, :m] = 1e6 * B.C
        rig = U[m + 3:]
        rig = self.rig(rig)
        _snow_jacobian(J, U, self.nr, self.mode == "carve", B.x, B.h, B.tr, B.b, B.bp, B.rest, B.restp, B.ski.sidewall, rig, self.edge, self.speed, self.P, self.sw, self.z, self.dy)
        return J

    def start(self):
        B, N = self.beam, self.beam.N
        U = np.zeros(3 * N + 3 + self.nr)
        a = abs(self.edge)
        U[3 * N + 3] = B.ski.waist / 2 * np.sin(a) - 0.004
        if self.mode == "carve":  # bend the ski into its groove
            k = np.tan(a) / B.ski.sidecut
            U[0:3 * N:3], U[1:3 * N:3] = k * B.x**2 / 2 - B.rest * (abs(B.x) < 0.7) * 0, k * B.x
            U[3 * N + 6] = -np.sign(self.edge) * self.speed / (B.ski.sidecut * np.cos(a))
        return U

    def solve(self, U=None, tol=1e-3, maxit=80, verbose=False):
        U = self.start() if U is None else U.copy()
        N = self.beam.N
        r = self.residual(U)
        norm = lambda r: np.sqrt((r**2).sum())
        for it in range(maxit):
            nr = norm(r)
            if verbose:
                print(it, nr, U[3 * N + 3:])
            if nr < tol:
                break
            d = lu_solve(lu_factor(self.jacobian(U, r)), -r)
            big = max(abs(d[0:3 * N:3]).max(), abs(d[3 * N + 3]))
            f = min(1.0, 5e-3 / max(big, 1e-30))
            best = None
            for _ in range(16):
                V = U + f * d
                rv = self.residual(V)
                nv = norm(rv)
                if np.isfinite(nv) and (best is None or nv < best[0]):
                    best = (nv, V, rv)
                if nv < (1 - 1e-4 * f) * nr:
                    break
                f *= 0.5
            if best is None:
                break
            _, U, r = best
        self.U, self.res, self.its = U, norm(r), it
        return U

    def answer(self):
        out, rig = self.strips(self.U)
        B, N = self.beam, self.beam.N
        f = self.total(out)
        A = self.axes(rig[1])
        d = dict(res=self.res, its=self.its, depth=_at0(B.x, out[:, 7]), groove=float(out[:, 7].max()), twist_tip=float(self.U[3 * N - 1]), twist_tail=float(self.U[2]), pitch=float(rig[1]), height=float(rig[0]),
                 F=f[:3], M=f[4:7], strips=out, x=B.x)
        on = (out[:, 11] + out[:, 12]) > 0
        if self.mode == "carve":
            back = on & (B.x <= 0)
            d |= dict(radius=circle(out[back, 14], out[back, 15]) if back.sum() > 3 else np.nan, path=self.speed / abs(rig[3]) if rig[3] else np.inf, drift=float(rig[2]), drag=float(-f[:3] @ A[0]))
        else:
            tv = np.array([np.cos(self.attack), -np.sin(self.attack), 0])  # travel seen from the heading
            lv = np.array([np.sin(self.attack), np.cos(self.attack), 0])
            d |= dict(brake=float(-f[:3] @ tv), side=float(f[:3] @ lv), yaw_moment=float(f[6]))
        return d


RAMP = [dict(v0=1.0, memory=False, wall=False)] + [dict(v0=v, wall_sign=w) for v, w in
        [(1, 0), (0.5, 0), (0.3, 0), (0.2, 0), (0.1, 0), (0.07, 0), (0.05, 0), (0.05, 0.1), (0.05, 0.2), (0.05, 0.35), (0.05, 0.5), (0.05, 0.75), (0.05, 1)]]


def carve(edge, load, speed=10.0, cop=0.0, ski=None, snow=None, nodes=81, law=Law(), dy=1e-5, ramp=RAMP, verbose=False, coarse=5e-5):
    """Steady carve, reached by first solving an easy snow (no trench, blurred friction) and then turning the real one on in steps."""
    s = Steady(ski, snow, nodes, edge, load, speed, "carve", cop=cop, law=law, dy=coarse)
    U = None
    for k in ramp:
        s.set(snow, replace(law, **({**k, "wall_sign": k["wall_sign"] * law.wall_sign, "memory": law.memory} if "wall_sign" in k else k)))
        U = s.solve(U, tol=1e-2, maxit=40)
        if verbose:
            a = s.answer()
            print(k, s.its, f"res {s.res:.2g} depth {a['depth']*1e3:.3f} mm radius {a['radius']:.3f} path {a['path']:.3f}", flush=True)
    s.grid(dy)
    s.solve(U, tol=1e-3, maxit=100)
    return s.answer()


def skid(edge, attack, load, speed=8.0, ski=None, snow=None, nodes=81, law=Law(), dy=1e-5):
    s = Steady(ski, snow, nodes, edge, load, speed, "skid", attack=attack, law=law, dy=dy)
    s.solve(maxit=200)
    return s.answer()


def glide(edge, load, speed=5.0, ski=None, snow=None, nodes=41, sub=8, law=Law(), dy=4e-5, lengths=3.0):
    """Straight ahead at fixed edge, pitch and heading, load along z_K. work: compaction left in the snow, J per metre of track; drag: backward force."""
    m = March(ski, snow, nodes, edge, load, speed, law=law, dy=dy, sub=sub, glide=True)
    m.run(lengths)
    return m.answer()


def circle(x, y):
    """Radius of the least-squares circle through points (Gauss-Newton on distances, started from the algebraic fit)."""
    A = np.c_[2 * x, 2 * y, np.ones(len(x))]
    c = np.linalg.lstsq(A, x**2 + y**2, rcond=None)[0]
    p = np.r_[c[:2], np.sqrt(max(c[2] + c[0]**2 + c[1]**2, 1e-12))]
    for _ in range(50):
        d = np.hypot(x - p[0], y - p[1])
        s = np.linalg.lstsq(np.c_[(p[0] - x) / d, (p[1] - y) / d, -np.ones(len(x))], p[2] - d, rcond=None)[0]
        p = p + s
        if abs(s).max() < 1e-12 * abs(p).max():
            break
    return float(abs(p[2]))
