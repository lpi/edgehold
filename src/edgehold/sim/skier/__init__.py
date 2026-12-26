"""Reduced skier (SPEC.md 4.7, tier 2): one trunk, two force-limited legs, two skis on snow.

    from edgehold.sim.skier import simulate
    m = simulate("stem", strength=0.7, seed=3)              # a Motion on core A
    m.turns       every finished turn with its style as MEASURED from the run, and the fault that was put in
    m.meta["fall"]   None, or what went wrong and when; the motion ends just before it

Everything it produces is our own model. It is good for labelled test runs, not for claims about real skiers."""
import subprocess
from dataclasses import asdict, replace

import numpy as np

from ...motion import HINGE_IN_SKI, Motion
from ..api import SNOWS, Ski
from .body import BODY, HINGE, cross, params, rot
from .control import D, GAINS, Intent
from .measure import turn_table
from .run import run

# style: intent, slope in degrees, start speed in m/s
BASES = {
    "carve": (Intent(), 7.0, 8.0),
    "steep": (Intent(drift=18 * D, lean_max=47 * D, turn_to=40 * D, outside=0.67), 12.0, 8.0),  # skis turned in down to the fall line, then the edge: how speed is kept on steeper ground
    "skid": (Intent(pivot=16 * D, radius=7.5, lean_max=42 * D, turn_to=40 * D, outside=0.67), 10.0, 7.0),
    "gentle": (Intent(pivot=15 * D, radius=10.0, lean_max=30 * D), 8.0, 5.5),  # a learner's skidded turns; speed as the beginner of arXiv 2411.08056
    "hold": (Intent(plan="traverse", heading=55 * D, pivot=20 * D), 12.0, 6.0),
    "wedge": (Intent(plan="straight", toe=14 * D, wedge_edge=14 * D, stance=0.5), 6.0, 4.5),
}
lerp = lambda a, b, s: a + (b - a) * s

# fault: (style it is put on, what changes with strength s from 0 to 1). Exactly one named number differs from the healthy run
FAULTS = {
    "stem": ("gentle", lambda s: dict(late_edge=lerp(0.05, 0.40, s))),
    "stem_one": ("gentle", lambda s: dict(late_edge=lerp(0.05, 0.40, s), late_side=1)),  # left turns only
    "flat_inside": ("carve", lambda s: dict(inside_edge=lerp(0.85, 0.50, s))),
    "late_load": ("gentle", lambda s: dict(late_load=lerp(0.05, 0.20, s))),
    "skidded_entry": ("carve", lambda s: dict(entry_pivot=lerp(8, 25, s) * D)),
    "uneven_rhythm": ("skid", lambda s: dict(switch_spread=lerp(0.10, 0.40, s))),
    # tails washing out in the second half of a turn on steeper ground, one cause each. Healthy partner: "steep"
    "washout_edge": ("steep", lambda s: dict(edge_loss=lerp(3, 14, s) * D)),  # too little edge
    "washout_early": ("steep", lambda s: dict(early_release=lerp(0.15, 0.6, s))),  # edge given up before the turn is over
    "washout_late": ("steep", lambda s: dict(turn_to=lerp(55, 80, s) * D)),  # same turn held on too long
    "washout_ahead": ("steep", lambda s: dict(press_ahead=lerp(0.03, 0.15, s))),  # pressure too far forward
    "washout_inside": ("steep", lambda s: dict(outside=lerp(0.6, 0.35, s))),  # weight on the inside ski
    "wedge": ("wedge", lambda s: dict(toe=lerp(6, 18, s) * D)),
}
NOT_FAULTS = ("carve", "steep", "skid", "gentle", "hold", "speed_only", "brake_on_purpose", "safety_wedge", "wedge_turn")
CASES = tuple(FAULTS) + NOT_FAULTS


def plan(case, strength=0.5, base=None):
    """(intent, slope in degrees, start speed, fault name or None, notes) of a case."""
    s = float(strength)
    if not 0 <= s <= 1:
        raise ValueError("strength goes from 0 to 1")
    if case in FAULTS:
        style, change = FAULTS[case]
        style = base or style
        intent, slope, speed = BASES[style]
        return replace(intent, **change(s)), slope, speed, case, dict(base=style, changed=change(s))
    if case in BASES:
        intent, slope, speed = BASES[case]
        return intent, slope, speed, None, dict(base=case, changed={})
    if case == "speed_only":  # nothing about the skier changes
        style = base or "skid"
        intent, slope, speed = BASES[style]
        return intent, slope + 3 * s, speed * (1 + 0.35 * s), None, dict(base=style, changed=dict(speed=speed * (1 + 0.35 * s), slope_deg=slope + 3 * s))
    if case == "brake_on_purpose":  # a sound skier who skids whole turns to lose speed
        intent, slope, speed = BASES["skid"]
        pivot = lerp(22, 34, s) * D
        return replace(intent, pivot=pivot), slope, speed + 1.5, None, dict(base="skid", changed=dict(pivot=pivot))
    if case == "safety_wedge":  # the wedge of the fault table, but on steep ground
        intent, slope, speed = BASES["wedge"]
        toe = lerp(12, 20, s) * D
        return replace(intent, toe=toe, wedge_edge=lerp(16, 24, s) * D), 14.0, 5.0, None, dict(base="wedge", changed=dict(slope_deg=14.0, toe=toe))
    if case == "wedge_turn":  # more load on the left ski: turns right
        intent, slope, speed = BASES["wedge"]
        return replace(intent, load_bias=lerp(0.03, 0.12, s)), slope, speed, None, dict(base="wedge", changed=dict(load_bias=lerp(0.03, 0.12, s)))
    raise KeyError(f"unknown case {case!r}; there are {CASES}")


def _commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True, cwd=__file__.rsplit("/", 1)[0]).stdout.strip()
    except OSError:
        return ""


def simulate(case, strength=0.5, seed=0, core="a", *, base=None, speed=None, slope=None, duration=16.0, snow="recreational", ski=Ski(), dt=1 / 416, noise=0.05, first=None, intent=None, **options):
    """One run as a Motion. seed sets the turn-to-turn spread, the first turn's side and small differences in start speed. noise is that spread (share of turn size and edge)."""
    it, sl, sp, fault, notes = plan(case, strength, base)
    rng = np.random.default_rng([seed, 77])
    side = first or (1 if rng.random() < 0.5 else -1)
    it = replace(it, noise=noise, first=side)
    if it.plan == "traverse":
        it = replace(it, heading=it.heading * side)
    if intent:
        it = replace(it, **intent)
    sl = sl if slope is None else slope
    sp = sp * (1 + noise * rng.standard_normal()) if speed is None else speed
    out, ctl, body = run(it, core=core, speed=sp, slope=sl, T=duration + SETTLE, dt=dt, snow=snow, ski=ski, seed=seed, **options)
    meta = dict(kind="simulated", source=f"edgehold.sim.skier core {core}", case=case, strength=float(strength), seed=int(seed), commit=_commit(), core=core, slope_deg=float(sl), start_speed=float(sp),
                snow=snow if isinstance(snow, str) else asdict(snow), sidecut=ski.sidecut, params=dict(intent=asdict(it), gains=GAINS, body=BODY), **notes,
                worst_residual=float(body.worst), unsolved_stages=int(body.fails), core_unsolved=int(body.core_fails))
    return to_motion(out, ctl, ski, meta, fault)


SETTLE = 0.4  # s cut off at the start, while the skis sink in


def to_motion(o, ctl, ski, meta, fault=None):
    P = meta["params"]["body"]
    keep = np.arange(round(SETTLE / o["dt"]), len(o["t"]) - (round(0.25 / o["dt"]) if o["fall"] else 0))
    T = len(keep)
    if T < 10:
        raise RuntimeError(f"the skier fell at once: {o['fall']}")
    g = {k: o[k][keep] for k in ("p", "q", "v", "w", "a", "dw", "F", "force", "moment", "info", "loss")}
    p, v, a, mom, com = np.empty((T, 2, 3)), np.empty((T, 2, 3)), np.empty((T, 2, 3)), np.empty((T, 2, 3)), np.empty((T, 3))
    M = P["m_trunk"] + 2 * P["m_boot"] + 2 * ski.mass
    xs = (ski.tip + ski.tail) / 2
    for i in range(T):
        com[i] = P["m_trunk"] * g["p"][i, 0]
        for b in range(2):
            R = rot(g["q"][i, 1 + b])
            r, w, dw = R[:, 2] * HINGE, g["w"][i, 1 + b], g["dw"][i, 1 + b]
            p[i, b] = g["p"][i, 1 + b] + r
            v[i, b] = g["v"][i, 1 + b] + cross(w, r)
            a[i, b] = g["a"][i, 1 + b] + cross(dw, r) + cross(w, cross(w, r))
            mom[i, b] = g["moment"][i, b] - cross(r, g["force"][i, b])
            com[i] += P["m_boot"] * (g["p"][i, 1 + b] + R[:, 2] * P["z_boot"]) + ski.mass * (g["p"][i, 1 + b] + R[:, 0] * xs)
    t = o["t"][keep]
    t0 = t[0]
    table = turn_table(o, ctl, ski)
    turns = [dict(t0=float(max(k["t0"] - t0, 0)), t1=float(k["t1"] - t0), dir=k["dir"], style=k["style"], fault=fault, **{n: k[n] for n in ("slip_deg", "radius_ratio", "attack_deg", "radius", "edge_deg", "speed", "partial")})
             for k in table if k["t0"] < t[-1] and k["t1"] <= t[-1] + 1e-9]
    meta = dict(meta, mass_kg=float(M), fall=None if o["fall"] is None else dict(reason=o["fall"], t=float(o["t"][-1] - t0)), turns_started=len(ctl.turns), stopped=bool(o["fall"] is None and o["log"]["speed"][-1] < 0.8))
    I = g["info"]
    return Motion(t=(t - t0), p=p, q=g["q"][:, 1:].copy(), v=v, w=g["w"][:, 1:].copy(), a=a, dw=g["dw"][:, 1:].copy(), n=np.broadcast_to(o["n"], (T, 2, 3)).copy(), snow_force=g["F"].copy(), ski_attack=I[:, :, 1].copy(),
                  slip=I[:, :, 2].copy(), grip_margin=I[:, :, 3].copy(), depth=I[:, :, 0].copy(), com=com / M, boot_moment=mom, cut_W=g["loss"][:, :, 0].copy(), pack_W=g["loss"][:, :, 1].copy(),
                  glide_W=g["loss"][:, :, 2].copy(), turns=turns, meta=meta)


__all__ = ["simulate", "plan", "CASES", "FAULTS", "NOT_FAULTS", "BASES", "Intent", "GAINS", "BODY", "HINGE_IN_SKI", "params", "run", "to_motion"]
