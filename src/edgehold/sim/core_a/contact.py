"""Contact law of SPEC.md 4.2 and 4.3 for one place in the snow, in closed form and with derivatives.

A place keeps z_max(y), the deepest the base has been at sideways position y, as a polyline: points (y, z) with y not decreasing, straight lines between them,
two points at the same y where the depth jumps, and zero (fresh snow) outside. The base of a strip is a straight line through that picture, so every integral of
the pressure is exact. Nothing here uses a grid.

One point differs from the letter of 4.3: unloading starts from min(H z_max, S) with the CURRENT strength S instead of S0. A strip that retreats has cutting
speed 0, so S = S0 and the two agree; the difference is confined to the few micrometres in which a strip still counts as cutting, and removes a force jump there."""
import math

import numpy as np
from ._jit import jit

V0 = 0.05  # m/s, speed at which friction is developed
MV = 40  # most points one place can keep
TRIM = 1e-4  # a point that changes the pressure by less than this share of S0 is dropped
FAR = 1000.0  # times that where the base is not
JOIN = {"max": 0.0, "sum": 1.0, "scale": 2.0}


def snow_params(s):
    """Flat array for the compiled code: H, S0, S90, exponent, K, mu, join, the tilt table in rad, atan(mu),
    and a cutting speed below which strength S0 certainly governs."""
    t = np.radians(np.array(s.tilt_deg, float))
    k = s.S90 * (s.S0 / 86e3 if s.join == "scale" else 1) * (1 + math.pi / 2)
    slow = 0.0 if s.join == "sum" else 1e9 if k == 0 else (s.S0 / k) ** (1 / s.rate_exp)
    return np.r_[s.H, s.S0, s.S90, s.rate_exp, max(s.Ku, 10 * s.H), s.mu, JOIN[s.join], t[:, 0], t[:, 1], np.arctan(s.mu), slow]


@jit
def tilt(a, sn):
    """Force tilt beyond the base normal while cutting, and its slope with edge angle."""
    n = (len(sn) - 9) // 2
    i = 7
    if a <= sn[7]:
        d, g = sn[7 + n], 0.0
    elif a >= sn[6 + n]:
        d, g = sn[6 + 2 * n], 0.0
    else:
        while a > sn[i + 1]:
            i += 1
        g = (sn[i + n + 1] - sn[i + n]) / (sn[i + 1] - sn[i])
        d = sn[i + n] + g * (a - sn[i])
    low = sn[7 + 2 * n]
    return (d, g) if d > low else (low, 0.0)


@jit
def strength(a, ta, vc, td, dd, sn):
    """Pressure ceiling S and its derivatives with edge angle and cutting speed. ta = tan a, td = tan of the force tilt,
    dd its slope with a."""
    S0, k, p, join = sn[1], sn[2], sn[3], sn[6]
    if vc <= 0 or a <= 0 or join != 1 and vc < sn[-1]:
        return S0, 0.0, 0.0
    if join == 2:
        k = k * S0 / 86e3
    f, g = 1 + math.pi / 2 - a, ta / (ta + td)
    v = vc**p
    R = k * f * g * v
    dg = ((1 + ta * ta) * td - ta * (1 + td * td) * dd) / (ta + td) ** 2
    Ra, Rv = k * v * (f * dg - g), k * f * g * p * v / max(vc, 1e-3)
    if join == 1:
        return S0 + R, Ra, Rv
    return (R, Ra, Rv) if R > S0 else (S0, 0.0, 0.0)


@jit
def _add(o, r0, r1, A, B, pz, pm, ps, ma, q, ca):
    """Add a stretch r0..r1 of base with pressure A + B r. pz, pm, ps: slope of pressure with depth, with remembered depth, with S.
    ma: d(remembered depth)/d(edge angle) per r; q: slope of remembered depth with sideways position."""
    i0, i1, i2 = r1 - r0, (r1 * r1 - r0 * r0) / 2, (r1**3 - r0**3) / 3
    o[0] += A * i0 + B * i1
    o[1] += A * i1 + B * i2
    o[2] += pz * i0
    o[3] += pz * i1
    o[4] += pm * q * i0
    o[5] += pm * q * i1
    o[6] += (pm * ma - pz * ca) * i1
    o[7] += (pm * ma - pz * ca) * i2
    o[8] += ps * i0
    o[9] += ps * i1


@jit
def _piece(o, r0, r1, e, sa, ca, zc, zq, q, H, S, K, d0Y, d0a, d1Y, d1a, lift):
    """Pressure over r0..r1 where depth is e - r sa and remembered depth zc + zq r. d0Y to d1a: how the two ends move with Y and with edge angle."""
    if r1 <= r0:
        return
    ma, cap = -q * sa, S / H
    # part of the stretch that is loading: depth >= remembered depth
    E = e + lift  # the base has been this much deeper within the step
    g0, g1 = E - r0 * sa - zc - zq * r0, E - r1 * sa - zc - zq * r1
    split = r0 + (r1 - r0) * g0 / (g0 - g1) if (g0 > 0) != (g1 > 0) and g0 != g1 else r1
    for part in range(2):
        a, b = (r0, split) if part == 0 else (split, r1)
        if b <= a:
            continue
        mid = (a + b) / 2
        if E - mid * sa >= zc + zq * mid:
            less = K * lift
            rs = (E - cap) / sa if sa > 0 else (1e9 if E > cap else -1e9)  # deeper than cap for r < rs
            rs = min(max(rs, a), b)
            if rs > a and S > less:
                _add(o, a, rs, S - less, 0.0, 0.0, 0.0, 1.0, ma, q, ca)
                o[11] -= K * (rs - a)
                o[12] -= K * (rs * rs - a * a) / 2
            if lift > 0 and sa > 0:
                b = min(b, (E - less / H) / sa)
            if b > rs and H * E - H * sa * rs > less:
                _add(o, rs, b, H * E - less, -H * sa, H, 0.0, 0.0, ma, q, ca)
                o[11] += (H - K) * (b - rs)
                o[12] += (H - K) * (b * b - rs * rs) / 2
        else:
            # remembered depth above or below the cap
            c = b
            if zq != 0:
                x = (cap - zc) / zq
                if a < x < b:
                    c = x
            for sub in range(2):
                u, v = (a, c) if sub == 0 else (c, b)
                if v <= u:
                    continue
                m = (u + v) / 2
                if zc + zq * m > cap:
                    A, B, pm, ps = S - K * (zc - e), -K * (zq + sa), -K, 1.0
                else:
                    A, B, pm, ps = H * zc - K * (zc - e), H * zq - K * (zq + sa), H - K, 0.0
                pu, pv = A + B * u, A + B * v
                if pu <= 0 and pv <= 0:
                    continue
                if pu < 0:
                    u = min(-A / B, v)
                elif pv < 0:
                    v = max(-A / B, u)
                _add(o, u, v, A, B, K, pm, ps, ma, q, ca)
    # moving ends
    if d0a != 0 or d0Y != 0:
        p = _p(e - r0 * sa, zc + zq * r0, H, S, K, lift)
        o[4] -= p * d0Y
        o[5] -= p * d0Y * r0
        o[6] -= p * d0a
        o[7] -= p * d0a * r0
    if d1a != 0 or d1Y != 0:
        p = _p(e - r1 * sa, zc + zq * r1, H, S, K, lift)
        o[4] += p * d1Y
        o[5] += p * d1Y * r1
        o[6] += p * d1a
        o[7] += p * d1a * r1


@jit
def _p(z, zm, H, S, K, lift):
    if z <= 0:
        return 0.0
    return max(0.0, min(H * (z + lift), S) - K * lift) if z + lift >= zm else max(0.0, min(H * zm, S) - K * (zm - z))


@jit
def base_force(n, vy, vz, row, Y, s, e, a, W, H, S, K, lift, o):
    """Base of one strip against one place. n, vy, vz, row: the polyline is the first n points of that row. Y: loaded edge, positive left; s = +1 if the base reaches to the left of it.
    lift: how much deeper it has been within this very step.
    o, 13 numbers: force F and moment M about the edge, then their derivatives with e (2, 3), outward position (4, 5), edge angle (6, 7), S (8, 9); 10 is the pressure at r = W; with lift (11, 12)."""
    o[:] = 0
    if e <= 0:
        return
    sa, ca = math.sin(a), max(math.cos(a), 1e-6)
    R = min(W, e / sa) if sa > 0 else W
    Yo = s * Y
    r, rY, ra, done = 0.0, 0.0, 0.0, False
    zm_end, reach = 0.0, S / K  # a base lifted further than this off the old floor feels nothing
    for i in range(n):
        j = i if s > 0 else n - 1 - i
        oj = s * vy[row, j]
        if oj <= Yo:
            continue
        rj = (oj - Yo) / ca
        if i == 0:
            zc = zq = q = 0.0  # fresh snow before the first point
        else:
            k = j - 1 if s > 0 else j + 1
            ok = s * vy[row, k]
            if oj - ok < 1e-9:  # a jump, perhaps with rounding dust in it
                continue
            q = (vz[row, j] - vz[row, k]) / (oj - ok)
            zc, zq = vz[row, k] + q * (Yo - ok), q * ca
        if rj <= r:
            continue
        end = min(rj, R)
        last = rj >= R
        if zc + zq * r - e + r * sa < reach or zc + zq * end - e + end * sa < reach:
            _piece(o, r, end, e, sa, ca, zc, zq, q, H, S, K, rY, ra, 0.0 if last else -1 / ca, 0.0 if last else rj * sa / ca, lift)
        if last:
            zm_end = zc + zq * R
            done = True
            break
        r, rY, ra = rj, -1 / ca, rj * sa / ca
    if not done:
        _piece(o, r, R, e, sa, ca, 0.0, 0.0, 0.0, H, S, K, rY, ra, 0.0, 0.0, lift)
    if R >= W:
        o[10] = _p(e - W * sa, zm_end, H, S, K, lift)


@jit
def _I0(z, H, S):
    c = S / H
    return H * z * z / 2 if z < c else S * (z - c / 2)


@jit
def _I1(z, H, S):
    c = S / H
    return H * z**3 / 3 if z < c else S * (z * z / 2 - c * c / 6)


@jit
def _side(e, sa, ca, side, H, S0):
    """One sidewall whose lower corner is at depth e: force, moment about that corner, wetted length, then derivatives with e and edge angle of each."""
    if e <= 0:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    if ca * side < 1e-5 * e:  # side of the ski flat on the snow
        F, Fe = min(H * e, S0) * side, H * side if H * e < S0 else 0.0
        return F, F * side / 2, side, Fe, Fe * side / 2, 0.0, 0.0, 0.0, 0.0
    full = e / ca > side
    l, le, la, z, ze, za = (side, 0.0, 0.0, e - side * ca, 1.0, side * sa) if full else (e / ca, 1 / ca, e * sa / ca**2, 0.0, 0.0, 0.0)
    D0, D1 = _I0(e, H, S0) - _I0(z, H, S0), _I1(e, H, S0) - _I1(z, H, S0)
    pe, pz = min(H * e, S0), min(H * z, S0)
    F, M = D0 / ca, (e * D0 - D1) / ca**2
    Fe, Fa = (pe - pz * ze) / ca, -pz * za / ca + F * sa / ca
    Me, Ma = (D0 - (e - z) * pz * ze) / ca**2, -(e - z) * pz * za / ca**2 + 2 * M * sa / ca
    return F, M, l, Fe, Me, le, Fa, Ma, la


@jit
def wall_force(e, a, gap, side, W, H, S0, K, o, at):
    """Inside sidewall against its stored point, less the outer sidewall if the far edge is buried too. o, 10 numbers: force, moment about the edge line, derivatives
    of the force with e, a, gap, of the moment with the same, and of both with the width W. They go to o[at] onwards."""
    for i in range(at, at + 10):
        o[i] = 0
    if e <= 0:
        return
    sa, ca = math.sin(a), math.cos(a)
    F, M, l, Fe, Me, le, Fa, Ma, la = _side(e, sa, ca, side, H, S0)
    F2, M2, _, Ge, Ne, _, Ga, Na, _ = _side(e - W * sa, sa, ca, side, H, S0)
    F, M, Fe, Me = F - F2, M - M2, Fe - Ge, Me - Ne
    Fa, Ma = Fa - Ga + Ge * W * ca, Ma - Na + Ne * W * ca
    Fg = Mg = 0.0
    if gap > 0:
        c = K * gap
        F, Fe, Fa, Fg = F - c * l, Fe - c * le, Fa - c * la, -K * l
        M, Me, Ma, Mg = M - c * l * l / 2, Me - c * l * le, Ma - c * l * la, -K * l * l / 2
        if F <= 0:
            return
    o[at + 0], o[at + 1], o[at + 2], o[at + 3], o[at + 4], o[at + 5], o[at + 6], o[at + 7], o[at + 8], o[at + 9] = F, M, Fe, Fa, Fg, Me, Ma, Mg, Ge * sa, Ne * sa


@jit
def _push(n, y, z, py, pz):
    if n > 0 and y[n - 1] == py and z[n - 1] == pz:
        return n
    y[n], z[n] = py, pz
    return n + 1


@jit
def deepen(n, vy, vz, y1, z1, y2, z2, ty, tz, tol, s, near):
    """Lower the profile to the straight line from (y1, z1) to (y2, z2) wherever that is deeper. ty, tz: work arrays of length > 3 MV + 8. Returns the new count."""
    if y1 > y2:
        y1, z1, y2, z2 = y2, z2, y1, z1
    if z1 <= 0 and z2 <= 0 or y2 - y1 < 1e-9:
        return n
    q = (z2 - z1) / (y2 - y1)
    if z1 < 0:
        y1, z1 = y1 - z1 / q, 0.0
    if z2 < 0:
        y2, z2 = y1 - z1 / q, 0.0
    if y2 - y1 < 1e-9:
        return n
    m = 0
    i = 0
    while i < n and vy[i] < y1:
        m = _push(m, ty, tz, vy[i], vz[i])
        i += 1
    # old depth as a line on successive stretches of [y1, y2]
    y = y1
    first = True
    while True:
        while i < n and vy[i] <= y:
            i += 1
        if i == 0 or i == n:
            lo, slope = 0.0, 0.0
        else:
            slope = (vz[i] - vz[i - 1]) / (vy[i] - vy[i - 1])
            lo = vz[i - 1] + slope * (y - vy[i - 1])
        end = min(y2, vy[i]) if i < n else y2
        new = z1 + q * (y - y1)
        if first:
            before = lo
            if i > 0 and vy[i - 1] == y:  # a jump exactly here: the value on its left
                k = i - 1
                while k > 0 and vy[k - 1] == y:
                    k -= 1
                before = vz[k]
            m = _push(m, ty, tz, y, before)
            first = False
        he, ne = lo + slope * (end - y), z1 + q * (end - y1)
        m = _push(m, ty, tz, y, max(lo, new))
        d0, d1 = new - lo, ne - he
        if (d0 > 0) != (d1 > 0) and d0 != d1:
            x = y + (end - y) * d0 / (d0 - d1)
            if y < x < end:
                m = _push(m, ty, tz, x, z1 + q * (x - y1))
        m = _push(m, ty, tz, end, max(he, ne))
        y = end
        if y >= y2:
            break
    # old depth just right of y2
    while i < n and vy[i] <= y2:
        i += 1
    right = 0.0
    if 0 < i < n:
        right = vz[i - 1] + (vz[i] - vz[i - 1]) / (vy[i] - vy[i - 1]) * (y2 - vy[i - 1])
    m = _push(m, ty, tz, y2, right)
    while i < n:
        m = _push(m, ty, tz, vy[i], vz[i])
        i += 1
    return _simplify(vy, vz, ty, tz, m, tol, s, near)


@jit
def _simplify(vy, vz, ty, tz, m, tol, s, near):
    """Copy the work profile back without points that change it by less than tol; tol grows until it fits, and is
    FAR times larger away from the stretch near[0]..near[1] that the base covers now. Runs outward from the loaded edge, so that mirror images
    stay mirror images."""
    k = 0
    for attempt in range(40):
        k = 0
        for i in range(m):
            j = i if s > 0 else m - 1 - i
            while k >= 2:
                w = abs(ty[j] - vy[k - 2])
                if w < 1e-9:  # no width: a jump, or a splinter left by rounding
                    drop = True
                else:
                    at = vz[k - 2] + (tz[j] - vz[k - 2]) * (abs(vy[k - 1] - vy[k - 2]) / w)
                    far = FAR if vy[k - 1] < near[0] or vy[k - 1] > near[1] else 1.0
                    drop = abs(at - vz[k - 1]) <= tol * far * max(1.0, min(abs(tz[j] - vz[k - 2]) / w, 1e3))
                if not drop:
                    break
                k -= 1
            if k == MV:
                k += 1
                break
            vy[k], vz[k] = ty[j], tz[j]
            k += 1
        if k <= MV:
            break
        tol *= 4
    k = min(k, MV)
    if s < 0:
        for i in range(k // 2):
            j = k - 1 - i
            vy[i], vy[j], vz[i], vz[j] = vy[j], vy[i], vz[j], vz[i]
    return k


@jit
def update_profile(n, vy, vz, old, new, had, ty, tz, tol, s):
    """The base moved in a straight line from old to new, each (y, z) of the left end and (y, z) of the right end. had: old exists. s: side of the loaded edge."""
    near = (new[0] - 1e-3, new[2] + 1e-3)
    if had:
        for i in ((0, 2) if s > 0 else (2, 0)):
            n = deepen(n, vy, vz, old[i], old[i + 1], new[i], new[i + 1], ty, tz, tol, s, near)
    return deepen(n, vy, vz, new[0], new[1], new[2], new[3], ty, tz, tol, s, near)


@jit
def profile_work(n, vy, vz, H, S):
    """Compaction work left in a profile, J per metre of track: the integral of I(z_max) dy with I(z) = integral of min(H z, S)."""
    w, c = 0.0, S / H
    for i in range(n - 1):
        d = vy[i + 1] - vy[i]
        if d <= 0:
            continue
        a, b = vz[i], vz[i + 1]
        x = (c - a) / (b - a) if (a - c) * (b - c) < 0 else 1.0
        for u, v in ((0.0, x), (x, 1.0)):
            if v > u:
                p, q = a + (b - a) * u, a + (b - a) * v
                w += d * (v - u) * (_I0(p, H, S) + 4 * _I0((p + q) / 2, H, S) + _I0(q, H, S)) / 6
    return w
