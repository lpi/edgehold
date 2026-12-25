"""Newton's Featherstone solver (CPU) against exact linear eigenvalues: pendulum chains and a boot-cuff-shank chain.

The exact side is written here from the energy of rigid links, in absolute angles; it shares nothing with Newton. Each mode is started alone and its complex rate
(decay + i 2 pi f) is read from the slope of the log of its amplitude, found with the left eigenvector.
  newton/.venv/bin/python newton/joints.py
"""
import json, math, sys

import numpy as np
import warp as wp

import newton

wp.config.quiet = True
G = 9.81
Y, X = wp.vec3(0, 1, 0), wp.vec3(1, 0, 0)


def chain_matrices(links, g, free=None):
    """Links hang from or stand on each other. link = (mass, inertia, a = pivot to centre, l = pivot to next pivot, k, c), lengths positive UP.
    Coordinates: absolute angles; with free = (mass, inertia, height of the first pivot above its centre) also the base's sideways motion and angle, first."""
    n, o = len(links), 2 if free else 0
    N = n + o
    M, K, C = np.zeros((N, N)), np.zeros((N, N)), np.zeros((N, N))
    if free:
        M[0, 0], M[1, 1] = free[0], free[1]
    for i, (m, I, a, l, k, c) in enumerate(links):
        j = np.zeros(N)                      # sideways motion of centre i per coordinate
        if free:
            j[0], j[1] = 1, free[2]
        for p in range(i):
            j[o + p] = links[p][3]
            K[o + p, o + p] -= m * g * links[p][3]
        j[o + i] = a
        K[o + i, o + i] -= m * g * a
        M += m * np.outer(j, j)
        M[o + i, o + i] += I
        d = np.zeros(N)                      # joint angle
        d[o + i] = 1
        if i:
            d[o + i - 1] = -1
        elif free:
            d[1] = -1
        K += k * np.outer(d, d)
        C += c * np.outer(d, d)
    return M, C, K


def modes(M, C, K):
    n = len(M)
    A = np.block([[np.zeros((n, n)), np.eye(n)], [-np.linalg.solve(M, K), -np.linalg.solve(M, C)]])
    lam, V = np.linalg.eig(A)
    W = np.linalg.pinv(V)
    # drop rigid-body modes, whose left vectors are not unique, and keep one of each pair
    return [(lam[i], V[:, i], W[i]) for i in np.argsort(abs(lam)) if lam[i].imag > 1e-3 and abs(lam[i]) > 0.5]


def build(links, g, axis, free=None):
    b = newton.ModelBuilder(gravity=wp.vec3(0, 0, -g))
    js, parent, up = [], -1, 0.0
    if free:
        m, I, up = free
        parent = b.add_link(mass=m, inertia=wp.mat33(I, 0, 0, 0, I, 0, 0, 0, I))
        js.append(b.add_joint_free(parent=-1, child=parent))
    for i, (m, I, a, l, k, c) in enumerate(links):
        body = b.add_link(mass=m, inertia=wp.mat33(I, 0, 0, 0, I, 0, 0, 0, I))
        js.append(b.add_joint_revolute(parent=parent, child=body, axis=axis, parent_xform=wp.transform(wp.vec3(0, 0, up), wp.quat_identity()),
                                       child_xform=wp.transform(wp.vec3(0, 0, -a), wp.quat_identity()), target_ke=k, target_kd=c))
        parent, up = body, l - a
    b.add_articulation(js)
    return b.finalize(device="cpu")


def simulate(model, q0, v0, hz, seconds, free, axis):
    """q0, v0 in the coordinates of chain_matrices. Returns the state history in the same coordinates."""
    s = +1.0 if axis is Y else -1.0          # a positive turn about y moves the top to +x, about x to -y
    side, rot = (0, 4) if axis is Y else (1, 3)
    sol = newton.solvers.SolverFeatherstone(model, angular_damping=0.0)
    st, nx, ctl = model.state(), model.state(), model.control()
    jq, jqd = model.joint_q.numpy(), model.joint_qd.numpy()
    a0, w0 = np.array(q0, float), np.array(v0, float)
    if free:
        h = a0[1] / 2 * s
        jq[:7] = 0
        jq[side], jq[3 + rot - 3], jq[6] = a0[0], math.sin(h), math.cos(h)
        jqd[:6] = 0
        jqd[side], jqd[rot] = w0[0], w0[1] * s
        jq[7:], jqd[6:] = np.diff(a0[1:]) * s, np.diff(w0[1:]) * s
    else:
        jq[:], jqd[:] = np.diff(np.r_[0, a0]) * s, np.diff(np.r_[0, w0]) * s
    for z in (st, nx):
        z.joint_q.assign(jq), z.joint_qd.assign(jqd)
    newton.eval_fk(model, st.joint_q, st.joint_qd, st)
    n = round(seconds * hz)
    H = np.empty((n + 1, 2 * len(a0)))
    for i in range(n + 1):
        q, v = st.joint_q.numpy().astype(float), st.joint_qd.numpy().astype(float)
        if free:
            ang = 2 * math.atan2(q[rot], q[6]) * s
            H[i] = np.r_[q[side], ang, ang + np.cumsum(q[7:]) * s, v[side], v[rot] * s, (v[rot] + np.cumsum(v[6:])) * s]
        else:
            H[i] = np.r_[np.cumsum(q) * s, np.cumsum(v) * s]
        if i < n:
            sol.step(st, nx, ctl, None, 1 / hz)
            st, nx = nx, st
    return H


def compare(name, links, g, axis, hz, free=None, amp=0.01):
    M, C, K = chain_matrices(links, g, free)
    model, out = build(links, g, axis, free), []
    n = len(M)
    for lam, v, w in modes(M, C, K):
        zeta = -lam.real / abs(lam)
        v = v / abs(v[:n]).max() * amp
        v = v * np.exp(-1j * np.angle(v[np.argmax(abs(v[:n]))]))
        f = lam.imag / 2 / math.pi
        T = 4 / f if zeta < 0.01 else min(4 / f, 2.5 / -lam.real)
        H = simulate(model, 2 * v.real[:n] / 2, v.real[n:], hz, T, free, axis)
        z = H @ w
        t = np.arange(len(z)) / hz
        L = np.log(abs(z)) + 1j * np.unwrap(np.angle(z))
        per = 1 / f                                              # average over the last and first period to remove the ripple inside a period
        a, b = t < per, t >= t[-1] - per
        if zeta < 0.3:
            fit = (L[b].mean() - L[a].mean()) / (t[b].mean() - t[a].mean())
        else:                                                    # gone before two periods are over: straight-line fit instead
            fit = complex(np.polyfit(t, L.real, 1)[0], np.polyfit(t, L.imag, 1)[0])
        out.append(dict(case=name, hz=hz, f_exact=f, f_newton=fit.imag / 2 / math.pi, err_f=fit.imag / lam.imag - 1, zeta=zeta,
                        decay_exact=-lam.real, decay_newton=-fit.real, err_decay=(fit.real / lam.real - 1) if zeta > 0.01 else None))
    return out


def big_swing(hz):
    """90 degree swing of a rod against the elliptic integral, by the arithmetic-geometric mean."""
    m, l = 2.0, 0.6
    a = -l / 2
    I = m * l * l / 12
    w0 = math.sqrt(m * G * l / 2 / (I + m * a * a))
    x, y = 1.0, math.cos(math.pi / 4)
    while abs(x - y) > 1e-14:
        x, y = (x + y) / 2, math.sqrt(x * y)
    T = 2 * math.pi / w0 / x
    H = simulate(build([(m, I, a, -l, 0, 0)], G, Y), [math.pi / 2], [0.0], hz, 5.2 * T, None, Y)[:, 0]
    t = np.arange(len(H)) / hz
    i = np.flatnonzero((H[:-1] > 0) & (H[1:] <= 0))
    c = t[i] + H[i] / (H[i] - H[i + 1]) / hz
    return dict(case="single pendulum, 90 deg swing", hz=hz, f_exact=1 / T, f_newton=1 / np.diff(c).mean(), err_f=T / np.diff(c).mean() - 1)


ROD = lambda m, l: (m, m * l * l / 12, -l / 2, -l, 0.0, 0.0)
# Assumed (docs/background.md): shell 3 kg, cuff 0.5 kg, shank 3.5 kg. Pitch: two hinges. Roll: the shank is fixed to the cuff.
SHELL_P, SHELL_R = (3.0, 0.50, 0.10), (3.0, 0.10, 0.10)
def boot(axis, damp):
    if axis is Y:
        return [(0.5, 0.01, 0.10, 0.20, 150.0, 2.0 * damp), (3.5, 0.05, 0.15, 0.30, 80.0, 1.5 * damp)]
    zc = (0.5 * 0.10 + 3.5 * 0.35) / 4.0
    return [(4.0, 0.01 + 0.05 + 0.5 * (0.10 - zc) ** 2 + 3.5 * (0.35 - zc) ** 2, zc, 0.5, 250.0, 2.0 * damp)]


def all_cases(hz):
    r = []
    r += compare("single pendulum", [ROD(2.0, 0.6)], G, Y, hz)
    r += compare("double pendulum", [ROD(2.0, 0.6), ROD(1.0, 0.4)], G, Y, hz)
    r += compare("five-link pendulum", [ROD(1.0, 0.3)] * 5, G, X, hz)
    r.append(big_swing(hz))
    for d, dn in ((0, "dampers off"), (1, "dampers on")):
        for ax, an in ((Y, "pitch"), (X, "roll")):
            r += compare(f"boot chain, clamped shell, {an}, {dn}", boot(ax, d), G, ax, hz)
            r += compare(f"boot chain, free shell, {an}, {dn}", boot(ax, d), 0.0, ax, hz, SHELL_P if ax is Y else SHELL_R)
    return r


def damped(hz):
    r = []
    for ax, an in ((Y, "pitch"), (X, "roll")):
        r += compare(f"boot chain, clamped shell, {an}, dampers on", boot(ax, 1), G, ax, hz)
        r += compare(f"boot chain, free shell, {an}, dampers on", boot(ax, 1), 0.0, ax, hz, SHELL_P if ax is Y else SHELL_R)
    return r


def main():
    rows = []
    for hz in (832, 416, 1664, 3328):
        rows += all_cases(hz) if hz < 3000 else damped(hz)
        print(hz, "done", flush=True)
    ok = all(abs(x["err_f"]) <= 0.01 and abs(x.get("err_decay") or 0) <= 0.01 for x in rows if x["hz"] == 832 and x.get("zeta", 0) < 0.9)
    json.dump(dict(rows=rows, pass_at_832=ok, newton=newton.__version__), open(sys.argv[1] if len(sys.argv) > 1 else "newton/results/joints.json", "w"), indent=1)
    for x in rows:
        print(f"{x['hz']:5d} {x['case']:48s} {x['f_exact']:8.3f} Hz {100*x['err_f']:+7.3f} %  zeta {x.get('zeta', 0):.3f}  decay {100*x['err_decay'] if x.get('err_decay') is not None else float('nan'):+7.3f} %")
    print("at 832 steps/s:", "PASS" if ok else "MISS")


if __name__ == "__main__":
    main()
