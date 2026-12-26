"""Test vectors for the contact law of SPEC.md section 4, made with validation/law.py, so neither core's code is involved. Also prints what the law does with the
two published snow tests, both already seen. Run: python validation/make_vectors.py"""
import csv
import json
import math
import pathlib

import numpy as np

import law
from law import SNOW, W, Place, base, strength, tilt, wall

R = pathlib.Path(__file__).resolve().parents[1]


def vertical(e, a, v, H, S0):
    """N per metre carried at depth e by the base alone. v > 0: steady cutting with the full force tilt. v = 0: at rest, friction off."""
    F = base(e, a, strength(a, v, S0), H)[0]
    return F * (math.cos(a) - (math.tan(tilt(a)) * math.sin(a) if v > 0 else 0))


def depth(n, a, v, H, S0):
    lo, hi = 0.0, 0.5
    if vertical(hi, a, v, H, S0) < n:
        return None  # this snow cannot carry the load at this angle
    for _ in range(100):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if vertical(m, a, v, H, S0) < n else (lo, m)
    return hi


def strips():
    out = []
    for name, (H, S0) in SNOW.items():
        for deg in (0, 10, 30, 45, 60, 70):
            a = math.radians(deg)
            for n in (100, 400, 1000):
                for v in (0.0, 1.0, 4.0):
                    if v and not deg:
                        continue
                    e = depth(n, a, v, H, S0)
                    if e is None:
                        continue
                    F, yc, w = base(e, a, strength(a, v, S0), H)
                    out.append(dict(snow=name, edge_deg=deg, load_per_m=n, v_cross=v, depth=e, wetted=w, centre=yc, side_per_m=n * math.tan(a + (tilt(a) if v else 0)) if deg else 0.0))
    return out


SUB = 50  # equal straight steps from each listed point to the next; every one of them is committed


def dense(points, sub=SUB):
    p = np.array(points, float)
    return np.vstack([p[:1]] + [a + (b - a) * np.arange(1, sub + 1)[:, None] / sub for a, b in zip(p, p[1:])])


def trench(snow, points, dy=2e-6, sub=SUB, **faults):
    """One strip at rest, moved through listed points (edge angle deg, depth m, sideways position m, positive left) in `sub` straight steps each.
    Returns base force, wall force and base moment about the edge, per metre, at the listed points."""
    P = Place(snow, dy, **faults)
    return [P.go(math.radians(d), e, y)[:3] for d, e, y in dense(points, sub)][::sub]


mm = 1e-3
PATHS = {
    "press_lift_press": [(45, 2 * mm, 0), (45, 4 * mm, 0), (45, 3.998 * mm, 0), (45, 3.99 * mm, 0), (45, 4 * mm, 0), (45, 5 * mm, 0)],
    "outward_then_back": [(45, 4 * mm, 0), (45, 4 * mm, 1 * mm), (45, 4 * mm, 0.998 * mm), (45, 4 * mm, 0.5 * mm), (45, 4 * mm, 1.2 * mm)],
    "slide_up_the_face": [(45, 5 * mm, 0), (45, 4 * mm, 1 * mm), (45, 3 * mm, 2 * mm), (45, 5 * mm, 0)],
    "fresh_snow_inside": [(45, 6 * mm, 0), (45, -1 * mm, 0), (45, -1 * mm, -30 * mm), (45, 6 * mm, -30 * mm)],
    "tail_flatter_than_shovel": [(50, 6 * mm, 0), (47, 6 * mm, 0), (44, 6 * mm, 0), (44, 6.2 * mm, 0)],
    "tail_steeper_than_shovel": [(44, 6 * mm, 0), (47, 6 * mm, 0), (50, 6 * mm, 0), (50, 6.2 * mm, 0)],
    "edge_change": [(30, 3 * mm, 0), (30, -1 * mm, 0), (0, -1 * mm, 0), (-30, -1 * mm, 5 * mm), (-30, 3 * mm, 5 * mm), (-30, 4 * mm, 5 * mm)],
    "left_edge_mirror": [(-45, 4 * mm, 0), (-45, 4 * mm, -1 * mm), (-45, 4 * mm, -0.5 * mm), (-45, 4 * mm, -1.2 * mm)],
    # new in SPEC 2.3. Steps of 0.2 to 0.8 mm, so a program that marks the snow only at the ends of a step is caught
    "retreat_in_and_up": [(45, -1 * mm, 0), (45, 12 * mm, 0), (45, 4.5 * mm, -20 * mm), (45, 0.75 * mm, -30 * mm)],
    "sink_while_sliding_out": [(30, -1 * mm, 0), (30, 8 * mm, 40 * mm), (30, 10 * mm, 40 * mm)],
    "shallow_mark_then_deeper_tail": [(15, -0.5 * mm, -10 * mm), (15, 1 * mm, -10 * mm), (15, 4 * mm, 0), (15, 4.5 * mm, -5 * mm), (15, 4 * mm, -14 * mm)],
}

RETREAT = dict(edge_deg=45, depth=12e-3, v_in=4.0, v_up=1.5, T=0.025)  # board, r-physics finding 2
PRISM = dict(camber=0.0, shovel_rise=0.0, sidecut=1e6, EI_mid=8.2e5, EI_end=8.2e5, damping=0.0)  # every strip of this ski is the same, so the ski is 1.55 m of one strip


def retreat(rate):
    """Every step of the retreat case: pressed straight down from the air in 20 steps, then T seconds inward and up."""
    r, n = RETREAT, round(RETREAT["T"] * rate)
    return [(r["edge_deg"], -1 * mm + (r["depth"] + 1 * mm) * k / 20, 0.0) for k in range(21)] + [(r["edge_deg"], r["depth"] - r["v_up"] * k / rate, -r["v_in"] * k / rate) for k in range(1, n + 1)]


def roll():
    """Edge change in the snow: from the right edge over the flat ski to the left one. The loaded edge, and so y, changes side at 0 deg."""
    a = [(20, -1 * mm, 0), (20, 3 * mm, 0), (14, 3 * mm, 0), (7, 3 * mm, 0), (2, 3 * mm, 0), (0, 3 * mm, 0)]
    return a + [(-d, 3 * mm + x * mm, W) for d, x in ((2, 0), (7, 0), (14, 0), (20, 0), (20, 1))] + [(-20, 2 * mm, W - 3 * mm), (-20, 2 * mm, W + 3 * mm), (-20, -1 * mm, W + 3 * mm)]


def follow(snow, path, start=0, dy=2e-6, **faults):
    """Answers at every step of a path, and the work on the snow after step `start` with the force at the end of each step, J per metre."""
    P, out, w = Place(snow, dy, reach=0.2, **faults), [], 0.0
    for i, (d, e, y) in enumerate(path):
        out.append(P.go(math.radians(d), e, y)[:3])
        w = P.work_end if i == start else w
    return out, P.work_end - w


def steps(dy=2e-6):
    out = []
    for s in ("recreational", "race"):
        for name, path, start in [(f"retreat_{r}_per_s", retreat(r), 20) for r in (416, 1664, 6656)] + [("sink_while_sliding_out", [(30, -1 * mm + 1.5 * k / 416, 4 * k / 416) for k in range(4)], 0), ("edge_change_in_the_snow", roll(), 0)]:
            f, w = follow(s, path, start, dy)
            out.append(dict(name=name, snow=s, start=start, path=[list(map(float, p)) for p in path], base_wall_moment=[list(map(float, x)) for x in f], work_J_per_m=w))
    return out

if __name__ == "__main__":
    cases = strips()
    (R / "validation/vectors/strip.json").write_text(json.dumps(dict(
        about="SPEC.md 4.2, fresh snow, base only (wall unloaded). v_cross 0: resting, friction off, side = N tan(edge). v_cross > 0: steady horizontal cutting, side = N tan(edge + tilt). "
              "centre: distance of the load from the edge along the base. SI units.", waist=W, cases=cases), indent=0))
    print(len(cases), "strip vectors")
    paths = [dict(name=k, snow=s, points=[[d, e, y] for d, e, y in p], base_wall_moment=trench(s, p)) for k, p in PATHS.items() for s in ("recreational", "race")]
    fine = [np.array(trench(c["snow"], c["points"], 1e-6)) for c in paths]
    print(len(paths), "trench paths; largest change on halving the reference grid: %.3f %%" % (100 * max(np.abs(np.array(c["base_wall_moment"]) - f)[:, :2].max() / np.abs(f[:, :2]).max() for c, f in zip(paths, fine))))
    (R / "validation/vectors/trench.json").write_text(json.dumps(dict(
        about="SPEC.md 4.3. One strip at rest (no friction, no cutting), moved through points [edge deg, depth m, sideways position m (left positive)]. From each point to the next in `substeps` equal straight steps, all committed. "
              "Answers per metre: force along n_b, wall force along n_w, moment of the base force about the edge. SI units.", waist=W, substeps=SUB, cases=paths), indent=0))

    every = steps()
    e = max(np.abs(np.array(a["base_wall_moment"]) - b["base_wall_moment"])[:, :2].max() / np.array(b["base_wall_moment"])[:, :2].max() for a, b in zip(every, steps(1e-6)))
    conv = {s: follow(s, retreat(832000), 20, 4e-6)[1] for s in ("recreational", "race")}
    print(len(every), "paths with every step listed; largest change on halving the reference grid: %.3f %%" % (100 * e))
    for c in every:
        print("  %-26s %-13s work %7.3f J/m" % (c["name"], c["snow"], c["work_J_per_m"]), "converged %.3f" % conv[c["snow"]] if "retreat" in c["name"] else "")
    (R / "validation/vectors/steps.json").write_text(json.dumps(dict(
        about="SPEC.md 4.3, the path inside a step. Every step is listed: [edge deg, depth m, sideways position of the loaded edge m (left positive)], all committed, straight line from each to the next. At 0 deg the right edge is the loaded "
              "one; where the edge changes side, y jumps by the width because it now belongs to the other edge: the ski has not moved. Answers per metre at every step: force along n_b, wall force along n_w, moment of the base force "
              "about the edge. work_J_per_m: work done on the snow after step `start`, force at the END of each step times the movement, friction left out. SI units.", waist=W, cases=every,
        retreat=dict(RETREAT, about="45 deg, 12 mm deep, then inward and up. converged_J_per_m: work on the snow for endless small steps. No single step may give work back. prism: changes to the default Ski that make all its "
                                    "strips alike and stiff, so that a whole core can run the case: work = 1.55 m x the numbers of this file.", converged_J_per_m=conv, prism=PRISM)), indent=0))

    if not (R / "data/digitised/moessner2013_fig5.csv").exists() or not (R / "data/digitised/tada2005.csv").exists():
        raise SystemExit("The comparison with measurements needs two tables that are not in this copy: data/SOURCES.md, numbers read from papers")
    print("\nMoessner 2013 Fig 5, 45 deg, 200 mm tool: fit H on 4 loads, RMSE on the last 3 (limit in CRITERIA.md: 75 N)")
    pts = [[float(v) for v in r.values()] for r in csv.DictReader(x for x in open(R / "data/digitised/moessner2013_fig5.csv") if x[0] != "#")]
    d, f = np.array([(e * 1e-3, n) for deg, e, n in pts if deg == 45]).T
    a = math.radians(45)
    for S0 in (0.086e6, 0.40e6, 0.52e6, 1e12):
        for held in (False, True):
            def load(e, H):
                Fb, Fw = base(e, a, S0, H)[0], wall(e, a, S0, H)[0]
                return 0.2 * (Fb * math.cos(a) + Fw * math.sin(a) if held else Fb * math.cos(a))
            Hs = np.logspace(7.5, 11, 1500)
            err = [np.sqrt(np.mean([(load(x, H) - y) ** 2 for x, y in zip(d[:4], f[:4])])) for H in Hs]
            H = Hs[int(np.argmin(err))]
            print(f"  {'no plateau   ' if S0 > 1e9 else f'S0 {S0/1e6:.3f} MPa'}, side {'held' if held else 'free'}: H {'without limit' if H > 0.99 * Hs[-1] else f'{H/1e9:.2f} N/mm3'}, RMSE {np.sqrt(np.mean([(load(x, H) - y) ** 2 for x, y in zip(d[4:], f[4:])])):4.0f} N")

    print("\nTada & Kobayashi 2005, side force and direction, plateau pressure over the whole contact")
    rows = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(x for x in open(R / "data/digitised/tada2005.csv") if x[0] != "#")]
    table = law.TX.copy(), law.TY.copy()
    for tag, keep in (("full tilt table", [0, 1, 2, 3, 4]), ("15 deg row removed", [0, 2, 3, 4])):
        def dl(a):
            return max(np.interp(a, table[0][keep], table[1][keep]), math.atan(law.MU))
        for s0 in (0.0, 86.0):
            res = {}
            for r in rows:
                a, g = math.radians(r["alpha_deg"]), math.radians(r["gamma_deg"])
                side, v = r["PH_kPa"] * math.sin(g) + r["PT_kPa"] * math.cos(g), r["V_mps"] * math.sin(g)
                S = max(s0, 45 * (1 + math.pi / 2 - a) * v**law.RATE / (1 + math.tan(dl(a)) / math.tan(a)))
                model = S if a > 1.5 else S / math.sin(a) * (math.sin(a) + math.tan(dl(a)) * math.cos(a))
                tilt_err = abs(math.degrees(math.atan2(side, r["PV_kPa"]) - a - dl(a))) if a < 1.5 else float("nan")
                res.setdefault(round(r["alpha_deg"]), []).append((abs(model / side - 1), model / side - 1, tilt_err, abs(math.degrees(math.atan2(side, r["PV_kPa"]) - a)) if a < 1.5 else float("nan")))
            print(f"  {tag:20s} S0 {s0:3.0f} kPa | " + " | ".join("%d deg: median error %.0f %% (signed %+.0f), direction %.1f deg (no tilt: %.1f)" % (
                k, *(100 * np.median(np.array(v)[:, j]) for j in (0, 1)), *(np.median(np.array(v)[:, j]) for j in (2, 3))) for k, v in sorted(res.items())))
