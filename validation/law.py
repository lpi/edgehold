"""Reference for the contact law of SPEC.md 4.2 and 4.3: closed forms for one strip on fresh snow, and a brute-force model (`Place`) for one place in the snow
that a strip presses, cuts and leaves. It makes the test vectors and checks the equations. The cores must NOT import or copy it: they are compared with its output."""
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
def _corners(s, a, e, y, width):
    """Right and left bottom corner of a strip as (y, depth). s: +1 if the right edge is loaded. y: position of the loaded edge, positive left."""
    c, d = y + s * width * math.cos(a), e - width * math.sin(a)
    return (y, e, c, d) if s > 0 else (c, d, y, e)


@njit
def _clip(lo, hi, f0, f1):
    """Part of [lo, hi] in 0..1 where the line from f0 to f1 is >= 0."""
    if f0 < 0 and f1 < 0:
        return 1.0, 0.0
    if f0 < 0:
        lo = max(lo, f0 / (f0 - f1))
    elif f1 < 0:
        hi = min(hi, f0 / (f0 - f1))
    return lo, hi


@njit
def sweep(z, yw, y0, dy, dz, A, B, side):
    """Remember what a strip does to one place while its two bottom corners move in straight lines from A to B.
    z[i]: deepest the base has been at y0 + (i + 1/2) dy. yw[k, j]: furthest inward position (outward positive) of the side of the ski at depth (j + 1/2) dz, k = 0
    for the right edge, 1 for the left. Exact for a move without turning; a turning strip is cut into pieces of 1/1000 rad."""
    n = int(abs(math.atan2(B[1] - B[3], B[2] - B[0]) - math.atan2(A[1] - A[3], A[2] - A[0])) / 1e-3) + 1
    for k in range(n):
        p, q = A + (B - A) * (k / n), A + (B - A) * ((k + 1) / n)
        i0 = max(0, int((min(p[0], q[0]) - y0) / dy))
        i1 = min(len(z), int((max(p[2], q[2]) - y0) / dy) + 1)
        for i in range(i0, i1):  # base: when was this column under it, and how deep at both ends of that time
            Y = y0 + (i + 0.5) * dy
            lo, hi = _clip(0.0, 1.0, Y - p[0], Y - q[0])
            lo, hi = _clip(lo, hi, p[2] - Y, q[2] - Y)
            if hi < lo:
                continue
            for f in (lo, hi):
                r = p + (q - p) * f
                z[i] = max(z[i], r[1] + (r[3] - r[1]) * (Y - r[0]) / (r[2] - r[0]))
        m = (p + q) / 2
        s = 1 if m[1] >= m[3] else -1  # the loaded edge is the deeper corner
        c = 0 if s > 0 else 2
        tp, tq = abs(p[1] - p[3]) / (p[2] - p[0]), abs(q[1] - q[3]) / (q[2] - q[0])  # tan(edge)
        hp, hq = side / math.sqrt(1 + tp * tp), side / math.sqrt(1 + tq * tq)  # height of the side of the ski
        w = yw[(1 - s) // 2]
        j0 = max(0, int(min(p[c + 1] - hp, q[c + 1] - hq) / dz))
        j1 = min(len(w), int(max(p[c + 1], q[c + 1]) / dz) + 1)
        for j in range(j0, j1):  # side: the same, with depth and position exchanged
            Z = (j + 0.5) * dz
            lo, hi = _clip(0.0, 1.0, p[c + 1] - Z, q[c + 1] - Z)
            lo, hi = _clip(lo, hi, Z - p[c + 1] + hp, Z - q[c + 1] + hq)
            if hi < lo:
                continue
            for f in (lo, hi):
                e = p[c + 1] + (q[c + 1] - p[c + 1]) * f
                w[j] = min(w[j], s * (p[c] + (q[c] - p[c]) * f) - (e - Z) * (tp + (tq - tp) * f))


@njit
def press(z, yw, y0, dy, dz, s, a, e, y, S, H, S0, KR, width, side):
    """Forces of the snow on a strip, after `sweep` has remembered the path up to and including where it is now. Returns force along n_b, along n_w, and the moment
    of each about the loaded edge."""
    F = M = Fw = Mw = 0.0
    if e <= 0:
        return F, Fw, M, Mw
    tie = 1e-11  # m; at its deepest or furthest means loading
    ca, sa = math.cos(a), math.sin(a)
    ta = sa / ca
    lo, hi = (y, y + width * ca) if s > 0 else (y - width * ca, y)
    for i in range(max(0, int((lo - y0) / dy)), min(len(z), int((hi - y0) / dy) + 1)):
        l, r = max(lo, y0 + i * dy), min(hi, y0 + (i + 1) * dy)
        x = s * ((l + r) / 2 - y)
        d = e - x * ta
        if r <= l or d <= 0:
            continue
        p = min(H * d, S) if d >= z[i] - tie else max(0.0, min(H * z[i], S0) - KR * (z[i] - d))
        F += p * (r - l) / ca
        M += p * (r - l) / ca * x / ca
    w, top = yw[(1 - s) // 2], max(0.0, e - side * ca)
    for j in range(int(top / dz), min(len(w), int(e / dz) + 1)):
        l, r = max(top, j * dz), min(e, (j + 1) * dz)
        if r <= l:
            continue
        Z = (l + r) / 2
        gap = (s * y - (e - Z) * ta - w[j]) * ca
        p = max(0.0, min(H * Z, S0) - (KR * gap if gap > tie else 0.0))
        Fw += p * (r - l) / ca
        Mw += p * (r - l) / ca * (e - Z) / ca
    e2 = e - width * sa  # far edge buried too: the outer side of the ski pushes back
    if e2 > 0:
        t2 = max(0.0, e2 - side * ca)
        full = Fw
        Fw = max(0.0, Fw - (I0(e2, H, S0) - I0(t2, H, S0)) / ca)
        Mw *= Fw / full if full > 0 else 0.0  # close enough: used only for the work of turning
    return F, Fw, M, Mw


class Place:
    """One place along the track, brute force. go(...) moves a strip there in a straight line and returns (base force, wall force, base moment, wall moment) per metre
    at the end of the move. J per metre of ski done on the snow so far, friction left out: `work` by the trapezoid rule, `work_end` with the force at the end of each move.
    path=False and by_depth=False bring back the two faults of SPEC 2.2, for the tests: the snow is only marked at the ends of a move; one wall point for all depths."""

    def __init__(self, snow, dy=2e-6, reach=0.1, deep=0.02, width=W, side=SIDEWALL, path=True, by_depth=True):
        self.H, self.S0 = SNOW[snow] if isinstance(snow, str) else snow
        self.K, self.width, self.side, self.path, self.by_depth = max(KU, 10 * self.H), width, side, path, by_depth
        self.dy, self.y0, self.z, self.yw = dy, -reach, np.zeros(int(2 * reach / dy)), np.full((2, int(deep / dy)), np.inf)
        self.at, self.work, self.work_end, self.point = None, 0.0, 0.0, {}

    def go(self, edge, e, y, width=None, vc=0.0):
        """edge in radians, positive on the right edge; e: depth of the loaded edge; y: its sideways position, positive left."""
        s, a, width = (1 if edge >= 0 else -1), abs(edge), width or self.width
        B = np.array(_corners(s, a, e, y, width))
        was = self.at
        A = was["corners"] if was and self.path else B
        far = y + s * min(width * math.cos(a), e / max(math.tan(a), 1e-9))
        lo, hi = (int((q - self.y0) / self.dy) for q in sorted((y, far)))
        if e > 0 and not (was and was["e"] > 0) and self.z[lo:hi + 1].max() <= 0:  # down from the air, nothing under the base has been pressed before
            self.yw[(1 - s) // 2] = np.inf
            self.point.pop(s, None)
        sweep(self.z, self.yw, self.y0, self.dy, self.dy, A, B, self.side)
        Fb, Fw, Mb, Mw = press(self.z, self.yw, self.y0, self.dy, self.dy, s, a, e, y, strength(a, vc, self.S0), self.H, self.S0, self.K, width, self.side)
        if not self.by_depth and e > 0:
            Y, E = self.point.get(s, (s * y, e))
            gap = (s * y - Y) * math.cos(a) - (e - E) * math.sin(a)
            Fw, l = wall(e, a, self.S0, self.H, self.side, width)
            if gap <= 0:
                self.point[s] = s * y, e
            else:
                Fw = max(0.0, Fw - self.K * l * gap)
        # generalised forces against depth, position to the left and signed edge
        g = np.array([Fb * math.cos(a) + Fw * math.sin(a), s * (Fb * math.sin(a) - Fw * math.cos(a)), s * (Mw - Mb)])
        x = np.array([e, y, edge])
        if was and was["s"] == s:
            self.work += float((g + was["g"]) @ (x - was["x"])) / 2
            self.work_end += float(g @ (x - was["x"]))
        self.at = dict(corners=B, e=e, s=s, g=g, x=x)
        return Fb, Fw, Mb, Mw

    def left(self):
        """Work of pressing every column down to where the base has been, J per metre of ski."""
        return sum(I0(d, self.H, self.S0) for d in self.z[self.z > 0]) * self.dy


@njit
def traction(Fb, a, vt, vc):
    """Force along -n_w: friction, plus the extra force tilt of cutting. The second part fades out when the strip stops sliding outward along its own base, so the
    traction never pushes along with the sliding."""
    return Fb * (MU * math.tanh(vt / V0) + (math.tan(tilt(a)) - MU) * math.tanh(min(vc, max(0.0, vt)) / V0))


@njit
def cutting_speed(vout, vsink, a):
    """Outward speed across the edge, reduced when the strip rises along the trench face, zero when it does not advance."""
    return max(0.0, vout + min(0.0, vsink / math.tan(a))) if a > 1e-4 else 0.0
