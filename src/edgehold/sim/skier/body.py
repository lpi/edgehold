"""Reduced skier: one trunk and two boots, joined by two massless legs, standing on two SkiCores. SPEC.md 4.5 and 4.7.

Every number that moves the skier is here or in control.py. Outside forces: gravity, air drag at the trunk, snow. Nothing else; `run()` books them and the
tests compare the book with the momentum.

Bodies: trunk (everything above the boots, mass at its own centre), left boot, right boot. A boot's reference point is the sole origin of SPEC.md section 3, so
the core's load applies there directly. The core already contains the ski's weight and inertia.

Leg i carries a force f_i from boot hinge to trunk and a moment m_i on the boot. Being massless it hands the trunk  (h_i - C) x f_i - m_i  about its centre.
Where the hip sits therefore changes no motion. The moment of a leg on the trunk about the trunk's centre is reported as hip torque.

One step is TR-BDF2, as in sim/guided.py, with all 18 accelerations unknown and both stages committed to the cores."""
from collections import namedtuple

import numpy as np
from numba import njit

from ...frames import G, qnormalise
from ..guided import GAMMA

HINGE = 0.14
AIR = 1.13

# ---- body constants (index into the vector P) ----
BODY = dict(
    m_trunk=74.0,  # kg, all above the boots. Assumed: 82 kg skier with clothes and gear minus the boots
    Ix=7.3, Iy=7.3, Iz=2.6,  # kg m^2 about the trunk's own centre: skiers A to C, segment masses at the places the suit measured (6.3 to 7.4 across, 1.4 to 2.3 about the leg line), scaled to 74 kg, plus 0.7 and 0.5 assumed for the segments themselves
    m_boot=4.0,  # kg: boot, binding, foot and lower shank. Assumed; stability is shown for 0.5 to 6
    Ib=0.03,  # kg m^2 about the boot's own centre, x and z; twice that about y. Assumed; scales with m_boot in make_params
    z_boot=0.10,  # height of the boot's centre above the running surface
    CdA=0.31,  # m^2, SPEC.md 4.6
    # joints: stiffness and damping, solved implicitly
    k_len=9000.0, c_len=1640.0,  # leg length servo, N/m and N s/m
    k_edge=1430.0, c_edge=14.0,  # edging: 25 N m/deg, the shell and cuff stiffness of SPEC.md section 6
    k_twist=438.0, c_twist=32.4,  # leg twist, N m/rad
    k_pitch=120.0, c_pitch=8.0,  # keeps an unloaded ski parallel to the snow
    k_feet=4760.0, c_feet=628.0,  # adduction: holds the distance between the feet
    k_hip=18000.0, c_hip=1530.0,  # hips: hold the light feet at their place under the heavy body, fore-aft and sideways
    # limits
    F_max=2400.0,  # N per leg
    M_edge=160.0, M_twist=70.0, M_pitch=180.0, F_feet=400.0, F_hip=400.0,
)
Body_ = namedtuple("Body_", BODY)
BASE_BOOT = 4.0

# Commands held during one step. n, fwd: snow normal and mean ski direction. F: force along the leg line. share: part carried by the left leg.
# M: moment wanted on the trunk by tilting the leg force; yaw_m: moment on the trunk about n, taken from the feet. length: from pressure point to trunk centre.
# edge, yaw, cop: per boot (rad, rad from fwd, m ahead of the boot centre). apart, ahead: left foot minus right foot, sideways and along fwd. spin: turning rate.
# rel, relv: where the trunk should be from the middle between the feet, along the snow, and how fast that moves.
Cmd = namedtuple("Cmd", "n fwd F share M yaw_m length edge yaw cop apart ahead spin rel relv")


def params(**kw):
    d = dict(BODY)
    d.update(kw)
    if set(d) != set(BODY):
        raise KeyError(set(d) - set(BODY))
    if "Ib" not in kw:
        d["Ib"] *= d["m_boot"] / BASE_BOOT
    return Body_(**{k: float(v) for k, v in d.items()})


@njit(cache=True)
def rot(q):
    w, x, y, z = q[0], q[1], q[2], q[3]
    R = np.empty((3, 3))
    R[0, 0], R[0, 1], R[0, 2] = 1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)
    R[1, 0], R[1, 1], R[1, 2] = 2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)
    R[2, 0], R[2, 1], R[2, 2] = 2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)
    return R


@njit(cache=True)
def cross(a, b):
    r = np.empty(3)
    r[0], r[1], r[2] = a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]
    return r


@njit(cache=True)
def clamp(x, m):
    return min(max(x, -m), m)


@njit(cache=True)
def wrap(x):
    return np.arctan2(np.sin(x), np.cos(x))


@njit(cache=True)
def rotq(d, q):
    """exp(d) q for a small rotation d in world axes."""
    a = np.sqrt((d * d).sum())
    s = 0.5 if a < 1e-8 else np.sin(a / 2) / a
    b0 = np.cos(a / 2)
    b = d * s
    r = np.empty(4)
    r[0] = b0 * q[0] - (b * q[1:]).sum()
    r[1:] = b0 * q[1:] + q[0] * b + cross(b, q[1:])
    return r


@njit(cache=True)
def joints(p, q, v, w, u, P, f, m, diag):
    """Leg loads for given poses (p: trunk centre, left sole, right sole), velocities and commands u. Fills f[i] (force of leg i on the trunk, the opposite
    on the boot), m[i] (moment of leg i on boot i about its hinge)."""
    n, fwd = u.n, u.fwd
    h, vh, cop, R = np.empty((2, 3)), np.empty((2, 3)), np.empty((2, 3)), np.empty((2, 3, 3))
    share = np.array([u.share, 1 - u.share])
    c, vc, edge = np.zeros(3), np.zeros(3), np.empty(2)
    for i in range(2):
        R[i] = rot(q[1 + i])
        z = R[i, :, 2] * HINGE
        h[i] = p[1 + i] + z
        vh[i] = v[1 + i] + cross(w[1 + i], z)
        edge[i] = np.arcsin(clamp((n * R[i, :, 1]).sum(), 1.0))
        # where the snow should push: the loaded edge, moved along the ski by the command
        cop[i] = p[1 + i] + u.cop[i] * R[i, :, 0] - 0.034 * np.tanh(edge[i] / 0.05) * R[i, :, 1]
        c += share[i] * cop[i]
        vc += share[i] * v[1 + i]
    side = cross(n, fwd)  # to the left of the mean ski direction, in the snow
    r = p[0] - c
    L = np.sqrt((r * r).sum())
    rh = r / L
    F = max(0.0, u.F + P.k_len * (u.length - L) - P.c_len * ((v[0] - vc) * rh).sum())
    Ftot = F * rh + cross(rh, u.M) / L
    b = p[0] - (p[1] + p[2]) / 2 - u.rel
    vb = v[0] - (v[1] + v[2]) / 2 - u.relv
    b = -P.k_hip * (b - (b * n).sum() * n) - P.c_hip * (vb - (vb * n).sum() * n)
    k = np.sqrt((b * b).sum())
    if k > P.F_hip:
        b *= P.F_hip / k
    Ftot = Ftot + b
    # adduction: an equal and opposite pair between the feet
    d, dv = h[0] - h[1], vh[0] - vh[1]
    S = clamp(P.k_feet * (u.apart - (d * side).sum()) - P.c_feet * (dv * side).sum(), P.F_feet) * side
    S = S + clamp(P.k_feet / 4 * (u.ahead - (d * fwd).sum()) - P.c_feet / 2 * (dv * fwd).sum(), P.F_feet / 2) * fwd
    for i in range(2):
        f[i] = share[i] * Ftot - (S if i == 0 else -S)  # pushing the boots apart by S pushes the trunk by -S
        k = np.sqrt((f[i] * f[i]).sum())
        if k > P.F_max:
            f[i] *= P.F_max / k
        xk = R[i, :, 0].copy()
        xt = xk - (xk * n).sum() * n
        xt /= np.sqrt((xt * xt).sum())
        yt = cross(n, xt)
        wb = w[1 + i]
        yaw = np.arctan2((xt * side).sum(), (xt * fwd).sum())
        pitch = np.arcsin(clamp((n * xk).sum(), 1.0))  # tip up is positive, which is a NEGATIVE turn about y
        me = clamp(P.k_edge * (u.edge[i] - edge[i]) - P.c_edge * (wb * xt).sum(), P.M_edge)
        mt = clamp(P.k_twist * wrap(u.yaw[i] - yaw) - P.c_twist * ((wb * n).sum() - u.spin), P.M_twist)
        mp = clamp(-(cross(cop[i] - h[i], f[i]) * yt).sum() + P.k_pitch * pitch - P.c_pitch * (wb * yt).sum(), P.M_pitch)
        m[i] = me * xt + mp * yt + (mt - 0.5 * u.yaw_m) * n
        hip = m[i] + cross(p[0] - h[i], f[i])
        diag[i, 0], diag[i, 1], diag[i, 2], diag[i, 3], diag[i, 4], diag[i, 5], diag[i, 6] = k, me, mt, mp, edge[i], yaw, np.sqrt((hip * hip).sum())


@njit(cache=True)
def internal(p, q, v, w, u, P, out):
    """Generalised joint loads on (trunk force, trunk moment, left boot force, moment about the sole origin, right ...)."""
    f, m, diag = np.empty((2, 3)), np.empty((2, 3)), np.empty((2, 7))
    joints(p, q, v, w, u, P, f, m, diag)
    out[:] = 0.0
    for i in range(2):
        z = HINGE * rot(q[1 + i])[:, 2]
        h = p[1 + i] + z
        out[0:3] += f[i]
        out[3:6] += cross(h - p[0], f[i]) - m[i]
        k = 6 + 6 * i
        out[k:k + 3] -= f[i]
        out[k + 3:k + 6] += m[i] - cross(z, f[i])


@njit(cache=True)
def inertia(q, w, a, dw, v, P, n_air, g, res, M):
    """res = mass x acceleration - gravity - air, and its derivative M with respect to (a, dw)."""
    res[:] = 0.0
    M[:] = 0.0
    R = rot(q[0])
    I = np.zeros((3, 3))
    I[0, 0], I[1, 1], I[2, 2] = P.Ix, P.Iy, P.Iz
    Iw = R @ I @ R.T
    sp = np.sqrt((v[0] * v[0]).sum())
    for k in range(3):
        M[k, k] = P.m_trunk
    res[0:3] = P.m_trunk * a[0] + 0.5 * n_air * P.CdA * sp * v[0]
    res[2] += P.m_trunk * g
    M[3:6, 3:6] = Iw
    res[3:6] = Iw @ dw[0] + cross(w[0], Iw @ w[0])
    for i in range(2):
        k = 6 + 6 * i
        R = rot(q[1 + i])
        I[0, 0], I[1, 1], I[2, 2] = P.Ib, 2 * P.Ib, P.Ib
        Iw = R @ I @ R.T
        r = R[:, 2] * P.z_boot
        C = np.array([[0.0, -r[2], r[1]], [r[2], 0.0, -r[0]], [-r[1], r[0], 0.0]])
        wb, mb = w[1 + i], P.m_boot
        ac = a[1 + i] + cross(dw[1 + i], r) + cross(wb, cross(wb, r))
        ac[2] += g
        res[k:k + 3] = mb * ac
        res[k + 3:k + 6] = Iw @ dw[1 + i] + cross(wb, Iw @ wb) + mb * cross(r, ac)
        for j in range(3):
            M[k + j, k + j] = mb
        M[k:k + 3, k + 3:k + 6] = -mb * C
        M[k + 3:k + 6, k:k + 3] = mb * C
        M[k + 3:k + 6, k + 3:k + 6] = Iw - mb * C @ C


@njit(cache=True)
def assemble(p, q, v, w, a, dw, u, P, c, want=True):
    """Residual without the cores, and its derivative with respect to the 18 accelerations, for positions = base + c velocity, velocity = base + c acceleration.
    want=False leaves the derivative out."""
    res, M, J = np.empty(18), np.empty((18, 18)), np.empty((18, 18))
    inertia(q, w, a, dw, v, P, AIR, G, res, M)
    o, o1 = np.empty(18), np.empty(18)
    internal(p, q, v, w, u, P, o)
    res -= o
    if not want:
        return res, J
    eps = 1e-6
    for k in range(18):  # moving acceleration k by eps/c moves velocity by eps and position by c eps
        b, j = k // 6, k % 6
        p1, q1, v1, w1 = p, q, v, w
        if j < 3:
            p1, v1 = p.copy(), v.copy()
            p1[b, j] += c * eps
            v1[b, j] += eps
        else:
            q1, w1 = q.copy(), w.copy()
            d = np.zeros(3)
            d[j - 3] = c * eps
            q1[b] = rotq(d, q[b])
            w1[b, j - 3] += eps
        internal(p1, q1, v1, w1, u, P, o1)
        J[:, k] = -(o1 - o) / eps * c
    return res, M + J


W1, W0 = 1 / (GAMMA * (2 - GAMMA)), (1 - GAMMA) ** 2 / (GAMMA * (2 - GAMMA))
SCALE = np.r_[np.full(3, 74.0), np.full(3, 5.0), np.tile(np.r_[np.full(3, 5.6), np.full(3, 0.3)], 2)]  # typical inertia, to weigh the residual


class Body:
    """State and stepping. p[0] is the trunk's centre, p[1], p[2] the sole origins; world components."""

    def __init__(self, cores, P, p, q, v, w):
        self.cores, self.P = cores, P
        self.p, self.q, self.v, self.w = (np.array(x, float) for x in (p, q, v, w))
        self.a, self.dw = np.zeros((3, 3)), np.zeros((3, 3))
        self.t, self.rounds, self.worst, self.fails, self.core_fails = 0.0, 0, 0.0, 0, 0
        self.r = [None, None]
        self.push = np.array([0.0, 0.0, 1.0])  # sum of the leg forces on the trunk
        self.work = np.zeros((2, 3))  # cut, pack, glide since the start, J

    def _stage(self, pb, thb, vb, wb, c, step, u):
        """Solve for the accelerations at the end of a stage. Rotation is a vector measured from self.q."""
        a, dw = self.a.copy(), self.dw.copy()

        def state(a, dw):
            v, w = vb + c * a, wb + c * dw
            return pb + c * v, np.stack([rotq(d, k) for d, k in zip(thb + c * w, self.q)]), v, w

        def full(a, dw):
            p, q, v, w = state(a, dw)
            res, J = assemble(p, q, v, w, a, dw, u, self.P, c)
            rs = []
            for i, core in enumerate(self.cores):
                r = core.trial(p[1 + i], q[1 + i], v[1 + i], w[1 + i], a[1 + i], dw[1 + i], step)
                k = slice(6 + 6 * i, 12 + 6 * i)
                res[k] -= np.r_[r.force, r.moment]
                J[k, k] -= r.J_acc + c * r.J_vel + c * c * r.J_pose
                rs.append(r)
            return res, J, rs, (p, q, v, w)

        res, J, rs, st = last = full(a, dw)
        norm = lambda r: np.sqrt(((r / SCALE) ** 2).mean())
        err = norm(res)
        best = (err, a, dw, last)
        for it in range(30):
            if err < 1e-3:  # m/s^2
                break
            d = -np.linalg.solve(J, res).reshape(3, 6)
            fac, tried = 1.0, None
            for _ in range(7):
                a1, dw1 = a + fac * d[:, :3], dw + fac * d[:, 3:]
                last = full(a1, dw1)
                e = norm(last[0])
                if tried is None or e < tried[0]:
                    tried = (e, a1, dw1, last)
                if e < (1 - 0.1 * fac) * err:
                    break
                fac *= 0.4
            stall = tried[0] > 0.98 * err
            err, a, dw, (res, J, rs, st) = tried
            if err < best[0]:
                best = tried
            self.rounds += 1
            if stall and it > 12:
                break
        err, a, dw, (res, J, rs, st) = best
        if best[3] is not last:  # the cores must commit the accepted point, so ask for it once more
            res, J, rs, st = full(a, dw)
        for core in self.cores:
            core.commit()
        if self.t > 0:  # the first step drops the skis onto the snow from a guessed height; it is cut from every result
            self.worst = max(self.worst, err)
            self.fails += err > 0.05
        self.core_fails += sum(r.info.get("rounds", 1) < 0 for r in rs)
        self.a, self.dw, self.r = a, dw, rs
        for i in range(2):
            self.work[i] += [rs[i].info["cut_J"], rs[i].info["pack_J"], rs[i].info["glide_J"]]
        return st

    def step(self, dt, u):
        p0, v0, w0, a0, dw0 = self.p, self.v, self.w, self.a, self.dw
        c = GAMMA * dt / 2
        pg, _, vg, wg = self._stage(p0 + c * v0, c * w0, v0 + c * a0, w0 + c * dw0, c, GAMMA * dt, u)
        thg = c * (w0 + wg)
        c = (1 - GAMMA) / (2 - GAMMA) * dt
        self.p, q, self.v, self.w = self._stage(W1 * pg - W0 * p0, W1 * thg, W1 * vg - W0 * v0, W1 * wg - W0 * w0, c, (1 - GAMMA) * dt, u)
        self.q = qnormalise(q)
        self.t += dt
        self.legs(u)
        self.p, self.v, self.w = self.p.copy(), self.v.copy(), self.w.copy()

    def legs(self, u):
        """Leg forces, boot moments and joint readings at the present state: force, edge moment, twist, ankle, edge, yaw, hip torque per leg."""
        self.u, self.f, self.m, self.joint = u, np.empty((2, 3)), np.empty((2, 3)), np.empty((2, 7))
        joints(self.p, self.q, self.v, self.w, u, self.P, self.f, self.m, self.joint)
        self.push = self.f.sum(0)
