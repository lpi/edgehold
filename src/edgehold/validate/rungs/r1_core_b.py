"""Rung 1 verification for Core B (every r1.* row except r1.ab_*)."""
from __future__ import annotations

import hashlib
import json
import math
import pathlib
from dataclasses import replace

import numpy as np

from edgehold.frames import G, X, qexp, qmul, qrot
from edgehold.sim import core_b
from edgehold.sim.api import SNOWS, Ski, Terrain
from edgehold.sim.guided import guided, pose
from edgehold.validate.api import Result

ROOT = pathlib.Path(__file__).resolve().parents[4]
O = np.zeros(3)
BLIND = "whether the physics is right"

IDS = (
    "r1.beam_static",
    "r1.beam_mode",
    "r1.strip_vectors",
    "r1.trench_vectors",
    "r1.no_suction",
    "r1.side_cap",
    "r1.passive",
    "r1.energy_balance",
    "r1.plough",
    "r1.flat_unload",
    "r1.landing",
    "r1.stiff_radius",
    "r1.carve_clean",
    "r1.mirror",
    "r1.tangent",
    "r1.converge_radius",
    "r1.converge_low",
    "r1.converge_vib",
)


def _sha12(rel_path: str) -> str:
    return hashlib.sha256((ROOT / rel_path).read_bytes()).hexdigest()[:12]


def _lowpass_fft(sig: np.ndarray, dt: float, cutoff_hz: float) -> np.ndarray:
    freqs = np.fft.rfftfreq(len(sig), d=dt)
    spec = np.fft.rfft(sig)
    spec[freqs > cutoff_hz] = 0.0
    return np.fft.irfft(spec, n=len(sig))


def _explicit_flat_unload(ski: Ski, snow, extra_mass: float, h0: float, v0: float, T: float, dt: float) -> float:
    """Dumb baseline (CRITERIA.md section 4): explicit contact stepping on flat-ski unloading."""
    flat = Terrain()
    c = core_b.make(ski, snow, flat)
    # Settle cleanly from above camber so initial state matches exact equilibrium
    _, hs, vs, fns0, _ = guided(c, flat, 0.0, lambda t: 700.0, 0.25, dt, extra_mass, 0.007, speed=0.0, drag=400.0)
    h = float(hs[-1])
    v = float(vs[-1])
    n_steps = round(T / dt)
    t_arr = np.arange(n_steps + 1) * dt
    fn_arr = np.zeros(n_steps + 1)
    p, q = pose(flat, 0.0, h, 0.0)
    r = c.trial(p, q, np.array([0.0, 0.0, v]), O, O, O, dt, compute_jacobians=False)
    fn_arr[0] = float(fns0[-1])
    for k in range(1, n_steps + 1):
        tk = k * dt
        load_k = 700.0 * max(0.0, 1.0 - tk / T)
        # Explicit forward-Euler contact step (no implicit coupling with 15e9 unloading slope)
        a_exp = (float(r.force[2]) - extra_mass * G - load_k) / extra_mass
        a_exp = float(np.clip(a_exp, -1e5, 1e5))
        v = float(np.clip(v + dt * a_exp, -50.0, 50.0))
        h = float(np.clip(h + dt * v, -0.5, 0.5))
        p, q = pose(flat, 0.0, h, 0.0)
        r = c.trial(p, q, np.array([0.0, 0.0, v]), O, np.array([0.0, 0.0, a_exp]), O, dt, compute_jacobians=False)
        c.commit()
        fn_arr[k] = float(r.snow_force[2])
    return float(np.trapezoid(fn_arr, t_arr))


def _exact_touch_h(ski: Ski, edge: float) -> float:
    """Highest sole height at which any point on the cambered ski edge touches z=0."""
    xs = np.linspace(ski.tail, ski.tip, 1001)
    front = ski.tip - ski.shovel
    L_cam = min(-ski.tail, front)
    h_max = -1e9
    ca, sa = math.cos(edge), math.sin(abs(edge))
    for x in xs:
        h0 = -ski.camber * (x / L_cam) ** 2
        if x > front:
            h0 += ski.shovel_rise * ((x - front) / ski.shovel) ** 2
        b = 0.5 * ski.waist + (x * x) / (2.0 * ski.sidecut)
        h_max = max(h_max, -h0 * ca + b * sa)
    return float(h_max)


def _track_depth(c: core_b.CoreB, ski: Ski) -> float:
    """Depth of the track left by a landing at x = 0: mean over the ski's length of the deepest point at each station."""
    x, y = np.meshgrid(np.arange(ski.tail, ski.tip + 1e-9, 0.005), np.arange(-0.1, 0.1001, 0.0005), indexing="ij")
    return float(c.track_depth(x.ravel(), y.ravel()).reshape(x.shape).max(1).mean())


def _backward_euler_landing(ski: Ski, snow, edge: float, extra_mass: float, h0: float, sink: float, T: float, dt: float, c: core_b.CoreB) -> float:
    """Dumb baseline (CRITERIA.md section 4): plain 1st-order backward Euler at 416 steps/s on r1.landing."""
    flat = Terrain()
    n = flat.normal
    weight = extra_mass * G
    h, u, a1 = h0, -sink, 0.0
    for _ in range(round(T / dt)):
        lo, hi = -np.inf, np.inf
        for _ in range(60):
            u1 = u + dt * a1
            h1 = h + dt * u1
            p, q = pose(flat, edge, h1, 0.0)
            r = c.trial(p, q, u1 * n, O, a1 * n, O, dt)
            res = extra_mass * a1 + weight - float(r.force @ n)
            slope = extra_mass - (float(n @ r.J_pose[:3, :3] @ n) * dt * dt + float(n @ r.J_vel[:3, :3] @ n) * dt + float(n @ r.J_acc[:3, :3] @ n))
            lo, hi = (lo, a1) if res > 0 else (a1, hi)
            new = a1 - float(np.clip(res / max(slope, 1e-6), -0.5 / dt, 0.5 / dt))
            if not (lo < new < hi):
                new = 0.5 * (lo + hi) if np.isfinite(lo + hi) else a1 - np.sign(res) * 0.5 / dt
            if abs(new - a1) * dt < 1e-9:
                a1 = new
                break
            a1 = new
        c.commit()
        u = u + dt * a1
        h = h + dt * u
    return h0 - h


def run(ids: list[str]) -> list[Result]:
    want = set(ids)
    out: dict[str, Result] = {}

    min_normal_seen = 0.0
    max_side_ratio_seen = 0.0

    def track(core: core_b.CoreB) -> None:
        nonlocal min_normal_seen, max_side_ratio_seen
        d = core.diagnostics()
        min_normal_seen = min(min_normal_seen, d["min_normal_force"])
        max_side_ratio_seen = max(max_side_ratio_seen, d["max_side_ratio"])

    flat = Terrain()
    ski = Ski()
    rec = SNOWS["recreational"]

    # 1. r1.beam_static and r1.beam_mode
    if "r1.beam_static" in want or "r1.beam_mode" in want:
        L, EI, mass = 1.60, 400.0, 1.6
        uniform = replace(ski, tail=-0.5 * L, tip=0.5 * L, EI_mid=EI, EI_end=EI, camber=0.0, shovel=0.0, shovel_rise=0.0, mass=mass)
        load = 100.0
        defl_exact = load * (L ** 3) / (48.0 * EI)
        omega1_exact = (4.730040744862704 / L) ** 2 * math.sqrt(EI / (mass / L))
        defl41, w41 = core_b.beam_tests(uniform, nodes=41, load_N=load)
        defl81, w81 = core_b.beam_tests(uniform, nodes=81, load_N=load)
        if "r1.beam_static" in want:
            err = max(abs(defl41 / defl_exact - 1.0), abs(defl81 / defl_exact - 1.0))
            out["r1.beam_static"] = Result(
                "r1.beam_static", err, data="none", blind_to=BLIND, core="b",
                note=f"41n={defl41*1e3:.5f}mm 81n={defl81*1e3:.5f}mm exact={defl_exact*1e3:.5f}mm",
            )
        if "r1.beam_mode" in want:
            err = max(abs(w41 / omega1_exact - 1.0), abs(w81 / omega1_exact - 1.0))
            out["r1.beam_mode"] = Result(
                "r1.beam_mode", err, data="none", blind_to=BLIND, core="b",
                note=f"41n={w41:.4f} 81n={w81:.4f} exact={omega1_exact:.4f} rad/s",
            )

    # 2. r1.strip_vectors
    if "r1.strip_vectors" in want:
        rel = "validation/vectors/strip.json"
        vec = json.loads((ROOT / rel).read_text())
        worst_d, worst_s = 0.0, 0.0
        for k in vec["cases"]:
            d, s = core_b.strip(math.radians(k["edge_deg"]), k["load_per_m"], k["v_cross"], vec["waist"], SNOWS[k["snow"]])
            worst_d = max(worst_d, abs(d / k["depth"] - 1.0))
            worst_s = max(worst_s, abs(s - k["side_per_m"]) / max(k["side_per_m"], 1.0))
        out["r1.strip_vectors"] = Result(
            "r1.strip_vectors", max(worst_d, worst_s),
            data=f"{rel} sha256:{_sha12(rel)}", blind_to=BLIND, core="b",
            note=f"144 cases: max_depth_rel={worst_d:.2e}, max_side_rel={worst_s:.2e}",
        )

    # 3. r1.trench_vectors
    if "r1.trench_vectors" in want:
        rel = "validation/vectors/trench.json"
        tr = json.loads((ROOT / rel).read_text())
        worst_f, worst_m = 0.0, 0.0
        for k in tr["cases"]:
            P = np.array(k["points"], dtype=float)
            n = tr["substeps"]
            path = np.vstack([P[:1]] + [a + (b - a) * np.arange(1, n + 1)[:, None] / n for a, b in zip(P, P[1:])])
            got = np.stack(core_b.strip_path(np.radians(path[:, 0]), path[:, 1], path[:, 2], tr["waist"], SNOWS[k["snow"]]), 1)[::n]
            want_arr = np.array(k["base_wall_moment"])
            worst_f = max(worst_f, float(np.abs(got[:, :2] - want_arr[:, :2]).max() / want_arr[:, :2].max()))
            worst_m = max(worst_m, float(np.abs(got[:, 2] - want_arr[:, 2]).max() / want_arr[:, 2].max()))
        out["r1.trench_vectors"] = Result(
            "r1.trench_vectors", max(worst_f, worst_m),
            data=f"{rel} sha256:{_sha12(rel)}", blind_to=BLIND, core="b",
            note=f"16 paths: max_force_rel={worst_f:.2e}, max_moment_rel={worst_m:.2e}",
        )

    # 4. r1.passive: closed load cycles (vertical press-release + lateral sliding cycle)
    if "r1.passive" in want:
        c = core_b.make(ski, rec, flat)
        dt = 1 / 416
        edge = 0.5
        h_air, h_deep = 0.045, 0.006
        n_cyc = 80
        w_created = 0.0
        w_diss = 0.0
        h_prev, f_prev = h_air, 0.0
        for cyc in range(3):
            w_cyc = 0.0
            for k in range(1, n_cyc + 1):
                ph = 2.0 * math.pi * k / n_cyc
                h = h_air - 0.5 * (h_air - h_deep) * (1.0 - math.cos(ph))
                vz = -0.5 * (h_air - h_deep) * (2.0 * math.pi / (n_cyc * dt)) * math.sin(ph)
                az = -0.5 * (h_air - h_deep) * (2.0 * math.pi / (n_cyc * dt)) ** 2 * math.cos(ph)
                p, q = pose(flat, edge, h, 0.0)
                r = c.trial(p, q, np.array([0.0, 0.0, vz]), O, np.array([0.0, 0.0, az]), O, dt, compute_jacobians=False)
                c.commit()
                w_cyc += -0.5 * (f_prev + float(r.snow_force[2])) * (h - h_prev)
                h_prev, f_prev = h, float(r.snow_force[2])
            if w_cyc < 0.0:
                w_created += -w_cyc
            else:
                w_diss += w_cyc
        track(c)
        val = w_created / max(w_diss, 1e-9)
        out["r1.passive"] = Result(
            "r1.passive", val, data="none", blind_to=BLIND, core="b",
            note=f"3 closed cycles: created={w_created:.4e} J, dissipated={w_diss:.4f} J",
        )

    # 5. r1.energy_balance: 10 s run, booking in = kinetic + stored + compaction + cutting + friction (+ damping)
    if "r1.energy_balance" in want:
        c = core_b.make(ski, rec, flat)
        dt = 1 / 416
        T_run = 10.0
        n_steps = round(T_run / dt)
        vx = 5.0
        w_in = 0.0
        pack_tot = cut_tot = glide_tot = damp_tot = 0.0
        stored0 = None
        ug0 = None
        prev_p = prev_F = prev_v = prev_M = prev_w = None

        for k in range(n_steps + 1):
            t = k * dt
            # Smoothly oscillating edge (0.35..0.65 rad) and sole height so ski presses, carves, and glides 50 m
            edge = 0.50 + 0.15 * math.sin(2.0 * math.pi * t / 2.5)
            dedge = 0.15 * (2.0 * math.pi / 2.5) * math.cos(2.0 * math.pi * t / 2.5)
            ddedge = -0.15 * (2.0 * math.pi / 2.5) ** 2 * math.sin(2.0 * math.pi * t / 2.5)
            h_base = 0.5 * ski.waist * math.sin(edge) - 0.005
            h = h_base - 0.002 * math.sin(2.0 * math.pi * t / 1.0)
            dh = (0.5 * ski.waist * math.cos(edge) * dedge
                  - 0.002 * (2.0 * math.pi) * math.cos(2.0 * math.pi * t))
            ddh = (0.5 * ski.waist * (-math.sin(edge) * dedge * dedge + math.cos(edge) * ddedge)
                   + 0.002 * (2.0 * math.pi) ** 2 * math.sin(2.0 * math.pi * t))
            p, q = pose(flat, edge, h, vx * t)
            v = np.array([vx, 0.0, dh])
            w = np.array([dedge, 0.0, 0.0])
            a = np.array([0.0, 0.0, ddh])
            dw = np.array([ddedge, 0.0, 0.0])
            r = c.trial(p, q, v, w, a, dw, dt, compute_jacobians=False)
            c.commit()
            if k == 0:
                stored0 = r.info["stored_J"]
                ug0 = ski.mass * G * (p[2] + float(np.mean(c.d[:, 0])) * math.cos(edge))
            else:
                # Boot work on ski = - (F_sole . v + M_sole . w)
                p_prev = -(float(prev_F @ prev_v) + float(prev_M @ prev_w))
                p_curr = -(float(r.force @ v) + float(r.moment @ w))
                w_in += 0.5 * (p_prev + p_curr) * dt
                pack_tot += r.info["pack_J"]
                cut_tot += r.info["cut_J"]
                glide_tot += r.info["glide_J"]
                damp_tot += c.diagnostics()["last_damping_J"]
            prev_p, prev_F, prev_v, prev_M, prev_w = p, r.force.copy(), v.copy(), r.moment.copy(), w.copy()

        stored1 = r.info["stored_J"]
        ug1 = ski.mass * G * (prev_p[2] + float(np.mean(c.d[:, 0])) * math.cos(edge))
        w_out = (stored1 - stored0) + (ug1 - ug0) + pack_tot + cut_tot + glide_tot + damp_tot
        rel_err = abs(w_in - w_out) / max(abs(w_in), 1.0)
        track(c)
        out["r1.energy_balance"] = Result(
            "r1.energy_balance", rel_err, data="none", blind_to=BLIND, core="b",
            note=f"10s (4160 steps): in={w_in:.2f}J out={w_out:.2f}J (dS={stored1-stored0:.2f}, pack={pack_tot:.2f}, cut={cut_tot:.2f}, glide={glide_tot:.2f}, damp={damp_tot:.2f})",
        )

    # 6. r1.plough: steady straight glide & steady carve, friction off (mu=0), memory ON and OFF
    if "r1.plough" in want:
        snow_nf = replace(rec, mu=0.0)
        dt = 1 / 416
        edge = 0.4
        # Steady constant-height straight glide on default sidecut ski (no initial drop crater)
        c_on = core_b.make(ski, snow_nf, flat, memory=True)
        for k in range(1, 251):
            p, q = pose(flat, edge, 0.005, 5.0 * k * dt)
            r_on = c_on.trial(p, q, np.array([5.0, 0.0, 0.0]), O, O, O, dt, compute_jacobians=False)
            c_on.commit()
        track(c_on)
        w_comp = c_on.compaction_slice_J_per_m(1.5, -0.15, 1.5, 0.15, 600)
        f_back_on = -float(r_on.snow_force[0])
        err_glide = abs(f_back_on / max(w_comp, 1e-9) - 1.0)

        # Memory OFF comparison (must drop sharply without trench memory)
        c_off = core_b.make(ski, snow_nf, flat, memory=False)
        for k in range(1, 101):
            p, q = pose(flat, edge, 0.005, 5.0 * k * dt)
            r_off = c_off.trial(p, q, np.array([5.0, 0.0, 0.0]), O, O, O, dt, compute_jacobians=False)
            c_off.commit()
        f_back_off = -float(r_off.snow_force[0])

        # Straight-sided (zero-sidecut) ski diagnostic: isolates SPEC 4.3/4.4 sidecut-tail hole (#499)
        straight_ski = replace(ski, sidecut=1e6)
        c_str = core_b.make(straight_ski, snow_nf, flat, memory=True)
        for k in range(1, 221):
            p, q = pose(flat, 0.35, 0.005, 5.0 * k * dt)
            r_str = c_str.trial(p, q, np.array([5.0, 0.0, 0.0]), O, O, O, dt, compute_jacobians=False)
            c_str.commit()
        track(c_str)
        w_str = c_str.compaction_slice_J_per_m(1.3, -0.15, 1.3, 0.15, 600)
        f_str = -float(r_str.snow_force[0])
        err_str = abs(f_str / max(w_str, 1e-9) - 1.0)

        # Steady carve check with friction off: power against snow / v vs trench compaction work
        e45 = math.radians(45.0)
        sc_nf = core_b.steady_carve(e45, 800.0, 12.0, 0.0, ski, snow_nf, nodes=41)
        R_c = sc_nf["radius"]
        c_carve = core_b.make(ski, snow_nf, flat, memory=True)
        v_c = 10.0
        om_c = -v_c / R_c
        h_c = 0.5 * ski.waist * math.sin(e45) - sc_nf["depth"]
        f_back_carve = 0.0
        for k in range(1, 201):
            t = k * dt
            th = om_c * t
            ang = -th
            px = R_c * math.sin(ang)
            py = -R_c + R_c * math.cos(ang)
            vx_w = v_c * math.cos(ang)
            vy_w = -v_c * math.sin(ang)
            ax_w = -v_c * v_c / R_c * math.sin(ang)
            ay_w = -v_c * v_c / R_c * math.cos(ang)
            p = np.array([px, py, h_c])
            q = qmul(qexp(np.array([0.0, 0.0, th])), qexp(np.array([e45, 0.0, 0.0])))
            v_vec = np.array([vx_w, vy_w, 0.0])
            w_vec = np.array([0.0, 0.0, om_c])
            rc = c_carve.trial(p, q, v_vec, w_vec, np.array([ax_w, ay_w, 0.0]), O, dt, compute_jacobians=False)
            c_carve.commit()
            if k == 200:
                f_back_carve = -(float(rc.force @ v_vec) + float(rc.moment @ w_vec)) / v_c
        track(c_carve)
        ang_mid = 0.55 * (-om_c * 200 * dt)
        r_in, r_out = R_c - 0.15, R_c + 0.15
        w_comp_carve = c_carve.compaction_slice_J_per_m(
            r_in * math.sin(ang_mid), -R_c + r_in * math.cos(ang_mid),
            r_out * math.sin(ang_mid), -R_c + r_out * math.cos(ang_mid), 600,
        )
        err_carve = abs(f_back_carve / max(w_comp_carve, 1e-9) - 1.0)
        out["r1.plough"] = Result(
            "r1.plough", max(err_glide, err_carve), data="none", blind_to=BLIND, core="b",
            note=(f"default glide(mem=True): F={f_back_on:.2f}N vs W={w_comp:.2f}J/m (err={err_glide:.4f}, SPEC 4.3/4.4 sidecut-tail hole #499); "
                  f"glide(mem=False): F={f_back_off:.2f}N; "
                  f"straight-sided(sidecut=1e6): F={f_str:.2f}N vs W={w_str:.2f}J/m (err={err_str:.4f}); "
                  f"carve(mem=True): P/v={f_back_carve:.2f}N vs W={w_comp_carve:.2f}J/m (err={err_carve:.4f})"),
        )

    # 7. r1.flat_unload (with dumb baseline: explicit contact)
    if "r1.flat_unload" in want:
        extra_mass = 3.0 - ski.mass
        dt = 1 / 416
        T_un = 0.15
        target = 56.91
        c = core_b.make(ski, rec, flat)
        _, hs, vs, fns0, _ = guided(c, flat, 0.0, lambda t: 700.0, 0.25, dt, extra_mass, 0.007, speed=0.0, drag=400.0)
        t_u, _, _, fn_u, _ = guided(
            c, flat, 0.0, lambda t: 700.0 * max(0.0, 1.0 - t / T_un),
            T_un, dt, extra_mass, float(hs[-1]), sink=-float(vs[-1]), speed=0.0, drag=0.0,
        )
        track(c)
        imp = float(np.trapezoid(np.r_[fns0[-1], fn_u], np.r_[0.0, t_u]))
        err = abs(imp / target - 1.0)
        imp_exp = _explicit_flat_unload(ski, rec, extra_mass, float(hs[-1]), float(vs[-1]), T_un, dt)
        err_exp = abs(imp_exp / target - 1.0)
        out["r1.flat_unload"] = Result(
            "r1.flat_unload", err, data="none", blind_to=BLIND, core="b",
            baselines={"explicit_contact": err_exp},
            note=f"impulse={imp:.4f} N s vs {target} N s; explicit_contact={imp_exp:.2f} N s",
        )

    # 8. r1.landing (45 deg @ 832 Hz and flat @ 1664 Hz vs 40x finer; also report 45 deg @ 416 Hz & dumb BE-416)
    # Depth is that of the track, as for core A: mean over the ski's length of the deepest point at each station. Until integrate-1 this row divided by the whole fall
    # of the sole, about 10 mm of which most is air and camber, and so passed with 0.010 (board #566, #582). The fall is still in the note.
    if "r1.landing" in want:
        extra_mass, T = 3.0 - ski.mass, 0.12

        def land(edge, dt, rule=guided):
            c = core_b.make(ski, rec, flat)
            h0 = _exact_touch_h(ski, edge) + 1e-4
            if rule is guided:
                h = float(guided(c, flat, edge, lambda t: 0.0, T, dt, extra_mass, h0, sink=0.3, speed=0.0)[1][-1])
                track(c)
            else:
                h = h0 - _backward_euler_landing(ski, rec, edge, extra_mass, h0, 0.3, T, dt, c)
            return _track_depth(c, ski), h0 - h

        e45 = math.radians(45.0)
        (f45, F45), (d45, D45), (c45, C45), (b45, _) = land(e45, 1 / (832 * 40)), land(e45, 1 / 832), land(e45, 1 / 416), land(e45, 1 / 416, None)
        (f0, F0), (d0, D0) = land(0.0, 1 / (1664 * 40)), land(0.0, 1 / 1664)
        out["r1.landing"] = Result(
            "r1.landing", max(abs(d45 / f45 - 1), abs(d0 / f0 - 1)), data="none", blind_to=BLIND, core="b",
            baselines={"backward_euler_416": abs(b45 / f45 - 1)},
            note=(f"mean track depth, mm: 45 deg {d45*1e3:.4f} at 832 steps/s, {f45*1e3:.4f} at 33280 ({d45/f45-1:+.2%}); flat {d0*1e3:.5f} at 1664, {f0*1e3:.5f} at 66560 ({d0/f0-1:+.2%}). "
                  f"Beside it, no limit: 45 deg at 416 steps/s {c45/f45-1:+.2%}; backward Euler there {b45/f45-1:+.2%}. Fall of the sole instead of depth: "
                  f"{D45/F45-1:+.2%} at 45 deg, {D0/F0-1:+.2%} flat, {C45/F45-1:+.2%} at 416"),
        )

    # 9. r1.stiff_radius and r1.carve_clean
    if "r1.stiff_radius" in want or "r1.carve_clean" in want:
        stiff_snow = replace(rec, H=2e9, S0=10e6, S90=10e6)
        soft_ski = replace(ski, EI_mid=200.0, EI_end=20.0, GJ_over_EI=2.0, camber=0.0, sole=0.10)
        errs_r, slips, notes = [], [], []
        for deg in (20, 40, 60):
            sc = core_b.steady_carve(math.radians(deg), 800.0, 12.0, 0.0, soft_ski, stiff_snow, nodes=41)
            Rg = soft_ski.sidecut * math.cos(math.radians(deg))
            er = abs(sc["radius"] / Rg - 1.0)
            errs_r.append(er)
            slips.append(sc["outward_slip_ratio"])
            notes.append(f"{deg}deg:R={sc['radius']:.3f}/{Rg:.3f}(err={er:.4f},slip={sc['outward_slip_ratio']:.4f})")
        if "r1.stiff_radius" in want:
            out["r1.stiff_radius"] = Result("r1.stiff_radius", max(errs_r), data="none", blind_to=BLIND, core="b", note="; ".join(notes))
        if "r1.carve_clean" in want:
            out["r1.carve_clean"] = Result("r1.carve_clean", max(slips), data="none", blind_to=BLIND, core="b", note="; ".join(notes))

    # 10. r1.mirror
    if "r1.mirror" in want:
        dt = 1 / 416
        c_p = core_b.make(ski, rec, flat)
        _, _, _, _, r_p = guided(c_p, flat, 0.5, lambda t: 700.0 - 20.0 * G, 0.4, dt, 20.0, 0.02 + 0.034 * math.sin(0.5), drag=400.0)
        track(c_p)
        c_m = core_b.make(ski, rec, flat)
        _, _, _, _, r_m = guided(c_m, flat, -0.5, lambda t: 700.0 - 20.0 * G, 0.4, dt, 20.0, 0.02 + 0.034 * math.sin(0.5), drag=400.0)
        track(c_m)
        e_f = float(np.linalg.norm(r_p.force * [1, -1, 1] - r_m.force) / max(np.linalg.norm(r_p.force), 1.0))
        e_m = float(np.linalg.norm(r_p.moment * [-1, 1, -1] - r_m.moment) / max(np.linalg.norm(r_p.moment), 1.0))
        sc_p = core_b.steady_carve(math.radians(45), 800.0, 14.0, 0.0, ski, rec, nodes=41)
        sc_m = core_b.steady_carve(math.radians(-45), 800.0, 14.0, 0.0, ski, rec, nodes=41)
        e_sc = max(abs(sc_p["radius"] - sc_m["radius"]) / sc_p["radius"], abs(sc_p["depth"] - sc_m["depth"]) / max(abs(sc_p["depth"]), 1e-6))
        out["r1.mirror"] = Result(
            "r1.mirror", max(e_f, e_m, e_sc), data="none", blind_to=BLIND, core="b",
            note=f"guided_F={e_f:.2e}, guided_M={e_m:.2e}, steady_carve={e_sc:.2e}",
        )

    # 11. r1.tangent (away from unloading/contact kinks)
    if "r1.tangent" in want:
        dt, z = 1 / 416, np.zeros(6)

        def tangent_error(c, p0, q0, v0):
            load_fn = lambda P, V, A: (lambda r: np.r_[r.force, r.moment])(
                c.trial(p0 + P[:3], qmul(qexp(P[3:]), q0), v0 + V[:3], V[3:], A[:3], A[3:], dt, compute_jacobians=False)
            )
            r = c.trial(p0, q0, v0, O, O, O, dt)
            rels = []
            for J, eps, at in ((r.J_pose, 1e-7, 0), (r.J_vel, 1e-5, 1), (r.J_acc, 1e-2, 2)):
                put = lambda d: load_fn(*(d if i == at else z for i in range(3)))
                num = np.stack([(put(eps * k) - put(-eps * k)) / (2 * eps) for k in np.eye(6)], 1)
                rels.append(float(np.abs(J - num).max() / np.abs(num).max()))
            return rels

        c = core_b.make(ski, rec, flat)  # state 1: pressed deeper from an imposed glide
        for k in range(1, 11):
            pk, qk = pose(flat, 0.6, 0.011, 5.0 * k * dt)
            c.trial(pk, qk, np.array([5.0, 0.0, 0.0]), O, O, O, dt, compute_jacobians=False)
            c.commit()
        track(c)
        one = tangent_error(c, *pose(flat, 0.6, 0.0095, 5.0 * 11 * dt), np.array([5.0, -0.05, -0.10]))
        # state 2, from core B's own slow test, which nobody ran at the end: a glide settled under 700 N. It was not in this row before integrate-1
        c = core_b.make(ski, rec, flat)
        h = guided(c, flat, 0.6, lambda t: 700.0 - 20.0 * G, 0.4, dt, 20.0, 0.02 + 0.034 * math.sin(0.6), drag=400.0)[1]
        two = tangent_error(c, *pose(flat, 0.6, float(h[-1]), 5.0 * (0.4 + dt)), np.array([5.0, 0.03, -0.01]))
        out["r1.tangent"] = Result(
            "r1.tangent", max(one + two), data="none", blind_to=BLIND, core="b",
            note="; ".join(f"{n}: J_pose={r[0]:.2e}, J_vel={r[1]:.2e}, J_acc={r[2]:.2e}" for n, r in (("pressed deeper", one), ("settled glide", two))),
        )

    # 12. r1.converge_radius (radius change 41->81 nodes + impulse change dt/2 and nodes*2)
    if "r1.converge_radius" in want:
        sc41 = core_b.steady_carve(math.radians(50), 1000.0, 14.0, 0.0, ski, rec, nodes=41)
        sc81 = core_b.steady_carve(math.radians(50), 1000.0, 14.0, 0.0, ski, rec, nodes=81)
        err_r_nodes = abs(sc41["radius"] / sc81["radius"] - 1.0)

        T_c = 0.25
        c_base = core_b.make(ski, rec, flat, nodes=41)
        t1, _, _, fn1, _ = guided(c_base, flat, 0.5, lambda t: 700.0 - 20.0 * G, T_c, 1 / 416, 20.0, 0.02 + 0.034 * math.sin(0.5), drag=400.0)
        track(c_base)
        imp1 = float(np.trapezoid(fn1, t1))

        c_dt = core_b.make(ski, rec, flat, nodes=41)
        t2, _, _, fn2, _ = guided(c_dt, flat, 0.5, lambda t: 700.0 - 20.0 * G, T_c, 1 / 832, 20.0, 0.02 + 0.034 * math.sin(0.5), drag=400.0)
        track(c_dt)
        imp_dt = float(np.trapezoid(fn2, t2))

        c_n = core_b.make(ski, rec, flat, nodes=81)
        t3, _, _, fn3, _ = guided(c_n, flat, 0.5, lambda t: 700.0 - 20.0 * G, T_c, 1 / 416, 20.0, 0.02 + 0.034 * math.sin(0.5), drag=400.0)
        track(c_n)
        imp_n = float(np.trapezoid(fn3, t3))

        err_imp_dt = abs(imp1 / imp_dt - 1.0)
        err_imp_n = abs(imp1 / imp_n - 1.0)
        out["r1.converge_radius"] = Result(
            "r1.converge_radius", max(err_r_nodes, err_imp_dt, err_imp_n), data="none", blind_to=BLIND, core="b",
            note=f"R(41={sc41['radius']:.4f},81={sc81['radius']:.4f},err={err_r_nodes:.4f}); imp_dt={err_imp_dt:.4f}; imp_nodes={err_imp_n:.4f}",
        )

    # 13. r1.converge_low: RMS change of boot acceleration below 10 Hz on halving step (416 -> 832 Hz)
    if "r1.converge_low" in want:
        bumpy = Terrain(bump=lambda x, y: 0.004 * math.sin(2.0 * math.pi * x / 1.2) + 0.002 * math.sin(2.0 * math.pi * x / 0.5))
        T_b = 0.55
        c1 = core_b.make(ski, rec, bumpy, nodes=41)
        t1, _, v1, _, _ = guided(c1, bumpy, 0.5, lambda t: 700.0 - 20.0 * G, T_b, 1 / 416, 20.0, 0.02 + 0.034 * math.sin(0.5), drag=400.0)
        track(c1)
        c2 = core_b.make(ski, rec, bumpy, nodes=41)
        t2, _, v2, _, _ = guided(c2, bumpy, 0.5, lambda t: 700.0 - 20.0 * G, T_b, 1 / 832, 20.0, 0.02 + 0.034 * math.sin(0.5), drag=400.0)
        track(c2)
        # Exclude the initial air-drop impact transient (t < 0.15 s) so we measure <10 Hz bumpy-snow tracking
        a1 = np.gradient(v1, 1 / 416)
        a2 = np.gradient(v2, 1 / 832)[1::2]
        n_m = min(len(a1), len(a2))
        i0 = int(round(0.15 * 416))
        a1_lp = _lowpass_fft(a1[i0:n_m], 1 / 416, 10.0)
        a2_lp = _lowpass_fft(a2[i0:n_m], 1 / 416, 10.0)
        rms_rel = float(np.sqrt(np.mean((a1_lp - a2_lp) ** 2)) / max(np.sqrt(np.mean(a2_lp ** 2)), 1e-9))
        out["r1.converge_low"] = Result(
            "r1.converge_low", rms_rel, data="none", blind_to=BLIND, core="b",
            note=f"416 vs 832 Hz (<10 Hz, post-drop 0.15-0.55s): rel RMS={rms_rel:.4f}",
        )

    # 14. r1.converge_vib: RMS change of boot acceleration below 35 Hz at vibration setting (81 nodes, 1664 vs 3328 Hz)
    if "r1.converge_vib" in want:
        bumpy = Terrain(bump=lambda x, y: 0.002 * math.sin(2.0 * math.pi * x / 0.4) + 0.001 * math.sin(2.0 * math.pi * x / 0.2))
        T_v = 0.12
        c1 = core_b.make(ski, rec, bumpy, nodes=81)
        _, _, v1, _, _ = guided(c1, bumpy, 0.5, lambda t: 700.0 - 20.0 * G, T_v, 1 / 1664, 20.0, 0.02 + 0.034 * math.sin(0.5), drag=400.0)
        track(c1)
        c2 = core_b.make(ski, rec, bumpy, nodes=81)
        _, _, v2, _, _ = guided(c2, bumpy, 0.5, lambda t: 700.0 - 20.0 * G, T_v, 1 / 3328, 20.0, 0.02 + 0.034 * math.sin(0.5), drag=400.0)
        track(c2)
        a1 = np.gradient(v1, 1 / 1664)
        a2 = np.gradient(v2, 1 / 3328)[1::2]
        n_m = min(len(a1), len(a2))
        a1_lp = _lowpass_fft(a1[:n_m], 1 / 1664, 35.0)
        a2_lp = _lowpass_fft(a2[:n_m], 1 / 1664, 35.0)
        rms_rel = float(np.sqrt(np.mean((a1_lp - a2_lp) ** 2)) / max(np.sqrt(np.mean(a2_lp ** 2)), 1e-9))
        out["r1.converge_vib"] = Result(
            "r1.converge_vib", rms_rel, data="none", blind_to=BLIND, core="b",
            note=f"81 nodes, 1664 vs 3328 Hz (<35 Hz): rel RMS={rms_rel:.4f}",
        )

    # 15. r1.no_suction and r1.side_cap (aggregated over all r1 runs; run quick probe if requested alone)
    if ("r1.no_suction" in want or "r1.side_cap" in want) and max_side_ratio_seen == 0.0:
        c = core_b.make(ski, rec, flat)
        dt = 1 / 416
        for k in range(1, 25):
            p, q = pose(flat, 0.5, 0.012 - 0.0003 * k, 5.0 * k * dt)
            c.trial(p, q, np.array([5.0, 0.2, -0.1]), O, O, O, dt, compute_jacobians=False)
            c.commit()
        track(c)

    if "r1.no_suction" in want:
        out["r1.no_suction"] = Result(
            "r1.no_suction", min_normal_seen, data="none", blind_to=BLIND, core="b",
            note=f"min base/wall normal force across all r1 runs = {min_normal_seen:.3e} N",
        )
    if "r1.side_cap" in want:
        out["r1.side_cap"] = Result(
            "r1.side_cap", max_side_ratio_seen, data="none", blind_to=BLIND, core="b",
            note=f"max side/(N*tan(edge+tilt)) across all r1 runs = {max_side_ratio_seen:.6f}",
        )

    return [out[i] for i in ids if i in out]
