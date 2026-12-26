"""Reduced body: one trunk with mass and inertia, two boots, two legs. All forces between them come in equal and opposite pairs, so nothing but gravity, air
and snow pushes from outside. Stepped with TR-BDF2 (SPEC 4.5); every stage solves body, legs and both skis together with the core's derivatives.

Order of the 18 coordinates: trunk position, trunk rotation, left boot (sole origin), left rotation, right boot, right rotation. Rotations are world
rotation vectors from the start of the step."""
import math

import numpy as np
from numba import njit

from ...frames import G
from ..guided import GAMMA
from .edgelaw import EdgeLaw, cross, rotmat, tangent

ANKLE = 0.14  # leg joint above the running surface, m (SPEC 3, assumed)
BOOT_CG = 0.10  # mass centre of boot, foot and binding above the running surface, m (assumed)
# columns of the parameter vector
P = {n: i for i, n in enumerate("mT IT1 IT2 IT3 mb Ib1 Ib2 Ib3 K C Fmax_knee thigh Lfull Kf Cf Ks Cs Fhip Kr Cr Ky Cy Tankle Thip kT cT drag push cop Tsteer sx sy sp st lam lamt sg stop kstop cap Iup Tspine sspine kup cup rup sboot Tyaw held sboot_free".split())}

IUP = P["Iup"]


@njit(cache=True)
def qexp_(r):
    a = math.sqrt(r @ r)
    s = 0.5 - a * a / 48 if a < 1e-3 else math.sin(a / 2) / a
    return np.array([math.cos(a / 2), s * r[0], s * r[1], s * r[2]])


@njit(cache=True)
def qmul_(a, b):
    return np.array([a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3], a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
                     a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1], a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0]])


@njit(cache=True)
def clip(x, a):
    return max(-a, min(a, x))


@njit(cache=True)
def small_solve(Q, b):
    """Q y = b for a small positive definite Q, changed in place. Much cheaper than the library call, which is made for large matrices."""
    n = len(b)
    y = b.copy()
    for k in range(n):
        p = 1 / Q[k, k]
        for i in range(k + 1, n):
            f = Q[i, k] * p
            if f != 0:
                for j in range(k + 1, n):
                    Q[i, j] -= f * Q[k, j]
                y[i] -= f * y[k]
    for k in range(n - 1, -1, -1):
        for j in range(k + 1, n):
            y[k] -= Q[k, j] * y[j]
        y[k] /= Q[k, k]
    return y


@njit(cache=True)
def legs(x, v, Rs, S, cmd, par):
    """Forces of both legs on the trunk (2,3), torques on both boots (2,3), and diagnostics.
    S: rows fall line, left, normal of the plane. cmd: per boot rows [share, length, length rate, dx, dy, dz, vx, vy, vz, heading, edge, heading rate, edge rate],
    then row 2 = [force forward, target trunk rotvec error frame ...] see step()."""
    mT, I1, I2, I3, mb, _, _, _, K, C, Tknee, thigh, Lfull, Kf, Cf, Ks, Cs, Fhip, Kr, Cr, Ky, Cy, Tank, Thip, kT, cT, _, push, cop, Tsteer, sx, sy, sp, sq, lam, lamt, sg, stop, kstop, cap, Iup, Tspine, sspine, kup, cup, rup, sboot, Tyaw, held, sboot_free = par
    n = S[2]
    r, vr, wT = x[:3], v[:3], v[3:6]
    d, u, xf, yf, eps, deps = np.zeros((2, 3)), np.zeros((2, 3)), np.zeros((2, 3)), np.zeros((2, 3)), np.zeros((2, 2)), np.zeros((2, 2))
    L, dL = np.zeros(2), np.zeros(2)
    tau, F, dia = np.zeros((2, 3)), np.zeros((2, 3)), np.zeros((2, 10))
    xk = np.zeros((2, 3))
    for i in range(2):
        o = 6 + 6 * i
        Rk = Rs[1 + i]
        w = v[o + 3:o + 6]
        arm = ANKLE * Rk[:, 2]
        d[i] = r - x[o:o + 3] - arm
        vd = vr - v[o:o + 3] - cross(w, arm)
        L[i] = math.sqrt(d[i] @ d[i])
        u[i] = d[i] / L[i]
        dL[i] = vd @ u[i]
        xk[i] = Rk[:, 0]
        q = xk[i] - (xk[i] @ u[i]) * u[i]
        xf[i] = q / math.sqrt(q @ q)
        yf[i] = cross(u[i], xf[i])
        e, de = cmd[i, 3:6] - d[i], cmd[i, 6:9] - vd
        eps[i, 0], eps[i, 1] = e @ xf[i], e @ yf[i]
        deps[i, 0], deps[i, 1] = de @ xf[i], de @ yf[i]
        psi = math.atan2(xk[i] @ S[1], xk[i] @ S[0])
        edge = math.asin(max(-1.0, min(1.0, Rk[:, 1] @ n)))
        dh = (cmd[i, 9] - psi + math.pi) % (2 * math.pi) - math.pi
        tr = clip(Kr * (cmd[i, 10] - edge) + Cr * (cmd[i, 12] - w @ xk[i]), Tank)
        ty = Ky * dh + Cy * (cmd[i, 11] - w @ n)
        tau[i] = tr * xk[i]
        dia[i, 0], dia[i, 1] = tr, ty
    s = cmd[:, 0]
    # legs hold the body's height over the feet, measured along the snow normal; each pushes along its own line
    h, dh, hw, dhw = 0.0, 0.0, 0.0, 0.0
    for i in range(2):
        h += s[i] * (d[i] @ n)
        dh += s[i] * ((v[:3] - v[6 + 6 * i:9 + 6 * i]) @ n)
        hw += s[i] * (cmd[i, 3:6] @ n)
        dhw += s[i] * (cmd[i, 6:9] @ n)
    Fn = max(0.0, cmd[2, 0] + K * (hw - h) + C * (dhw - dh)) * cmd[2, 9]
    # a glide-ready ski carries no force along itself, so the hip must hold what the leg line sends along the ski. A leg that is too far fore or aft for
    # its hip pushes less, and the other leg takes over
    ax = np.zeros(2)
    left = 0.0
    for i in range(2):
        hip = Fhip / L[i]
        along = abs(u[i] @ xk[i])
        want = s[i] * Fn / max(0.25, u[i] @ n)
        ax[i] = min(want, Tknee / cmd[2, 7 + i], 0.8 * hip / max(along, 1e-3))
        left += (want - ax[i]) * (u[i] @ n)
    if left > 0:
        for i in range(2):
            more = min(left / max(0.25, u[i] @ n), min(Tknee / cmd[2, 7 + i], 0.8 * Fhip / L[i] / max(abs(u[i] @ xk[i]), 1e-3)) - ax[i])
            if more > 0:
                ax[i] += more
                left -= more * (u[i] @ n)
    mean = s[0] * eps[0, 1] + s[1] * eps[1, 1]
    dmean = s[0] * deps[0, 1] + s[1] * deps[1, 1]
    for i in range(2):
        hip = Fhip / L[i]
        fx = clip(Kf * eps[i, 0] + Cf * deps[i, 0] - ax[i] * (u[i] @ xk[i]) / max(0.5, xf[i] @ xk[i]), hip)
        fy = clip(Ks * (eps[i, 1] - mean) + Cs * (deps[i, 1] - dmean), hip)
        F[i] = ax[i] * u[i] + fx * xf[i] + fy * yf[i]
        dia[i, 2], dia[i, 3], dia[i, 4], dia[i, 5] = ax[i], fx, fy, ax[i] * cmd[2, 7 + i]
    # The trunk keeps its attitude only by what the legs push against it. Four things can give: fore-aft and side force and ankle and twist torque of each leg.
    # Take the values nearest to what steering and foot placement ask for (weighted by how freely each may change) that give the trunk the moment it needs.
    RT = Rs[0]
    err = cmd[2, 1:4] - x[3:6]  # rotation still missing, from step start
    need = RT @ (np.array([I1, I2, I3 - Iup]) * (RT.T @ (kT * err + cT * (cmd[2, 4:7] - wT)))) + tau[0] + tau[1]
    um = s[0] * u[0] + s[1] * u[1]
    um /= math.sqrt(um @ um)
    Lm = s[0] * L[0] + s[1] * L[1]
    side = clip(push * mean + 0.2 * push * dmean, 0.5 * Fhip / Lm)
    A, val, top, w = np.zeros((5, 9)), np.zeros(9), np.zeros(9), np.zeros(9)
    want = np.array([need[0], need[1], need[2], 0.0, 0.0])
    for i in range(2):
        val[i], val[2 + i], val[4 + i], val[6 + i] = dia[i, 3], dia[i, 4] + s[i] * side, 0.0, clip(dia[i, 1], Tsteer * (1 - held * cmd[i, 2]))
        top[i] = top[2 + i] = Fhip / L[i]
        top[4 + i], top[6 + i] = min(Tank, cop * ax[i] + 1e-9), Thip
        dia[i, 8] = -val[2 + i]
        w[i], w[2 + i], w[4 + i], w[6 + i] = sx * sx, (sy * s[i]) ** 2, (sp * s[i]) ** 2, (sq + 2 * s[i] * cmd[i, 2] * sg) ** 2
        A[:3, i], A[:3, 2 + i], A[:3, 4 + i], A[:3, 6 + i] = -cross(d[i], xf[i]), -cross(d[i], yf[i]), -yf[i], -n
        if sboot > 0:  # the ankle's axis points partly out of the snow when the leg leans, so holding the trunk with it turns a flat ski (cmd[i, 13]: by how much). Solved together, the twist makes up for it
            want[3 + i] = val[6 + i]
            A[3 + i, 4 + i], A[3 + i, 6 + i] = cmd[i, 13], 1.0
            top[6 + i], w[6 + i] = Tyaw, sboot_free ** 2
    if Iup > 0:  # the spine turns the upper body against the hips. Left alone it brings the upper body back to the front; near the end of its range it can only do that
        zT = RT[:, 2].copy()
        th, dth = cmd[2, 10], cmd[2, 11] - wT @ zT
        A[:3, 8] = -zT
        val[8] = clip(-Iup * (kup * th + cup * dth), Tspine)
        room = min(1.0, max(0.0, (rup - abs(th + 0.1 * dth)) / (0.4 * rup)))
        top[8], w[8] = Tspine, (sspine * room) ** 2
        if abs(th) > rup:
            val[8] = clip(val[8] - 300.0 * (abs(th) - rup) * (1.0 if th > 0 else -1.0) - 15.0 * dth, Tspine)
    for _ in range(3):  # a value at its limit stays there and the others take over
        miss, Q = want.copy(), np.zeros((5, 5))
        for k in range(5):
            for j in range(9):
                f = A[k, j]
                if f != 0:
                    miss[k] -= f * val[j]
                    for m in range(k + 1):
                        Q[k, m] += f * w[j] * A[m, j]
            for m in range(k):
                Q[m, k] = Q[k, m]
        for k in range(3):
            Q[k, k] += lam
            for j in range(3):
                Q[k, j] += (lamt - lam) * um[k] * um[j]
        for k in range(3, 5):
            Q[k, k] += sboot * sboot + 1e-6
        y = small_solve(Q, miss)
        for k in range(9):
            f = 0.0
            for m in range(5):
                f += A[m, k] * y[m]
            val[k] = clip(val[k] + w[k] * f, top[k])
        for i in range(2):  # a foot can be pushed sideways only as hard as the snow under it holds
            base = -dia[i, 8]
            val[2 + i] = clip(base + clip(val[2 + i] - base, cap * ax[i] + 1e-9), top[2 + i])
    for i in range(2):
        F[i] = ax[i] * u[i] + val[i] * xf[i] + val[2 + i] * yf[i]
        tau[i] += val[4 + i] * yf[i] + val[6 + i] * n
        dia[i, 1], dia[i, 3], dia[i, 4], dia[i, 6], dia[i, 7] = val[6 + i], val[i], val[2 + i], val[4 + i], L[i]
        dia[i, 8] += val[2 + i]
    dia[0, 9] = val[8]
    # Hips turn only so far. Beyond the range their ligaments twist trunk and boot against each other about the leg line, whatever the muscles do
    if kstop > 0:
        xT = RT[:, 0]
        for i in range(2):
            far = math.atan2(cross(xk[i], xT) @ um, (xk[i] @ xT) - (xk[i] @ um) * (xT @ um))
            over = abs(far) - stop
            if over > 0:
                rate = (wT - v[9 + 6 * i:12 + 6 * i]) @ um
                hold = min(Thip, max(0.0, kstop * over + 0.06 * kstop * rate * (1.0 if far > 0 else -1.0))) * (1.0 if far > 0 else -1.0)
                tau[i] += hold * um
                dia[i, 1] = clip(dia[i, 1] + hold, Thip)
    return F, tau, dia


@njit(cache=True)
def residual(x, v, a, q0, S, cmd, par):
    """Mass x acceleration minus every force except the skis' (sole load is subtracted by the caller)."""
    Rs = np.zeros((3, 3, 3))
    for k in range(3):
        Rs[k] = rotmat(qmul_(qexp_(x[6 * k + 3:6 * k + 6]), q0[k]))
    F, tau, dia = legs(x, v, Rs, S, cmd, par)
    mT, mb, drag = par[0], par[4], par[26]
    r = np.zeros(18)
    up = np.array([0.0, 0.0, G])
    vr = v[:3]
    air = -drag * math.sqrt(vr @ vr) * vr
    r[:3] = mT * (a[:3] + up) - F[0] - F[1] - air
    w = v[3:6]
    Iup, zT = par[IUP], Rs[0][:, 2].copy()
    J = Rs[0] * np.array([par[1], par[2], par[3] - Iup]) @ Rs[0].T
    m = J @ a[3:6] + cross(w, J @ w) + tau[0] + tau[1] + dia[0, 9] * zT + Iup * cmd[2, 11] * cross(w, zT)  # the upper body is a wheel on the trunk's long axis
    for i in range(2):
        o = 6 + 6 * i
        Rk = Rs[1 + i]
        arm = ANKLE * Rk[:, 2]
        m += cross(x[:3] - x[o:o + 3] - arm, F[i])
        wb, dw = v[o + 3:o + 6], a[o + 3:o + 6]
        c = BOOT_CG * Rk[:, 2]
        fb = mb * (a[o:o + 3] + cross(dw, c) + cross(wb, cross(wb, c)) + up)
        r[o:o + 3] = fb + F[i]
        J = Rk * par[5:8] @ Rk.T
        r[o + 3:o + 6] = J @ dw + cross(wb, J @ wb) + cross(c, fb) + cross(arm, F[i]) - tau[i]
    r[3:6] = m
    return r, dia


@njit(cache=True)
def linearise(xb, vb, a, c, q0, S, cmd, par):
    x, v = place(xb, vb, a, c)
    r, dia = residual(x, v, a, q0, S, cmd, par)
    J = np.zeros((18, 18))
    h = 1e-3
    for k in range(18):
        a2 = a.copy()
        a2[k] += h
        x2, v2 = place(xb, vb, a2, c)
        J[:, k] = (residual(x2, v2, a2, q0, S, cmd, par)[0] - r) / h
    return x, v, r, J, dia


@njit(cache=True)
def place(xb, vb, a, c):
    v = vb + c * a
    x = xb + c * v
    for k in range(3):  # rotation vector rate = w - x × w / 2 to second order
        o = 6 * k + 3
        for _ in range(2):
            x[o:o + 3] = xb[o:o + 3] + c * (v[o:o + 3] - 0.5 * cross(x[o:o + 3], v[o:o + 3]))
    return x, v


@njit(cache=True)
def stage_own(xb, vb, a, c, q0, S, cmd, par, W, tol, ms, Is, law):
    """Stepper.stage for our own memoryless law, compiled in one piece. Same equations, same stopping rule."""
    old, f, size = np.inf, 1.0, 0.0
    a0, da = a.copy(), np.zeros(18)
    big = np.inf
    grav = np.array([0.0, 0.0, G])
    out = np.zeros((2, 14))
    for it in range(40):
        x, v, r, J, dia = linearise(xb, vb, a, c, q0, S, cmd, par)
        for i in range(2):
            o = 6 + 6 * i
            q = qmul_(qexp_(x[o + 3:o + 6]), q0[1 + i])
            F, M, inf, Jp, Jv = tangent(x[o:o + 3], q, v[o:o + 3], v[o + 3:o + 6], *law)
            out[i, :3], out[i, 3:6], out[i, 6:14] = F, M, inf
            r[o:o + 3] -= F - ms * (a[o:o + 3] + grav)
            r[o + 3:o + 6] -= M - Is * a[o + 3:o + 6]
            J[o:o + 6, o:o + 6] -= Jp * c * c + Jv * c
            for k in range(3):
                J[o + k, o + k] += ms
                J[o + 3 + k, o + 3 + k] += Is
        size = np.sqrt(np.sum((W * r) ** 2))
        if it > 0 and size > old and f > 0.02 * min(1.0, 1.0 / big):
            f *= 0.5
            a = a0 + f * da
            continue
        da = np.linalg.solve(J, -r)
        big = np.abs(da).max() * c
        if not np.isfinite(big) or big < tol:
            break
        old, a0 = size, a
        f = min(1.0, 1.0 / big) * (0.5 if it > 15 else 1.0)
        a = a + f * da
    return x, v, a, out, dia, it + 1, big


class Fall(RuntimeError):
    pass


class Stepper:
    def __init__(self, cores, S, par, tol=1e-4):
        self.cores, self.S, self.par, self.tol = cores, np.ascontiguousarray(S), np.ascontiguousarray(par), tol
        self.iters = self.rough = 0
        self.up = np.zeros(3)  # upper body: angle against the hips, its own turning rate about the trunk's axis, last spine torque
        self.W = np.r_[np.full(3, 1 / par[0]), np.full(3, 0.1), np.tile(np.r_[np.full(3, 0.2), np.full(3, 1.0)], 2)]

    def stage(self, xb, vb, a, c, q0, cmd, h):
        W = self.W  # rough inverse masses: residual as accelerations
        if isinstance(self.cores[0], EdgeLaw):
            k = self.cores[0]
            x, v, a, out, dia, n, big = stage_own(xb, vb, a, c, q0, self.S, cmd, self.par, W, self.tol, k.m, k.I, k.args)
            self.iters += n
            if not big < 0.05:
                raise Fall(f"stage did not converge, {big:.2g} m/s left")
            loads = [self.cores[i].reaction(out[i, :3], out[i, 3:6], out[i, 6:], qmul_(qexp_(x[9 + 6 * i:12 + 6 * i]), q0[1 + i]), a[6 + 6 * i:12 + 6 * i], h) for i in range(2)]
            return x, v, a, loads, dia
        old = np.inf
        a0 = da = None
        f = 1.0
        for it in range(40):
            x, v, r, J, dia = linearise(xb, vb, a, c, q0, self.S, cmd, self.par)
            loads = []
            for i, core in enumerate(self.cores):
                o = slice(6 + 6 * i, 12 + 6 * i)
                q = qmul_(qexp_(x[o][3:]), q0[1 + i])
                s = core.trial(x[o][:3], q, v[o][:3], v[o][3:], a[o][:3], a[o][3:], h)
                r[o] -= np.concatenate([s.force, s.moment])
                J[o, o] -= s.J_pose * c * c + s.J_vel * c + s.J_acc
                loads.append(s)
            size = np.linalg.norm(W * r)
            if da is not None and size > old and f > 0.02 * min(1.0, 1.0 / big):  # overshoot at a kink: go back and take half the step
                f *= 0.5
                a = a0 + f * da
                continue
            da = np.linalg.solve(J, -r)
            big = np.abs(da).max() * c
            if not np.isfinite(big):
                raise Fall("no finite step")
            if big < self.tol:
                break
            old, a0 = size, a
            f = min(1.0, 1.0 / big) * (0.5 if it > 15 else 1.0)
            a = a + f * da
        else:
            if big > 0.05:
                raise Fall(f"stage did not converge, {big:.2g} m/s left")
        self.iters += it + 1
        for core in self.cores:
            core.commit()
        return x, v, a, loads, dia

    def small(self, x, v, a, q, cmd, h, parts=4):
        """Fallback at a kink: the same stretch in small backward Euler steps. Loses accuracy, not balance; counted in self.rough."""
        self.rough += 1
        left, self.push = h, 0.0  # push: what the spine gave the upper body over this stretch, N m s
        while left > 1e-3 * h:
            for d in (h / parts, h / parts / 3, left, h / parts / 10, h / parts / 40):  # a failed try changes nothing, so another length may be tried
                d = min(d, left)
                try:
                    x1, v1, a1, loads, dia = self.stage(x, v, a, d, q, cmd, d)
                    break
                except Fall:
                    pass
            else:
                raise Fall("no solution even in small steps")
            x, v, a, left = x1, v1, a1, left - d
            self.push += d * dia[0, 9]
        return x, v, a, loads, dia

    def step(self, x, v, a, q, cmd, dt, first=False):
        """x holds positions; rotations restart at zero every step. Returns the new state and both stages' loads.
        first: the acceleration is not known yet, which the trapezoid stage needs, so take small backward Euler steps."""
        x = x.copy()
        x[[3, 4, 5, 9, 10, 11, 15, 16, 17]] = 0
        cmd[2, 10:12] = self.up[:2]
        before = v[3:6] @ rotmat(q[0])[:, 2]
        if first:
            xn, vn, an, l2, dia = self.small(x, v, a, q, cmd, dt)
            self.rough -= 1
            self._turn_upper(self.push, dia[0, 9], before, xn, vn, q, dt)
            return xn, vn, an, self.turned(xn, q), (l2, l2), dia
        c = GAMMA * dt / 2
        t0 = self.up[2]
        try:
            xg, vg, ag, l1, d1 = self.stage(x + c * v, v + c * a, a, c, q, cmd, GAMMA * dt)
            p1 = c * (t0 + d1[0, 9])
        except Fall:
            xg, vg, ag, l1, d1 = self.small(x, v, a, q, cmd, GAMMA * dt)
            p1 = self.push
        w1, w0 = 1 / (GAMMA * (2 - GAMMA)), (1 - GAMMA) ** 2 / (GAMMA * (2 - GAMMA))
        try:
            xn, vn, an, l2, dia = self.stage(w1 * xg - w0 * x, w1 * vg - w0 * v, ag, (1 - GAMMA) / (2 - GAMMA) * dt, q, cmd, (1 - GAMMA) * dt)
            push = w1 * p1 + (1 - GAMMA) / (2 - GAMMA) * dt * dia[0, 9]  # the same rule as for the body, so that what the hips lose the upper body gains
        except Fall:
            xn, vn, an, l2, dia = self.small(xg, vg, ag, q, cmd, (1 - GAMMA) * dt)
            push = p1 + self.push
        self._turn_upper(push, dia[0, 9], before, xn, vn, q, dt)
        return xn, vn, an, self.turned(xn, q), (l1, l2), dia

    def _turn_upper(self, push, torque, before, xn, vn, q, dt):
        I = self.par[IUP]
        if I <= 0:
            return
        th, s, _ = self.up
        new = s + push / I
        after = vn[3:6] @ rotmat(qmul_(qexp_(xn[3:6]), q[0]))[:, 2]
        self.up = np.array([th + dt * ((s - before) + (new - after)) / 2, new, torque])

    @staticmethod
    def turned(xn, q):
        qn = np.stack([qmul_(qexp_(xn[6 * k + 3:6 * k + 6]), q[k]) for k in range(3)])
        return qn / np.sqrt((qn * qn).sum(1, keepdims=True))
