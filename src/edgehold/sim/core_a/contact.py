"""Contact law of SPEC.md 4.2 and 4.3 (version 2.3) for one place in the snow, in closed form and with derivatives.

A place keeps z_max(y), the deepest the base has been at sideways position y, as a polyline: points (y, z) with y not decreasing, straight lines between them,
two points at the same y where the depth jumps, and zero (fresh snow) outside. The base of a strip is a straight line through that picture, so every integral of
the pressure is exact. Nothing here uses a grid.

The wall is the same picture turned on its side: for every depth z the furthest inward the side of the ski has been. It is kept as FAR_OUT minus the outward position, so that further
inward is larger, as deeper is for the base, and 0 means never touched. One routine, face_force, serves both.

Unloading starts from the resting strength S0, as 4.3 says, although a strip that cuts fast presses with more: speed never strengthens snow that is being left."""
import math

import numpy as np
from ._jit import jit

V0 = 0.05  # m/s, speed at which friction is developed
MV = 40  # most points one place can keep
TRIM = 1e-4  # a point that changes the pressure by less than this share of S0 is dropped
FAR = 1000.0  # times that where the base is not
FAR_OUT = 4.0  # m, see above. Small, because rounding errors grow with it; planes are laid anew (kernel.relay) before the ski is half as far beside them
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
def _add(o, m, r0, r1, A, B, pz, pm, ps):
    """Add a stretch r0..r1 of base with pressure A + B r. pz, pm, ps: slope of pressure with depth, with remembered depth, with S. m collects the integrals of pz and of pm
    times 1, r, r^2."""
    i0, i1, i2 = r1 - r0, (r1 * r1 - r0 * r0) / 2, (r1 * r1 * r1 - r0 * r0 * r0) / 3
    o[0] += A * i0 + B * i1
    o[1] += A * i1 + B * i2
    o[8] += ps * i0
    o[9] += ps * i1
    m[0] += pz * i0
    m[1] += pz * i1
    m[2] += pz * i2
    m[3] += pm * i0
    m[4] += pm * i1
    m[5] += pm * i2


@jit
def _piece(o, m, r0, r1, e, sa, zc, zq, H, S, Su, K, lift):
    """Pressure over r0..r1 where depth is e - r sa and remembered depth zc + zq r."""
    m[:] = 0
    cap = S / H
    # part of the stretch that is loading: depth >= remembered depth
    E = e + lift  # the base has been this much deeper within the step
    g0, g1 = E - r0 * sa - zc - zq * r0, E - r1 * sa - zc - zq * r1
    split = r0 + (r1 - r0) * g0 / (g0 - g1) if (g0 > 0) != (g1 > 0) and g0 != g1 else r1
    if S > Su and r0 < split < r1:
        # while cutting, the pressure steps from S to the resting strength where the base leaves the floor. The step moves along the base with depth
        z = E - split * sa
        w = (min(H * z, S) - min(H * z, Su)) / abs(zq + sa)
        for i in range(3):
            m[i] += w
            m[3 + i] -= w
            w *= split
    for part in range(2):
        a, b = (r0, split) if part == 0 else (split, r1)
        if b <= a:
            continue
        mid = (a + b) / 2
        if E - mid * sa >= zc + zq * mid:
            less = K * lift
            rs = min(max((E - cap) / sa if sa != 0 else (b if E > cap else a), a), b)  # depth passes cap here
            u, v, a, b = (a, rs, rs, b) if sa >= 0 else (rs, b, a, rs)  # deeper than cap, and not
            if v > u and S > less:
                _add(o, m, u, v, S - less, 0.0, 0.0, 0.0, 1.0)
                o[11] -= K * (v - u)
                o[12] -= K * (v * v - u * u) / 2
            if sa < 0 or lift > 0 and sa > 0:
                x = (E - less / H) / sa
                a, b = (a, min(b, x)) if sa > 0 else (max(a, x), b)
            if b > a and H * E - H * sa * (a + b) / 2 > less:
                _add(o, m, a, b, H * E - less, -H * sa, H, 0.0, 0.0)
                o[11] += (H - K) * (b - a)
                o[12] += (H - K) * (b * b - a * a) / 2
        else:
            # remembered depth above or below the cap
            c = b
            if zq != 0:
                x = (Su / H - zc) / zq
                if a < x < b:
                    c = x
            for sub in range(2):
                u, v = (a, c) if sub == 0 else (c, b)
                if v <= u:
                    continue
                if H * (zc + zq * (u + v) / 2) > Su:
                    A, B, pm, ps = Su - K * (zc - e), -K * (zq + sa), -K, 1.0 if Su == S else 0.0
                else:
                    A, B, pm, ps = H * zc - K * (zc - e), H * zq - K * (zq + sa), H - K, 0.0
                pu, pv = A + B * u, A + B * v
                if pu <= 0 and pv <= 0:
                    continue
                if pu < 0:
                    u = min(-A / B, v)
                elif pv < 0:
                    v = max(-A / B, u)
                _add(o, m, u, v, A, B, K, pm, ps)


@jit
def _p(z, zm, H, S, Su, K, lift):
    if z <= 0:
        return 0.0
    return max(0.0, min(H * (z + lift), S) - K * lift) if z + lift >= zm else max(0.0, min(H * zm, Su) - K * (zm - z))


@jit
def _side_piece(o, m, r0, r1, e, sa, zc, zq, E, g, H, S, K):
    """The same for the wall: ceiling min(H (E - r g), S) at the depth of the point, less K times how far the side e - r sa has come out of the remembered zc + zq r."""
    m[:] = 0
    u0, uq = zc - e, zq + sa  # distance from the wall: u0 + uq r
    rc = min(max((E - S / H) / g, r0), r1)  # ceiling S up to here
    a0, a1 = u0 + uq * r0, u0 + uq * r1
    split = r0 + (r1 - r0) * a0 / (a0 - a1) if (a0 > 0) != (a1 > 0) else r1
    x, y = min(rc, split), max(rc, split)
    for a, b in ((r0, x), (x, y), (y, r1)):
        if b <= a:
            continue
        mid = (a + b) / 2
        off, flat = u0 + uq * mid > 0, mid < rc
        A, B = (S, 0.0) if flat else (H * E, -H * g)
        if off:
            A, B = A - K * u0, B - K * uq
        pa, pb = A + B * a, A + B * b
        if pa <= 0 and pb <= 0:
            continue
        if pa < 0:
            a = min(-A / B, b)
        elif pb < 0:
            b = max(-A / B, a)
        i0, i1, i2 = b - a, (b * b - a * a) / 2, (b * b * b - a * a * a) / 3
        o[0] += A * i0 + B * i1
        o[1] += A * i1 + B * i2
        if not flat:
            o[8] += H * i0
            o[9] += H * i1
            o[17] -= H * i1
            o[18] -= H * i2
        if off:
            m[0] += K * i0
            m[1] += K * i1
            m[2] += K * i2
            o[11] -= u0 * i0 + uq * i1
            o[12] -= u0 * i1 + uq * i2
    m[3], m[4], m[5] = -m[0], -m[1], -m[2]


@jit
def _side_p(r, u, E, g, H, S, K):
    return max(0.0, min(H * (E - r * g), S) - K * max(0.0, u))


NO = 20  # numbers face_force writes


@jit
def face_force(wall, n, vy, vz, row, Y, s, e, sa, W, g, H, S, Su, K, lift, E, had, old, o, m):
    """One face of one strip against one place: the base, or (wall) the inside of the ski.

    Base. n, vy, vz, row: the polyline is the first n points of that row. Y: loaded edge, positive left; s = +1 if the base reaches to the left of it.
    sa, g: loss of depth and sideways distance in the plane of the place, per metre across the base: sine and cosine of the edge angle if the ski stands square to it.
    lift: how much deeper it has been within this very step. had, old: the two ends of the base at the start of the step, as from ends(). Su: strength that unloading starts from.

    The snow is met as it is NOW, not as it was at the start of the step: each end of the base has moved in a straight line from old to its present place, and what it swept is as
    deep as the end was when it passed. That matters where the base stands now on snow that it only reached during the step. A base that moves inward and up is above the path of
    its own edge there, so it presses nothing.

    Wall. Depth and position change places: Y is the depth of the edge and s = -1, e how far inward the edge stands (FAR_OUT - outward position), sa the loss of that per metre up
    the side, W the height of the side, g the loss of depth per metre up the side, K the unloading stiffness times gc of oblique(), E the depth of the edge.

    o, NO numbers: force F and moment M about the edge, then their derivatives with e (2, 3), s Y (4, 5), sa (6, 7), S (8, 9); 10 is the pressure at r = W;
    with lift (11, 12), g (13, 14), and with W beyond the pressure at its end (15, 16). For the wall 8, 9 are with E, 11, 12 with K, and 17, 18 belong to g as well. m: work array of 6."""
    o[:] = 0
    if e <= 0 and e - W * sa <= 0:  # with sa < 0 the far end is the deeper one: a nearly flat ski that has turned
        return
    R = min(W, E / g) if wall else min(W, e / sa) if sa > 0 else W
    Yo, gi = s * Y, 1 / g
    zm_end, reach = 0.0, S / K  # a base lifted further than this off the old floor feels nothing
    # what the two ends swept. near: from the loaded edge outward to where it was; far: from where the far end was to where it is
    near, far = 0.0, R
    dn = df = kn = zf = B = A0 = A1 = 0.0
    if had:
        i = 0 if s > 0 else 2
        dn, z0 = s * old[i] - Yo, old[i + 1]
        if dn > 1e-12 and z0 > 0:
            near, kn = dn / g, (z0 - e) * g / dn
        i = 2 - i
        df, zf = Yo + g * W - s * old[i], e - W * sa
        B = old[i + 1] - zf
        if R >= W and df > 1e-12 and B > 0:
            far, A0, A1 = max(near, W - df / g), 1 - g * W / df, g / df
    r = zl = ql = 0.0  # start of the present stretch; the polyline on it
    i = 0
    fixed = False  # the start of the stretch stands still in the snow
    while r < R:
        # the polyline from r on, up to its next point
        stop, zl, ql, still = R, 0.0, 0.0, False
        while i < n:
            j = i if s > 0 else n - 1 - i
            oj = s * vy[row, j]
            rj = (oj - Yo) * gi
            if rj <= r:
                i += 1
                continue
            if i > 0:
                k = j - 1 if s > 0 else j + 1
                ok = s * vy[row, k]
                if oj - ok < 1e-9:  # a jump, perhaps with rounding dust in it
                    i += 1
                    continue
                ql = (vz[row, j] - vz[row, k]) / (oj - ok)
                zl = vz[row, k] + ql * (Yo - ok)
            if rj < R:
                stop, still = rj, True
            break
        if r < near < stop:
            stop, still = near, True
        if r < far < stop:
            stop, still = far, True
        zq = ql * g
        if stop < R and zl + (zq + sa) * r >= e + reach and zl + (zq + sa) * stop >= e + reach:
            r, fixed = stop, still  # lifted off a floor this deep already; nothing swept can change that
            continue
        # the deeper of polyline and swept line; they may cross once
        way = 1 if stop <= near else 2 if r >= far else 0
        cut = stop
        if way > 0:
            zs, qs = (e, kn) if way == 1 else (zf + B * (1 - A0), -B * A1)
            d0, d1 = zs + qs * r - zl - zq * r, zs + qs * stop - zl - zq * stop
            if (d0 > 0) != (d1 > 0):
                cut = min(max(r + (stop - r) * d0 / (d0 - d1), r), stop)
        for half in range(2):
            u, v = (r, cut) if half == 0 else (cut, stop)
            if v <= u:
                continue
            swept = way > 0 and (d0 > 0 if half == 0 else d1 > 0)
            zc, q = (zs, qs) if swept else (zl, zq)
            if v == R and stop == R:
                zm_end = zc + q * R
            if zc + q * u - e + u * sa < reach or zc + q * v - e + v * sa < reach:
                if wall:
                    _side_piece(o, m, u, v, e, sa, zc, q, E, g, H, S, K)
                else:
                    _piece(o, m, u, v, e, sa, zc, q, H, S, Su, K, lift)
                o[2] += m[0]
                o[3] += m[1]
                o[6] -= m[1]
                o[7] -= m[2]
                if not swept:
                    o[4] += ql * m[3]
                    o[5] += ql * m[4]
                    o[13] += ql * m[4]
                    o[14] += ql * m[5]
                elif way == 1:
                    o[2] += m[3] - g / dn * m[4]
                    o[3] += m[4] - g / dn * m[5]
                    o[4] += kn / dn * m[4]
                    o[5] += kn / dn * m[5]
                    o[13] += kn / g * m[4]
                    o[14] += kn / g * m[5]
                else:
                    for c in range(2):
                        q0, q1 = m[3 + c], m[4 + c]
                        w = A0 * q0 + A1 * q1
                        o[2 + c] += w
                        o[6 + c] -= W * w
                        o[4 + c] -= B / df * (q0 - w)
                        o[13 + c] += B / df * A0 * (W * q0 - q1)
                        o[15 + c] += (B * A1 - sa) * w
                # ends that stand still in the snow move along the base
                if u == r and fixed:
                    p = (_side_p(u, zc + q * u - e + u * sa, E, g, H, S, K) if wall else _p(e - u * sa, zc + q * u, H, S, Su, K, lift)) * gi
                    o[4] += p
                    o[5] += p * u
                    o[13] += p * u
                    o[14] += p * u * u
                if v == stop and still:
                    p = (_side_p(v, zc + q * v - e + v * sa, E, g, H, S, K) if wall else _p(e - v * sa, zc + q * v, H, S, Su, K, lift)) * gi
                    o[4] -= p
                    o[5] -= p * v
                    o[13] -= p * v
                    o[14] -= p * v * v
        r, fixed = stop, still
    if R >= W and not wall:
        o[10] = _p(e - W * sa, zm_end, H, S, Su, K, lift)


@jit
def _I0(z, H, S):
    c = S / H
    return H * z * z / 2 if z < c else S * (z - c / 2)


@jit
def _I1(z, H, S):
    c = S / H
    return H * z**3 / 3 if z < c else S * (z * z / 2 - c * c / 6)


@jit
def fresh_side(e, nb, side, H, S0):
    """Outer side of the ski on fresh snow, lower corner at depth e, nb = n . n_b: force, moment about that corner, then derivatives of each with e and nb."""
    if e <= 0:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    if nb * side < 1e-5 * e:  # side of the ski flat on the snow
        F, Fe = min(H * e, S0) * side, H * side if H * e < S0 else 0.0
        return F, F * side / 2, Fe, Fe * side / 2, 0.0, 0.0
    full = e > side * nb
    z, ze, zn = (e - side * nb, 1.0, -side) if full else (0.0, 0.0, 0.0)
    D0, D1 = _I0(e, H, S0) - _I0(z, H, S0), _I1(e, H, S0) - _I1(z, H, S0)
    pe, pz = min(H * e, S0), min(H * z, S0)
    F, M = D0 / nb, (e * D0 - D1) / nb**2
    return F, M, (pe - pz * ze) / nb, (D0 - (e - z) * pz * ze) / nb**2, -(pz * zn + F) / nb, -(e - z) * pz * zn / nb**2 - 2 * M / nb


@jit
def side_ends(Y, s, e, tau, side, nb, new):
    """Top and lower corner of the inside of the ski in the plane of a place, as (depth, FAR_OUT - outward position). tau: how much further inward it stands per metre of height."""
    new[0], new[1], new[2], new[3] = e - side * nb, FAR_OUT - s * Y + side * nb * tau, e, FAR_OUT - s * Y


@jit
def pressed(n, vy, vz, a, b):
    """How much of the stretch between a and b has been pressed before, m."""
    lo, hi, w = min(a, b), max(a, b), 0.0
    for i in range(1, n):
        if vz[i] > 0 or vz[i - 1] > 0:
            w += max(0.0, min(hi, vy[i]) - max(lo, vy[i - 1]))
    return w


@jit
def _push(n, y, z, py, pz):
    if n > 0 and y[n - 1] == py and z[n - 1] == pz:
        return n
    y[n], z[n] = py, pz
    return n + 1


@jit
def _covered(n, vy, vz, y1, z1, y2, z2):
    """The line is nowhere deeper than the profile: nothing to do, which is the usual case behind the boot."""
    if n < 2 or y1 < vy[0] or y2 > vy[n - 1]:
        return False
    q, i = (z2 - z1) / (y2 - y1), 1
    while i < n - 1 and vy[i] <= y1:
        i += 1
    if vy[i] <= vy[i - 1] or z1 > vz[i - 1] + (vz[i] - vz[i - 1]) * (y1 - vy[i - 1]) / (vy[i] - vy[i - 1]):
        return False
    while vy[i] < y2:
        if z1 + q * (vy[i] - y1) > vz[i]:
            return False
        i += 1
    return vy[i] > vy[i - 1] and z2 <= vz[i - 1] + (vz[i] - vz[i - 1]) * (y2 - vy[i - 1]) / (vy[i] - vy[i - 1])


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
    if y2 - y1 < 1e-9 or _covered(n, vy, vz, y1, z1, y2, z2):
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
        if not y < y2:  # also ends it if a number is not finite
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
def ends(Y, s, e, sa, W, g, new):
    """Left and right end of the base in the plane of a place, as (y, z) pairs. sa, g as in base_force."""
    y2, z2 = Y + s * W * g, e - W * sa
    if s > 0:
        new[0], new[1], new[2], new[3] = Y, e, y2, z2
    else:
        new[0], new[1], new[2], new[3] = y2, z2, Y, e


@jit
def update_profile(n, vy, vz, old, new, had, ty, tz, tol, s):
    """The base moved in a straight line from old to new, each (y, z) of the left end and (y, z) of the right end, see ends(). had: old exists. s: side of the loaded edge."""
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


@jit
def mark_side(n, vz, vv, z1, v1, z2, v2, ty, tz, tol, near):
    """deepen() for the wall, leaving out what is above the snow."""
    if z1 > z2:
        z1, v1, z2, v2 = z2, v2, z1, v1
    if z2 <= 0:
        return n
    if z1 < 0:
        z1, v1 = 0.0, v1 - z1 * (v2 - v1) / (z2 - z1)
    return deepen(n, vz, vv, z1, v1, z2, v2, ty, tz, tol, -1, near)


@jit
def update_side(n, vz, vv, old, new, had, ty, tz, tol):
    """The side of the ski moved in a straight line from old to new, see side_ends()."""
    near = (new[0] - 1e-3, new[2] + 1e-3)
    if had:
        for i in (2, 0):
            n = mark_side(n, vz, vv, old[i], old[i + 1], new[i], new[i + 1], ty, tz, tol, near)
    return mark_side(n, vz, vv, new[0], new[1], new[2], new[3], ty, tz, tol, near)


@jit
def side_work(n, y, z, m, vz, vv, s, H, S):
    """Work left in the snow by the side of the ski, J per metre of track: over all depths, min(H z, S) times how far the wall stands inward of the snow the base has pressed."""
    if n < 2 or m < 2:
        return 0.0
    w, deep, N = 0.0, 0.0, 400
    for i in range(n):
        deep = max(deep, z[i])
    i, k = 0, 0
    for q in range(N):  # from the surface down: the first place, from inside, that the base has pressed as deep as d
        d = (q + 0.5) * deep / N
        while k < m - 1 and vz[k + 1] < d:
            k += 1
        if k == m - 1 or vz[k] > d:
            continue
        a = lambda j: j if s > 0 else n - 1 - j
        while i < n and z[a(i)] < d:
            i += 1
        if i == n:
            break
        x = s * y[a(i)]
        if i > 0 and z[a(i)] > z[a(i - 1)]:
            x -= s * (y[a(i)] - y[a(i - 1)]) * (z[a(i)] - d) / (z[a(i)] - z[a(i - 1)])
        v = vv[k] + (vv[k + 1] - vv[k]) * (d - vz[k]) / (vz[k + 1] - vz[k])
        if v > 0:
            w += min(H * d, S) * deep / N * max(0.0, x - (FAR_OUT - v))
    return w
