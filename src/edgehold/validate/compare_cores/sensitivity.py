"""What a simulated ski depends on: one input at a time over the ranges of SPEC table 4.6, and the assumed choices switched one at a time.

python -m edgehold.validate.compare_cores.sensitivity run DIR [--with ref|a|b] [--jobs 10]     every finished case is a file in DIR, so it can be stopped and restarted
python -m edgehold.validate.compare_cores.sensitivity table DIR                                 ranked tables

Operating points: carve 50 deg, 1000 N, 10 m/s; skid 30 deg edge, 25 deg attack, 800 N, 8 m/s; grip = skid at 10 deg attack. Snow recreational and race."""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import pathlib
import time
from dataclasses import replace

import numpy as np

from ...sim.api import SNOWS, Ski
from . import ab, reference as ref

POINT = dict(edge=50.0, load=1000.0, speed=10.0, cop=0.0, s_edge=30.0, attack=25.0, s_load=800.0, s_speed=8.0)


def shift_tilt(snow, d):
    return replace(snow, tilt_deg=tuple((a, max(0.0, t + d)) if a < 63 else (a, t) for a, t in snow.tilt_deg))


def variants(snow):
    """(input, setting, snow, ski, change of the operating point). Ranges are those of SPEC 4.6 unless the input is marked 'mine'."""
    s, k = SNOWS[snow], Ski()
    out = [("base", "", s, k, {})]
    add = lambda name, label, sn=s, sk=k, **pt: out.append((name, label, sn, sk, pt))
    for H in (0.02, 0.05, 0.1, 0.16, 0.21, 0.5, 2.0, 10.0, 90.0):
        add("H, N/mm3", f"{H:g}", replace(s, H=H * 1e9))
    for S in (0.04, 0.086, 0.15, 0.30, 0.40, 1.3):
        add("S0, MPa", f"{S:g}", replace(s, S0=S * 1e6))
    add("plateau off", "", replace(s, S0=1e12))
    for f in (0.85, 1.15):
        add("S90", f"x{f:g}", replace(s, S90=45e3 * f))
    for n in (0.3, 0.6):
        add("speed exponent", f"{n:g}", replace(s, rate_exp=n))
    for d in (-3, 3):
        add("force tilt table", f"{d:+d} deg", shift_tilt(s, d))
    add("tilt = friction only", "", replace(s, tilt_deg=((0, 0), (90, 0))))
    for j in ("sum", "scale"):
        add("join", j, replace(s, join=j))
    for K in (5, 50):
        add("Ku, MPa/mm", f"{K}", replace(s, Ku=K * 1e9))
    for m in (0.023, 0.139):
        add("mu", f"{m:g}", replace(s, mu=m))
    for f in (0.5, 2.0):
        add("EI (GJ fixed)", f"x{f:g}", s, replace(k, EI_mid=820 * f, EI_end=60 * f, GJ_over_EI=0.36 / f))
        add("GJ", f"x{f:g}", s, replace(k, GJ_over_EI=0.36 * f))
    for c in (0.0, 0.012):
        add("camber, mm (mine)", f"{c*1e3:g}", s, replace(k, camber=c))
    for w in (0.009, 0.020):
        add("side height, mm (mine)", f"{w*1e3:g}", s, replace(k, sidewall=w))
    for r in (13.0, 17.0):
        add("sidecut, m (mine)", f"{r:g}", s, replace(k, sidecut=r))
    for d in (-4.0, 4.0):  # what the skier does, for scale: 4 deg is the measured error of an edge angle from a boot sensor
        add("edge (mine)", f"{d:+g} deg", edge=50 + d, s_edge=30 + d)
        add("attack (mine)", f"{d:+g} deg", attack=25 + d)
    for f in (0.8, 1.2):
        add("load (mine)", f"x{f:g}", load=1000 * f, s_load=800 * f)
        add("speed (mine)", f"x{f:g}", speed=10 * f, s_speed=8 * f)
    for c in (-0.05, 0.05):
        add("fore-aft, cm (mine)", f"{c*100:+g}", cop=c)
    return out


def one(job):
    path, who, sn, sk, pt, nodes = job
    if path.exists():
        return
    t, p, d = time.time(), POINT | pt, {}
    mod = ab.Reference(**ab.FINE) if who == "ref" else ab.core(who)
    rad = np.radians
    try:
        c = mod.steady_carve(rad(p["edge"]), p["load"], p["speed"], p["cop"], sk, sn, nodes)
        if "e" in c:
            c = {**c, "groove": float(np.max(c["e"])), "path": c.get("path", c.get("yaw_radius", float("nan")))}
        d |= {f"carve_{k}": float(c[k]) for k in ("depth", "groove", "radius", "path", "drift", "drag", "wobble") if k in c}
    except Exception as e:
        d["carve_error"] = repr(e)[:200]
    try:
        for tag, att in (("skid", p["attack"]), ("grip", 10.0)):
            r = mod.steady_skid(rad(p["s_edge"]), -rad(att), p["s_load"], p["s_speed"], sk, sn, nodes)
            across = -r["side"] * np.cos(rad(att)) + r["brake"] * np.sin(rad(att))  # square to the ski, towards the inside of the turn
            d |= {f"{tag}_depth": r["depth"], f"{tag}_brake": r["brake"], f"{tag}_tilt_deg": float(np.degrees(np.arctan2(across, p["s_load"])))}
    except Exception as e:
        d["skid_error"] = repr(e)[:200]
    d["seconds"] = time.time() - t
    path.write_text(json.dumps(d))


def jobs(out, who, nodes, snows=("recreational", "race")):
    for snow in snows:
        for name, label, sn, sk, pt in variants(snow):
            tag = "".join(ch if ch.isalnum() or ch in "+-." else "_" for ch in f"{snow}__{name}__{label}")
            yield out / f"{tag}.json", who, sn, sk, pt, nodes


COLUMNS = {"depth": "carve_depth", "groove": "carve_groove", "radius": "carve_radius", "path radius": "carve_path", "carve drag": "carve_drag", "skid depth": "skid_depth", "skid braking": "skid_brake", "grip angle": "grip_tilt_deg"}


def table(out):
    """Per snow and input: largest change of every result against the base, in % (grip in degrees), with sign, over the settings."""
    rows = {}
    for snow in ("recreational", "race"):
        base = json.loads(next(out.glob(f"{snow}__base__*.json")).read_text())
        for name, label, *_ in variants(snow)[1:]:
            tag = "".join(ch if ch.isalnum() or ch in "+-." else "_" for ch in f"{snow}__{name}__{label}")
            p = out / f"{tag}.json"
            d = json.loads(p.read_text()) if p.exists() else {}
            r = {}
            for c, k in COLUMNS.items():
                if d.get(k) is None or base.get(k) is None or not np.isfinite(d[k]):
                    r[c] = None
                else:
                    r[c] = d[k] - base[k] if c == "grip angle" else 100 * (d[k] / base[k] - 1)
            rows[(snow, name, label)] = r
    return rows


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("what", choices=["run", "table"])
    a.add_argument("dir", type=pathlib.Path)
    a.add_argument("--with", dest="who", default="ref")
    a.add_argument("--jobs", type=int, default=4)
    a.add_argument("--nodes", type=int, default=41)
    a.add_argument("--snow", nargs="*", default=["recreational", "race"])
    a = a.parse_args(argv)
    if a.what == "run":
        a.dir.mkdir(parents=True, exist_ok=True)
        js = list(jobs(a.dir, a.who, a.nodes, a.snow))
        one(js[0])  # compiles once, before the workers start
        with mp.Pool(a.jobs) as p:
            for i, _ in enumerate(p.imap_unordered(one, js)):
                print(i + 1, len(js), flush=True)
        return
    rows = table(a.dir)
    for snow in ("recreational", "race"):
        base = json.loads(next(a.dir.glob(f"{snow}__base__*.json")).read_text())
        print(f"\n{snow}: " + ", ".join(f"{c} {base.get(k, float('nan')):.4g}" for c, k in COLUMNS.items()))
        print(f"{'':32s}" + "".join(f"{c:>14s}" for c in COLUMNS))
        for (s, n, l), r in rows.items():
            if s == snow:
                print(f"{n + ' ' + l:32s}" + "".join(f"{'-' if v is None else format(v, '+.1f'):>14s}" for v in r.values()))


if __name__ == "__main__":
    main()
