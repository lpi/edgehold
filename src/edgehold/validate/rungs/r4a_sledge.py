"""Rung 4a: the sledge on two skis of Moessner et al. 2006, as far as the paper allows. Supporting evidence only: a plain circle does nearly as well as their model.

Given by the paper: slope 13 deg, edge 35 deg, start heading, start speed, friction 0.07, nominal ski radius, hardness and strength measured beside the track.
Not given: mass, centre of mass, stance, ski length and stiffness. These are assumed (SLEDGE) and mass and stiffness are swept. Nothing is fitted, so the circle fits nothing either.
`python -m edgehold.validate.rungs.r4a_sledge` prints the dumb circles."""
from __future__ import annotations

import math
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np

from ...sim.api import Ski, Snow, Terrain, make_core
from ..api import Result
from .r2_snow import PRESET, laws, path, plate_snow, sha
from .r3_ski import TOO_SLOW, Glider, cpu_cost

IDS = ("r4a.sledge_skill",)
SLOPE, EDGE, MU = math.radians(13), math.radians(35), 0.07
RUNS = {  # table 1 of the paper: start angle to the fall line, start speed, run time, track length, H and p* as measured, nominal radius
    "WC": dict(phi=44, v0=0.8, T=9.6, S=62, H=0.67e9, S0=150e3, R=32.0),
    "XT": dict(phi=72, v0=2.0, T=8.0, S=38, H=0.12e9, S0=57e3, R=12.5)}
# Assumed. inertia: radius of gyration squared, m^2. ROLL_FREE: the paper does not say where the centre of mass was, only that the weights could be shifted sideways.
# With it in the middle, 0.40 or 0.28 m up, this sledge tips over after 7 and 5 s (docs/streams/b1-val-snow.md). The real one stayed up, so roll is held here.
SLEDGE = dict(mass=100.0, height=0.28, stance=0.40, inertia=(0.10, 0.12, 0.06))
ROLL_FREE = False
CEILINGS = ("filed", "none")  # beside the scored row, which keeps the measured shear strength as its ceiling
SWEEP = {"mass 50": (50, 1), "mass 150": (150, 1), "EI x0.5": (100, 0.5), "EI x2": (100, 2)}


def track(name):
    """Surveyed points, x down the fall line and y to the left of it, start near (0, 0)."""
    d = np.array([[float(v) for v in l.split(",")] for l in path(f"moessner2006_fig3_{name}.csv").read_text().splitlines() if l[0] != "#"])
    p = d[:, ::-1]
    p = p[np.argsort(np.arange(len(p)) * (1 if np.hypot(*p[0]) < np.hypot(*p[-1]) else -1))]
    L = np.hypot(*np.diff(p, axis=0).T).sum()
    if abs(L / RUNS[name]["S"] - 1) > 0.15:
        raise ValueError(f"track {name} is {L:.0f} m long, the paper says {RUNS[name]['S']}")
    return p


def deviation(data, path):
    """Equation 8 of the paper: largest distance of a surveyed point from the path."""
    a, b = path[:-1], path[1:]
    d = b - a
    w = np.clip(((data[:, None] - a) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-12), 0, 1)
    return float(np.hypot(*np.moveaxis(data[:, None] - a - w[..., None] * d, -1, 0)).min(1).max())


def circle(name, R=None):
    """Arc to the left from the start point with the start heading. R: nominal radius x cos(edge) unless given."""
    r, h = RUNS[name], -math.radians(RUNS[name]["phi"])
    R = R or r["R"] * math.cos(EDGE)
    c = R * np.array([-math.sin(h), math.cos(h)])
    q = np.linspace(0, min(2 * math.pi, 1.25 * r["S"] / R), 4000) + h
    return lead_in(name, c + R * np.c_[np.sin(q), -np.cos(q)])


def lead_in(name, path):
    """The survey has a point 1.1 m before the start. Every path gets the same 1.5 m of straight track with the start heading in front."""
    h = -math.radians(RUNS[name]["phi"])
    return np.vstack([[-1.5 * math.cos(h), -1.5 * math.sin(h)], path])


def straight_down(name):
    r, h = RUNS[name], -math.radians(RUNS[name]["phi"])
    s = np.array([-0.02, 1.0])[:, None] * r["S"]
    return s * np.array([[math.cos(h), math.sin(h)]])


def sledge(core, name, mass=None, ei=1.0, dt=1 / 416, nodes=41, snow=None, T=None, memory=True, roll=ROLL_FREE):
    """Free run of the rigid sledge. Returns the path of the outside (right) ski, time, speed and how many stages did not converge."""
    r, m = RUNS[name], mass or SLEDGE["mass"]
    base = Ski()
    ski = replace(base, sidecut=r["R"], EI_mid=base.EI_mid * ei, EI_end=base.EI_end * ei)
    snow = snow or Snow(H=r["H"], S0=r["S0"], mu=MU)
    ter, w = Terrain(SLOPE), SLEDGE["stance"] / 2
    boots = [(make_core(core, ski, snow, ter, nodes, memory=memory), (0, y, 0), -EDGE) for y in (w, -w)]
    g = Glider(boots, ter, m, (0, 0, SLEDGE["height"]), [m * k for k in SLEDGE["inertia"]], free=(1, 1, 1, 1, 1, roll))
    h = -math.radians(r["phi"])
    y0 = np.array([-math.sin(h), math.cos(h)]) * w  # body origin so that the right ski starts at (0, 0)
    z0 = ski.half_width(0) * math.sin(EDGE)
    t, s, u, k = g.run([*y0, z0, h, 0, 0], [r["v0"] * math.cos(h), r["v0"] * math.sin(h), 0, 0, 0, 0], T or 1.3 * r["T"], dt)
    p = s[:, :2] - np.c_[-np.sin(s[:, 3]), np.cos(s[:, 3])] * w
    return dict(path=lead_in(name, np.vstack([[0, 0], p])), t=t, speed=np.hypot(u[:, 0], u[:, 1]), hard=g.hard, load=np.array([[x.snow_force @ ter.normal for x in q] for q in k]))


def other_snow(name, ceiling):
    """The snow of a track with another ceiling. filed: validation/predictions/pressing_ceiling.json scaled by the measured hardness alone, because a shear strength is no pressing strength."""
    if ceiling is None:
        return None
    snow = Snow(H=RUNS[name]["H"], S0=1e12, mu=MU)
    return snow if ceiling == "none" else plate_snow(EDGE, RUNS[name]["H"] / PRESET["H_Pa_per_m"], snow)


def score(core, name, mass=None, ei=1.0, memory=True, ceiling=None):
    r = sledge(core, name, mass, ei, snow=other_snow(name, ceiling), memory=memory)
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(r["path"][1:], axis=0).T))]
    T = float(np.interp(RUNS[name]["S"], s[1:], r["t"])) if s[-1] >= RUNS[name]["S"] else math.nan
    return dict(dev=deviation(track(name), r["path"]), T=T, hard=r["hard"], n=len(r["t"]))


def _job(a):
    try:
        return score(*a)
    except Exception as e:
        return dict(dev=math.nan, T=math.nan, hard=-1, n=0, why=f"{type(e).__name__}: {e}")


def run(ids):
    out = []
    null = {n: deviation(track(n), circle(n)) for n in RUNS}
    best = {n: min(deviation(track(n), circle(n, f * RUNS[n]["R"] * math.cos(EDGE))) for f in np.arange(0.7, 1.3, 0.01)) for n in RUNS}
    line = {n: deviation(track(n), straight_down(n)) for n in RUNS}
    dumb = {"circle, nothing fitted": 0.0, "straight line": min(null[n] - line[n] for n in RUNS)}
    for core in laws():
        if not core:
            out.append(Result(IDS[0], None, sha("moessner2006_fig3_WC.csv"), [], dumb, note="no core with trial() yet"))
            continue
        if (cost := cpu_cost(core)) > TOO_SLOW:
            out.append(Result(IDS[0], None, "none", [], dumb, core=core, note=f"trial() of this core takes {cost:.0f} CPU s per simulated second and slows down along the track; 150 s of ski time are needed"))
            continue
        jobs = [(core, n) for n in RUNS] + [(core, n, None, 1.0, False) for n in RUNS] + [(core, n, *SWEEP[k]) for k in SWEEP for n in RUNS]
        more = {f"{c} ceiling" + (f", {k}" if k else ""): (*SWEEP.get(k, (None, 1.0)), True, c) for c in CEILINGS for k in ((None, *SWEEP) if c == "filed" else (None,))}
        with ProcessPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
            res = list(ex.map(_job, jobs + [(core, n, *a) for a in more.values() for n in RUNS]))
        main, bare, rest, extra = dict(zip(RUNS, res[:2])), dict(zip(RUNS, res[2:4])), res[4:len(jobs)], res[len(jobs):]
        beside = "; ".join(f"{k}: " + " / ".join(f"{extra[2*i+j]['dev']:.2f}" for j in range(2)) for i, k in enumerate(more))
        say = "; ".join(f"{n}: model {main[n]['dev']:.2f} m, circle {null[n]:.2f} m ({best[n]:.2f} if its radius is fitted), run time {main[n]['T']:.1f} s against {RUNS[n]['T']} s" + (f", {main[n]['hard']} stages not converged" if main[n]["hard"] else "") for n in RUNS)
        sw = "; ".join(f"{k}: " + " / ".join(f"{rest[2*i+j]['dev']:.2f}" for j in range(2)) for i, k in enumerate(SWEEP))
        v = min(null[n] - main[n]["dev"] for n in RUNS)
        without = {"no trench memory": min(null[n] - bare[n]["dev"] for n in RUNS)}  # NaN counts as a miss
        out.append(Result(IDS[0], v if math.isfinite(v) else None, sha("moessner2006_fig3_WC.csv") + ", " + sha("moessner2006_fig3_XT.csv"), [], dumb | without, core=core, crashed=not math.isfinite(v),
                          spread="deviation in m, WC / XT. " + sw + ". Not scored, other ceilings on the pressure: " + beside, blind_to="depth, time",
                          note="".join(f"{x['why']}. " for x in res if "why" in x)[:300] + f"{say}. Worse track counts. Measured H and p*, nothing fitted. Assumed, not in the paper: 100 kg, skis 0.40 m apart, default ski stiffness and length, and roll held, because with a centred mass this sledge tips over"))
    return out


if __name__ == "__main__":
    for n in RUNS:
        p = track(n)
        Rs = np.arange(0.5, 1.6, 0.005) * RUNS[n]["R"] * math.cos(EDGE)
        d = [deviation(p, circle(n, R)) for R in Rs]
        print(f"{n}: {len(p)} points; circle, nothing fitted {deviation(p, circle(n)):.2f} m; radius fitted {min(d):.2f} m at R = {Rs[int(np.argmin(d))]:.1f}; straight line {deviation(p, straight_down(n)):.1f} m. Paper, H and p* adjusted: 0.31 / 0.17 m")
