"""Reference for the contact law of SPEC.md 4.2 and 4.3: closed forms for one strip on fresh snow, and a brute-force column model for a strip on snow with a
history. It makes the test vectors and checks the equations. The cores must NOT import or copy it: they are compared with its output."""
import math

import numpy as np
from numba import njit

W, SIDEWALL, V0 = 0.068, 0.012, 0.05
SNOW = {"recreational": (0.16e9, 0.086e6), "race": (0.21e9, 0.40e6), "spring": (0.022e9, 0.094e6)}  # H, S0
S90, RATE, KU, MU = 45e3, 0.47, 15e9, 0.054
TX, TY = np.radians([0.0, 15, 45, 63, 90]), np.radians([3.0, 9, 6, 0, 0])


@njit
def tilt(a):
    """Force tilt beyond the base normal while cutting, never less than the friction angle."""
    return max(np.interp(a, TX, TY), math.atan(MU))


@njit
def strength(a, vc, s0):
    if vc <= 0 or a <= 0:
        return s0
    return max(s0, S90 * (1 + math.pi / 2 - a) * vc**RATE / (1 + math.tan(tilt(a)) / math.tan(a)))


@njit
def I0(z, H, S):
    """Integral of min(H z, S) dz from 0."""
    if z <= 0:
        return 0.0
    c = S / H
    return H * z * z / 2 if z < c else H * c * c / 2 + S * (z - c)


@njit
def I1(z, H, S):
    """Integral of min(H z, S) z dz from 0."""
    if z <= 0:
        return 0.0
    c = S / H
    return H * z**3 / 3 if z < c else H * c**3 / 3 + S * (z * z - c * c) / 2


@njit
def base(e, a, S, H, width=W):
    """Load per metre on the base, fresh snow. Returns force along n_b, distance of its centre from the edge along the base, wetted length."""
    if e <= 0:
        return 0.0, 0.0, 0.0
    sa = math.sin(a)
    if a < 1e-4:
        return min(H * e, S) * width, width / 2, width
    w = min(width, e / sa)
    zt = e - w * sa
    F = (I0(e, H, S) - I0(zt, H, S)) / sa
    M = (e * (I0(e, H, S) - I0(zt, H, S)) - (I1(e, H, S) - I1(zt, H, S))) / sa**2
    return F, M / F, w


@njit
def wall(e, a, S0, H, side=SIDEWALL, width=W):
    """Load per metre on the inside sidewall while it is being pushed into the snow, along n_w, and the wetted length. If the far edge is buried too, the outer
    sidewall pushes back, so a flat ski feels nothing."""
    if e <= 0:
        return 0.0, 0.0
    ca = math.cos(a)
    if ca < 1e-4:
        return min(H * e, S0) * side, side
    l = min(side, e / ca)
    F = (I0(e, H, S0) - I0(e - l * ca, H, S0)) / ca
    e2 = e - width * math.sin(a)
    if e2 > 0:
        F -= (I0(e2, H, S0) - I0(e2 - min(side, e2 / ca) * ca, H, S0)) / ca
    return F, l


@njit
def columns(z, y0, dy, e, y, a, S, H, S0, KR, width=W, store=True):
    """Column law on a grid. z[i]: deepest compaction so far at outward position y0 + (i + 1/2) dy. The edge is at outward position y, depth e.
    Returns force along n_b and its moment about the edge."""
    F = M = 0.0
    ca, ta = math.cos(a), math.tan(a)
    i0 = max(0, int((y - y0) / dy))
    i1 = min(len(z), int((y + width * ca - y0) / dy) + 1)
    for i in range(i0, i1):
        l, r = max(y, y0 + i * dy), min(y + width * ca, y0 + (i + 1) * dy)
        if r <= l:
            continue
        d = e - ((l + r) / 2 - y) * ta
        if d <= 0:
            break
        if d >= z[i]:
            p = min(H * d, S)
            if store:
                z[i] = d
        else:
            p = max(0.0, min(H * z[i], S0) - KR * (z[i] - d))
        F += p * (r - l) / ca
        M += p * (r - l) / ca * ((l + r) / 2 - y) / ca
    return F, M


@njit
def traction(Fb, a, vt, vc):
    """Force along -n_w: friction, plus the extra force tilt of cutting."""
    return Fb * (MU * math.tanh(vt / V0) + (math.tan(tilt(a)) - MU) * math.tanh(vc / V0))


@njit
def cutting_speed(vout, vsink, a):
    """Outward speed across the edge, reduced when the strip rises along the trench face, zero when it does not advance."""
    return max(0.0, vout + min(0.0, vsink / math.tan(a))) if a > 1e-4 else 0.0
