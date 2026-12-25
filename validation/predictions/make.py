"""Predictions of track depth and width, filed BEFORE any ski day (rung r3c.track_depth). Run from the repository root:

    python validation/predictions/make.py prints          rigid strip, closed form of the law: standing prints and plate test   -> prints.csv
    python validation/predictions/make.py grooves a|b      carved grooves with a core's steady_carve()                           -> grooves_a.csv, grooves_b.csv

Loads are always along the BASE NORMAL. Three readings of the open question in CRITERIA.md rung 2:
  plateau   pressure = min(H z, S0) with the S0 of the presets, as the simulator runs today
  none      pressure = H z
  plate     pressure = min(H z, S) with S as Federolf's plate tests found it (docs/streams/b1-val-snow.md): 3 to 4 times higher on race and ordinary pistes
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

PLATE = {"race": 1.3e6, "recreational": 0.30e6, "spring": 0.07e6}  # Pa. race: figs 68; recreational: his "average" piste at 5 mm; spring: no plate test of spring snow, value of the ski hall
SNOW = {(s, r): replace(SNOWS[s], S0={"plateau": SNOWS[s].S0, "none": 1e12, "plate": PLATE[s]}[r]) for s in SNOWS for r in ("plateau", "none", "plate")}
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


def prints():
    rows = []
    for (s, r), snow in SNOW.items():
        for deg in (15, 25, 40, 45):
            for f in (150, 300, 600, 1000, 2700):
                a = math.radians(deg)
                m = band(lambda sn, _: strip_depth(sn, a, f), snow)
                rows.append(row(*m, a, snow=s, reading=r, edge_deg=deg, base_force_N_per_m=f, q_N_per_mm=round(f * math.sin(a) / 1e3, 3)))
    save("prints.csv", "Standing prints (15 to 40 deg) and plate test (45 deg), rigid strip on fresh snow. q = base force per length x sin(edge)", rows)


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
        m = band(f, SNOW[s, r], (soft, stiff, "61 nodes"))  # 61 and 81 nodes can settle in two different steady states of the same law
    except Exception as e:
        return dict(snow=s, reading=r, edge_deg=deg, load_N=load, depth_mm="", low_mm="", high_mm="", width_base_mm="", width_total_mm="", radius_m="", note=f"{type(e).__name__}: {e}"[:120])
    return row(*m, a, snow=s, reading=r, edge_deg=deg, load_N=load) | dict(radius_m=round(keep["mid"]["radius"], 2), note="")


def grooves(core):
    jobs = [(core, s, r, d, n) for s, r in SNOW for d in EDGES for n in LOADS]
    part = HERE / f"grooves_{core}.part.json"  # finished cases, so that a stopped job goes on where it was
    done = json.loads(part.read_text()) if part.exists() else {}
    todo = [j for j in jobs if str(j) not in done]
    with ProcessPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
        for j, r in zip(todo, ex.map(groove, todo)):
            done[str(j)] = r
            part.write_text(json.dumps(done))
    rows = [done[str(j)] for j in jobs]
    part.unlink()
    save(f"grooves_{core}.csv", f"Carved grooves under the boot, core {core}, default Ski, 10 m/s, load on one ski in the middle of the boot", rows)


if __name__ == "__main__":
    prints() if sys.argv[1] == "prints" else grooves(sys.argv[2])
