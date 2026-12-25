"""The same three bodies in Newton's Featherstone solver (CPU), against skier_ref.py. Two things are independent of the skier's code: the rigid-body dynamics with their
integrator, and the leg loads, which are written again here (same law, applied as outside forces at each centre of mass).
  newton/.venv/bin/python newton/skier_newton.py"""
import json, math

import numpy as np
import warp as wp

import newton

wp.config.quiet = True
G, HINGE = 9.81, 0.14


def R_of(q):                              # w x y z
    w, v = q[0], np.asarray(q[1:])
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + 2 * w * K + 2 * K @ K


def rotvec(R):
    c = np.clip((np.trace(R) - 1) / 2, -1, 1)
    a = math.acos(c)
    v = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
    return v / 2 if a < 1e-6 else v * a / (2 * math.sin(a))


cap = lambda x, m: float(np.clip(x, -m, m))
def shorten(v, m):
    k = np.linalg.norm(v)
    return v * (m / k) if k > m else v


def legs(p, R, v, w, P, u):
    """Leg loads as (force, moment about the centre of mass) for trunk, left boot, right boot. p, v: trunk centre and the two soles."""
    n, fwd = np.array(u["n"]), np.array(u["fwd"])
    left, share = np.cross(n, fwd), (u["share"], 1 - u["share"])
    flat = lambda x: x - (x @ n) * n
    up = [HINGE * R[i][:, 2] for i in (1, 2)]
    hinge = [p[i + 1] + up[i] for i in (0, 1)]
    vhinge = [v[i + 1] + np.cross(w[i + 1], up[i]) for i in (0, 1)]
    edge = [math.asin(cap(n @ R[i][:, 1], 1)) for i in (1, 2)]
    push = [p[i + 1] + u["cop"][i] * R[i + 1][:, 0] - 0.034 * math.tanh(edge[i] / 0.05) * R[i + 1][:, 1] for i in (0, 1)]
    line = p[0] - share[0] * push[0] - share[1] * push[1]
    L = np.linalg.norm(line)
    e = line / L
    axial = max(0.0, u["F"] + P["k_len"] * (u["length"] - L) - P["c_len"] * ((v[0] - share[0] * v[1] - share[1] * v[2]) @ e))
    total = axial * e + np.cross(e, u["M"]) / L
    total = total + shorten(-P["k_hip"] * flat(p[0] - (p[1] + p[2]) / 2 - np.array(u["rel"])) - P["c_hip"] * flat(v[0] - (v[1] + v[2]) / 2 - np.array(u["relv"])), P["F_hip"])
    gap, dgap = hinge[0] - hinge[1], vhinge[0] - vhinge[1]
    spread = (cap(P["k_feet"] * (u["apart"] - gap @ left) - P["c_feet"] * (dgap @ left), P["F_feet"]) * left
              + cap(P["k_feet"] / 4 * (u["ahead"] - gap @ fwd) - P["c_feet"] / 2 * (dgap @ fwd), P["F_feet"] / 2) * fwd)
    out = [[np.zeros(3), np.zeros(3)] for _ in range(3)]
    for i, s in ((0, -1), (1, 1)):
        f = shorten(share[i] * total + s * spread, P["F_max"])
        along = R[i + 1][:, 0]
        xt = flat(along) / np.linalg.norm(flat(along))
        yt = np.cross(n, xt)
        turn = math.atan2(xt @ left, xt @ fwd)
        wb = w[i + 1]
        d = u["yaw"][i] - turn
        m = (cap(P["k_edge"] * (u["edge"][i] - edge[i]) - P["c_edge"] * (wb @ xt), P["M_edge"]) * xt
             + cap(-np.cross(push[i] - hinge[i], f) @ yt + P["k_pitch"] * math.asin(cap(n @ along, 1)) - P["c_pitch"] * (wb @ yt), P["M_pitch"]) * yt
             + (cap(P["k_twist"] * math.atan2(math.sin(d), math.cos(d)) - P["c_twist"] * (wb @ n - u["spin"]), P["M_twist"]) - u["yaw_m"] / 2) * n)
        com = p[i + 1] + P["z_boot"] * R[i + 1][:, 2]
        out[0][0] += f
        out[0][1] += np.cross(hinge[i] - p[0], f) - m
        out[i + 1] = [-f, m - np.cross(hinge[i] - com, f)]
    return out


def build(P):
    b = newton.ModelBuilder(gravity=wp.vec3(0, 0, -G))
    for m, I in ((P["m_trunk"], (P["Ix"], P["Iy"], P["Iz"])), *[(P["m_boot"], (P["Ib"], 2 * P["Ib"], P["Ib"]))] * 2):
        body = b.add_link(mass=m, inertia=wp.mat33(I[0], 0, 0, 0, I[1], 0, 0, 0, I[2]))   # origin = centre of mass
        b.add_articulation([b.add_joint_free(parent=-1, child=body)])
    return b.finalize(device="cpu")


def simulate(model, P, u, start, hz):
    p, q, v, w = (np.array(x) for x in start)
    zb = P["z_boot"]
    sol = newton.solvers.SolverFeatherstone(model, angular_damping=0.0)
    a, b, ctl = model.state(), model.state(), model.control()
    jq, jd = np.zeros(21), np.zeros(18)
    for i in range(3):
        c = R_of(q[i])[:, 2] * (zb if i else 0)
        jq[7 * i:7 * i + 7] = [*(p[i] + c), *q[i][1:], q[i][0]]
        jd[6 * i:6 * i + 6] = [*(v[i] + np.cross(w[i], c)), *w[i]]
    for s in (a, b):
        s.joint_q.assign(jq.astype(np.float32)), s.joint_qd.assign(jd.astype(np.float32))
        newton.eval_fk(model, s.joint_q, s.joint_qd, s)
    out = []
    for k in range(hz + 1):
        Q, D = a.body_q.numpy().astype(float), a.body_qd.numpy().astype(float)
        R = [R_of([Q[i, 6], *Q[i, 3:6]]) for i in range(3)]
        w = D[:, 3:]
        c = [R[i][:, 2] * (zb if i else 0) for i in range(3)]
        p = np.array([Q[i, :3] - c[i] for i in range(3)])
        v = np.array([D[i, :3] - np.cross(w[i], c[i]) for i in range(3)])
        if k % (hz // 104) == 0:
            out.append((p, R))
        if k < hz:
            a.body_f.assign(np.array([np.r_[f, m] for f, m in legs(p, R, v, w, P, u)], np.float32))
            sol.step(a, b, ctl, None, 1 / hz)
            a, b = b, a
    return out


def readings(tr):
    """Boot attitude relative to the trunk (3 each) and the distance from trunk to each hinge."""
    return np.array([[*rotvec(R[0].T @ R[1]), *rotvec(R[0].T @ R[2]), *(np.linalg.norm(p[0] - p[i] - HINGE * R[i][:, 2]) for i in (1, 2))] for p, R in tr])


def main():
    d = json.load(open("out/skier_ref.json"))
    P, u = d["P"], d["cmd"]
    model, rows = build(P), []
    names = [f"{s} boot about {a}" for s in ("left", "right") for a in "xyz"] + ["left leg length", "right leg length"]
    for c in d["cases"]:
        ref = {int(h): readings([(np.array(p), [R_of(x) for x in q]) for p, q in tr]) for h, tr in c["runs"].items()}
        best = ref[6656]
        span = np.ptp(best, axis=0)
        for h, x in ref.items():
            if h != 6656:
                rows.append(dict(seed=c["seed"], code="skier", hz=h, worst=float((abs(x - best).max(0) / span).max()), each=(abs(x - best).max(0) / span).tolist()))
        for hz in (832, 1664, 3328, 6656, 13312):
            x = readings(simulate(model, P, u, c["start"], hz))
            e = abs(x - best).max(0) / span
            rows.append(dict(seed=c["seed"], code="newton", hz=hz, worst=float(e.max()), worst_in=names[int(e.argmax())], each=e.tolist()))
            print(rows[-1]["seed"], hz, f"worst {100*e.max():.2f} % in {rows[-1]['worst_in']}", " skier at the same step", [round(100 * r["worst"], 2) for r in rows if r["code"] == "skier" and r["hz"] == hz and r["seed"] == c["seed"]], flush=True)
    json.dump(dict(names=names, spans=span.tolist(), rows=rows), open("newton/results/skier_joints.json", "w"), indent=1)


if __name__ == "__main__":
    main()
