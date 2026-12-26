"""One strip on its own, for the test vectors: strip() on fresh snow and strip_path() along a given path."""
import math

import numpy as np
from ._jit import jit

from .contact import FAR_OUT, MV, NO, TRIM, ends, face_force, fresh_side, pressed, side_ends, snow_params, strength, tilt, update_profile, update_side

SIDEWALL = 0.012


@jit
def _strip(a, load, v, W, sn):
    o, m, none = np.zeros(NO), np.zeros(6), np.zeros((1, 1))
    H, K = sn[0], sn[4]
    d, dd = tilt(a, sn)
    S = strength(a, math.tan(a), v, math.tan(d), dd, sn)[0]
    td = math.tan(d) if v > 0 else 0.0
    f = math.cos(a) - td * math.sin(a)
    if load >= f * S * W:  # the whole width at the ceiling is not enough
        return math.inf, load * math.tan(a + math.atan(td))
    lo, hi = 0.0, W * math.sin(a) + S / H  # everything at the ceiling
    e = hi / 2
    for _ in range(200):
        face_force(False, 0, none, none, 0, 0.0, 1, e, math.sin(a), W, math.cos(a), H, S, S, K, 0.0, e, False, none[0], o, m)
        r = o[0] * f - load
        if r > 0:
            hi = e
        else:
            lo = e
        new = e - r / (o[2] * f) if o[2] > 0 else lo
        if not lo < new < hi:
            new = (lo + hi) / 2
        if abs(new - e) <= 1e-15 + 1e-13 * e:
            break
        e = new
    return e, load * math.tan(a + math.atan(td))


def strip(edge, load_per_m, v_cross, width, snow):
    """Depth of the edge and side force per metre of one strip on fresh snow. v_cross 0: resting, friction off. v_cross > 0: steady cutting straight outward."""
    e, side = _strip(abs(float(edge)), float(load_per_m), float(v_cross), float(width), snow_params(snow))
    return e, side * (1 if edge >= 0 else -1)


@jit
def _path(edge, depth, y, W, side, sn, out):
    H, S0, K = sn[0], sn[1], sn[4]
    vy, vz, ty, tz = np.zeros((1, MV)), np.zeros((1, MV)), np.zeros(4 * MV), np.zeros(4 * MV)
    o, m, old, new, sold, snew = np.zeros(NO), np.zeros(6), np.zeros(4), np.zeros(4), np.zeros(4), np.zeros(4)
    wz, wv, wn = np.zeros((2, MV)), np.zeros((2, MV)), np.zeros(2, np.int64)
    n, was_in, was = 0, False, -1
    for i in range(len(edge)):
        s = 1 if edge[i] >= 0 else -1
        a, e, Y, j = abs(edge[i]), depth[i], y[i], 0 if s > 0 else 1
        sa, ca = math.sin(a), max(math.cos(a), 1e-6)
        face_force(False, n, vy, vz, 0, Y, s, e, sa, W, ca, H, S0, S0, K, 0.0, e, i > 0, old, o, m)
        out[i, 0], out[i, 2] = o[0], o[1]
        side_ends(Y, s, e, sa / ca, side, ca, snew)
        if e > 0:
            if not was_in and pressed(n, vy[0], vz[0], Y, Y + s * ca * (min(W, e / sa) if sa > 0 else W)) <= 0:
                wn[j] = 0
            face_force(True, wn[j], wz, wv, j, e, -1, snew[3], -sa, side, ca, H, S0, S0, K * ca, 0.0, e, was == j, sold, o, m)
            out[i, 1] = max(0.0, o[0] - fresh_side(e - W * sa, ca, side, H, S0)[0])
            wn[j] = update_side(wn[j], wz[j], wv[j], sold, snew, was == j, ty, tz, TRIM * S0 / K)
        was_in, was = e > 0, j
        ends(Y, s, e, sa, W, ca, new)
        n = update_profile(n, vy[0], vz[0], old, new, i > 0, ty, tz, TRIM * S0 / K, s)
        old[:], sold[:] = new, snew


def strip_path(edge, depth, y, width, snow):
    """One strip at rest moved through the given points, each committed. Returns base force, wall force and base moment about the edge, per metre."""
    edge, depth, y = (np.atleast_1d(np.asarray(v, float)) for v in (edge, depth, y))
    out = np.zeros((len(edge), 3))
    _path(edge, depth, y, float(width), SIDEWALL, snow_params(snow), out)
    return tuple(out.T)
