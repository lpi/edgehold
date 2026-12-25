"""One strip on its own, for the test vectors: strip() on fresh snow and strip_path() along a given path."""
import math

import numpy as np
from ._jit import jit

from .contact import MV, TRIM, base_force, snow_params, strength, tilt, update_profile, wall_force

SIDEWALL = 0.012


@jit
def _strip(a, load, v, W, sn):
    o, none = np.zeros(13), np.zeros((1, 1))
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
        base_force(0, none, none, 0, 0.0, 1, e, a, W, H, S, K, 0.0, o)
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
    o, ow, old, new = np.zeros(13), np.zeros(10), np.zeros(4), np.zeros(4)
    wall, has = np.zeros((2, 2)), np.zeros(2, np.bool_)
    n, was_in = 0, False
    for i in range(len(edge)):
        s = 1 if edge[i] >= 0 else -1
        a, e, Y = abs(edge[i]), depth[i], y[i]
        base_force(n, vy, vz, 0, Y, s, e, a, W, H, S0, K, 0.0, o)
        out[i, 0], out[i, 2] = o[0], o[1]
        j = 0 if s > 0 else 1
        if e > 0:
            if not was_in and fresh(n, vy[0], Y):
                has[j] = False
            gap = (s * Y - wall[j, 0]) * math.cos(a) - (e - wall[j, 1]) * math.sin(a) if has[j] else 0.0
            wall_force(e, a, gap, side, W, H, S0, K, ow, 0)
            out[i, 1] = ow[0]
            if gap <= 0:
                wall[j, 0], wall[j, 1], has[j] = s * Y, e, True
        was_in = e > 0
        ends(Y, s, e, a, W, new)
        n = update_profile(n, vy[0], vz[0], old, new, i > 0, ty, tz, TRIM * S0 / K, s)
        old[:] = new


@jit
def ends(Y, s, e, a, W, new):
    """Left and right end of the base as (y, z) pairs."""
    y2, z2 = Y + s * W * math.cos(a), e - W * math.sin(a)
    if s > 0:
        new[0], new[1], new[2], new[3] = Y, e, y2, z2
    else:
        new[0], new[1], new[2], new[3] = y2, z2, Y, e


@jit
def fresh(n, vy, Y):
    """No strip has touched the snow at Y yet."""
    return n == 0 or Y < vy[0] or Y > vy[n - 1]


def strip_path(edge, depth, y, width, snow):
    """One strip at rest moved through the given points, each committed. Returns base force, wall force and base moment about the edge, per metre."""
    edge, depth, y = (np.atleast_1d(np.asarray(v, float)) for v in (edge, depth, y))
    out = np.zeros((len(edge), 3))
    _path(edge, depth, y, float(width), SIDEWALL, snow_params(snow), out)
    return tuple(out.T)
