"""Model, parameter, motion, and data-hygiene saboteurs (S1-S4, S7-S9, S11).

Covers the model-altering saboteurs from CRITERIA.md section 5:
  S1  snow_twin           : (4 * H, 2 * S0) snow twin and (10 * H) shear-branch twin
  S2  plain_circle        : zero-snow-physics circular arc / R * cos(edge) model
      glide_only_motion   : point-mass / glide-friction-only energy loss (no cutting/compaction)
  S3  double_speed        : same spatial path traversed at 2x speed (or retimed split)
  S4  explicit_bounce     : explicit unilateral flat-ski contact creating ~30% fake impulse
      first_order_landing : plain backward Euler landing at 416 Hz (too shallow)
  S7  hidden_plane_tilt   : tilts snow normal n by +-tilt_deg with identical world trajectory
      cuff_pitch_in_step  : 4.6 deg cuff pitch at 90 deg phase (in step with heading)
  S8  true_asymmetry      : true 8 deg left/right edge difference
  S9  crooked_strap       : -10 to +20 deg constant strap roll on one boot
      speed_only_motion   : speed-only change with fixed technique
  S11 data_hygiene        : synthetic duplicate zip, clipped recording, commercial score check
"""
from __future__ import annotations

import copy
import math
import zipfile
from dataclasses import replace

import numpy as np

from ...frames import G, X, Y, Z, qaxis, qrot
from ...motion import Motion
from ...sim.api import SNOWS, Ski, Snow, Terrain


# ---------------------------------------------------------------- S1: snow twin (4*H, 2*S0)

def snow_twin(snow: Snow | str = "race", h_mult: float = 4.0, s0_mult: float = 2.0) -> Snow:
    """S1: Return the (4*H, 2*S0) snow twin (or custom multipliers).

    In uncoupled Moessner laws, (4*H, 2*S0) gives identical lateral force at half depth;
    on giant slalom paths (`r4b`), snow strength barely moves total loss (<0.01) while
    track depth (`r3c`) and pressing (`r2a`) separate it.
    """
    base = SNOWS[snow] if isinstance(snow, str) else snow
    return replace(base, H=base.H * float(h_mult), S0=base.S0 * float(s0_mult))


def shear_branch_twin(snow: Snow | str = "recreational", h_mult: float = 10.0) -> Snow:
    """S1 variant: 10x H on recreational snow where S0 governs depth."""
    return snow_twin(snow, h_mult=h_mult, s0_mult=1.0)


# ---------------------------------------------------------------- S2: plain circle, R*cos(edge), glide only

def cosine_radius(edge_rad: float | np.ndarray, sidecut_m: float = 12.5) -> np.ndarray | float:
    """S2: Zero-snow-physics Howe cosine carving rule R = sidecut * cos(edge)."""
    return sidecut_m * np.cos(edge_rad)


def plain_circle_arc(start_xy: tuple[float, float], heading_rad: float, radius_m: float, length_m: float, n: int = 2000) -> np.ndarray:
    """S2: Pure circular arc from start_xy with initial heading_rad curving left with radius_m."""
    c = np.array(start_xy, float) + radius_m * np.array([-math.sin(heading_rad), math.cos(heading_rad)])
    q = np.linspace(0.0, min(2 * math.pi, length_m / radius_m), n) + heading_rad
    return c + radius_m * np.c_[np.sin(q), -np.cos(q)]


def glide_only_motion(motion: Motion, mu: float = 0.054, cda: float = 0.31, rho: float = 1.13) -> Motion:
    """S2 / r4b dumb model: rebuild energy along the SAME spatial path with glide friction ONLY (no cutting/compaction).

    Produces a Motion whose spatial path matches `motion` (so path-only checks like peak_load / force_tilt
    barely notice at matched speed) while its snow loss coefficient collapses to ~mu (0.054 vs real ~0.16).
    """
    if motion.com is None:
        raise ValueError("glide_only_motion requires Motion.com")
    m = copy.deepcopy(motion)
    mass = float(m.meta.get("mass_kg", 80.0))
    dt = float(m.t[1] - m.t[0])
    # Integrate speed along the given COM trajectory using gravity + air drag + glide friction mu*N ONLY
    com = np.asarray(m.com, float)
    ds_vec = np.diff(com, axis=0)
    ds = np.linalg.norm(ds_vec, axis=1)
    # Use real speed & normal load magnitude to compute glide-only energy dissipation
    v_real = np.gradient(com, dt, axis=0)
    a_real = np.gradient(v_real, dt, axis=0)
    f_spec = a_real + G * Z
    load_n = mass * np.linalg.norm(f_spec, axis=1)
    speed_real = np.linalg.norm(v_real, axis=1)

    # Re-synthesize COM height/speed so that -d(v^2/2 + g*z) = (mu*load + 0.5*rho*cda*v^2)*ds / mass
    e0 = 0.5 * speed_real[0] ** 2 + G * com[0, 2]
    air_force = 0.5 * rho * cda * speed_real ** 2
    loss_per_m = (mu * load_n + air_force) / mass
    e_glide = e0 - np.r_[0.0, np.cumsum(0.5 * (loss_per_m[:-1] + loss_per_m[1:]) * ds)]
    # Keep horizontal path identical; adjust com z so mechanical energy equals e_glide at the same speeds
    z_new = (e_glide - 0.5 * speed_real ** 2) / G
    com_new = com.copy()
    com_new[:, 2] = z_new
    glide_w = 0.5 * mu * load_n * speed_real
    zeros = np.zeros((len(m.t), 2))
    return replace(
        m,
        com=com_new,
        cut_W=zeros,
        pack_W=zeros,
        glide_W=np.stack([glide_w, glide_w], axis=1),
        meta={**m.meta, "saboteur": "S2_glide_only", "helper_W": "none", "com_lowpass_hz": None},
    )


# ---------------------------------------------------------------- S3: double speed (same path, 2x faster)

def double_speed(motion: Motion, factor: float = 2.0) -> Motion:
    """S3: Traverse the EXACT same spatial path at `factor` times the speed (default 2x).

    Every position p(s), com(s), attitude q(s), and snow normal n(s) lies on the exact same spatial curve,
    so any pure spatial-distance metric (Eq. 8 nearest-point deviation) reads 0.0 m error, while time,
    velocity (x factor), acceleration (x factor^2), and energy loss fail cleanly.
    """
    f = float(factor)
    if f <= 0:
        raise ValueError("factor must be positive")
    t_new = motion.t[0] + (motion.t - motion.t[0]) / f
    turns_new = [
        {**tr, "t0": float(motion.t[0] + (tr["t0"] - motion.t[0]) / f), "t1": float(motion.t[0] + (tr["t1"] - motion.t[0]) / f)}
        for tr in motion.turns
    ]
    return replace(
        motion,
        t=t_new,
        v=motion.v * f,
        w=motion.w * f,
        a=motion.a * (f * f),
        dw=motion.dw * (f * f),
        slip=None if motion.slip is None else motion.slip * f,
        cut_W=None if motion.cut_W is None else motion.cut_W * f,
        pack_W=None if motion.pack_W is None else motion.pack_W * f,
        glide_W=None if motion.glide_W is None else motion.glide_W * f,
        turns=turns_new,
        meta={**motion.meta, "saboteur": f"S3_speed_x{f:g}"},
    )


def retime_path(t: np.ndarray, factor: float = 2.0) -> np.ndarray:
    """S3 helper for trajectory-only rungs (e.g. r4a sledge run time): same path, time divided by factor."""
    return t[0] + (t - t[0]) / float(factor)


# ---------------------------------------------------------------- S4: explicit bounce & first-order landing

def explicit_bounce(
    dt: float = 1 / 416,
    duration: float = 0.15,
    mass: float = 3.0,
    load0: float = 700.0,
    snow: Snow | None = None,
    ski: Ski | None = None,
) -> dict:
    """S4a: Explicit symplectic Euler on a flat ski unloading from load0 to 0 N in `duration` s.

    Reproduces sim-arch #75: stays finite (no NaNs!) while unilateral explicit contact bounces on stiff
    unloading (K_u = 15 MPa/mm), silently injecting ~+25% to +80% fake vertical impulse vs exact 56.91 N s.
    """
    snow = snow or SNOWS["recreational"]
    ski = ski or Ski()
    area = (ski.tip - ski.tail) * ski.waist  # flat ski contact area, m^2
    K_u = max(snow.Ku, 10.0 * snow.H)
    H, S0 = snow.H, snow.S0

    # Equilibrium starting depth under load0 + mass*g on fresh snow
    p_eq = (load0 + mass * G) / area
    z_max = min(p_eq / H, S0 / H) if p_eq < S0 else S0 / H + 1e-4
    z = z_max  # depth positive downward
    vz = 0.0   # downward velocity
    n_steps = int(round(duration / dt))
    impulse = 0.0
    max_bounce_m = 0.0

    for i in range(n_steps):
        t = i * dt
        ext_load = max(0.0, load0 * (1.0 - t / duration))
        if z <= 0.0:
            p = 0.0
        elif z >= z_max:
            p = min(H * z, S0)
            z_max = z
        else:
            p = max(0.0, min(H * z_max, S0) - K_u * (z_max - z))
        f_snow = area * p
        impulse += f_snow * dt
        az = (ext_load + mass * G - f_snow) / mass
        vz += az * dt
        z += vz * dt
        if z < 0.0:
            max_bounce_m = max(max_bounce_m, -z)

    exact_impulse = 0.5 * load0 * duration + mass * G * duration  # 52.50 + 4.4145 = 56.9145 N s
    rel_err = abs(impulse - exact_impulse) / exact_impulse
    return dict(
        impulse_Ns=float(impulse),
        exact_Ns=float(exact_impulse),
        rel_err=float(rel_err),
        max_bounce_mm=float(max_bounce_m * 1e3),
        dt=float(dt),
        finite=bool(math.isfinite(impulse)),
    )


def first_order_landing(
    dt: float = 1 / 416,
    v0: float = 0.3,
    edge_deg: float = 45.0,
    mass: float = 3.0,
    snow: Snow | None = None,
    ski: Ski | None = None,
    ref_mult: int = 40,
) -> dict:
    """S4b: Plain backward Euler landing of a 3 kg rigid ski at v0 = 0.3 m/s on recreational snow.

    Reproduces snow-a #128 / SPEC 4.5: unconditionally stable, zero NaNs, yet lands >20% too shallow
    at 416 steps/s compared to a 40x finer reference step.
    """
    snow = snow or SNOWS["recreational"]
    ski = ski or Ski()
    L = ski.tip - ski.tail
    W = ski.waist
    a = math.radians(edge_deg)
    H, S0, K_u = snow.H, snow.S0, max(snow.Ku, 10.0 * snow.H)

    def _force(e: float, e_max: float) -> float:
        if e <= 0.0:
            return 0.0
        # Fresh loading base + wall (held vertical guide)
        if a < 1e-4:
            if e >= e_max:
                p = min(H * e, S0)
            else:
                p = max(0.0, min(H * e_max, S0) - K_u * (e_max - e))
            return L * W * p
        # Exact clipped-interval integral for base + wall on a rigid strip at edge angle a
        sa, ca = math.sin(a), math.cos(a)
        def _I(z: float) -> float:
            if z <= 0.0:
                return 0.0
            zc = S0 / H
            return 0.5 * H * z * z if z <= zc else 0.5 * H * zc * zc + S0 * (z - zc)
        wb = min(W, e / sa)
        Fb = (_I(e) - _I(e - wb * sa)) / sa
        ww = min(ski.sidewall, e / ca)
        Fw = (_I(e) - _I(e - ww * ca)) / ca
        f_load = L * (Fb * ca + Fw * sa)
        if e >= e_max:
            return f_load
        # Unloading stiffness along vertical
        f_peak = _force(e_max, e_max)
        return max(0.0, f_peak - L * (wb * ca + ww * sa) * K_u * (e_max - e))

    def _run_be(step_dt: float) -> float:
        e, v, e_max = 0.0, float(v0), 0.0
        t_end = 0.08
        for _ in range(int(round(t_end / step_dt))):
            # Backward Euler: v_new = v + dt*(g - F(e_new)/m), e_new = e + dt*v_new
            # Solve r(e_new) = (e_new - e)/dt^2 - v/dt - g + F(e_new)/m = 0 by bisection/Newton
            lo = max(-0.05, e + step_dt * v - 0.02)
            hi = max(e + step_dt * max(v, 0.0) + step_dt * step_dt * G + 1e-4, e + 0.02)
            def res(en: float) -> float:
                return (en - e) / (step_dt * step_dt) - v / step_dt - G + _force(en, max(e_max, en)) / mass
            while res(lo) > 0:
                lo -= 0.02
            while res(hi) < 0:
                hi += 0.02
            for _ in range(50):
                mid = 0.5 * (lo + hi)
                if res(mid) > 0:
                    hi = mid
                else:
                    lo = mid
            e_new = 0.5 * (lo + hi)
            v = (e_new - e) / step_dt
            e = e_new
            e_max = max(e_max, e)
        return float(e_max)

    d_coarse = _run_be(dt)
    d_ref = _run_be(dt / ref_mult)
    rel_err = abs(d_coarse - d_ref) / max(d_ref, 1e-12)
    return dict(
        depth_mm=d_coarse * 1e3,
        ref_depth_mm=d_ref * 1e3,
        rel_err=float(rel_err),
        dt=float(dt),
        edge_deg=float(edge_deg),
    )


# ---------------------------------------------------------------- S7: hidden plane tilt & phase-locked cuff pitch

def hidden_plane_tilt(motion: Motion, tilt_deg: float = 6.0) -> Motion:
    """S7: Tilt the local snow normal `n` across the fall line by `tilt_deg` WITHOUT changing
    world trajectory (p, q, v, w, a, dw, phi, lam) at all.

    Because IMU specific force and angular velocity depend ONLY on (p, q, v, w, a, dw, phi, lam)
    and gravity G*Z — never on `m.n` — two scenes with +6 deg and -6 deg cross-slope tilt produce
    BIT-FOR-BIT IDENTICAL .skr bytes (with GNSS disabled or identical) while their true peak edge
    differs by 12 deg!
    """
    q_tilt = qaxis(X, -math.radians(tilt_deg))
    n_new = qrot(np.broadcast_to(q_tilt, (len(motion.t), 2, 4)), motion.n)
    n_new = n_new / np.linalg.norm(n_new, axis=-1, keepdims=True)
    return replace(motion, n=n_new, meta={**motion.meta, "saboteur": f"S7_plane_tilt_{tilt_deg:+.1f}deg"})


def hidden_mounting_roll(motion: Motion, left_deg: float = 10.0, right_deg: float = -10.0) -> tuple[Motion, dict]:
    """S7/S8 truth-test helper: roll the skis/shells by (+left_deg, +right_deg) about their long axes
    and counter-roll the sensor mounting `q_ci` by (-left_deg, -right_deg) while keeping sensor position
    at the hinge (`r_m = [0, 0, 0]`, rigid boot).

    The sensor's world attitude `q_WI = q_WB * q_BI` and world position are IDENTICAL, so the rendered
    .skr bytes are BIT-FOR-BIT IDENTICAL, while true wedge and true L/R edge difference change by
    `(left_deg - right_deg) / 2` and `left_deg - right_deg`!
    """
    from ...frames import qmul
    q_new = motion.q.copy()
    for b, deg in enumerate((left_deg, right_deg)):
        q_roll = qaxis(X, math.radians(deg))
        q_new[:, b] = qmul(motion.q[:, b], np.broadcast_to(q_roll, (len(motion.t), 4)))
    mount = {
        "left": dict(roll_deg=-float(left_deg), lean_deg=0.0, yaw_deg=0.0, axes=0, r_m=[0.0, 0.0, 0.0]),
        "right": dict(roll_deg=-float(right_deg), lean_deg=0.0, yaw_deg=0.0, axes=0, r_m=[0.0, 0.0, 0.0]),
    }
    m_new = replace(motion, q=q_new, meta={**motion.meta, "saboteur": f"S7_mount_roll_{left_deg:+.1f}_{right_deg:+.1f}deg"})
    return m_new, mount


def cuff_pitch_in_step(motion: Motion, grade: str = "g2", seed: int = 0, pitch_deg: float = 4.6):
    """S7: Render motion with 4.6 deg cuff forward pitch at 90 deg phase (in step with heading).

    This is the exact adversarial phase where snow-plane fit residual shrinks while peak edge bias explodes.
    """
    from ...sim.render import render
    return render(
        motion,
        grade=grade,
        seed=seed,
        red=dict(items=("pitch",), pitch_deg=float(pitch_deg), pitch_phase_deg=90.0),
    )


# ---------------------------------------------------------------- S8: true 8 deg left/right asymmetry

def true_asymmetry(motion: Motion, asym_deg: float = 8.0) -> Motion:
    """S8: Inject a true left/right edge asymmetry (`asym_deg`, default 8 deg) into Motion."""
    from ...sim.render.body import tip
    m = tip(motion, float(asym_deg), 0.0)
    return replace(m, meta={**m.meta, "saboteur": f"S8_true_asymmetry_{asym_deg:+.1f}deg"})


# ---------------------------------------------------------------- S9: crooked strap & speed-only

def crooked_strap(motion: Motion, roll_deg: float = 20.0, boot: str = "left", grade: str = "g2", seed: int = 0):
    """S9a: Render a healthy skier with a constant crooked strap roll (-10 to +20 deg)."""
    from ...sim.render import render
    return render(
        motion,
        grade=grade,
        seed=seed,
        red=dict(items=("strap_roll",), strap_roll_deg=float(roll_deg), boot=boot),
    )


# ---------------------------------------------------------------- S11: data hygiene fixtures

def make_duplicate_zip(zip_path) -> list[list[str]]:
    """S11a: Create a zip archive containing an exact duplicate file pair to test `manifest.duplicates(zip_hashes(...))`."""
    payload = b"t,ax,ay,az,gx,gy,gz\n" + b"0.01,0.1,0.2,9.8,0.0,0.0,0.0\n" * 50
    other = b"t,ax,ay,az,gx,gy,gz\n" + b"0.01,0.3,0.4,9.7,0.1,0.0,0.0\n" * 50
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("run1.txt", payload)
        z.writestr("dump/data_4.txt", payload)
        z.writestr("run2.txt", other)
    return [["dump/data_4.txt", "run1.txt"]]
