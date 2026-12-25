"""Compiled heart of core A: snow stations, contact of one station with the bent and twisted ski, and the implicit solve of one step.

Everything here is in the snow frame S (x down the fall line, z along n) or in ski axes K. Contact is evaluated at stations: planes across the track, fixed in the
snow, that keep the trench. The ski passes over them; its shape at a station comes from the beam's own shape functions. So what a place remembers never has to be
interpolated, and the pull of pressing the groove adds up to the compaction work place by place."""
import math
from typing import NamedTuple

import numpy as np
from ._jit import jit

from .beam import BW, factor, mul, solve3, solve_many
from .contact import MV, V0, _I0, base_force, deepen, profile_work, strength, tilt, update_profile, wall_force
from .strips import ends

NB = 13  # samples of the bump height across a station
DB = 0.02  # m between them


class Snowpack(NamedTuple):
    """Ring of stations; station k lives in slot k % size."""
    O: np.ndarray  # (NS, 2) a point of the plane
    T: np.ndarray  # (NS, 2) its normal, along the track
    n: np.ndarray  # number of profile points
    y: np.ndarray  # (NS, MV) sideways position, positive left of T
    z: np.ndarray  # deepest base so far
    wall: np.ndarray  # (NS, 2, 2) outward position and depth of the stored wall point, right-edge and left-edge trench
    has: np.ndarray  # (NS, 2) wall point exists
    old: np.ndarray  # (NS, 4) ends of the base at the last commit
    had: np.ndarray  # old exists
    was_in: np.ndarray  # the edge was in the snow at the last commit
    bump: np.ndarray  # (NS, NB) surface height
    mid: np.ndarray  # sideways position of the middle sample
    work: np.ndarray  # (NS, 3) J per m of track: base work left as compaction, wall work, friction across


def snowpack(size):
    f = np.zeros
    return Snowpack(f((size, 2)), f((size, 2)), f(size, np.int64), f((size, MV)), f((size, MV)), f((size, 2, 2)), f((size, 2), np.bool_), f((size, 4)),
                    f(size, np.bool_), f(size, np.bool_), f((size, NB)), f(size), f((size, 3)))


@jit
def clear(sp, j, ox, oy, tx, ty):
    sp.O[j, 0], sp.O[j, 1], sp.T[j, 0], sp.T[j, 1] = ox, oy, tx, ty
    sp.n[j] = 0
    sp.has[j, :] = False
    sp.had[j] = sp.was_in[j] = False
    sp.bump[j, :] = 0
    sp.mid[j] = 0
    sp.work[j, :] = 0


@jit
def where(sp, j, p, X):
    """Place along the ski (m from the boot) where the plane of slot j cuts it."""
    c = sp.T[j, 0] * X[0] + sp.T[j, 1] * X[1]
    return ((sp.O[j, 0] - p[0]) * sp.T[j, 0] + (sp.O[j, 1] - p[1]) * sp.T[j, 1]) / c


@jit
def lay(sp, lo, hi, first, p, X, pc, Xc, tail, tip, ds):
    """Make sure stations lo..hi-1 cover the ski at the trial pose p, X (its axis). New ones are laid along the axis of the committed pose pc, Xc, so they do not
    depend on the trial. Returns lo, hi, and whether the ski left all its stations behind and got a new set."""
    size = len(sp.n)
    if not first:
        new = X[0] * sp.T[(lo + hi) // 2 % size, 0] + X[1] * sp.T[(lo + hi) // 2 % size, 1] < 0.3
        new = new or where(sp, (hi - 1) % size, p, X) < tail or where(sp, lo % size, p, X) > tip
        if new:
            first = True
            lo = hi  # the slots after the live ones are free: at most half the ring is live
    else:
        new = True
        hi = lo
    if first:
        l = math.hypot(X[0], X[1])
        count = int((tip - tail) / ds) + 2
        for i in range(count):
            x = tail - ds / 2 + i * ds
            clear(sp, (lo + i) % size, p[0] + x * X[0], p[1] + x * X[1], X[0] / l, X[1] / l)
        return lo, lo + count, True
    l = math.hypot(Xc[0], Xc[1])
    xh, xl = where(sp, (hi - 1) % size, pc, Xc), where(sp, lo % size, pc, Xc)
    while where(sp, (hi - 1) % size, p, X) < tip + ds / 2 and hi - lo < size // 2 - 1:
        xh += ds / l
        clear(sp, hi % size, pc[0] + xh * Xc[0], pc[1] + xh * Xc[1], Xc[0] / l, Xc[1] / l)
        hi += 1
    while where(sp, lo % size, p, X) > tail - ds / 2 and hi - lo < size // 2 - 1:
        lo -= 1
        xl -= ds / l
        clear(sp, lo % size, pc[0] + xl * Xc[0], pc[1] + xl * Xc[1], Xc[0] / l, Xc[1] / l)
    return lo, hi, False


@jit
def surface(sp, j, Y):
    """Height of the undisturbed surface and its sideways slope."""
    x = (Y - sp.mid[j]) / DB + (NB - 1) / 2
    if x <= 0:
        return sp.bump[j, 0], 0.0
    if x >= NB - 1:
        return sp.bump[j, NB - 1], 0.0
    i = int(x)
    d = sp.bump[j, i + 1] - sp.bump[j, i]
    return sp.bump[j, i] + d * (x - i), d / DB


@jit
def untouched(n, y, j, Y):
    """1 where the edge meets snow no strip has touched, 0 inside an old trench, with 0.2 mm between them (a switch there would leave a step without a solution).
    Also the slope with Y."""
    if n == 0:
        return 1.0, 0.0
    d, g = (y[j, 0] - Y, -1.0) if Y < y[j, 0] else (Y - y[j, n - 1], 1.0)
    if d <= 0:
        return 0.0, 0.0
    return (1.0, 0.0) if d >= 2e-4 else (d / 2e-4, g / 2e-4)


# rows of the seed matrix: how each direction moves the local quantities. seeds and dout are flat, 16 numbers a row
Sx, Sw, Sw1, St, St1, Swd, Std, Sn, SL, Sz, SY, SV, SO, NSEED = 0, 1, 2, 3, 4, 5, 6, 7, 10, 13, 14, 15, 18, 21
NOUT = 8  # lift on the beam, twisting moment, force (3), moment about the sole origin (3), all in ski axes, per metre
NDIAG = 16  # base force, wall force, friction across, friction along, v_out, v_sink, v_t, v_along, v_cut, depth, Y, signed edge, x, power into the snow (forces and power per metre), length, force along z_K per metre


@jit
def _cossin(x):
    if abs(x) > 0.25:
        return math.cos(x), math.sin(x)
    y = x * x  # series, exact to rounding in this range
    return (1 - y / 2 * (1 - y / 12 * (1 - y / 30 * (1 - y / 56 * (1 - y / 90 * (1 - y / 132))))),
            x * (1 - y / 6 * (1 - y / 20 * (1 - y / 42 * (1 - y / 72 * (1 - y / 110 * (1 - y / 156)))))))


@jit
def _tanh(x):
    return math.tanh(x) if abs(x) < 19 else math.copysign(1.0, x)


@jit
def contact(sp, j, x, w, w1, tw, tw1, wd, twd, geo, sn, memory, n, L, pz, pY, V, Om, dt, seeds, D, out, dout, diag, o, ow):
    """Snow load per metre at one station and its derivative in D directions. n, L: snow normal and station's left, in ski axes. pz, pY: sole origin along them.
    V, Om: velocity and turning of the sole, in ski axes. dt: length of the step. Returns False if there is no contact."""
    b, b1, b2 = geo[0] / 2 + x * x * geo[1] / 2, x * geo[1], geo[1]
    up = max(0.0, x - geo[3])
    h0, h01, h02 = -geo[2] * x * x + geo[4] * up * up, -2 * geo[2] * x + 2 * geo[4] * up, -2 * geo[2] + (2 * geo[4] if up > 0 else 0.0)
    ct, st = _cossin(tw)
    hh, h1 = h0 + w, h01 + w1
    nc0 = n[1] * ct + n[2] * st
    s = 1.0 if nc0 >= 0 else -1.0
    ey, ez = -s * b * ct, hh - s * b * st
    Y = pY + L[0] * x + L[1] * ey + L[2] * ez
    pe = pz + n[0] * x + n[1] * ey + n[2] * ez
    # the surface is read under the loaded edge, moving to the centre line below 0.05 rad: on a bump the two edges stand at different heights, and the switch from one
    # to the other would be a jump
    Yc = pY + L[0] * x + L[2] * hh
    a0 = abs(nc0)
    toward = min(1.0, 20 * a0)
    hs, hs1 = surface(sp, j, Yc + toward * (Y - Yc))
    e = hs - pe
    ws = e / (2 * b * a0) if a0 * 2 * b > e else 1.0
    active = 0.75 < ws < 1
    kap = min(1.0, 4 * (1 - ws))
    diag[9], diag[10], diag[12] = e, Y, x
    if e <= 0:
        return False
    gy, gz = -s * kap * (b1 * ct - b * tw1 * st), h1 - s * kap * (b1 * st + b * tw1 * ct)
    lg = math.sqrt(1 + gy * gy + gz * gz)
    tx, ty, tz = 1 / lg, gy / lg, gz / lg
    q = ct * ty + st * tz
    lc = math.sqrt(1 - q * q)
    cx, cy, cz = -q * tx / lc, (ct - q * ty) / lc, (st - q * tz) / lc
    bx, by, bz = ty * cz - tz * cy, tz * cx - tx * cz, tx * cy - ty * cx
    sa = min(max(0.0, s * (n[0] * cx + n[1] * cy + n[2] * cz)), 0.99999)
    a = math.asin(sa)
    ca = math.sqrt(1 - sa * sa)
    B = kap * b
    ry, rz = -s * B * ct, hh - s * B * st
    ux, uy, uz = V[0] + Om[1] * rz - Om[2] * ry, V[1] + Om[2] * x - Om[0] * rz + s * twd * B * st, V[2] + Om[0] * ry - Om[1] * x + wd - s * twd * B * ct
    kx, ky, kz = n[1] * tz - n[2] * ty, n[2] * tx - n[0] * tz, n[0] * ty - n[1] * tx
    lk = math.sqrt(kx * kx + ky * ky + kz * kz)
    mx, my, mz = -s * kx / lk, -s * ky / lk, -s * kz / lk
    vo, vs = -(ux * mx + uy * my + uz * mz), -(ux * n[0] + uy * n[1] + uz * n[2])
    vt, vl = s * (ux * cx + uy * cy + uz * cz), ux * tx + uy * ty + uz * tz
    ta = sa / ca
    vc = 0.0
    if a > 1e-4:
        vc = max(0.0, vo + min(0.0, vs / ta))
    d, dd = tilt(a, sn)
    td = d * (1 + d * d * (1 / 3 + d * d * (2 / 15 + d * d * (17 / 315 + d * d * 62 / 2835)))) if d < 0.2 else math.tan(d)
    S, Sa, Sv = strength(a, ta, vc, td, dd, sn)
    H, S0, K, mu = sn[0], sn[1], sn[4], sn[5]
    W = 2 * b
    # The shovel is a sharp bend. A place that passed it during this step was pressed deepest at the bend, between two steps, and has been rising with the present
    # speed since. Without this the snow just behind the bend would seem to be still loading, and hold the tip up by an amount that grows with the step.
    lift, part, rise = 0.0, 0.0, 0.0
    if memory and V[0] > 0 and x < geo[3] < x + V[0] * dt:
        part, rise = (geo[3] - x) / V[0], vo * ta + vs
        lift = max(0.0, -rise * part)
    base_force(sp.n[j] if memory else 0, sp.y, sp.z, j, Y, int(s), e, a, W, H, S, K, lift, o)
    Fb, Mb = o[0], o[1]
    side, gap, stored, new, dnew = 0 if s > 0 else 1, 0.0, False, 0.0, 0.0
    if memory and sp.has[j, side] and not sp.was_in[j]:
        new, dnew = untouched(sp.n[j], sp.y, j, Y)
    if memory and sp.has[j, side] and new < 1:
        Yw, ew = sp.wall[j, side, 0], sp.wall[j, side, 1]
        gap = (s * Y - Yw) * ca - (e - ew) * sa
        stored = gap > 0
    # a place that met its first edge during this very step has no stored point yet. If the edge is moving off the wall it has done so for half a step on average
    start = max(0.0, vt) * dt / 2 if memory else 0.0
    if not stored and new == 0 and not (memory and sp.has[j, side]) or new >= 1:
        gap = start
    wall_force(e, a, gap, geo[7], W, H, S0, K, ow, 0)
    F0 = M0 = 0.0
    if stored and new > 0:
        wall_force(e, a, start, geo[7], W, H, S0, K, ow, 10)
        F0, M0 = (ow[10] - ow[0]) * dnew, (ow[11] - ow[1]) * dnew
        for i in range(10):
            ow[i] += new * (ow[10 + i] - ow[i])
    ramp, dramp = 1.0, 0.0
    if not memory:
        ramp = math.tanh(max(0.0, -vt) / V0)
        dramp = -(1 - ramp * ramp) / V0 if vt < 0 else 0.0
    Fw, Mw = ow[0] * ramp, ow[1] * ramp
    if Fb <= 0 and Fw <= 0:  # riding in its trench without touching it
        diag[4], diag[5], diag[6], diag[7], diag[8], diag[11] = vo, vs, vt, vl, vc, s * a
        return False
    t1, t2, t3 = _tanh(vt / V0), _tanh(vc / V0), _tanh(vl / V0)
    rT, rg = mu * t1 + (td - mu) * t2, mu * t3
    T, G = Fb * rT, Fb * rg
    side_f = s * (Fw - T)
    fx, fy, fz = Fb * bx + side_f * cx - G * tx, Fb * by + side_f * cy - G * ty, Fb * bz + side_f * cz - G * tz
    Mt, Mn = s * (Mb - Mw), s * Mb * rg
    out[0] = fz
    out[1] = -s * b * (ct * fz - st * fy) + Mt * tx + Mn * bx
    out[2], out[3], out[4] = fx, fy, fz
    out[5], out[6], out[7] = ey * fz - ez * fy + Mt * tx + Mn * bx, ez * fx - x * fz + Mt * ty + Mn * by, x * fy - ey * fx + Mt * tz + Mn * bz
    diag[0], diag[1], diag[2], diag[3], diag[4], diag[5], diag[6], diag[7], diag[8], diag[11] = Fb, Fw, T, G, vo, vs, vt, vl, vc, s * a
    diag[15] = fz
    # power of the snow on the strip: force at the point (x, ry, rz) whose velocity is u, plus the moment about that point times the turning rate of the strip
    P0, P1, P2 = out[5] - ry * fz + rz * fy, out[6] - rz * fx + x * fz, out[7] - x * fy + ry * fx
    diag[13] = -(fx * ux + fy * uy + fz * uz + P0 * (Om[0] + twd) + P1 * Om[1] + P2 * Om[2])
    c1, c2, c3 = (1 - t1 * t1) / V0, (1 - t2 * t2) / V0, (1 - t3 * t3) / V0
    # everything that branches is settled here, so that the loop over directions is plain arithmetic the compiler can do four at a time
    yy, zz = b1 * ct - b * tw1 * st, b1 * st + b * tw1 * ct
    fk, iW = -4.0 if active else 0.0, 1 / (W * max(a0, 1e-300)) if active else 0.0
    ft = 20.0 if toward < 1 else 0.0
    a0 = a0 if active else 1.0
    f1 = f2 = f3 = gY = gE = gA = 0.0
    if vc > 0:
        f1 = 1.0
        if vs < 0:
            f2, f3 = 1 / ta, -vs / (sa * sa)
    gV = dt / 2 if gap > 0 and not stored else 0.0
    if stored:
        gY, gE, gA = s * ca, sa, (s * Y - Yw) * sa + (e - ew) * ca
    Fe, Me, FY, MY, Fa, Ma, FS, MS, Fr = o[2], o[3], s * o[4], s * o[5], o[6], o[7], o[8], o[9], o[10]
    We, Wa, Wg, Wm, Wn, Wh, Wb, Wc = ow[2] * ramp, ow[3] * ramp, ow[4] * ramp, ow[5] * ramp, ow[6] * ramp, ow[7] * ramp, ow[8] * ramp, ow[9] * ramp
    F0, M0, Wv, Wu, dtd = F0 * ramp, M0 * ramp, ow[0] * dramp, ow[1] * dramp, (1 + td * td) * dd * t2
    Rv, Ra, Rx, FR, MR = (-part, -part * vo * (1 + ta * ta), rise / V[0], o[11], o[12]) if lift > 0 else (0.0, 0.0, 0.0, 0.0, 0.0)
    n0, n1, n2 = n
    L0, L1, L2 = L
    O0, O1, O2 = Om
    for i in range(min(D, 16)):  # rows of 16: the compiler sees that they do not overlap and takes four directions at a time
        dx, dw, dw1, dtw, dt1, dn0, dn1, dn2 = seeds[i], seeds[i + 16], seeds[i + 32], seeds[i + 48], seeds[i + 64], seeds[i + 112], seeds[i + 128], seeds[i + 144]
        db, db1 = b1 * dx, b2 * dx
        dhh, dh1 = h01 * dx + dw, h02 * dx + dw1
        dey, dez = -s * (db * ct - b * st * dtw), dhh - s * (db * st + b * ct * dtw)
        dY = seeds[i + 224] + seeds[i + 160] * x + seeds[i + 176] * ey + seeds[i + 192] * ez + L0 * dx + L1 * dey + L2 * dez
        dpe = seeds[i + 208] + dn0 * x + dn1 * ey + dn2 * ez + n0 * dx + n1 * dey + n2 * dez
        dYc = seeds[i + 224] + seeds[i + 160] * x + seeds[i + 192] * hh + L0 * dx + L2 * dhh
        dnc = s * (dn1 * ct + dn2 * st + (n2 * ct - n1 * st) * dtw)
        de = hs1 * (dYc + toward * (dY - dYc) + ft * dnc * (Y - Yc)) - dpe
        dk = fk * (de * iW - ws * (db / b + dnc / a0))
        dgy = -s * (dk * yy + kap * (db1 * ct - db * tw1 * st - b * dt1 * st - zz * dtw))
        dgz = dh1 - s * (dk * zz + kap * (db1 * st + db * tw1 * ct + b * dt1 * ct + yy * dtw))
        dl = (ty * dgy + tz * dgz) / lg
        dtx, dty, dtz = -tx * dl, dgy / lg - ty * dl, dgz / lg - tz * dl
        dct, dst = -st * dtw, ct * dtw
        dq = dct * ty + ct * dty + dst * tz + st * dtz
        dlc = -q * dq / lc
        dcx, dcy, dcz = (-dq * tx - q * dtx - cx * dlc) / lc, (dct - dq * ty - q * dty - cy * dlc) / lc, (dst - dq * tz - q * dtz - cz * dlc) / lc
        dbx = dty * cz - dtz * cy + ty * dcz - tz * dcy
        dby = dtz * cx - dtx * cz + tz * dcx - tx * dcz
        dbz = dtx * cy - dty * cx + tx * dcy - ty * dcx
        da = s * (dn0 * cx + dn1 * cy + dn2 * cz + n0 * dcx + n1 * dcy + n2 * dcz) / ca
        dB = dk * b + kap * db
        dry, drz = -s * (dB * ct - B * st * dtw), dhh - s * (dB * st + B * ct * dtw)
        k1, k2 = s * (seeds[i + 96] * B + twd * dB), s * twd * B * dtw
        dux = seeds[i + 240] + seeds[i + 304] * rz - seeds[i + 320] * ry + O1 * drz - O2 * dry
        duy = seeds[i + 256] + seeds[i + 320] * x - seeds[i + 288] * rz + O2 * dx - O0 * drz + k1 * st + k2 * ct
        duz = seeds[i + 272] + seeds[i + 288] * ry - seeds[i + 304] * x + O0 * dry - O1 * dx + seeds[i + 80] - k1 * ct + k2 * st
        dkx, dky, dkz = dn1 * tz - dn2 * ty + n1 * dtz - n2 * dty, dn2 * tx - dn0 * tz + n2 * dtx - n0 * dtz, dn0 * ty - dn1 * tx + n0 * dty - n1 * dtx
        dlk = (kx * dkx + ky * dky + kz * dkz) / lk
        dmx, dmy, dmz = (-s * dkx - mx * dlk) / lk, (-s * dky - my * dlk) / lk, (-s * dkz - mz * dlk) / lk
        dvo = -(dux * mx + duy * my + duz * mz + ux * dmx + uy * dmy + uz * dmz)
        dvs = -(dux * n0 + duy * n1 + duz * n2 + ux * dn0 + uy * dn1 + uz * dn2)
        dvt = s * (dux * cx + duy * cy + duz * cz + ux * dcx + uy * dcy + uz * dcz)
        dvl = dux * tx + duy * ty + duz * tz + ux * dtx + uy * dty + uz * dtz
        dvc = f1 * dvo + f2 * dvs + f3 * da
        dS = Sa * da + Sv * dvc
        dW = 2 * db
        dR = Rv * (ta * dvo + dvs) + Ra * da + Rx * dx
        dFb = Fe * de + FY * dY + Fa * da + FS * dS + Fr * dW + FR * dR
        dMb = Me * de + MY * dY + Ma * da + MS * dS + Fr * W * dW + MR * dR
        dg = gY * dY - gE * de - gA * da + gV * dvt
        dFw = We * de + Wa * da + Wg * dg + Wb * dW + F0 * dY + Wv * dvt
        dMw = Wm * de + Wn * da + Wh * dg + Wc * dW + M0 * dY + Wu * dvt
        dT = dFb * rT + Fb * (mu * c1 * dvt + dtd * da + (td - mu) * c2 * dvc)
        drg = mu * c3 * dvl
        dG = dFb * rg + Fb * drg
        ds = s * (dFw - dT)
        dfx = dFb * bx + Fb * dbx + ds * cx + side_f * dcx - dG * tx - G * dtx
        dfy = dFb * by + Fb * dby + ds * cy + side_f * dcy - dG * ty - G * dty
        dfz = dFb * bz + Fb * dbz + ds * cz + side_f * dcz - dG * tz - G * dtz
        dMt, dMn = s * (dMb - dMw), s * (dMb * rg + Mb * drg)
        dout[i] = dfz
        dout[i + 16] = -s * (db * (ct * fz - st * fy) + b * (dct * fz - dst * fy + ct * dfz - st * dfy)) + dMt * tx + Mt * dtx + dMn * bx + Mn * dbx
        dout[i + 32], dout[i + 48], dout[i + 64] = dfx, dfy, dfz
        dout[i + 80] = dey * fz + ey * dfz - dez * fy - ez * dfy + dMt * tx + Mt * dtx + dMn * bx + Mn * dbx
        dout[i + 96] = dez * fx + ez * dfx - dx * fz - x * dfz + dMt * ty + Mt * dty + dMn * by + Mn * dby
        dout[i + 112] = dx * fy + x * dfy - dey * fx - ey * dfx + dMt * tz + Mt * dtz + dMn * bz + Mn * dbz
    return True


@jit
def hermite(z, h, f):
    """f[0..3] values, f[4..7] first, f[8..11] second derivatives of the bending shape functions."""
    z2, z3 = z * z, z * z * z
    f[0], f[1], f[2], f[3] = 1 - 3 * z2 + 2 * z3, h * (z - 2 * z2 + z3), 3 * z2 - 2 * z3, h * (z3 - z2)
    f[4], f[5], f[6], f[7] = 6 * (z2 - z) / h, 1 - 4 * z + 3 * z2, 6 * (z - z2) / h, 3 * z2 - 2 * z
    f[8], f[9], f[10], f[11] = (12 * z - 6) / h**2, (6 * z - 4) / h, (6 - 12 * z) / h**2, (6 * z - 2) / h


@jit
def rotmul(R, v, transpose):
    if transpose:
        return (R[0, 0] * v[0] + R[1, 0] * v[1] + R[2, 0] * v[2], R[0, 1] * v[0] + R[1, 1] * v[1] + R[2, 1] * v[2], R[0, 2] * v[0] + R[1, 2] * v[1] + R[2, 2] * v[2])
    return (R[0, 0] * v[0] + R[0, 1] * v[1] + R[0, 2] * v[2], R[1, 0] * v[0] + R[1, 1] * v[1] + R[1, 2] * v[2], R[2, 0] * v[0] + R[2, 1] * v[1] + R[2, 2] * v[2])


@jit
def pose_seeds(seeds, dxs, R, V, Om, T0, T1, xs, inside, w1, w2, tw1, wd1, twd1):
    """Directions 4 to 15: shift, small rotation, velocity and turning rate of the sole along the axes of S. Moving the sole also moves the station along the ski; dxs
    is how far."""
    X0, X1 = R[0, 0], R[1, 0]
    Tx = T0 * X0 + T1 * X1
    dxs[0], dxs[1], dxs[2] = -T0 / Tx, -T1 / Tx, 0
    seeds[16 * SY + 4], seeds[16 * SY + 5], seeds[16 * Sz + 6] = -T1, T0, 1
    VS, OS = rotmul(R, V, False), rotmul(R, Om, False)
    for u in range(3):
        r0, r1, r2 = R[0, u], R[1, u], R[2, u]
        # a fixed vector g changes in ski axes by R^T (g x axis): g x ex = (0, g2, -g1), g x ey = (-g2, 0, g0), g x ez = (g1, -g0, 0)
        seeds[16 * (Sn + u) + 7], seeds[16 * (Sn + u) + 8] = r1, -r0
        seeds[16 * (SL + u) + 7], seeds[16 * (SL + u) + 8], seeds[16 * (SL + u) + 9] = -T0 * r2, -T1 * r2, T0 * r0 + T1 * r1
        for at, g in ((SV, VS), (SO, OS)):
            seeds[16 * (at + u) + 7], seeds[16 * (at + u) + 8], seeds[16 * (at + u) + 9] = g[2] * r1 - g[1] * r2, g[0] * r2 - g[2] * r0, g[1] * r0 - g[0] * r1
        seeds[16 * (SV + u) + 10], seeds[16 * (SV + u) + 11], seeds[16 * (SV + u) + 12] = r0, r1, r2
        seeds[16 * (SO + u) + 13], seeds[16 * (SO + u) + 14], seeds[16 * (SO + u) + 15] = r0, r1, r2
    # the axis itself turns: d(T . X) = T . (axis x X)
    dxs[3], dxs[4], dxs[5] = xs * R[2, 0] * T1 / Tx, -xs * R[2, 0] * T0 / Tx, xs * (T0 * X1 - T1 * X0) / Tx
    for m in range(6):
        g = dxs[m] if inside else 0.0
        i = 4 + m
        seeds[16 * Sx + i], seeds[16 * Sw + i], seeds[16 * Sw1 + i], seeds[16 * St + i], seeds[16 * Swd + i], seeds[16 * Std + i] = g, w1 * g, w2 * g, tw1 * g, wd1 * g, twd1 * g


@jit
def assemble(beam, sn, sp, lo, hi, ds, memory, p, R, V, Om, d, dd, full, al, dt, Q, A, F, FX, Fd, QX, diag, wk):
    """Snow load of the whole ski for shape d and rates dd (all in ski axes; al = d(rate)/d(shape)).
    Q: load on the beam unknowns, A: minus its derivative, added to the band matrix. If full, also the force and moment F (ski axes) with its derivatives FX in the 12
    directions (shift, small rotation, velocity, turning rate, all in snow axes) and Fd with the beam unknowns, and QX = dQ in the 12 directions."""
    size, geo, h, N = len(sp.n), beam.geo, beam.h, beam.N
    tail, tip = geo[5], geo[6]
    seeds, out, dout, o, ow, f = wk
    n = (R[2, 0], R[2, 1], R[2, 2])
    X = (R[0, 0], R[1, 0])
    D = 16 if full else 4
    hit = 0
    dxs, Nw, N1, Nt, M1 = np.zeros(6), np.zeros(6), np.zeros(6), np.zeros(6), np.zeros(6)
    for k in range(lo, hi):
        j = k % size
        x = where(sp, j, p, X)
        c = min(ds, max(0.0, min(x + ds / 2, tip) - max(x - ds / 2, tail)))
        dg = diag[k - lo]
        dg[:] = 0
        if c <= 0:
            continue
        dg[14] = c
        inside = tail < x < tip
        dc = (1.0 if x - ds / 2 < tail else 0.0) - (1.0 if x + ds / 2 > tip else 0.0)
        xs = x
        x = min(max(x, tail), tip)
        i = min(int((x - tail) / h), N - 2)
        z = (x - tail) / h - i
        hermite(z, h, f)
        q = 3 * i
        w = w1 = w2 = wd = wd1 = 0.0
        for m, g in ((0, q), (1, q + 1), (2, q + 3), (3, q + 4)):
            w += f[m] * d[g]
            w1 += f[4 + m] * d[g]
            w2 += f[8 + m] * d[g]
            wd += f[m] * dd[g]
            wd1 += f[4 + m] * dd[g]
        tw, tw1 = (1 - z) * d[q + 2] + z * d[q + 5], (d[q + 5] - d[q + 2]) / h
        twd, twd1 = (1 - z) * dd[q + 2] + z * dd[q + 5], (dd[q + 5] - dd[q + 2]) / h
        T0, T1 = sp.T[j, 0], sp.T[j, 1]
        L = (R[1, 0] * T0 - R[0, 0] * T1, R[1, 1] * T0 - R[0, 1] * T1, R[1, 2] * T0 - R[0, 2] * T1)
        pY = -T1 * (p[0] - sp.O[j, 0]) + T0 * (p[1] - sp.O[j, 1])
        seeds[:] = 0
        seeds[16 * Sw + 0], seeds[16 * Swd + 0], seeds[16 * Sw1 + 1], seeds[16 * St + 2], seeds[16 * Std + 2], seeds[16 * St1 + 3] = 1, al, 1, 1, al, 1
        if full:
            pose_seeds(seeds, dxs, R, V, Om, T0, T1, xs, inside, w1, w2, tw1, wd1, twd1)
        if not contact(sp, j, x, w, w1, tw, tw1, wd, twd, geo, sn, memory, n, L, p[2], pY, V, Om, dt, seeds, D, out, dout, dg, o, ow):
            continue
        hit += 1
        # shape functions of the six unknowns: lift, slope, twist, twist rate; and how the load acts on them
        for u in range(2):
            g = 3 * u
            Nw[g], Nw[g + 1], Nw[g + 2], N1[g], N1[g + 1], N1[g + 2] = f[2 * u], f[2 * u + 1], 0, f[4 + 2 * u], f[5 + 2 * u], 0
            Nt[g], Nt[g + 1], Nt[g + 2], M1[g], M1[g + 1], M1[g + 2] = 0, 0, 1 - z if u == 0 else z, 0, 0, -1 / h if u == 0 else 1 / h
        for v in range(6):
            Q[q + v] += c * (Nw[v] * out[0] + Nt[v] * out[1])
            a0 = c * (Nw[v] * dout[0 + 0] + N1[v] * dout[0 + 1] + Nt[v] * dout[0 + 2] + M1[v] * dout[0 + 3])
            a1 = c * (Nw[v] * dout[16 + 0] + N1[v] * dout[16 + 1] + Nt[v] * dout[16 + 2] + M1[v] * dout[16 + 3])
            for u in range(6):
                A[q + u, v - u + BW] -= Nw[u] * a0 + Nt[u] * a1
        if full:
            for u in range(6):
                F[u] += c * out[2 + u]
                for v in range(6):
                    Fd[u, q + v] += c * (Nw[v] * dout[16 * (2 + u) + 0] + N1[v] * dout[16 * (2 + u) + 1] + Nt[v] * dout[16 * (2 + u) + 2] + M1[v] * dout[16 * (2 + u) + 3])
                for v in range(12):
                    FX[u, v] += c * dout[16 * (2 + u) + 4 + v]
                for v in range(6):
                    FX[u, v] += dc * dxs[v] * out[2 + u]
                for v in range(12):
                    QX[q + u, v] += c * (Nw[u] * dout[0 + 4 + v] + Nt[u] * dout[16 + 4 + v])
                a0, a1 = Nw[u] * out[0] + Nt[u] * out[1], c * (N1[u] * out[0] + M1[u] * out[1])
                for v in range(6):
                    QX[q + u, v] += dc * dxs[v] * a0 + seeds[16 * Sx + 4 + v] * a1
    return hit


@jit
def inertia(m, g, a, Om, dO, ints, out):
    """Weight minus mass times acceleration of the whole ski, and its moment about the sole origin, in ski axes. g, a: gravity and sole acceleration.
    ints: integrals of rho w, rho x w, rho (2 h0 w + w^2), then of the relative velocity: 1, x, h; relative acceleration: 1, x, h; twist acceleration."""
    M, Mx, Mxx, Mz, Mxz, Mzz = m[0], m[1], m[2], m[3] + ints[0], m[4] + ints[1], m[5] + ints[2]
    kx, ky, kz = a[0] - g[0], a[1] - g[1], a[2] - g[2]
    # acceleration of the point (x, 0, z): k + P x + Q z, plus 2 Om x (0, 0, zd) + (0, 0, zdd)
    ox, oy, oz = Om
    o2 = ox * ox + oy * oy + oz * oz
    P = (ox * ox - o2, oy * ox + dO[2], oz * ox - dO[1])
    Z = (ox * oz + dO[1], oy * oz - dO[0], oz * oz - o2)
    out[0] = -(M * kx + Mx * P[0] + Mz * Z[0] + 2 * oy * ints[3])
    out[1] = -(M * ky + Mx * P[1] + Mz * Z[1] - 2 * ox * ints[3])
    out[2] = -(M * kz + Mx * P[2] + Mz * Z[2] + ints[6])
    # moment: integral of (x, 0, z) x f = (-z fy, z fx - x fz, x fy)
    zfx = -(Mz * kx + Mxz * P[0] + Mzz * Z[0] + 2 * oy * ints[5])
    zfy = -(Mz * ky + Mxz * P[1] + Mzz * Z[1] - 2 * ox * ints[5])
    xfy = -(Mx * ky + Mxx * P[1] + Mxz * Z[1] - 2 * ox * ints[4])
    xfz = -(Mx * kz + Mxx * P[2] + Mxz * Z[2] + ints[7])
    out[3], out[4], out[5] = -zfy - m[6] * dO[0] - ints[9], zfx - xfz, xfy


@jit
def step(beam, sn, sp, lo, hi, ds, memory, p, R, v, w, a, dw, grav, al, dt, hv, ha, d, dd, d2, tol, res, FX, diag, wk, big, hot):
    """Solve the ski for one sole motion (all in snow axes) and give the load on the boot with its derivatives.
    Rates at the end: dd = al d - hv, d2 = al dd - ha. d holds the first guess, hot says that it should be a good one.
    res: force (3), moment (3), snow force (3), snow moment (3), elastic energy, kinetic energy, residual. FX: (6, 18) derivatives in shift, rotation, velocity,
    turning rate, acceleration, turning acceleration, all in snow axes. Returns the number of rounds, negative if it did not converge."""
    A, r, Q, B4, del_, Fd, QX, RX, lam, trial_d, keep = big
    n = 3 * beam.N
    VK, OK, aK, dOK, gK = rotmul(R, v, True), rotmul(R, w, True), rotmul(R, a, True), rotmul(R, dw, True), rotmul(R, grav, True)
    F = np.zeros(6)
    C, beta = beam.C, beam.beta
    A0 = aK[2] - gK[2]
    A1 = OK[2] * OK[0] - dOK[1]
    cc = -(OK[0] ** 2 + OK[1] ** 2)
    it, done, step_size, g0, back = 0, False, 1.0, 0.0, 0
    lo_s = lo_g = hi_s = hi_g = 0.0
    S3 = np.zeros((3, 3))
    b3 = np.zeros(3)
    out6 = np.zeros(6)
    err, full, solved = 0.0, hot, False
    # If the set of touching places is not found in 20 rounds (a flat ski on very hard snow), the snow is made 100 times softer, and then step by step itself again
    snow, soft, restart = sn, 1.0, True
    while True:
        it += 1
        for i in range(n):
            dd[i] = al * d[i] - hv[i]
            d2[i] = al * dd[i] - ha[i]
        for i in range(n):
            for k in range(2 * BW + 1):
                A[i, k] = (1 + al * beta) * beam.K[i, k] + (al * al + cc) * beam.M[i, k] + al * al * beam.J[i, k]
            r[i] = -A0 * beam.I0[i] - A1 * beam.I1[i] - cc * beam.Ih[i] - dOK[0] * beam.It[i]
            Q[i] = 0
            keep[i] = d[i] + beta * dd[i]
        mul(beam.K, keep, r, -1.0)
        mul(beam.M, d2, r, -1.0)
        mul(beam.J, d2, r, -1.0)
        if cc != 0:
            mul(beam.M, d, r, -cc)
        F[:] = 0
        if full:
            FX[:] = 0
            Fd[:] = 0
            QX[:] = 0
        assemble(beam, snow, sp, lo, hi, ds, memory, p, R, VK, OK, d, dd, full, al, dt, Q, A, F, FX, Fd, QX, diag, wk)
        size = 0.0
        for i in range(n):
            r[i] += Q[i]
            size += abs(Q[i]) if i % 3 == 0 else 0.0
        if done:
            break
        # multipliers and the free part of the residual
        if not restart:
            # line search on the work of the residual along the last move. It stops on the far side of a kink, so that the next tangent sees the stiffer branch
            g1 = 0.0
            for i in range(n):
                g1 += r[i] * del_[i]
            if g1 < -0.5 * g0 or not math.isfinite(g1):
                hi_s, hi_g = step_size, g1
            elif back > 0 and g1 > 0.1 * g0:
                lo_s, lo_g = step_size, g1
                hi_g *= 0.4  # the far end has not moved: trust it less (Illinois rule)
            else:
                hi_g = 0.0
            if hi_g != 0 and back < 10 and g0 > 0:
                f = lo_g / (lo_g - hi_g) if math.isfinite(hi_g) else 0.25
                new = lo_s + (hi_s - lo_s) * max(0.02, min(0.9, 1.1 * f if back == 0 else f + 0.03))
                for i in range(n):
                    d[i] = trial_d[i] + new * del_[i]
                step_size = new
                back += 1
                full = False
                continue
        restart = False
        factor(A)
        for i in range(n):
            B4[i, 0], B4[i, 1], B4[i, 2], B4[i, 3] = r[i], C[0, i], C[1, i], C[2, i]
        solve_many(A, B4)
        b3[:] = 0
        S3[:] = 0
        for i in range(n):
            for k in range(3):
                b3[k] += C[k, i] * (B4[i, 0] + d[i])
                for l in range(3):
                    S3[k, l] += C[k, i] * B4[i, 1 + l]
        l0, l1, l2 = solve3(S3, b3)
        g0 = big_ = 0.0
        for i in range(n):
            del_[i] = B4[i, 0] - B4[i, 1] * l0 - B4[i, 2] * l1 - B4[i, 3] * l2
            g0 += r[i] * del_[i]
        for i in range(n):
            if i % 3 == 0:
                big_ = max(big_, abs(del_[i]))
            elif i % 3 == 2:
                big_ = max(big_, 0.05 * abs(del_[i]))
        cut = min(1.0, 0.02 / big_) if big_ > 0 else 1.0
        for i in range(n):
            trial_d[i] = d[i]
            d[i] += cut * del_[i]
        step_size, back = cut, 0
        lo_s, lo_g, hi_s, hi_g = 0.0, g0, cut, 0.0
        before, err = err, abs(g0)
        res[14] = err
        # the work of the last correction is the square of its size in the energy norm
        small = tol * max(9e4, size * size) * (1.0 if soft == 1 else 1e3 / soft)
        met = cut == 1.0 and (err < small or err < 1e4 * small and err > 0.1 * before)
        if soft < 1 and met or it == 20 and not met:
            soft = 0.01 if soft == 1 else 1.0 if soft > 0.5 else 3 * soft
            snow = sn.copy()
            snow[0] *= soft
            snow[4] *= soft
            restart, full = True, False
            continue
        if met or it >= 150:
            done = True
            if full:  # the loads and derivatives just computed need only the last small move added
                for i in range(n):
                    dd[i] = al * d[i] - hv[i]
                    d2[i] = al * dd[i] - ha[i]
                    for k in range(6):
                        F[k] += Fd[k, i] * del_[i]
                solved = True
                break
        full = done or cut == 1.0 and err < 1e6 * small  # the next round will probably be the last
    # weight and inertia
    ints = np.zeros(10)
    keep[:] = 0
    mul(beam.M, d, keep, 1.0)
    for i in range(n):
        ints[0] += beam.I0[i] * d[i]
        ints[1] += beam.I1[i] * d[i]
        ints[2] += 2 * beam.Ih[i] * d[i] + keep[i] * d[i]
        ints[3] += beam.I0[i] * dd[i]
        ints[4] += beam.I1[i] * dd[i]
        ints[5] += beam.Ih[i] * dd[i] + keep[i] * dd[i]
        ints[6] += beam.I0[i] * d2[i]
        ints[7] += beam.I1[i] * d2[i]
        ints[8] += beam.Ih[i] * d2[i] + keep[i] * d2[i]
        ints[9] += beam.It[i] * d2[i]
    inertia(beam.m, gK, aK, OK, dOK, ints, out6)
    FS, MS = rotmul(R, (F[0], F[1], F[2]), False), rotmul(R, (F[3], F[4], F[5]), False)
    # derivative of weight and inertia with the beam unknowns
    ox, oy, oz = OK
    for i in range(n):
        b0, b1, bh, bt = beam.I0[i], beam.I1[i], beam.Ih[i] + keep[i], beam.It[i]
        kx, ky = aK[0] - gK[0], aK[1] - gK[1]
        zx, zy, zz = ox * oz + dOK[1], oy * oz - dOK[0], cc
        Fd[0, i] -= b0 * zx + 2 * oy * al * b0
        Fd[1, i] -= b0 * zy - 2 * ox * al * b0
        Fd[2, i] -= b0 * zz + al * al * b0
        zfx = -(b0 * kx + b1 * (ox * ox - ox * ox - oy * oy - oz * oz) + 2 * bh * zx + 2 * oy * al * bh)
        zfy = -(b0 * ky + b1 * (oy * ox + dOK[2]) + 2 * bh * zy - 2 * ox * al * bh)
        Fd[3, i] += -zfy - bt * al * al
        Fd[4, i] += zfx + b1 * zz + al * al * b1
        Fd[5, i] += -(b1 * zy - 2 * ox * al * b1)
    lam[0, :] = 0
    mul(beam.M, dd, lam[0], 1.0)
    for i in range(n):  # d(integral h zd)/dd also has the part M zd
        Fd[4, i] -= 2 * oy * lam[0, i]
        Fd[3, i] -= 2 * ox * lam[0, i]
    # derivatives of weight and inertia, and of the beam equations, in the 18 directions. Both are polynomials of degree 2, so central differences are exact.
    up, dn = np.zeros(6), np.zeros(6)
    FI = np.zeros((6, 18))
    for i in range(n):
        for k in range(18):
            RX[i, k] = QX[i, k] if k < 12 else 0.0
    for k in range(3, 18):
        ax = k % 3
        u = (R[ax, 0], R[ax, 1], R[ax, 2])  # that axis of S in ski axes
        ga = go = gd = gg = (0.0, 0.0, 0.0)
        if k < 6:
            ga, go, gd, gg = cross(aK, u), cross(OK, u), cross(dOK, u), cross(gK, u)
        elif k < 9:
            continue
        elif k < 12:
            go = u
        elif k < 15:
            ga = u
        else:
            gd = u
        inertia(beam.m, add(gK, gg, 1.0), add(aK, ga, 1.0), add(OK, go, 1.0), add(dOK, gd, 1.0), ints, up)
        inertia(beam.m, add(gK, gg, -1.0), add(aK, ga, -1.0), add(OK, go, -1.0), add(dOK, gd, -1.0), ints, dn)
        for u6 in range(6):
            FI[u6, k] = (up[u6] - dn[u6]) / 2
        dA0, dA1, dcc = ga[2] - gg[2], go[2] * OK[0] + OK[2] * go[0] - gd[1], -2 * (OK[0] * go[0] + OK[1] * go[1])
        for i in range(n):
            RX[i, k] -= dA0 * beam.I0[i] + dA1 * beam.I1[i] + dcc * (beam.Ih[i] + (keep[i] if i % 3 != 2 else 0.0)) + gd[0] * beam.It[i]
    # how the ski's shape follows each direction with the sole held (left in RX, which also gives the next trial its first guess), then the loads
    if not solved:
        factor(A)
    for i in range(n):
        RX[i, 18], RX[i, 19], RX[i, 20] = C[0, i], C[1, i], C[2, i]
    solve_many(A, RX)
    S3[:] = 0
    L3 = np.zeros((3, 18))
    for i in range(n):
        for k in range(3):
            if C[k, i] != 0:
                for l in range(3):
                    S3[k, l] += C[k, i] * RX[i, 18 + l]
                for l in range(18):
                    L3[k, l] += C[k, i] * RX[i, l]
    for l in range(18):
        L3[0, l], L3[1, l], L3[2, l] = solve3(S3, (L3[0, l], L3[1, l], L3[2, l]))
    G = np.zeros((6, 18))
    for u6 in range(6):
        for k in range(18):
            G[u6, k] = FI[u6, k] + (FX[u6, k] if k < 12 else 0.0)
    for i in range(n):
        for l in range(3):
            z = RX[i, 18 + l]
            for k in range(18):
                RX[i, k] -= z * L3[l, k]
        for u6 in range(6):
            z = Fd[u6, i]
            for k in range(18):
                G[u6, k] += z * RX[i, k]
    # back to snow axes
    tot = (F[0] + out6[0], F[1] + out6[1], F[2] + out6[2])
    mom = (F[3] + out6[3], F[4] + out6[4], F[5] + out6[5])
    f, m = rotmul(R, tot, False), rotmul(R, mom, False)
    for i in range(3):
        res[i], res[3 + i], res[6 + i], res[9 + i] = f[i], m[i], FS[i], MS[i]
    for k in range(18):
        c0, c1 = rotmul(R, (G[0, k], G[1, k], G[2, k]), False), rotmul(R, (G[3, k], G[4, k], G[5, k]), False)
        for i in range(3):
            FX[i, k], FX[3 + i, k] = c0[i], c1[i]
        if 3 <= k < 6:
            e = (1.0 if k == 3 else 0.0, 1.0 if k == 4 else 0.0, 1.0 if k == 5 else 0.0)
            c0, c1 = cross(e, f), cross(e, m)
            for i in range(3):
                FX[i, k] += c0[i]
                FX[3 + i, k] += c1[i]
    # energies
    for i in range(n):
        lam[0, i] = lam[1, i] = 0
    mul(beam.K, d, lam[0], 0.5)
    mul(beam.M, dd, lam[1], 0.5)
    mul(beam.J, dd, lam[1], 0.5)
    el = ke = 0.0
    for i in range(n):
        el += lam[0, i] * d[i]
        ke += lam[1, i] * dd[i]
    mm = beam.m
    Mz, Mxz, Mzz = mm[3] + ints[0], mm[4] + ints[1], mm[5] + ints[2]
    # velocity of (x, 0, z): V + (oy z, oz x - ox z, zd - oy x)
    ke += 0.5 * (mm[0] * (VK[0] ** 2 + VK[1] ** 2 + VK[2] ** 2) + oy * oy * Mzz + oz * oz * mm[2] + ox * ox * Mzz - 2 * ox * oz * Mxz + oy * oy * mm[2])
    ke += VK[0] * oy * Mz + VK[1] * (oz * mm[1] - ox * Mz) + VK[2] * (ints[3] - oy * mm[1]) - oy * ints[4] + mm[6] * ox * ox / 2 + ox * dot(beam.It, dd)
    res[12], res[13] = el, ke
    return it if it < 150 or err < 1e6 * small else -it


@jit
def dot(a, b):
    s = 0.0
    for i in range(len(a)):
        s += a[i] * b[i]
    return s


@jit
def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


@jit
def add(a, b, s):
    return (a[0] + s * b[0], a[1] + s * b[1], a[2] + s * b[2])


@jit
def outline(beam, sp, j, d, p, R, f):
    """Where the base of the ski cuts station j for shape d and sole pose p, R: sideways position and depth of the loaded edge, signed edge angle, width."""
    geo, h = beam.geo, beam.h
    x = min(max(where(sp, j, p, (R[0, 0], R[1, 0])), geo[5]), geo[6])
    i = min(int((x - geo[5]) / h), beam.N - 2)
    z, q = (x - geo[5]) / h - i, 3 * i
    hermite(z, h, f)
    w = f[0] * d[q] + f[1] * d[q + 1] + f[2] * d[q + 3] + f[3] * d[q + 4]
    w1 = f[4] * d[q] + f[5] * d[q + 1] + f[6] * d[q + 3] + f[7] * d[q + 4]
    tw, tw1 = (1 - z) * d[q + 2] + z * d[q + 5], (d[q + 5] - d[q + 2]) / h
    b, b1, up = geo[0] / 2 + x * x * geo[1] / 2, x * geo[1], max(0.0, x - geo[3])
    hh, h1 = w - geo[2] * x * x + geo[4] * up * up, w1 - 2 * geo[2] * x + 2 * geo[4] * up
    ct, st = _cossin(tw)
    a0 = R[2, 1] * ct + R[2, 2] * st
    s = 1.0 if a0 >= 0 else -1.0
    a0 = abs(a0)
    T0, T1 = sp.T[j, 0], sp.T[j, 1]
    L0, L1, L2 = R[1, 0] * T0 - R[0, 0] * T1, R[1, 1] * T0 - R[0, 1] * T1, R[1, 2] * T0 - R[0, 2] * T1
    Yc = -T1 * (p[0] - sp.O[j, 0]) + T0 * (p[1] - sp.O[j, 1]) + L0 * x + L2 * hh
    Y = Yc - s * b * (L1 * ct + L2 * st)
    e = surface(sp, j, Yc + min(1.0, 20 * a0) * (Y - Yc))[0] - (p[2] + R[2, 0] * x + R[2, 2] * hh - b * a0)
    ws = e / (2 * b * a0) if a0 * 2 * b > e else 1.0
    kap = min(1.0, 4 * (1 - ws))
    g1, g2 = -s * kap * (b1 * ct - b * tw1 * st), h1 - s * kap * (b1 * st + b * tw1 * ct)
    q0 = (g1 * ct + g2 * st) / (1 + g1 * g1 + g2 * g2)  # c0.t over |g|
    lc = math.sqrt(1 - q0 * (g1 * ct + g2 * st))
    sa = s * (R[2, 1] * ct + R[2, 2] * st - q0 * (R[2, 0] + R[2, 1] * g1 + R[2, 2] * g2)) / lc
    return Y, e, s * math.asin(min(max(sa, 0.0), 0.99999)), 2 * b


@jit
def sole_at(f, dt, p0, R0, v0, p1, R1, v1, d0, dd0, d1, dd1, p, R, d):
    """Sole pose and ski shape a fraction f into a step, on the cubic given by both ends. The straight chord of a 13 mm step in a 9 m turn lies 2 um inside the arc,
    which is a tenth of S0 in pressure."""
    h1, h2, h3 = f * f * (3 - 2 * f), f * (1 - f) ** 2 * dt, -f * f * (1 - f) * dt
    for i in range(3):
        p[i] = p0[i] + h1 * (p1[i] - p0[i]) + h2 * v0[i] + h3 * v1[i]
        for l in range(3):
            R[i, l] = R0[i, l] + f * (R1[i, l] - R0[i, l])
    for i in range(len(d)):
        d[i] = d0[i] + h1 * (d1[i] - d0[i]) + h2 * dd0[i] + h3 * dd1[i]


@jit
def press(beam, sn, sp, j, d, p, R, old, new, tol, ty, tz, wk, line):
    """Lower the profile to what the ski pressed at one moment BETWEEN two accepted steps, if it matters, and keep the wall point in the same way."""
    S0, K = sn[1], sn[4]
    Y, e, a, W = outline(beam, sp, j, d, p, R, wk)
    if e <= 0:
        return
    sg, side = (1, 0) if a >= 0 else (-1, 1)
    if not sp.was_in[j]:
        if untouched(sp.n[j], sp.y, j, Y)[0] >= 0.5:
            sp.has[j, side] = False
        sp.was_in[j] = True
    if not sp.has[j, side] or (sg * Y - sp.wall[j, side, 0]) * math.cos(a) - (e - sp.wall[j, side, 1]) * math.sin(abs(a)) <= 0:
        sp.wall[j, side, 0], sp.wall[j, side, 1], sp.has[j, side] = sg * Y, e, True
    ends(Y, sg, e, abs(a), W, line)
    gain = 0.0
    for i in range(0, 4, 2):  # deeper than both end lines at either end of what is in the snow?
        y, z = line[i], line[i + 1]
        if z < 0:
            y, z = line[2 - i] + (y - line[2 - i]) * line[3 - i] / (line[3 - i] - z), 0.0
        z0 = old[1] + (old[3] - old[1]) * (y - old[0]) / (old[2] - old[0]) if sp.had[j] else -1.0
        z1 = new[1] + (new[3] - new[1]) * (y - new[0]) / (new[2] - new[0])
        gain = max(gain, z - max(z0, z1))
    if gain > 0.01 * S0 / K:
        sp.n[j] = deepen(sp.n[j], sp.y[j], sp.z[j], line[0], line[1], line[2], line[3], ty, tz, tol, sg, (line[0] - 1e-3, line[2] + 1e-3))


@jit
def accept(beam, sn, sp, lo, hi, ds, dt, diag, p, X, keep_back, tol, ty, tz, left, dold, ddold, pold, Rold, vold, d, dd, R, v, first):
    """Write the end of the step into the snow. dold to vold: shape and its rate, sole pose and velocity one step earlier. Drops stations far from the ski; left collects the work stored in them: base, wall, friction across, metres."""
    size, geo = len(sp.n), beam.geo
    H, S0, K = sn[0], sn[1], sn[4]
    new, line, wk = np.zeros(4), np.zeros(4), np.zeros(12)
    travel = 0.0 if first else math.hypot(p[0] - pold[0], p[1] - pold[1])
    m = min(8, int(travel / 0.003))
    dm, pm, Rm = np.zeros((m + 1, len(d))), np.zeros((m + 1, 3)), np.zeros((m + 1, 3, 3))
    for k in range(m):
        sole_at((k + 1) / (m + 1), dt, pold, Rold, vold, p, R, v, dold, ddold, d, dd, pm[k], Rm[k], dm[k])
    Xold = (Rold[0, 0], Rold[1, 0])
    for k in range(lo, hi):
        j, g = k % size, diag[k - lo]
        x = where(sp, j, p, X)
        if x < geo[5] - ds / 2 or x > geo[6] + ds / 2 or g[12] == 0 and g[9] == 0:
            sp.had[j] = sp.was_in[j] = False
            continue
        e, Y, xs = g[9], g[10], g[12]
        if e <= 0:
            sp.had[j] = sp.was_in[j] = False
            continue
        sp.work[j, 2] += g[2] * g[6] * dt
        s = 1 if g[11] >= 0 else -1
        a = abs(g[11])
        side = 0 if s > 0 else 1
        ends(Y, s, e, a, geo[0] + xs * xs * geo[1], new)
        if m > 0:
            # a place passes from one part of the ski to the next in one step, and its deepest moment may lie in between: at even fractions of the step, and exactly where
            # the ski has a bend, at the shovel and at the nodes (twist is made of straight pieces, the sharpest corner is under the boot)
            for i in range(m):
                press(beam, sn, sp, j, dm[i], pm[i], Rm[i], sp.old[j], new, tol, ty, tz, wk, line)
            x0 = where(sp, j, pold, Xold)
            for bend in (geo[3], geo[5] + beam.h * math.floor((x0 - geo[5]) / beam.h)):
                if x < bend < x0:
                    f = (x0 - bend) / (x0 - x)
                    sole_at(f, dt, pold, Rold, vold, p, R, v, dold, ddold, d, dd, pm[m], Rm[m], dm[m])
                    press(beam, sn, sp, j, dm[m], pm[m], Rm[m], sp.old[j], new, tol, ty, tz, wk, line)
        if not sp.was_in[j] and untouched(sp.n[j], sp.y, j, Y)[0] >= 0.5:
            sp.has[j, side] = False
        gap = 0.0
        if sp.has[j, side]:
            gap = (s * Y - sp.wall[j, side, 0]) * math.cos(a) - (e - sp.wall[j, side, 1]) * math.sin(a)
        if gap <= 0:
            sp.work[j, 1] -= g[1] * gap
            sp.wall[j, side, 0], sp.wall[j, side, 1], sp.has[j, side] = s * Y, e, True
        sp.n[j] = update_profile(sp.n[j], sp.y[j], sp.z[j], sp.old[j], new, sp.had[j], ty, tz, tol, s)
        sp.old[j, :] = new
        sp.had[j] = sp.was_in[j] = True
    while hi - lo > 4 and where(sp, lo % size, p, X) < geo[5] - keep_back:
        j = lo % size
        left[0] += profile_work(sp.n[j], sp.y[j], sp.z[j], H, S0) * ds
        left[1] += sp.work[j, 1] * ds
        left[2] += sp.work[j, 2] * ds
        left[3] += ds
        lo += 1
    while hi - lo > 4 and where(sp, (hi - 1) % size, p, X) > geo[6] + keep_back:
        hi -= 1
    return lo, hi


@jit
def attitude(q, S, R, X):
    """Ski axes in snow axes. S turns world into snow axes."""
    w, x, y, z = q[0], q[1], q[2], q[3]
    m = ((1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)), (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)), (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)))
    for i in range(3):
        for j in range(3):
            R[i, j] = S[i, 0] * m[0][j] + S[i, 1] * m[1][j] + S[i, 2] * m[2][j]
        X[i] = R[i, 0]


@jit
def finish(beam, sn, sp, lo, hi, ds, memory, S, p, R, v, w, a, dw, grav, dt, r, d0, dd0, dm, ddm, d, dd, d2, tol, res, FX, diag, wk, big, J, out, power, hot):
    """One trial from the committed state d0, dd0 and the one before it dm, ddm. r: this step over the last one, 0 for backward Euler. d comes in as the first guess.
    v, w, a, dw are world components, p and R are in snow axes. J: (6, 18) derivatives in world axes. out: force, moment, snow force (world), then loads for info."""
    n = len(d)
    al, b0, b1 = (1 + 2 * r) / (1 + r) / dt, (1 + r) / dt, r * r / (1 + r) / dt  # BDF2 with variable step
    hv, ha = b0 * d0 - b1 * dm, b0 * dd0 - b1 * ddm
    vS, wS, aS, dwS = np.zeros(3), np.zeros(3), np.zeros(3), np.zeros(3)
    for i in range(3):
        for j in range(3):
            vS[i] += S[i, j] * v[j]
            wS[i] += S[i, j] * w[j]
            aS[i] += S[i, j] * a[j]
            dwS[i] += S[i, j] * dw[j]
    its = step(beam, sn, sp, lo, hi, ds, memory, p, R, vS, wS, aS, dwS, grav, al, dt, hv, ha, d, dd, d2, tol, res, FX, diag, wk, big, hot)
    for b in range(3):
        for i in range(3):
            out[3 * b + i] = S[0, i] * res[3 * b] + S[1, i] * res[3 * b + 1] + S[2, i] * res[3 * b + 2]
        out[9 + b] = res[6 + b]
        out[12 + b] = vS[b]
    t = np.zeros((3, 3))
    for bi in range(0, 6, 3):
        for bj in range(0, 18, 3):
            for i in range(3):
                for j in range(3):
                    t[i, j] = FX[bi + i, bj] * S[0, j] + FX[bi + i, bj + 1] * S[1, j] + FX[bi + i, bj + 2] * S[2, j]
            for i in range(3):
                for j in range(3):
                    J[bi + i, bj + j] = S[0, i] * t[0, j] + S[1, i] * t[1, j] + S[2, i] * t[2, j]
    # losses now, W: by strips that cut, by strips that do not, along the ski; and the outward speed of the tail third
    power[:] = 0
    third = beam.geo[5] + (beam.geo[6] - beam.geo[5]) / 3
    F = Fv = 0.0
    for m in range(hi - lo):
        g = diag[m]
        along = g[14] * g[3] * g[7]
        power[0 if g[8] > 0 else 1] += g[14] * g[13] - along
        power[2] += along
        if g[12] < third:
            F += g[14] * g[0]
            Fv += g[14] * g[0] * g[4]
    out[15] = Fv / F if F > 0 else 0.0
    return its


@jit
def predict(d, RX, p, R, m, p0, R0, m0, S):
    """Move the shape of the last trial to a new sole motion of the same step, to first order. m, m0: rows v, w, a, dw in world axes."""
    x = np.zeros(18)
    for i in range(3):
        x[i] = p[i] - p0[i]
        for j in range(3):
            for k in range(4):
                x[6 + 3 * k + i] += S[i, j] * (m[k, j] - m0[k, j])
    for i in range(3):  # small rotation from R0 to R: half the sum of the columns' cross products
        for c in range(3):
            j, k = (i + 1) % 3, (i + 2) % 3
            x[3 + i] += 0.5 * (R0[j, c] * R[k, c] - R0[k, c] * R[j, c])
    if abs(x[0]) + abs(x[1]) + abs(x[2]) > 0.01 or abs(x[3]) + abs(x[4]) + abs(x[5]) > 0.1:
        return
    for i in range(len(d)):
        for k in range(18):
            d[i] += RX[i, k] * x[k]
