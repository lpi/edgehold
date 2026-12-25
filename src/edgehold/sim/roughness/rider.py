"""One flexible ski over rough snow, carrying a boot and half a skier: what do sensors along the ski feel?

The slow motion (path, heading, edge below 1 Hz) is led by a Script. On top of it the boot is free to shake in three directions and to pitch:
  boot + binding + foot, rigid on the sole:  m_b (a_path + u'') = m_b g + ski load (core) + leg
  leg:   the load the turn needs, share(t) m (g - a_path), plus a spring and a damper to the body; the body can bob along the snow normal
  pitch: rotary inertia of boot and shank on an ankle spring and damper
Edge and yaw follow the script exactly, the body's speed is constant. TR-BDF2 as in sim/guided.py, both stages committed."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from math import cos, sin, tanh

import numpy as np

from ...frames import G, qmatrix, qmul
from ..api import Ski, Snow, Terrain, make_core
from ..guided import GAMMA
from . import real

# The ski of Beuken et al. 2024. Length and model: the paper. Where the boot sits: photo in the paper, and rigid-body fit. Sidecut 18 m, waist 98 mm: retailers' sheets.
# Mass: 2.13 kg on a reviewer's scale plus 0.41 kg of electronics (paper), spread evenly although a third of the electronics sits in one box at x = 0.31.
# EI: fitted to the ring-down of the clamped front half in the paper's Fig 7 (stiffness.py). Damping: 0.5 to 1.1 % there. Camber, shovel and GJ: guesses.
BONAFIDE = Ski(tail=-0.783, tip=1.017, waist=0.098, sidecut=18.0, EI_mid=780.0, EI_end=35.0, camber=0.004, shovel=0.20, shovel_rise=0.05, mass=2.54, damping=0.01)


@dataclass(frozen=True)
class Rider:
    """All guesses unless a source is named. SENSITIVITY below lists how far each is swept."""
    mass: float = 72.0  # kg; the paper's skiers weigh 75 and 69
    gear: float = 8.0  # kg, clothes, boots, helmet
    boot: float = 4.2  # kg on the sole: binding 1.2 (paper's 3.33 kg minus the ski), boot 2.0, foot 1.0
    outside: float = 0.65  # share of the load on the outside ski in a clear turn
    leg_k: float = 13e3  # N/m, a guess: half a skier on it bounces at about 3 Hz
    leg_zeta: float = 0.35
    pitch_I: float = 0.15  # kg m^2 about the sole, boot and part of the shank
    ankle_k: float = 600.0  # N m/rad, about 10 N m per degree
    ankle_zeta: float = 0.3


SENSITIVITY = {"boot": (3.2, 6.0), "leg_k": (6e3, 30e3), "leg_zeta": (0.15, 0.7), "ankle_k": (200.0, 2000.0), "pitch_I": (0.08, 0.3), "outside": (0.55, 0.8)}


def cross(a, b):
    """np.cross for two 3-vectors, twenty times faster."""
    a0, a1, a2 = a.tolist()
    b0, b1, b2 = b.tolist()
    return np.array([a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0])


def shake(core_name, script, bump, rider=Rider(), ski=BONAFIDE, snow=Snow(), nodes=81, rate=1664.0, slope=np.radians(12.0), T=None, progress=None, **options):
    """Simulate. Returns dict(t, fs, acc (n, 10, 3) in g at the Beuken positions in ski axes, foot kinematics, energy books, failures)."""
    terrain = Terrain(slope=slope, bump=bump)
    core = make_core(core_name, ski, snow, terrain, nodes, **options)
    Q = qmatrix(terrain.q_ws)
    g = Q.T @ np.array([0, 0, -G])
    dt = 1 / rate
    T = min(T or np.inf, script.T - 0.01)
    n_steps = int(T * rate)
    mb, m_all = rider.boot, rider.mass + rider.gear
    ms_ref = m_all / 2 - mb - ski.mass
    leg_c = 2 * rider.leg_zeta * np.sqrt(rider.leg_k * ms_ref)
    ank_c = 2 * rider.ankle_zeta * np.sqrt(rider.ankle_k * rider.pitch_I)
    times = np.stack([np.arange(n_steps) + GAMMA, np.arange(n_steps) + 1.0], 1).ravel() * dt  # both stages of every step
    flat = lambda f: np.column_stack([f(times), np.zeros(len(times))])
    pos, vel, acc = (flat(script.pos.derivative(k) if k else script.pos) for k in range(3))
    led = np.stack([f.derivative(k)(times) if k else f(times) for f in (script.heading, script.edge) for k in range(3)], 1).tolist()
    p0 = script.pos(0.0)
    read = sensor_rows(core, ski)

    def pose(j, y, yd, ydd):
        """Snow-axes kinematics of the sole from the script and the unknowns y = (ux, uy, uz, pitch)."""
        ps, dps, ddps, ed, ded, dded = led[j]
        th = float(y[3])
        cz, sz, ct, st = cos(ps), sin(ps), cos(th), sin(th)
        ax_y = np.array([-sz, cz, 0.0])
        ax_x = np.array([cz * ct, sz * ct, -st])
        w1 = np.array([0, 0, dps])
        w2 = w1 + ax_y * yd[3]
        w = w2 + ax_x * ded
        dw = np.array([0, 0, ddps]) + cross(w1, ax_y) * yd[3] + ax_y * ydd[3] + cross(w2, ax_x) * ded + ax_x * dded
        q = qmul(terrain.q_ws, qmul(np.array([cos(ps / 2), 0, 0, sin(ps / 2)]), qmul(np.array([cos(th / 2), 0, sin(th / 2), 0]), np.array([cos(ed / 2), sin(ed / 2), 0, 0]))))
        return pos[j] + y[:3], q, vel[j] + yd[:3], w, acc[j] + ydd[:3], dw, acc[j], ax_y, ed

    # unknowns z = (ux, uy, uz, pitch, body bob)
    M = np.diag([mb, mb, mb, rider.pitch_I, 1.0])
    e3 = np.array([0, 0, 1.0])
    QQ = np.zeros((6, 6))
    QQ[:3, :3] = QQ[3:, 3:] = Q

    def stage(j, step, yb, vb, c, a1):
        nonlocal failed
        best = np.inf
        damp = 1.0
        prev = None
        for it in range(60):
            v1 = vb + c * a1
            y1 = yb + c * v1
            p, q, v, w, a, dw, a_path, ax, ed = pose(j, y1, v1, a1)
            r = core.trial(Q @ p, q, Q @ v, Q @ w, Q @ a, Q @ dw, step)
            share = 0.5 - (rider.outside - 0.5) * tanh(ed / 0.17)  # right ski: outside in a left turn, where edge < 0
            ms = share * m_all - mb - ski.mass
            leg = ms * (g - a_path) - rider.leg_k * (y1[:3] - e3 * y1[4]) - leg_c * (v1[:3] - e3 * v1[4])
            R = np.empty(5)
            R[:3] = mb * a - mb * g - Q.T @ r.force - leg
            R[3] = rider.pitch_I * a1[3] - ax @ (Q.T @ r.moment) + rider.ankle_k * y1[3] + ank_c * v1[3]
            R[4] = ms * a1[4] - rider.leg_k * (y1[2] - y1[4]) - leg_c * (v1[2] - v1[4])
            size = np.abs(R / np.array([1, 1, 1, 0.15, 1])).max()
            if size < 1e-4:
                break
            if prev is not None and size > (2 if it < 6 else 0.98) * best and damp > 1e-4:  # overshoot at a kink of the contact law: go back half way
                damp *= 0.5
                a1 = prev[0] + damp * prev[1]
                continue
            best = min(best, size)
            D = np.zeros((6, 4))  # direction of a unit acceleration of each unknown
            D[:3, :3] = np.eye(3)
            D[3:, 3] = ax
            Jl = QQ.T @ (r.J_pose * c * c + r.J_vel * c + r.J_acc) @ QQ @ D
            K = M.copy()
            K[4, 4] = ms
            K[:3, :4] -= Jl[:3]
            K[3, :4] -= ax @ Jl[3:]
            s = rider.leg_k * c * c + leg_c * c
            K[0, 0] += s
            K[1, 1] += s
            K[2, 2] += s
            K[2, 4] -= s
            K[4, 2] -= s
            K[4, 4] += s
            K[3, 3] += rider.ankle_k * c * c + ank_c * c
            da = np.linalg.solve(K, -R)
            big = np.abs(da[:3]).max() * c * c / 0.02
            if big > 1:
                da /= big
            prev, damp = (a1, da), 1.0
            a1 = a1 + da
        else:
            failed += 1
            left.append(float(best))
        failed += r.info.get("rounds", 0) < 0  # core A marks a trial whose inner solve did not converge
        core.commit()
        return y1, v1, a1, r, (a, w, dw, q)

    failed, left = 0, []
    start = np.array([0, 0, 0.0, 0.0, 0.0])
    y, v, a = start.copy(), np.zeros(5), np.zeros(5)
    top = 0.0 if bump is None else float(np.max(bump(np.linspace(-0.8, 1.1, 40) + p0[0], 0 * np.linspace(-0.8, 1.1, 40) + p0[1])))
    y[2] = y[4] = top + 0.002
    out, foot, info = np.empty((n_steps, 10, 3)), np.empty((n_steps, 8)), np.empty((n_steps, 5))
    t = 0.0
    c = GAMMA * dt / 2
    w1, w0 = 1 / (GAMMA * (2 - GAMMA)), (1 - GAMMA) ** 2 / (GAMMA * (2 - GAMMA))
    for i in range(n_steps):
        yg, vg, ag, r, _ = stage(2 * i, GAMMA * dt, y + c * v, v + c * a, c, a)
        y, v, a, r, (acc_s, w, dw, q) = stage(2 * i + 1, (1 - GAMMA) * dt, w1 * yg - w0 * y, w1 * vg - w0 * v, (1 - GAMMA) / (2 - GAMMA) * dt, ag)
        t += dt
        RK = Q.T @ qmatrix(q)
        out[i] = read(RK.T @ (acc_s - g), RK.T @ w, RK.T @ dw) / G
        foot[i] = np.r_[y, r.snow_force @ terrain.normal, r.info["depth"], r.info["attack"]]
        info[i] = [r.info[k] for k in ("slip", "cut_J", "pack_J", "glide_J", "stored_J")]
        if progress and i % int(5 * rate) == 0:
            progress(f"t={t:.1f} s, failed stages {failed}")
    return dict(t=np.arange(1, n_steps + 1) * dt, fs=rate, acc=out, foot=foot, info=info, failed=failed, left=left, stages=2 * n_steps,
                setup=dict(core=core_name, nodes=nodes, rate=rate, rider=asdict(rider), ski=asdict(ski), snow=asdict(snow), V=script.V))


def sensor_rows(core, ski, x=real.X_M, height=0.025):
    """A function giving the specific force at sensors on the top of the ski in ski axes, from the sole's motion and the core's own beam state after commit."""
    nodes = np.size(core.d) // 3
    h = (ski.tip - ski.tail) / (nodes - 1)
    e = np.clip(((x - ski.tail) / h).astype(int), 0, nodes - 2)
    z = (x - ski.tail) / h - e
    N = np.stack([1 - 3 * z**2 + 2 * z**3, h * (z - 2 * z**2 + z**3), 3 * z**2 - 2 * z**3, h * (z**3 - z**2)], 1)
    dof = np.stack([3 * e, 3 * e + 1, 3 * e + 3, 3 * e + 4], 1)
    rest = ski.rest_height(x) + height

    def read(f, w, dw):
        """f + dw x r + w x (w x r) + the ski's own bending, with r = (x, 0, height of the sensor)."""
        u, ud, udd = ((N * np.ravel(b)[dof]).sum(1) for b in (core.d, core.dd, core.d2))  # core A: flat, core B: (nodes, 3)
        z = rest + u
        (w0, w1, w2), (d0, d1, d2) = w.tolist(), dw.tolist()
        wr = w0 * x + w2 * z
        return np.stack([f[0] + d1 * z + w0 * wr - (w @ w) * x + 2 * ud * w1, f[1] + d2 * x - d0 * z + w1 * wr - 2 * ud * w0, f[2] - d1 * x + w2 * wr - (w @ w) * z + udd], 1)

    return read
