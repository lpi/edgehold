"""Predictions of track depth and width, filed BEFORE any ski day (rung r3c.track_depth). Run from the repository root:

    python validation/predictions/make.py prints DATE      rigid strip, closed form of the law: standing prints and plate test   -> prints_DATE.csv
    python validation/predictions/make.py plate DATE       how depth grows with load on the plate, and what 12 readings can tell  -> plate_DATE.csv
    python validation/predictions/make.py grooves a|b DATE  carved grooves with a core's steady_carve()                          -> grooves_a_DATE.csv, grooves_b_DATE.csv

The files without a date are the first set (25 December 2026); this script made them in an earlier version. Their reading `plate` is replaced by `filed`.

Loads are always along the BASE NORMAL. Three readings of the open question in CRITERIA.md rung 2:
  plateau   pressure = min(H z, S0) with the S0 of the presets, as the simulator runs today
  none      pressure = H z
  filed     the preset of pressing_ceiling.json: ceiling P (1 + pi/2 - edge), H and P from Federolf's plate on a racing piste, times one factor for softer snow
Uncertainty: H and the ceiling halved and doubled, one at a time, bending stiffness halved and doubled for grooves (SPEC.md 4.6), combined as if independent. It covers our
ignorance of one piste, not the full range of all snows (H 0.02 to 90 N/mm3)."""
import csv
import json
import math
import os
import pathlib
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "src"), str(HERE.parent)]
from edgehold.sim.api import CORES, SNOWS, Ski  # noqa: E402

PRESET = json.loads((HERE / "pressing_ceiling.json").read_text())
SCALE = {"race": 1.0, "recreational": 0.27, "spring": 0.068}  # race: as filed; recreational: Federolf's "average" piste; spring: nobody pressed a plate into spring snow, this is his ski hall
READINGS = ("plateau", "none", "filed")


def snow_for(s, reading, a):
    """The snow at edge angle a (rad). The factor for the edge angle goes into S0, because the cores know one S0 for all angles."""
    if reading == "filed":
        return replace(SNOWS[s], H=SCALE[s] * PRESET["H_Pa_per_m"], S0=SCALE[s] * PRESET["P_Pa"] * (1 + math.pi / 2 - a))
    return SNOWS[s] if reading == "plateau" else replace(SNOWS[s], S0=1e12)


EDGES, LOADS = (20, 30, 40, 50, 60, 65), (500, 900, 1400)  # deg, N


def width(depth, edge):
    """Width of the groove at the surface: the base side and the wall side of a clean print, while neither is buried."""
    return depth / math.tan(edge), depth / math.tan(edge) + depth * math.tan(edge)


def strip_depth(snow, edge, f):
    """Edge depth for f N per metre along the base normal, base only."""
    from law import W, base

    lo, hi = 0.0, 0.2
    for _ in range(60):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if base(m, edge, snow.S0, snow.H, W)[0] < f else (lo, m)
    return hi


def band(f, snow, extra=()):
    """Central value and 90 % band in log depth; f(snow, ski change) -> depth."""
    mid = f(snow, None)
    var = [0.0, 0.0]
    for key in ("H", "S0"):
        for k in (0.5, 2.0):
            if key == "S0" and snow.S0 > 1e9:
                continue
            d = math.log(f(replace(snow, **{key: getattr(snow, key) * k}), None) / mid)
            var[d > 0] += d * d
    for x in extra:
        d = math.log(f(snow, x) / mid)
        var[d > 0] += d * d
    return mid, mid * math.exp(-math.sqrt(var[0])), mid * math.exp(math.sqrt(var[1]))


def head(what):
    h = subprocess.run(("git", "rev-parse", "--short=12", "HEAD"), capture_output=True, text=True, cwd=HERE).stdout.strip()
    return f"# {what}\n# Made by validation/predictions/make.py on commit {h}, before any ski day. low and high: H, ceiling and stiffness halved or doubled, and for grooves the second steady state. Lengths in mm.\n"


def save(name, what, rows):
    with open(HERE / name, "w") as f:
        f.write(head(what))
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)
    print(name, len(rows), "rows")


def row(mid, lo, hi, a, **k):
    b, t = width(mid, a)
    return k | dict(depth_mm=round(1e3 * mid, 2), low_mm=round(1e3 * lo, 2), high_mm=round(1e3 * hi, 2), width_base_mm=round(1e3 * b, 1), width_total_mm=round(1e3 * t, 1))


def prints(date):
    rows = []
    for s in SNOWS:
        for r in READINGS:
            for deg, loads in ((15, (150, 300, 600, 1000)), (25, (150, 300, 600, 1000)), (40, (150, 300, 600, 1000)), (45, (500, 1000, 2000, 4000))):
                a = math.radians(deg)
                for f in loads:
                    m = band(lambda sn, _: strip_depth(sn, a, f), snow_for(s, r, a))
                    rows.append(row(*m, a, snow=s, reading=r, edge_deg=deg, base_force_N_per_m=f, q_N_per_mm=round(f * math.sin(a) / 1e3, 3)))
    save(f"prints_{date}.csv", "Standing prints (15 to 40 deg) and plate test (45 deg; 500 to 4000 N/m is 5 to 40 kg on a plate 0.10 m long), rigid strip on fresh snow. q = base force per length x sin(edge)", rows)


def plate(date, tries=2000):
    """Depth at 40 kg over depth at 5 kg does not need the hardness: without a ceiling it is the root of 8. Then: 12 readings, 0.5 mm error, 15 % from spot to spot, fitted with hardness and ceiling free."""
    a, F = math.radians(45), np.repeat([500.0, 1000, 2000, 4000], 3)
    lnH, lnS = np.log(np.geomspace(0.01e9, 5e9, 60)), np.log(np.r_[np.geomspace(0.02e6, 6e6, 60), 1e12])
    grid = np.array([[[strip_depth(replace(SNOWS["race"], H=math.exp(h), S0=math.exp(q)), a, f) for f in F[::3]] for q in lnS] for h in lnH])
    rng, rows = np.random.default_rng(1), []
    for s in SNOWS:
        for r in READINGS:
            sn = snow_for(s, r, a)
            d = np.array([strip_depth(sn, a, f) for f in F])
            ratio = lambda q: strip_depth(q, a, 4000) / strip_depth(q, a, 500)
            around = [ratio(replace(sn, H=sn.H * h, S0=sn.S0 * q)) for h in (0.5, 1, 2) for q in (0.5, 1, 2)]
            got = []
            for _ in range(tries):
                x = d * np.exp(0.15 * rng.standard_normal(12)) + 0.5e-3 * rng.standard_normal(12)
                sd = np.hypot(0.5e-3, 0.15 * np.repeat(grid, 3, 2))
                L = (((x - np.repeat(grid, 3, 2)) / sd) ** 2 + 2 * np.log(sd)).sum(2).min(0)  # best hardness for each ceiling
                got.append((math.exp(lnS[:-1][np.argmin(L[:-1])]), L[-1] - L[:-1].min()))
            S, gain = np.array(got).T
            rows.append(dict(snow=s, reading=r, H_N_per_mm3=round(sn.H / 1e9, 3), ceiling_at_45_MPa="none" if r == "none" else round(sn.S0 / 1e6, 3), **{f"depth_{k}kg_mm": round(1e3 * x, 2) for k, x in zip((5, 10, 20, 40), d[::3])},
                             ratio_40_to_5=round(ratio(sn), 2), ratio_low=round(min(around), 2), ratio_high=round(max(around), 2), share_of_tries_that_see_a_ceiling=round(float((gain > 3.84).mean()), 2),
                             fitted_ceiling_5pc_MPa=round(float(np.quantile(S, 0.05)) / 1e6, 3), fitted_ceiling_95pc_MPa=round(float(np.quantile(S, 0.95)) / 1e6, 3)))
    save(f"plate_{date}.csv", "Plate test of the first ski day: 0.10 m long, 45 deg, pushed square to its face with 5, 10, 20 and 40 kg, three times each. ratio: depth at 40 kg over depth at 5 kg, low and high with hardness and ceiling halved and doubled together or apart. The last three columns: 2000 made-up tests", rows)


def groove(job):
    import importlib

    core, s, r, deg, load = job
    law, a = importlib.import_module(CORES[core]), math.radians(deg)
    ski = Ski()
    soft, stiff = (replace(ski, EI_mid=ski.EI_mid * k, EI_end=ski.EI_end * k) for k in (0.5, 2.0))
    keep = {}

    def f(snow, sk):
        nodes, sk = (61, ski) if sk == "61 nodes" else (81, sk or ski)
        out = law.steady_carve(a, load, 10.0, 0.0, sk, snow, nodes)
        keep.setdefault("mid", out)
        if out["depth"] <= 0:
            raise ValueError("the ski bridges: its edge under the boot does not reach the snow")
        return out["depth"]

    try:
        m = band(f, snow_for(s, r, a), (soft, stiff, "61 nodes"))  # 61 and 81 nodes can settle in two different steady states of the same law
    except Exception as e:
        return dict(snow=s, reading=r, edge_deg=deg, load_N=load, depth_mm="", low_mm="", high_mm="", width_base_mm="", width_total_mm="", radius_m="", note=f"{type(e).__name__}: {e}"[:120])
    return row(*m, a, snow=s, reading=r, edge_deg=deg, load_N=load) | dict(radius_m=round(keep["mid"]["radius"], 2), note="")


def grooves(core, date):
    jobs = [(core, s, r, d, n) for s in SNOWS for r in READINGS for d in EDGES for n in LOADS]
    part = HERE / f"grooves_{core}_{date}.part.json"  # finished cases, so that a stopped job goes on where it was
    done = json.loads(part.read_text()) if part.exists() else {}
    todo = [j for j in jobs if str(j) not in done]
    with ProcessPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
        for j, r in zip(todo, ex.map(groove, todo)):
            done[str(j)] = r
            part.write_text(json.dumps(done))
    rows = [done[str(j)] for j in jobs]
    part.unlink()
    save(f"grooves_{core}_{date}.csv", f"Carved grooves under the boot, core {core}, default Ski, 10 m/s, load on one ski in the middle of the boot", rows)


if __name__ == "__main__":
    {"prints": prints, "plate": plate, "grooves": grooves}[sys.argv[1]](*sys.argv[2:])
