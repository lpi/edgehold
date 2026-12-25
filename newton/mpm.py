"""Small blocks of snow and one rigid tool, with Newton's implicit MPM solver. Offline check only.

Tests: column (elastic, exact answer), punch (Prandtl, exact answer), cut (Tada & Kobayashi 2005), trench (press, lift, shift, press).
All are slices: the tool spans the slice and the end walls are smooth. SI inside; mm, ms, N and kPa in arguments and results.
A run is one call of `run(**settings)`; NUM holds the numerical settings that must be shared by the closed-form checks and the snow runs.

  heavy --gpu newton/.venv/bin/python newton/mpm.py --test cut --angle 45 --ys 17700 --out newton/results/x.json
"""
import argparse, json, math, os, subprocess, time

import numpy as np
import warp as wp

import newton
from newton.solvers import SolverImplicitMPM

wp.config.quiet = True
mm = 1e-3
NUM = dict(dx=1.0, dt=0.05, ppc=2, jitter=0.25, iters=150, tol=1e-5, solver="gauss-seidel", carry="unconverged",
           vbasis="Q1", sbasis="P1d", cbasis="pic", scheme="pic", warm="auto", E=2e7, nu=0.3, damping=0.0, height=30.0, slice=4.0, seed=1)
MAT = dict(mu=0.0, py=1e15, tyr=1.0, ys=2e4, hard=0.0, dil=0.0, Jp0=1.0, density=554.0, rate_n=0.0, rate_len=1.0, rate_cell=False)
M2 = dict(mu=0.5, py=1.4e6, tyr=0.2, ys=0.0, hard=5.0, dil=1.0, Jp0=0.975)   # Newton's snow-ball example
CASE = dict(test="cut", angle=45.0, depth=5.0, speed=3.0, travel=230.0, width=16.0, face=62.0, toolmu=0.0, shift=0.0, deeper=0.0, length=None, device=None, out=None, frames=0)


@wp.kernel
def rate_strength(grad: wp.array[wp.mat33], k1: float, n: float, length: float, ys: wp.array[float]):
    """k = k1 (slip speed / 1 m/s)^n, slip speed = engineering shear rate x length. Averaged with the last step's value on a log scale."""
    i = wp.tid()
    d = 0.5 * (grad[i] + wp.transpose(grad[i]))
    d = d - (wp.trace(d) / 3.0) * wp.identity(n=3, dtype=float)
    slip = wp.max(wp.sqrt(2.0 * wp.ddot(d, d)) * length, 1.0e-3)
    ys[i] = wp.sqrt(ys[i] * k1 * wp.pow(slip, n))


def gpu_mib():
    try:
        o = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10).stdout
        return next((int(l.split(",")[1]) for l in o.splitlines() if int(l.split(",")[0]) == os.getpid()), None)
    except Exception:
        return None


def run(**kw):
    a = {**NUM, **MAT, **CASE, **kw}
    c = argparse.Namespace(**a)
    dx, dt, sp = c.dx * mm, c.dt * 1e-3, c.dx * mm / c.ppc
    # bed length along y
    if c.length is None:
        c.length = {"column": 20.0, "punch": 100.0, "cut": max(300.0, c.travel + 100.0), "trench": 100.0}[c.test]
    n = np.round(np.array([c.slice, c.length, c.height]) * mm / sp).astype(int)
    q = np.stack(np.meshgrid(*[(np.arange(k) + 0.5) * sp for k in n], indexing="ij"), -1).reshape(-1, 3)
    q[:, 0] -= n[0] * sp / 2
    q[:, 1] -= n[1] * sp / 2
    q += np.random.default_rng(c.seed).uniform(-c.jitter, c.jitter, q.shape) * sp
    top, hx, hy = n[2] * sp, n[0] * sp / 2, n[1] * sp / 2

    b = newton.ModelBuilder()
    SolverImplicitMPM.register_custom_attributes(b)
    b.add_particles(pos=q.tolist(), vel=np.zeros_like(q).tolist(), mass=[c.density * sp**3] * len(q), radius=[sp / 2] * len(q))
    ang = math.radians(c.angle) if c.test in ("cut", "trench") else 0.0
    W = {"column": 2 * hy, "punch": c.width * mm}.get(c.test, c.face * mm)
    T = 10 * mm
    Cfg = newton.ModelBuilder.ShapeConfig
    body = b.add_body(is_kinematic=True, label="tool")
    # the box corner is the edge: base along +y, thickness along +z, then tilted about x
    b.add_shape_box(body, xform=wp.transform(wp.vec3(0, W / 2, T / 2), wp.quat_identity()), hx=4 * hx, hy=W / 2, hz=T / 2,
                    cfg=Cfg(mu=c.toolmu, density=0.0))
    b.add_shape_plane(xform=wp.transform_identity(), width=0, length=0, cfg=Cfg(mu=0.0 if c.test == "column" else 0.5))
    wall = lambda p, h: b.add_shape_box(-1, xform=wp.transform(wp.vec3(*p), wp.quat_identity()), hx=h[0], hy=h[1], hz=h[2],
                                        cfg=Cfg(mu=0.0))
    for s in (-1, 1):
        wall((s * (hx + 0.05), 0, 0), (0.05, 0.5, 0.5))
        if c.test == "column":
            wall((0, s * (hy + 0.05), 0), (0.5, 0.05, 0.5))
    model = b.finalize(device=c.device)
    ys0 = 1e12 if c.test == "column" else c.ys
    for name, v in dict(young_modulus=c.E, poisson_ratio=c.nu, damping=c.damping, friction=c.mu, yield_pressure=c.py if c.test != "column" else 1e15,
                        tensile_yield_ratio=c.tyr, yield_stress=ys0, hardening=c.hard if c.test != "column" else 0.0, dilatancy=c.dil).items():
        getattr(model.mpm, name).fill_(v)
    # one cell of fixed snow: at both ends (punch, trench), or along the base with both ends free, as the specimen of Tada & Kobayashi was held (cut)
    fixed = np.zeros(len(q), bool) if c.test == "column" else q[:, 2] < dx if c.test == "cut" else np.abs(q[:, 1]) > hy - dx
    if fixed.any():
        model.particle_mass[wp.array(np.flatnonzero(fixed), dtype=wp.int32, device=model.device)].fill_(0.0)
    s0, s1 = model.state(), model.state()
    for s in (s0, s1):
        s.mpm.particle_Jp.fill_(c.Jp0)
    solver = SolverImplicitMPM(model, config=SolverImplicitMPM.Config(
        voxel_size=dx, max_iterations=c.iters, tolerance=c.tol, solver=tuple(c.solver.split(",")), carry_residual_strain=c.carry,
        velocity_basis=c.vbasis, strain_basis=c.sbasis, collider_basis=c.cbasis, integration_scheme=c.scheme, warmstart_mode=c.warm))
    body_of = solver.collider_body_index.numpy()
    rot = [*wp.quat_from_axis_angle(wp.vec3(1, 0, 0), ang)]
    log, ms, frames, t = [], [], [], 0.0
    pos = [-20 * mm, 0.0]  # depth of the edge, y of the edge

    def go(depth_to, y_to, seconds):
        """Move the edge in a straight line at constant speed."""
        nonlocal s0, s1, t
        k = max(1, round(seconds / dt))
        vz, vy = (depth_to - pos[0]) / (k * dt), (y_to - pos[1]) / (k * dt)
        first = len(log)
        for _ in range(k):
            pose = np.array([[0, pos[1], top - pos[0], *rot]], np.float32)   # pose at the start of the step; the velocity carries it through
            twist = np.array([[0, vy, -vz, 0, 0, 0]], np.float32)
            for s in (s0, s1):
                s.body_q.assign(pose), s.body_qd.assign(twist)
            t0 = time.perf_counter()
            solver.step(s0, s1, None, None, dt)
            imp, _, ids = solver.collect_collider_impulses(s1)
            imp, ids = imp.numpy(), ids.numpy()
            if c.rate_n:
                wp.launch(rate_strength, len(q), inputs=[s1.mpm.particle_qd_grad, c.ys, c.rate_n, (c.dx if c.rate_cell else c.rate_len) * mm],
                          outputs=[model.mpm.yield_stress], device=model.device)
            ms.append((time.perf_counter() - t0) * 1e3)
            s0, s1 = s1, s0
            hit = ids >= 0
            hit[hit] = body_of[ids[hit]] == body
            f = imp[hit].sum(0) / dt
            pos[0] += vz * dt
            pos[1] += vy * dt
            t += dt
            log.append([t * 1e3, pos[0] / mm, pos[1] / mm, float(f[1]), float(f[2])])
        pos[0], pos[1] = depth_to, y_to
        if c.frames:
            frames.append((s0.particle_q.numpy()[:, 1:] / mm, s0.mpm.particle_Jp.numpy(), pos[0] / mm, pos[1] / mm))
        return np.array(log[first:])

    w = c.slice * mm
    r = {}
    if c.test == "column":
        z0 = s0.particle_q.numpy()[:, 2].copy()
        M = c.E * (1 - c.nu) / ((1 + c.nu) * (1 - 2 * c.nu))
        area = 4 * hx * hy
        pos[:] = 0.0, -hy    # start at rest on the surface: an approach move would strike the snow
        go(0, -hy, 0.001)
        F, X = [], []
        for e in (0.0025, 0.005, 0.0075, 0.01):
            go(e * top, -hy, (e * top - pos[0]) / 0.05)
            h = go(e * top, -hy, 0.004)
            F.append(float(h[len(h) // 2:, 4].mean())), X.append(M * e * area)
        r.update(force_N=F, exact_N=X, slope=float(np.polyfit(X, F, 1)[0]), slope0=float(np.dot(X, F) / np.dot(X, X)))
        # where the strain and the stress are: per layer 1/10 of the height, displacement and vertical stress relative to the exact ones at 1 % strain
        lay = np.minimum((z0 / top * 10).astype(int), 9)
        dz, sz = z0 - s0.particle_q.numpy()[:, 2], -s0.mpm.particle_stress.numpy()[:, 2, 2]
        r["layers"] = [[round(float(z0[lay == k].mean() / mm), 3), round(float(dz[lay == k].mean() / (0.01 * z0[lay == k].mean())), 4),
                        round(float(sz[lay == k].mean() / (0.01 * M)), 4)] for k in range(10)]
    elif c.test == "punch":
        pos[:] = 0.0, -W / 2
        go(0, -W / 2, 0.001)
        h = go(c.depth * mm, -W / 2, c.depth * mm / c.speed)
        late = h[:, 1] > 0.75 * c.depth
        p = float(h[late, 4].mean() / (w * W) / 1e3)
        r.update(pressure_kPa=p, exact_kPa=(2 + math.pi) * c.ys / 1e3, ratio=p * 1e3 / ((2 + math.pi) * c.ys))
    elif c.test == "cut":
        y0 = -hy - dx
        pos[0], pos[1] = c.depth * mm, y0
        parts = max(1, int(c.frames))        # with frames = n the shape of the snow is kept n times on the way
        h = np.concatenate([go(c.depth * mm, y0 + (i + 1) / parts * c.travel * mm, c.travel / parts * mm / c.speed) for i in range(parts)])
        A, s = w * c.depth * mm * 1e3, h[:, 2] - y0 / mm
        PH, PV = -h[:, 3] / A, h[:, 4] / A
        win = lambda lo, hi: [float(x[(s > lo) & (s <= hi)].mean()) for x in (PH, PV)] if c.travel >= hi - 1e-6 else None
        r["primary"] = win(35, 45)
        r["windows"] = {str(m): win(m - 5, m + 5) for m in (10, 20, 30, 45, 60, 75, 100, 125, 175, 200, 225)}
        r["windows"].update({"150": win(125, 175), "long": win(25, 175)})
        if r["primary"]:
            r.update(PH_kPa=r["primary"][0], PV_kPa=r["primary"][1], up_deg=math.degrees(math.atan2(r["primary"][1], r["primary"][0])))
    else:  # trench. forces in N per mm of edge; positive side force pushes the tool to +y (the base side)
        v, e = c.speed, c.depth * mm
        pos[:] = 0.0, 0.0
        go(0, 0, 0.001)
        seg = {"press": go(e, 0, e / v)}
        if c.shift is not None:
            fast = 2.0                      # m/s, only in the air: the snow is touched at the test speed
            seg["lift"] = go(-1 * mm, 0, (e + 1 * mm) / v)
            go(-8 * mm, 0, 7 * mm / fast)
            if c.shift:
                go(-8 * mm, c.shift * mm, abs(c.shift) * mm / fast)
            go(-4 * mm, c.shift * mm, 4 * mm / fast)
            seg["down"] = go(0, c.shift * mm, 4 * mm / v)
            seg["again"] = go(e, c.shift * mm, e / v)
        if c.deeper:
            seg["deeper"] = go(e + c.deeper * mm, pos[1], c.deeper * mm / v)
        r["segments"] = {k: dict(depth=h[:, 1].round(4).tolist(), side=(h[:, 3] / c.slice).round(4).tolist(),
                                 vert=(h[:, 4] / c.slice).round(4).tolist()) for k, h in seg.items()}
    J = s0.mpm.particle_Jp.numpy()
    x = np.array(ms[5:] or ms)
    r.update(finite=bool(np.isfinite(s0.particle_q.numpy()).all() and np.isfinite(J).all()), Jp=[float(J.min()), float(np.median(J)), float(J.max())],
             particles=len(q), steps=len(ms), step_ms=float(np.median(x)), wall_s=float(sum(ms) / 1e3), gpu_MiB=gpu_mib())
    if c.test == "cut":
        every = max(1, len(log) // 300)
        r["curve_mm_kPa"] = [[round(float(np.mean(v[i:i + every])), 3) for v in (s, PH, PV)] for i in range(0, len(s), every)]
    if c.test in ("column", "punch"):
        k = max(1, len(log) // 200)
        r["history"] = [[round(x, 4) for x in l] for l in log[::k]]
    if c.frames:
        np.savez_compressed(c.out.replace(".json", ".npz"), **{f"{k}{i}": v for i, f in enumerate(frames) for k, v in zip("qJdy", f)})
    d = dict(args=vars(c), result=r, versions=dict(newton=newton.__version__, warp=wp.__version__))
    if c.out:
        os.makedirs(os.path.dirname(c.out) or ".", exist_ok=True)
        json.dump(d, open(c.out, "w"))
    return d


def main():
    p = argparse.ArgumentParser()
    for k, v in {**NUM, **MAT, **CASE}.items():
        if isinstance(v, bool):
            p.add_argument("--" + k, action="store_true")
        else:
            p.add_argument("--" + k, type=str if v is None and k != "length" else type(v) if v is not None else float, default=v)
    p.add_argument("--m2", type=float, default=None, help="Newton's snow-ball material, strength scaled by this factor")
    a = vars(p.parse_args())
    f = a.pop("m2")
    if f:
        a.update(M2, py=M2["py"] * f)
    r = run(**a)["result"]
    print(json.dumps({k: v for k, v in r.items() if k not in ("curve_mm_kPa", "segments", "history")}))


if __name__ == "__main__":
    main()
