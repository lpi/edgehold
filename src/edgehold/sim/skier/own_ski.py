"""The skier stream's OWN simplified ski, used while cores A and B are being built and afterwards as a cheap third opinion.

What it keeps from SPEC.md 4.2 and 4.4: base and wall that only push, the pressure ceiling, cutting strength, force tilt, the local edge tangent, sidecut,
camber, bending and twist. What it leaves out: the ski's vibration (bending and twist are six static shapes) and the TRENCH: every strip meets fresh snow, and
snow simply stops pushing where the base moves away from it. So do not use it for energy loss or vibration, and never quote its numbers as core results.
Smooth planes only."""
import numpy as np
from numba import njit

from ...frames import G, X, Y, Z, qexp, qmul
from ..api import SoleReaction

V0 = 0.05
NM = 6  # shapes: two bending shapes and one twist shape on each side of the boot


@njit(cache=True)
def _rot(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


@njit(cache=True)
def _cross(a, b):
    return np.array([a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]])


@njit(cache=True)
def _compact(z, H, S):
    """Integral of min(H z, S) from 0 to z, and of the same times z."""
    if z <= 0:
        return 0.0, 0.0
    k = S / H
    if z < k:
        return H * z * z / 2, H * z**3 / 3
    return H * k * k / 2 + S * (z - k), H * k**3 / 3 + S * (z * z - k * k) / 2


@njit(cache=True, fastmath=False)
def _loads(p, q, v, w, c, cd, n, tab, B, sn, tx, ty, side, out, res):
    """Snow force and moment about the sole origin (res[0:6]), generalised loads on the shapes (res[6:12]). out receives diagnostics.
    cd are the shapes of the last steps, smoothed: they set the DIRECTION of the edge, c sets its depth, so the solve for c is a plain contact problem.
    Written out in scalars because it runs about a million times per simulated minute."""
    H, S0, S90, rate, mu = sn[0], sn[1], sn[2], sn[3], sn[4]
    qw, qx, qy, qz = q[0], q[1], q[2], q[3]
    xx, xy, xz = 1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy + qw * qz), 2 * (qx * qz - qw * qy)
    yx, yy, yz = 2 * (qx * qy - qw * qz), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz + qw * qx)
    zx, zy, zz = 2 * (qx * qz + qw * qy), 2 * (qy * qz - qw * qx), 1 - 2 * (qx * qx + qy * qy)
    nx, ny, nz = n[0], n[1], n[2]
    pn = p[0] * nx + p[1] * ny + p[2] * nz
    res[:] = 0.0
    out[:] = 0.0
    N = tab.shape[0]
    third = tab[0, 0] + (tab[N - 1, 0] - tab[0, 0]) / 3
    dmu = np.arctan(mu)
    for i in range(N):
        x, ds, hw, dhw, rh, drh = tab[i, 0], tab[i, 1], tab[i, 2], tab[i, 3], tab[i, 4], tab[i, 5]
        w_, dw_, tau, dtau = rh, drh, 0.0, 0.0
        for k in range(4):
            w_ += c[k] * B[i, k]
            dw_ += cd[k] * B[i, NM + k]
        for k in range(4, NM):
            tau += c[k] * B[i, k]
            dtau += cd[k] * B[i, NM + k]
        ct, st = np.cos(tau), np.sin(tau)
        ax, ay, az = yx * ct + zx * st, yy * ct + zy * st, yz * ct + zz * st  # across
        nc = nx * ax + ny * ay + nz * az
        s = 1.0 if nc >= 0 else -1.0
        cx, cy, cz = x * xx + w_ * zx, x * xy + w_ * zy, x * xz + w_ * zz  # centre line
        ex, ey, ez = cx - s * hw * ax, cy - s * hw * ay, cz - s * hw * az  # loaded edge
        e = -(pn + ex * nx + ey * ny + ez * nz)
        if e <= 0:
            continue
        W = 2 * hw
        wet = min(W, e / max(abs(nc), 1e-9))
        kap = min(1.0, 4 * (1 - wet / W))
        f1, f2, f3 = s * kap * dhw, s * kap * hw * dtau * ct, s * kap * hw * dtau * st
        t1 = xx + dw_ * zx - f1 * ax - f2 * zx + f3 * yx
        t2 = xy + dw_ * zy - f1 * ay - f2 * zy + f3 * yy
        t3 = xz + dw_ * zz - f1 * az - f2 * zz + f3 * yz
        l = 1 / np.sqrt(t1 * t1 + t2 * t2 + t3 * t3)
        t1, t2, t3 = t1 * l, t2 * l, t3 * l
        d = ax * t1 + ay * t2 + az * t3
        ax, ay, az = ax - d * t1, ay - d * t2, az - d * t3
        l = 1 / np.sqrt(ax * ax + ay * ay + az * az)
        ax, ay, az = ax * l, ay * l, az * l
        sa = min(1.0, abs(nx * ax + ny * ay + nz * az))
        a = np.arcsin(sa)
        ca = np.cos(a)
        bx, by, bz = t2 * az - t3 * ay, t3 * ax - t1 * az, t1 * ay - t2 * ax  # base normal
        wx, wy, wz = s * ax, s * ay, s * az  # wall normal
        mx, my, mz = -s * (ny * t3 - nz * t2), -s * (nz * t1 - nx * t3), -s * (nx * t2 - ny * t1)
        l = 1 / np.sqrt(mx * mx + my * my + mz * mz)
        mx, my, mz = mx * l, my * l, mz * l
        ux, uy, uz = v[0] + w[1] * ez - w[2] * ey, v[1] + w[2] * ex - w[0] * ez, v[2] + w[0] * ey - w[1] * ex
        vout = -(ux * mx + uy * my + uz * mz)
        vsink = -(ux * nx + uy * ny + uz * nz)
        ta = max(sa / max(ca, 1e-9), 1e-6)
        vc = max(0.0, vout + min(0.0, vsink / ta)) if a > 1e-4 else 0.0
        delta = dmu
        for k in range(len(tx) - 1):
            if a < tx[k + 1]:
                delta = max(dmu, ty[k] + (ty[k + 1] - ty[k]) * (a - tx[k]) / (tx[k + 1] - tx[k]))
                break
        td = np.tan(delta)
        S = S0
        if vc > 0:
            S = max(S0, S90 * (1 + np.pi / 2 - a) * vc**rate / (1 + td / ta))
        if a < 1e-4:
            F, r = W * min(H * e, S), W / 2
        else:
            wl = min(W, e / sa)
            i0, j0 = _compact(e, H, S)
            i1, j1 = _compact(e - wl * sa, H, S)
            F = (i0 - i1) / sa
            r = (e * (i0 - i1) - (j0 - j1)) / (sa * sa) / F
        F *= min(1.0, max(0.0, 1 - (ux * bx + uy * by + uz * bz) / 0.2))  # snow does not follow a base that leaves it
        Fw = 0.0
        if vout < 0:
            lw = min(side, e / max(ca, 1e-6))
            i0, j0 = _compact(e, H, S0)
            i1, j1 = _compact(e - lw * ca, H, S0)
            Fw = (i0 - i1) / max(ca, 1e-6) * min(1.0, -vout / 0.05)
        vt = ux * wx + uy * wy + uz * wz
        T = F * mu * np.tanh(vt / V0)
        if vc > 0:
            T += F * (td - mu) * np.tanh(vc / V0)
        vg = ux * t1 + uy * t2 + uz * t3
        Fg = mu * F * np.tanh(vg / V0)
        T = Fw - T
        fx, fy, fz = (F * bx + T * wx - Fg * t1) * ds, (F * by + T * wy - Fg * t2) * ds, (F * bz + T * wz - Fg * t3) * ds
        rx, ry, rz = ex + r * wx, ey + r * wy, ez + r * wz
        res[0] += fx
        res[1] += fy
        res[2] += fz
        res[3] += ry * fz - rz * fy
        res[4] += rz * fx - rx * fz
        res[5] += rx * fy - ry * fx
        fn = fx * zx + fy * zy + fz * zz
        rx, ry, rz = rx - cx, ry - cy, rz - cz
        mt = (ry * fz - rz * fy) * xx + (rz * fx - rx * fz) * xy + (rx * fy - ry * fx) * xz
        for k in range(4):
            res[6 + k] += fn * B[i, k]
        for k in range(4, NM):
            res[6 + k] += mt * B[i, k]
        pw = -(fx * ux + fy * uy + fz * uz)
        g = Fg * vg * ds
        out[1] += g
        if vc > 0:
            out[2] += pw - g
        else:
            out[3] += pw - g
        if x < third:
            out[4] += F * ds * vout
            out[5] += F * ds
        if abs(x) < 0.6 * ds:
            out[0] = max(out[0], e)


@njit(cache=True)
def _solve(p, q, v, w, c, cd, n, tab, B, K, sn, tx, ty, side, jac):
    out = np.zeros(6)
    r, rn, rk = np.zeros(6 + NM), np.zeros(6 + NM), np.zeros(6 + NM)
    _loads(p, q, v, w, c, cd, n, tab, B, sn, tx, ty, side, out, r)
    h = 1e-7
    tmp = np.zeros(6)
    D = np.zeros((6 + NM, NM))
    err = np.sqrt(((r[6:] - K @ c) ** 2).sum())
    for it in range(8):
        for k in range(NM):
            d = c.copy()
            d[k] += h
            _loads(p, q, v, w, d, cd, n, tab, B, sn, tx, ty, side, tmp, rk)
            D[:, k] = (rk - r) / h
        step = np.linalg.solve(K - D[6:], r[6:] - K @ c)
        # Contact is nearly the gradient of a convex energy, so the work rate along the step falls steadily: look for its zero, not for a smaller norm
        g0 = (step * (r[6:] - K @ c)).sum()
        fac = 1.0
        for _ in range(12):
            cn = c + fac * step
            _loads(p, q, v, w, cn, cd, n, tab, B, sn, tx, ty, side, out, rn)
            g1 = (step * (rn[6:] - K @ cn)).sum()
            if g1 >= -0.5 * g0 or abs(g1) < 1e-9:
                break
            hi = fac
            fac = max(0.1 * hi, min(0.9 * hi, hi * g0 / max(g0 - g1, 1e-30)))
        c, err = cn, np.sqrt(((rn[6:] - K @ cn) ** 2).sum())
        r[:] = rn
        if err < 1e-3:
            break
    J = np.zeros((6, 12))
    if jac:
        for k in range(NM):
            d = c.copy()
            d[k] += h
            _loads(p, q, v, w, d, cd, n, tab, B, sn, tx, ty, side, tmp, rk)
            D[:, k] = (rk - r) / h
        A = np.linalg.inv(K - D[6:])
        for k in range(12):
            p1, q1, v1, w1 = p.copy(), q.copy(), v.copy(), w.copy()
            if k < 3:
                p1[k] += h
            elif k < 6:
                b = np.zeros(4)
                b[0], b[k - 2] = 1.0, h / 2
                q1 = np.array([b[0] * q[0] - (b[1:] * q[1:]).sum(), 0.0, 0.0, 0.0])
                q1[1:] = b[0] * q[1:] + q[0] * b[1:] + _cross(b[1:], q[1:])
            elif k < 9:
                v1[k - 6] += h
            else:
                w1[k - 9] += h
            _loads(p1, q1, v1, w1, c, cd, n, tab, B, sn, tx, ty, side, tmp, rk)
            g = (rk - r) / h
            J[:, k] = g[:6] + D[:6] @ (A @ g[6:])
    return r, c, J, out, err


def _shapes(ski, x):
    """Static shapes at the strips, their slopes, and the stiffness matrix. Bending: clamped at the end of the sole, loaded evenly or towards the tip."""
    B, K = np.zeros((len(x), 2 * NM)), np.zeros((NM, NM))
    for sg, end, js, jt in ((1, ski.tip, (0, 1), 4), (-1, -ski.tail, (2, 3), 5)):
        s = np.linspace(0, end - ski.sole / 2, 2001)
        h, EI, L = s[1], ski.EI(sg * (s + ski.sole / 2)), s[-1]
        cum = lambda f: np.r_[0, np.cumsum((f[1:] + f[:-1]) / 2 * h)]
        curv = []
        for load in (np.ones_like(s), (s / L) ** 4):
            Q = cum(load)[-1] - cum(load)
            k = (cum(Q)[-1] - cum(Q)) / EI
            slope = cum(k)
            w = cum(slope)
            curv.append(k / w[-1])
            j = js[len(curv) - 1]
            at = sg * x - ski.sole / 2
            B[:, j] = np.where(at > 0, np.interp(at, s, w / w[-1]), 0)
            B[:, NM + j] = np.where(at > 0, sg * np.interp(at, s, slope / w[-1]), 0)
        for a in (0, 1):
            for b in (0, 1):
                K[js[a], js[b]] = cum(EI * curv[a] * curv[b])[-1]
        s = np.linspace(0, end, 2001)
        h, GJ = s[1], ski.GJ_over_EI * ski.EI(sg * s)
        d = (s[-1] - s) / GJ
        tau = cum(d)
        B[:, jt] = np.where(sg * x > 0, np.interp(sg * x, s, tau / tau[-1]), 0)
        B[:, NM + jt] = np.where(sg * x > 0, sg * np.interp(sg * x, s, d / tau[-1]), 0)
        K[jt, jt] = cum(GJ * (d / tau[-1]) ** 2)[-1]
    return B, K


class OwnSki:
    def __init__(self, ski, snow, terrain, nodes):
        if terrain.bump is not None:
            raise ValueError("own_ski knows only smooth planes")
        self.ski, self.snow = ski, snow
        nodes += 1 - nodes % 2
        L = ski.tip - ski.tail
        ds = L / nodes
        x = ski.tail + (np.arange(nodes) + 0.5) * ds
        e = 1e-5
        self.tab = np.stack([x, np.full(nodes, ds), ski.half_width(x), x / ski.sidecut, ski.rest_height(x), (ski.rest_height(x + e) - ski.rest_height(x - e)) / (2 * e)], 1)
        self.B, self.K = _shapes(ski, x)
        self.n = terrain.normal
        self.sn = np.array([snow.H, snow.S0, snow.S90, snow.rate_exp, snow.mu])
        self.tx, self.ty = np.radians(np.array(snow.tilt_deg, float).T)
        self.c, self.cd, self._next = np.zeros(NM), np.zeros(NM), None
        I = np.array([(ski.twist_inertia(x) * ds).sum(), 0, 0])
        I[1:] = (ski.rho * x**2 * ds).sum()
        self.I, self.xc = I, float(x.mean())

    def trial(self, p, q, v, w, a, dw, dt):
        p, q, v, w, a, dw = (np.ascontiguousarray(z, float) for z in (p, q, v, w, a, dw))
        r, c, J, out, err = _solve(p, q, v, w, self.c, self.cd, self.n, self.tab, self.B, self.K, self.sn, self.tx, self.ty, self.ski.sidewall, True)
        self._next = c
        n, M = self.n, self.ski.mass
        R = _rot(q)
        rc = R[:, 0] * self.xc
        # rigid inertia about the sole origin; the bending motion itself is left out
        cr = lambda b: np.array([[0, -b[2], b[1]], [b[2], 0, -b[0]], [-b[1], b[0], 0]])
        C, Io = cr(rc), R @ np.diag(self.I) @ R.T
        Ja = -np.block([[M * np.eye(3), -M * C], [M * C, Io]])
        inert = Ja @ np.r_[a, dw] - np.r_[M * np.cross(w, np.cross(w, rc)), np.cross(w, Io @ w)]
        weight = -M * G * np.r_[Z, np.cross(rc, Z)]
        F = r[:6] + inert + weight
        y, xk = R[:, 1], R[:, 0]
        edge = np.arcsin(np.clip(n @ y, -1, 1))
        fn = r[:3] @ n
        s = 1.0 if edge >= 0 else -1.0
        inside = -s * np.cross(n, xk)
        tilt = np.arctan2(r[:3] @ inside, fn) if fn > 1 else 0.0
        attack = np.arctan2(np.cross(v, xk) @ n, v @ xk - (v @ n) * (xk @ n))
        info = dict(depth=float(out[0]), attack=float(attack), slip=float(out[4] / out[5]) if out[5] > 0 else 0.0, grip_margin=float(abs(edge) - tilt),
                    cut_J=float(out[2] * dt), pack_J=float(out[3] * dt), glide_J=float(out[1] * dt), stored_J=float(0.5 * c @ self.K @ c + 0.5 * M * v @ v), err=float(err))
        return SoleReaction(F[:3], F[3:], J[:, :6], J[:, 6:], Ja, r[:3].copy(), info)

    def commit(self):
        if self._next is None:
            raise RuntimeError("commit without a trial")
        self.c, self._next = self._next, None
        self.cd = self.cd + 0.3 * (self.c - self.cd)  # full strength would chatter: tilting the tip changes its load, which tilts it back one step later


def make(ski, snow, terrain, nodes=21, memory=False, **options):
    return OwnSki(ski, snow, terrain, nodes)
