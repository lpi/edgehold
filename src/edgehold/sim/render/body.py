"""From the boot shell to the sensor: Red's changes to the true motion, cuff bend, lever arm, strap ringing. SPEC.md sections 3 and 6."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
from scipy.interpolate import make_interp_spline
from scipy.signal import butter, sosfiltfilt

from ...frames import G, X, Y, Z, qaxis, qconj, qmul, qrot
from ...motion import HINGE_IN_SKI

HALF_WAIST = 0.034  # m, half of the default ski's waist: sideways lever arm of an edged ski, for motion without a boot moment
MASS = 80.0  # kg, ASSUMED for drawn motion only
SHARE = 0.20  # the outside ski carries 0.5 + this much of the load in a strongly edged turn. ASSUMED
MOVING = 2.0  # m/s


def smooth(x, rate, fc):
    if fc >= 0.45 * rate or len(x) < 30:
        return np.asarray(x, float)
    return sosfiltfilt(butter(2, fc, fs=rate, output="sos"), x, axis=0)


def with_derivatives(t, x):
    """The curve through x and its first two derivatives, all from one quintic spline, so they belong together."""
    s = make_interp_spline(t - t[0], x, k=5)
    return x, s(t - t[0], 1), s(t - t[0], 2)


def rhythm(m, fc=10.0):
    """edge/peak and heading/peak per boot, (T,2) each, both near +-1. Heading is the sine of the angle from the fall line, positive to the left, about its middle value.
    Peak is the 95th percentile while moving, at least 10 deg, so a straight glide is not blown up into turns."""
    rate = 1 / (m.t[1] - m.t[0])
    n = m.n.mean((0, 1))
    n /= np.linalg.norm(n)
    f = -Z + n[2] * n  # down the fall line
    if np.linalg.norm(f) < np.sin(np.radians(2)):  # flat ground: use the mean ski direction
        f = qrot(m.q, np.broadcast_to(X, m.p.shape)).mean((0, 1))
        f = f - (f @ n) * n
    f = f / max(np.linalg.norm(f), 1e-9)
    e = smooth(m.edge, rate, fc)
    h = smooth(qrot(m.q, np.broadcast_to(X, m.p.shape)) @ np.cross(n, f), rate, fc)
    go = np.linalg.norm(m.v, axis=-1).mean(1) > MOVING
    go = go if go.any() else np.ones(len(m.t), bool)
    h = h - np.median(h[go], 0)
    peak = lambda x, least: np.maximum(np.percentile(np.abs(x[go]), 95, axis=0), least)
    return e / peak(e, np.radians(10)), h / peak(h, np.sin(np.radians(10))), e


def tip(m, asym_deg, camber_deg):
    """Red's two changes to what really happened. Both roll the ski about its own long axis through the sole.
    Asymmetry: right turns get asym/2 more edge and left turns asym/2 less (at the peaks; nothing on a flat ski, so a flat reference stays flat).
    Camber: the snow normal rolls by camber_deg from one side to the other during each turn, fastest in mid-turn, and the ski rolls with it: edge to the snow is unchanged."""
    if not asym_deg and not camber_deg:
        return m
    _, h, e = rhythm(m)
    peak = np.percentile(np.abs(e), 95, axis=0)
    asym = np.radians(asym_deg) / 2 * (1 - np.exp(-(e / np.maximum(0.35 * peak, np.radians(10))) ** 2))
    camb = np.radians(camber_deg) / 2 * h
    d, d1, d2 = with_derivatives(m.t, asym + camb)
    x = qrot(m.q, np.broadcast_to(X, m.p.shape))
    q = qmul(m.q, qaxis(X, d))
    w = m.w + d1[..., None] * x
    dw = m.dw + d2[..., None] * x + d1[..., None] * np.cross(m.w, x)
    r, r0 = qrot(q, np.broadcast_to(HINGE_IN_SKI, m.p.shape)), qrot(m.q, np.broadcast_to(HINGE_IN_SKI, m.p.shape))
    at = lambda w, dw, r: np.cross(dw, r) + np.cross(w, np.cross(w, r))
    n = qrot(qaxis(x, camb), m.n)
    return replace(m, q=q, w=w, dw=dw, n=n, p=m.p + r - r0, v=m.v + np.cross(w, r) - np.cross(m.w, r0), a=m.a + at(w, dw, r) - at(m.w, m.dw, r0))


def leg_moment(m, e, fc):
    """Moment of the leg on the boot about +x_K, N m, (T,2), and the rule it came from. SPEC.md 6."""
    rate = 1 / (m.t[1] - m.t[0])
    if m.boot_moment is not None:
        x = qrot(m.q, np.broadcast_to(X, m.p.shape))
        return smooth(-(m.boot_moment * x).sum(-1), rate, fc), "minus boot_moment along x_K"
    arm = HALF_WAIST * np.tanh(e / np.radians(5))
    if m.snow_force is not None:
        return smooth(np.linalg.norm(m.snow_force, axis=-1), rate, fc) * arm, "snow_force x half waist x tanh(edge/5 deg)"
    mass = m.meta.get("mass_kg") or MASS
    load = mass * np.linalg.norm(smooth(m.a.mean(1), rate, 2.0) + G * Z, axis=-1)
    out = SHARE * np.tanh(e.mean(1) / np.radians(20))  # positive in a right turn, where the left ski is outside
    share = np.stack([0.5 + out, 0.5 - out], 1)
    return load[:, None] * share * arm, f"{mass:g} kg x |mean boot acceleration below 2 Hz - g| x share x half waist x tanh(edge/5 deg); outside share 0.5 + {SHARE} tanh(mean edge/20 deg)"


def bend(m, fx):
    """Cuff bend: forward phi and sideways lam, (T,2) rad, plus notes for the truth file. fx is setup['flex']."""
    fc, rate = fx["cutoff_hz"], 1 / (m.t[1] - m.t[0])
    e, h, edge = rhythm(m, fc)
    ph = np.radians(fx["pitch_phase_deg"])
    own_phi, own_lam = bool(np.any(m.phi)), bool(np.any(m.lam))
    phi = smooth(m.phi, rate, fc) if own_phi else np.radians(fx["pitch_mean_deg"] + fx["pitch_load_deg"] * np.minimum(e ** 2, 4))
    phi = phi + np.radians(fx["pitch_deg"]) * (np.cos(ph) * e + np.sin(ph) * h)
    note = dict(phi_from="Motion.phi" if own_phi else "pitch_load_deg x (edge/peak)^2")
    lam = 0.0
    red = fx["inside_factor"] != 1
    measured = m.meta.get("kind") == "measured"
    if own_lam:
        lam = smooth(m.lam, rate, fc)
        note["lam_from"] = "Motion.lam"
    if not own_lam or red:  # Red replaces a simulated bend, since both have the same cause, but comes on top of a measured one
        M, how = leg_moment(m, edge, fc)
        inside = 0.5 * (1 + np.tanh(edge.mean(1) / np.radians(5)) [:, None] * np.array([-1, 1]))  # share of being the inside boot: right boot in a right turn
        x = M / fx["k_lat_Nm_per_deg"] * (1 - (1 - fx["inside_factor"]) * inside)
        x = np.radians(x / (1 + np.abs(x / fx["limit_deg"]) ** 8) ** 0.125)
        lam = x + (lam if own_lam and measured else 0.0)
        note.update(lam_from=("Motion.lam + " if own_lam and measured else "") + "moment / k_lat", moment_rule=how, moment_max_Nm=float(np.abs(M).max()))
    note.update(phi_range_deg=[float(np.degrees(f(phi))) for f in (np.min, np.max)], lam_range_deg=[float(np.degrees(f(lam))) for f in (np.min, np.max)])
    return phi, lam, note


def at_sensor(m, boot, r, q_ci):
    """Specific force and body rate in sensor axes on the motion's own time grid, with every derivative of the bend. Bend is m.phi, m.lam."""
    T = len(m.t)
    row = lambda v: np.broadcast_to(v, (T, 3))
    q, w, dw = m.q[:, boot], m.w[:, boot], m.dw[:, boot]
    if np.any(m.phi[:, boot]) or np.any(m.lam[:, boot]):
        phi, p1, p2 = with_derivatives(m.t, m.phi[:, boot])
        lam, l1, l2 = with_derivatives(m.t, m.lam[:, boot])
        y = qrot(q, row(Y))
        q = qmul(q, qaxis(Y, phi))
        x = qrot(q, row(X))
        w1 = w + p1[:, None] * y
        dw = dw + p2[:, None] * y + np.cross(w, p1[:, None] * y) + l2[:, None] * x + np.cross(w1, l1[:, None] * x)
        w = w1 + l1[:, None] * x
        q = qmul(q, qaxis(X, lam))
    r = qrot(q, row(r))
    f = m.a[:, boot] + np.cross(dw, r) + np.cross(w, np.cross(w, r)) + G * Z
    q = qconj(qmul(q, np.broadcast_to(q_ci, (T, 4))))
    return qrot(q, f), qrot(q, w)
