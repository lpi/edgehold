"""The phone's satellite fixes, once per second. Speed error: median 0.52 m/s with quartile spread 0.78 (PMC12349078, through the board, #31 and #70)."""
from __future__ import annotations

import numpy as np
from scipy.special import ndtr

EARTH = 6371000.0


def drift(n, tau, g):
    """Unit normal noise that wanders with time constant tau, one value per second."""
    k = np.exp(-1.0 / tau)
    e = g.standard_normal(n) * np.r_[1.0, np.full(n - 1, np.sqrt(1 - k * k))]
    for i in range(1, n):
        e[i] += k * e[i - 1]
    return e


def fixes(m, ph, g, on):
    """Rows for SkrWriter.gnss. Speed is horizontal, as phones report it. World x points to compass direction ph['azimuth_deg']."""
    pos, vel = (m.p.mean(1) if m.com is None else m.com), m.v.mean(1)
    t = np.arange(np.ceil(m.t[0]), m.t[-1] + 1e-9)
    if not len(t):
        return []
    n, late = len(t), ph["delay_s"] if on else 0.0
    at = lambda x: np.stack([np.interp(t - late, m.t, c) for c in x.T], 1)
    p, v = at(pos), at(vel)
    a = np.radians(ph["azimuth_deg"])
    turn = lambda q: (q[:, 0] * np.cos(a) + q[:, 1] * np.sin(a), q[:, 0] * np.sin(a) - q[:, 1] * np.cos(a))  # north, east: y is left of x
    (north, east), (vn, ve) = turn(p), turn(v)
    speed, up = np.hypot(vn, ve), p[:, 2]
    course = np.degrees(np.arctan2(ve, vn))
    if on and ph["speed_err_median"] > 0:
        u = ndtr(drift(n, 5.0, g))
        speed = np.maximum(0, speed - np.sign(u - 0.5) * np.log(np.maximum(1 - 2 * np.abs(u - 0.5), 1e-12)) * ph["speed_err_median"] / np.log(2))  # two-sided exponential
        course = course + np.degrees(0.5 / np.maximum(speed, 0.5)) * g.standard_normal(n)
    if on and ph["pos_err_m"] > 0:
        north, east, up = (x + s * ph["pos_err_m"] * drift(n, 30.0, g) for x, s in ((north, 0.7), (east, 0.7), (up, 1.5)))
    lat = ph["lat0"] + np.degrees(north / EARTH)
    lon = ph["lon0"] + np.degrees(east / (EARTH * np.cos(np.radians(ph["lat0"]))))
    e = max(ph["pos_err_m"], 0.1) if on else 0.1
    return [(tk, la, lo, ph["alt0"] + z, s, c % 360, e, 1.5 * e, max(ph["speed_err_median"], 0.05) if on else 0.05)
            for tk, la, lo, z, s, c in zip(t, lat, lon, up, speed, course)]
