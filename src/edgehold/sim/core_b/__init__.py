"""Core B: independent C++17 + ctypes ski-and-snow physics core (SPEC.md section 4)."""
from __future__ import annotations

import ctypes
import math
import numpy as np

from ..api import INFO_KEYS, Ski, Snow, SoleReaction, Terrain
from ._loader import BUMP_CB_TYPE, load_lib

_JOIN_MODES = {"max": 0, "sum": 1, "scale": 2}
_DP = ctypes.POINTER(ctypes.c_double)


def _ski_array(ski: Ski) -> np.ndarray:
    return np.ascontiguousarray(
        [
            ski.tail, ski.tip, ski.waist, ski.sidecut,
            ski.EI_mid, ski.EI_end, ski.EI_flat, ski.EI_power,
            ski.GJ_over_EI, ski.camber, ski.shovel, ski.shovel_rise,
            ski.sidewall, ski.mass, ski.sole, ski.damping,
        ],
        dtype=np.float64,
    )


def _snow_args(snow: Snow, sidewall: float = 0.012):
    join_mode = _JOIN_MODES.get(snow.join, 0)
    tx = np.ascontiguousarray([math.radians(p[0]) for p in snow.tilt_deg], dtype=np.float64)
    ty = np.ascontiguousarray([math.radians(p[1]) for p in snow.tilt_deg], dtype=np.float64)
    return (
        float(snow.H),
        float(snow.S0),
        float(snow.S90),
        float(snow.rate_exp),
        float(snow.Ku),
        float(snow.mu),
        float(sidewall),
        int(join_mode),
        int(len(tx)),
        tx,
        ty,
    )


class CoreB:
    """One flexible ski on groomed snow backed by C++17 Hermite/torsion FE,
    exact piecewise-linear world-grid trench, and L-stable SDIRK2 implicit stepping."""

    def __init__(self, ski: Ski, snow: Snow, terrain: Terrain, nodes: int = 41,
                 memory: bool = True, cell_size: float = 0.006):
        self.ski = ski
        self.snow = snow
        self.terrain = terrain
        self.nodes = int(nodes)
        self.memory = bool(memory)
        self._lib = load_lib()

        ski_arr = _ski_array(ski)
        H, S0, S90, rate_exp, Ku, mu, _, join_mode, nt, tx, ty = _snow_args(snow, ski.sidewall)
        q_ws = np.ascontiguousarray(terrain.q_ws, dtype=np.float64)

        if terrain.bump is not None:
            bump_fn = terrain.bump
            self._bump_cb = BUMP_CB_TYPE(lambda xs, ys: float(bump_fn(xs, ys)))
            cb_ptr = ctypes.cast(self._bump_cb, ctypes.c_void_p)
        else:
            self._bump_cb = None
            cb_ptr = ctypes.c_void_p(0)

        self._handle = self._lib.core_b_create(
            ski_arr.ctypes.data_as(_DP),
            H, S0, S90, rate_exp, Ku, mu, join_mode,
            nt, tx.ctypes.data_as(_DP), ty.ctypes.data_as(_DP),
            q_ws.ctypes.data_as(_DP), cb_ptr,
            self.nodes, int(self.memory), float(cell_size),
        )
        self._last_damping_J = 0.0
        # Public nodal beam state (w, w', tau) and rates after commit() (#394)
        self.d = np.zeros((self.nodes, 3), dtype=np.float64)
        self.dd = np.zeros((self.nodes, 3), dtype=np.float64)
        self.d2 = np.zeros((self.nodes, 3), dtype=np.float64)

    def __del__(self):
        h = getattr(self, "_handle", None)
        if h:
            self._handle = None
            try:
                self._lib.core_b_destroy(h)
            except Exception:
                pass

    def trial(self, p, q, v, w, a, dw, dt, *, compute_jacobians: bool = True) -> SoleReaction:
        p_a = np.ascontiguousarray(p, dtype=np.float64)
        q_a = np.ascontiguousarray(q, dtype=np.float64)
        v_a = np.ascontiguousarray(v, dtype=np.float64)
        w_a = np.ascontiguousarray(w, dtype=np.float64)
        a_a = np.ascontiguousarray(a, dtype=np.float64)
        dw_a = np.ascontiguousarray(dw, dtype=np.float64)

        force = np.empty(3, dtype=np.float64)
        moment = np.empty(3, dtype=np.float64)
        J_pose = np.empty((6, 6), dtype=np.float64)
        J_vel = np.empty((6, 6), dtype=np.float64)
        J_acc = np.empty((6, 6), dtype=np.float64)
        snow_force = np.empty(3, dtype=np.float64)
        info_arr = np.empty(9, dtype=np.float64)

        self._lib.core_b_trial(
            self._handle,
            p_a.ctypes.data_as(_DP), q_a.ctypes.data_as(_DP),
            v_a.ctypes.data_as(_DP), w_a.ctypes.data_as(_DP),
            a_a.ctypes.data_as(_DP), dw_a.ctypes.data_as(_DP),
            float(dt), int(bool(compute_jacobians)),
            force.ctypes.data_as(_DP), moment.ctypes.data_as(_DP),
            J_pose.ctypes.data_as(_DP), J_vel.ctypes.data_as(_DP), J_acc.ctypes.data_as(_DP),
            snow_force.ctypes.data_as(_DP), info_arr.ctypes.data_as(_DP),
        )
        self._last_damping_J = float(info_arr[8])
        info = {k: float(info_arr[i]) for i, k in enumerate(INFO_KEYS)}
        return SoleReaction(force, moment, J_pose, J_vel, J_acc, snow_force, info)

    def commit(self) -> None:
        rc = self._lib.core_b_commit(self._handle)
        if rc != 0:
            raise RuntimeError("commit without a trial")
        self._lib.core_b_get_state(
            self._handle,
            self.d.ctypes.data_as(_DP),
            self.dd.ctypes.data_as(_DP),
            self.d2.ctypes.data_as(_DP),
        )

    def compaction_slice_J_per_m(self, x0: float, y0: float, x1: float, y1: float, n_samples: int = 400) -> float:
        return float(self._lib.core_b_compaction_slice(self._handle, float(x0), float(y0), float(x1), float(y1), int(n_samples)))

    def track_depth(self, x, y, axis_y: float = 0.0) -> np.ndarray:
        """Deepest the base has been at the points (x, y) of the snow plane, m, for a ski whose centre line lies along y = axis_y."""
        x, y = (np.ascontiguousarray(a, dtype=np.float64) for a in np.broadcast_arrays(x, y))
        out = np.zeros(x.shape)
        self._lib.core_b_track_depth(self._handle, x.size, x.ctypes.data_as(_DP), y.ctypes.data_as(_DP), float(axis_y), out.ctypes.data_as(_DP))
        return out

    def diagnostics(self) -> dict[str, float]:
        mn = ctypes.c_double(0.0)
        ms = ctypes.c_double(0.0)
        cw = ctypes.c_double(0.0)
        w1 = ctypes.c_double(0.0)
        self._lib.core_b_diagnostics(
            self._handle,
            ctypes.byref(mn), ctypes.byref(ms), ctypes.byref(cw), ctypes.byref(w1),
        )
        return {
            "min_normal_force": float(mn.value),
            "max_side_ratio": float(ms.value),
            "compaction_work_J": float(cw.value),
            "omega1_rad_s": float(w1.value),
            "last_damping_J": float(self._last_damping_J),
        }


def make(ski: Ski = Ski(), snow: Snow = Snow(), terrain: Terrain = Terrain(),
         nodes: int = 41, memory: bool = True, **options) -> CoreB:
    cell_size = float(options.pop("cell_size", 0.006))
    return CoreB(ski, snow, terrain, nodes=nodes, memory=memory, cell_size=cell_size)


def strip(edge: float, load_per_m: float, v_cross: float, width: float, snow: Snow) -> tuple[float, float]:
    """Fresh-snow single-strip equilibrium (base only, wall unloaded). Returns (depth, side_per_m)."""
    lib = load_lib()
    H, S0, S90, rate_exp, Ku, mu, sidewall, join_mode, nt, tx, ty = _snow_args(snow)
    d_out = ctypes.c_double(0.0)
    s_out = ctypes.c_double(0.0)
    lib.core_b_strip(
        float(edge), float(load_per_m), float(v_cross), float(width),
        H, S0, S90, rate_exp, Ku, mu, sidewall, join_mode,
        nt, tx.ctypes.data_as(_DP), ty.ctypes.data_as(_DP),
        ctypes.byref(d_out), ctypes.byref(s_out),
    )
    return float(d_out.value), float(s_out.value)


def strip_path(edge, depth, y, width: float, snow: Snow):
    """Strip moved through a prescribed path with trench memory. Returns (Fb, Fw, moment) arrays per metre."""
    lib = load_lib()
    e_arr = np.ascontiguousarray(edge, dtype=np.float64)
    d_arr = np.ascontiguousarray(depth, dtype=np.float64)
    y_arr = np.ascontiguousarray(y, dtype=np.float64)
    n = len(e_arr)
    Fb = np.empty(n, dtype=np.float64)
    Fw = np.empty(n, dtype=np.float64)
    Mb = np.empty(n, dtype=np.float64)
    H, S0, S90, rate_exp, Ku, mu, sidewall, join_mode, nt, tx, ty = _snow_args(snow)
    lib.core_b_strip_path(
        int(n),
        e_arr.ctypes.data_as(_DP), d_arr.ctypes.data_as(_DP), y_arr.ctypes.data_as(_DP),
        float(width),
        H, S0, S90, rate_exp, Ku, mu, sidewall, join_mode,
        nt, tx.ctypes.data_as(_DP), ty.ctypes.data_as(_DP),
        Fb.ctypes.data_as(_DP), Fw.ctypes.data_as(_DP), Mb.ctypes.data_as(_DP),
    )
    return Fb, Fw, Mb


def beam_tests(ski: Ski, nodes: int = 41, load_N: float = 100.0) -> tuple[float, float]:
    """Return (3-point-bend midspan deflection m, first free-free bending angular frequency rad/s)."""
    lib = load_lib()
    ski_arr = _ski_array(ski)
    defl = ctypes.c_double(0.0)
    w1 = ctypes.c_double(0.0)
    lib.core_b_beam_tests(
        ski_arr.ctypes.data_as(_DP), int(nodes), float(load_N),
        ctypes.byref(defl), ctypes.byref(w1),
    )
    return float(defl.value), float(w1.value)


def steady_carve(edge: float, load: float, speed: float, cop: float = 0.0,
                 ski: Ski = Ski(), snow: Snow = Snow(), nodes: int = 41,
                 *, strip_spacing: float = 0.004) -> dict:
    """Steady carved turn (SPEC 4.5 + #297 + #364). Returns radius, depth, twist_tip, twist_tail, plus nodal x, w, tau, e, p."""
    lib = load_lib()
    ski_arr = _ski_array(ski)
    H, S0, S90, rate_exp, Ku, mu, _, join_mode, nt, tx, ty = _snow_args(snow, ski.sidewall)
    out = np.empty(6, dtype=np.float64)
    n = int(nodes)
    x = np.empty(n, dtype=np.float64)
    w = np.empty(n, dtype=np.float64)
    tau = np.empty(n, dtype=np.float64)
    e = np.empty(n, dtype=np.float64)
    p = np.empty(n, dtype=np.float64)
    lib.core_b_steady_carve(
        float(edge), float(load), float(speed), float(cop),
        ski_arr.ctypes.data_as(_DP),
        H, S0, S90, rate_exp, Ku, mu, join_mode,
        nt, tx.ctypes.data_as(_DP), ty.ctypes.data_as(_DP),
        n, float(strip_spacing),
        out.ctypes.data_as(_DP),
        x.ctypes.data_as(_DP), w.ctypes.data_as(_DP), tau.ctypes.data_as(_DP),
        e.ctypes.data_as(_DP), p.ctypes.data_as(_DP),
    )
    res = {
        "radius": float(out[0]),
        "depth": float(out[1]),
        "twist_tip": float(out[2]),
        "twist_tail": float(out[3]),
        "outward_slip_ratio": float(out[4]),
        "residual": float(out[5]),
        "x": x,
        "w": w,
        "tau": tau,
        "e": e,
        "p": p,
    }
    if not math.isfinite(res["residual"]) or res["residual"] > 1e-4:
        raise RuntimeError(
            f"core_b.steady_carve did not converge: residual={res['residual']:.3e} "
            f"(edge={math.degrees(edge):.1f} deg, load={load} N, speed={speed} m/s, nodes={n})"
        )
    return res


def steady_skid(edge: float, attack: float, load: float, speed: float,
                ski: Ski = Ski(), snow: Snow = Snow(), nodes: int = 41,
                *, strip_spacing: float = 0.004) -> dict:
    """Steady straight skid (SPEC 4.5 + #297 + #364). Returns side, brake, yaw_moment, depth, plus nodal x, w, tau, e, p."""
    lib = load_lib()
    ski_arr = _ski_array(ski)
    H, S0, S90, rate_exp, Ku, mu, _, join_mode, nt, tx, ty = _snow_args(snow, ski.sidewall)
    out = np.empty(5, dtype=np.float64)
    n = int(nodes)
    x = np.empty(n, dtype=np.float64)
    w = np.empty(n, dtype=np.float64)
    tau = np.empty(n, dtype=np.float64)
    e = np.empty(n, dtype=np.float64)
    p = np.empty(n, dtype=np.float64)
    lib.core_b_steady_skid(
        float(edge), float(attack), float(load), float(speed),
        ski_arr.ctypes.data_as(_DP),
        H, S0, S90, rate_exp, Ku, mu, join_mode,
        nt, tx.ctypes.data_as(_DP), ty.ctypes.data_as(_DP),
        n, float(strip_spacing),
        out.ctypes.data_as(_DP),
        x.ctypes.data_as(_DP), w.ctypes.data_as(_DP), tau.ctypes.data_as(_DP),
        e.ctypes.data_as(_DP), p.ctypes.data_as(_DP),
    )
    res = {
        "side": float(out[0]),
        "brake": float(out[1]),
        "yaw_moment": float(out[2]),
        "depth": float(out[3]),
        "residual": float(out[4]),
        "x": x,
        "w": w,
        "tau": tau,
        "e": e,
        "p": p,
    }
    if not math.isfinite(res["residual"]) or res["residual"] > 1e-4:
        raise RuntimeError(
            f"core_b.steady_skid did not converge: residual={res['residual']:.3e} "
            f"(edge={math.degrees(edge):.1f} deg, attack={math.degrees(attack):.1f} deg, load={load} N, nodes={n})"
        )
    return res
