"""Looking ahead: the skier decides how the FEET will curve over the next two seconds and leans so that the body fits that curve.

The body stands on the feet like a broom on a hand. For a leg of length L tilted by phi and feet accelerating sideways by f (gravity along the slope: g_t, across it: g_n)

    L phi'' = g_n sin(phi) - (f - g_t) cos(phi)

A lean that only follows the present push is always late, and a limited rate makes it later. Solved as a boundary value problem over the whole horizon, the lean starts to
come over BEFORE the push changes side, while the edge is still held. That is the change of lean of real skiers: the feet run through under the body."""
import numpy as np
from numba import njit

STEP, NODES = 0.03, 70  # s; the horizon of 2.1 s is about seven times the time in which the body falls over, so its far end hardly matters


REST = 0.3125  # first half of a change of push: integral of 1 - 2 w(s) from s = 0 to 1/2, w = 3 s^2 - 2 s^3


@njit(cache=True)
def push(v, gd, gn, radius, bend, extra, lean_max):
    """Sideways acceleration of the feet wanted in mid-turn. radius: of a skidded turn, 0 = the ski's own curve (radius bend x cos(edge)) at the lean that it holds up."""
    most = gn * np.tan(lean_max) + gd
    if radius > 0:
        return max(min(v * v / radius, most), 0.5)
    b = 0.0
    for _ in range(25):
        b = min(max(np.arctan2(v * v / (bend * np.cos(min(b + extra, 1.13))) - gd, gn), 0.0), lean_max)
    return max(gn * np.tan(b) + gd, 0.5)


@njit(cache=True)
def length(change, end, v, a):
    """s that a change of push takes, for a turn between headings -end and end."""
    return min(max(change * 2 * end * v / a, 0.35), 1.5)


@njit(cache=True)
def curve(chi, d, s, was, ramp, v, end, change, end2, gt, gn, radius, bend, extra, lean_max):
    """Planned sideways acceleration f (+ = left) and gravity's part g_t along it, at NODES times from now. chi: heading of the feet from the fall line; d: +1 left turn;
    s: how far the change into this turn has come, 0 to 1; was: 0 if it started from a straight glide, else 1; ramp: its length in s; end: heading at which the push passes through zero;
    change: length of the changes to come, as a share of the turn time; end2: end of the turns after this one."""
    f, g = np.empty(NODES), np.empty(NODES)
    for k in range(NODES):
        gy = -gt * np.sin(chi)  # gravity to the skier's left
        a = push(v, d * gy, gn, radius, bend, extra, lean_max)
        b = push(v, -d * gy, gn, radius, bend, extra, lean_max)
        w = s * s * (3 - 2 * s)
        f[k] = d * (a * w - was * b * (1 - w))
        g[k] = gy
        chi += STEP * f[k] / v
        s = min(1.0, s + STEP / ramp)
        r = length(change, end, v, a)
        if s >= 1.0 and d * chi + REST * a * r / v > end:  # the turn goes on while the push dies
            d, s, was, ramp, end = -d, 0.0, 1.0, r, end2
    return f, g


@njit(cache=True)
def lean(phi0, f, g, gn, L, phi):
    """Bounded solution of the broom equation from the present lean phi0. phi: first guess, overwritten."""
    n = len(f)
    h2 = STEP * STEP
    phi[0] = phi0
    phi[n - 1] = np.arctan2(f[n - 1] - g[n - 1], gn)
    c, r = np.empty(n), np.empty(n)
    for _ in range(12):
        c[0], r[0] = 0.0, 0.0
        worst = 0.0
        for k in range(1, n - 1):
            a = f[k] - g[k]
            res = L * (phi[k - 1] - 2 * phi[k] + phi[k + 1]) / h2 - gn * np.sin(phi[k]) + a * np.cos(phi[k])
            low = L / h2
            diag = -2 * L / h2 - gn * np.cos(phi[k]) - a * np.sin(phi[k])
            m = diag - low * c[k - 1]
            c[k] = low / m
            r[k] = (-res - low * r[k - 1]) / m
        x = 0.0
        for k in range(n - 2, 0, -1):
            x = r[k] - c[k] * x
            phi[k] += min(max(x, -0.5), 0.5)
            worst = max(worst, abs(x))
        if worst < 1e-6:
            break
    return phi
