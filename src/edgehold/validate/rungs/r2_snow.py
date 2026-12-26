"""Rung 2: the snow law against published tests. Everything here has been looked at before, so a pass is a regression check (kind "seen").

r2a  Moessner 2013 Fig 5: a 200 mm piece of ski pressed vertically into snow. Fit H on the first 4 loads, predict the last 3.
r2b  Tada & Kobayashi 2005: forces on a cutting ski edge. Fit at 90 and 45 deg, predict 15 deg.
evidence()  Not a criterion: plate tests of Federolf 2005, which measure the base force alone, to 25 mm depth. They say which reading of S0 is right.

`python -m edgehold.validate.rungs.r2_snow` prints the evidence tables."""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import math
import sys
from dataclasses import replace

import numpy as np
from scipy.optimize import minimize_scalar, nnls

from ...sim.api import CORES, SNOWS, Snow
from ..api import ROOT, NotInThisCopy, Result

IDS = ("r2a.press45", "r2a.press45_free", "r2a.press0", "r2b.cut_strength", "r2b.cut_direction")
DATA = ROOT / "data/digitised"
TOOL_L, TOOL_W = 0.200, 0.062  # Moessner's ski tool, m
OFF = 1e12  # S0 that switches the plateau off
PLATE_L = 0.10  # Federolf's plate along its edge, m: median of the four usable runs of fig 40 (federolf2005_plate.csv: 0.096 to 0.113)


def path(name):
    """A table read from a paper. Some are not published with the code, see data/SOURCES.md."""
    if not (DATA / name).exists():
        raise NotInThisCopy(f"{name} is not in this copy: we found no licence to pass on points from that paper. data/SOURCES.md says how to make the table")
    return DATA / name


def sha(name):
    return f"{name} {hashlib.sha256(path(name).read_bytes()).hexdigest()[:12]}"


def table(name):
    lines = [l for l in path(name).read_text().splitlines() if l and l[0] != "#"]
    head = lines[0].split(",")
    return [dict(zip(head, l.split(","))) for l in lines[1:]]


class Reference:
    """validation/law.py behind the public strip functions of a core. Used only while no core exists."""

    @staticmethod
    def _law():
        p = str(ROOT / "validation")
        if p not in sys.path:
            sys.path.insert(0, p)
        return importlib.import_module("law")

    @classmethod
    def strip_path(cls, edge, depth, y, width, snow):
        """Fresh snow, straight down only."""
        l = cls._law()
        r = [(*l.base(e, abs(a), snow.S0, snow.H, width), l.wall(e, abs(a), snow.S0, snow.H)[0]) for a, e in zip(edge, depth)]
        return np.array([x[0] for x in r]), np.array([x[3] for x in r]), np.array([x[0] * x[1] for x in r])

    @classmethod
    def strip(cls, edge, load, v, width, snow):
        """Base only, steady cutting at crossing speed v. Written out here because law.py keeps S90, exponent and tilt fixed."""
        l, d = cls._law(), math.radians(np.interp(math.degrees(edge), *np.transpose(snow.tilt_deg)))
        d = max(d, math.atan(snow.mu))
        S = max(snow.S0, snow.S90 * (1 + math.pi / 2 - edge) * v**snow.rate_exp / (1 + math.tan(d) / math.tan(edge)))
        up = lambda e: l.base(e, edge, S, snow.H, width)[0] * (math.cos(edge) - math.tan(d) * math.sin(edge))
        lo, hi = 0.0, 0.5
        for _ in range(80):
            m = (lo + hi) / 2
            lo, hi = (m, hi) if up(m) < load else (lo, m)
        return hi, load * math.tan(edge + d)


def laws():
    """The two cores if they exist, otherwise the reference law under the name ''."""
    got = {}
    for k in "ab":
        try:
            found = importlib.util.find_spec(CORES[k])
        except ModuleNotFoundError:
            found = None
        if found:
            got[k] = importlib.import_module(CORES[k])
    return got or {"": Reference}


# ---------------------------------------------------------------- r2a: pressing


def fig5(deg):
    a, e, F = np.array([[float(x[k]) for k in ("edge_deg", "depth_mm", "load_N")] for x in table("moessner2013_fig5.csv")]).T
    check_units(e * 1e-3, F)  # both series together: they share one file and one unit
    return e[a == deg] * 1e-3, F[a == deg]


def check_units(e, F):
    """The paper: weights up to 50 kg, loads 12 to 492 N, a gauge reading 0.01 mm. A wrong unit is swallowed by the fit of H, so it has to be caught here."""
    if not (12 <= F.min() and 400 < F.max() < 500 and 1e-5 <= e.min() and 1e-4 < e.max() < 5e-3):
        raise ValueError(f"Fig 5 is out of the range the paper states: loads {F.min():g} to {F.max():g} N, depths {e.min():g} to {e.max():g} m")


def press_load(law, e, deg, H, S0, held):
    """Vertical load on the tool at edge depth e. Side free: the rig takes the side force and the wall carries nothing. Side held: base and wall balance."""
    a = np.full(len(e), math.radians(deg))
    Fb, Fw, _ = law.strip_path(a, np.asarray(e, float), np.zeros(len(e)), TOOL_W, Snow(H=H, S0=S0))
    return TOOL_L * (np.asarray(Fb) * np.cos(a) + (np.asarray(Fw) * np.sin(a) if held else 0))


def rmse(x):
    return float(np.sqrt(np.mean(np.square(x))))


def fit_H(load, e, F, lo=0.02e9, hi=90e9):
    """Least squares on the first 4 loads inside the published range of H. Returns H and whether it ran into the end of the range."""
    cost = lambda q: rmse(load(e[:4], math.exp(q)) - F[:4])
    grid = np.linspace(math.log(lo), math.log(hi), 121)
    c = [cost(q) for q in grid]
    i = int(np.argmin(c))
    q = minimize_scalar(cost, bounds=(grid[max(i - 1, 0)], grid[min(i + 1, 120)]), method="bounded", options=dict(xatol=1e-7)).x
    return math.exp(q), i in (0, 120) or c[-1] < 1.001 * min(c)


def dumb_press(e, F, deg):
    """Laws without snow in them, one free number each, fitted on the same 4 loads."""
    t = math.tan(math.radians(deg))
    A = np.full(len(e), TOOL_L * TOOL_W) if deg == 0 else TOOL_L * e / t
    out = {}
    for name, x in {"constant pressure": A, "cubic": e**3}.items():
        c = nnls(x[:4, None] / x.max(), F[:4])[0][0] / x.max()
        out[name] = rmse(c * x[4:] - F[4:])
    return out


def press(law, deg, S0):
    """[(side, H, H at the end of its range, RMSE on the last 3 loads, predictions)]"""
    e, F = fig5(deg)
    res = []
    for held in ((False, True) if deg else (False,)):
        load = lambda x, H: press_load(law, x, deg, H, S0, held)
        H, end = fit_H(load, e, F)
        p = load(e[4:], H)
        res.append(("held" if held else "free", H, end, rmse(p - F[4:]), p))
    return res


def r2a(id, core, law):
    deg, S0 = (0 if id.endswith("0") else 45), (OFF if id.endswith("free") else SNOWS["race"].S0)
    res = press(law, deg, S0)
    e, F = fig5(deg)
    say = "; ".join(f"side {s}: H {'at the end of its range, ' if end else ''}{H/1e9:.2f} N/mm3, RMSE {r:.0f} N" for s, H, end, r, _ in res)
    if id == "r2a.press45":
        say += ". Known miss (CRITERIA.md rung 2). Measured mean pressure at the last load, side free: %.2f MPa, above the ceiling of 0.40" % (F[-1] / (TOOL_L * e[-1]) / 1e6)
    return Result(id, max(r for *_, r, _ in res), sha("moessner2013_fig5.csv"), [f"H (side {s}) = {H:.3g} Pa/m on the first 4 loads of the {deg} deg series" for s, H, *_ in res], dumb_press(e, F, deg),
                  spread="one series; none published", blind_to="edge-angle dependence, unloading, any depth beyond 1.73 mm", note=say, core=core)


# ---------------------------------------------------------------- r2b: cutting


def tada():
    """edge (rad), crossing speed, side stress across the edge, vertical stress (Pa per metre of edge and metre of depth)."""
    r = np.array([[float(x[k]) for k in ("alpha_deg", "gamma_deg", "V_mps", "PH_kPa", "PT_kPa", "PV_kPa")] for x in table("tada2005.csv")]).T
    a, g = np.radians(r[0]), np.radians(r[1])
    side = 1e3 * (r[3] * np.sin(g) + r[4] * np.cos(g))
    if not (0.1 < r[2].min() and r[2].max() <= 5 and 1e4 < side.min() and side.max() < 1e6 and a.max() < 1.6):
        raise ValueError("Tada & Kobayashi: speeds must be 1 to 5 m/s and stresses 10 to 1000 kPa")
    return a, r[2] * np.sin(g), side, 1e3 * r[5]


def cut_model(a, v, S90, n, S0, tilt45, factor=True):
    """Side stress at 45 and 90 deg when the whole contact is at its strength: the regime of a 3 to 6 mm cut."""
    d = np.where(a > 1.5, 0.0, tilt45)
    ta = np.tan(np.minimum(a, 1.5533))
    S = np.maximum(S0, S90 * ((1 + math.pi / 2 - a) if factor else 1.0) * v**n / np.where(a > 1.5, 1.0, 1 + np.tan(d) / ta))
    return S * np.where(a > 1.5, 1.0, 1 + np.tan(d) / ta)


def fit_cut(a, v, side, up, S0=None):
    """S90, exponent, S0 and tilt on the 45 and 90 deg rows. S0 given: held at that value."""
    from scipy.optimize import least_squares

    m45, k = np.abs(a - math.pi / 4) < 0.01, a > 0.5
    tilt45 = float(np.median(np.arctan2(side[m45], up[m45]) - a[m45]))
    f = lambda q: np.log(cut_model(a[k], v[k], math.exp(q[0]), q[1], S0 if S0 is not None else math.exp(q[2]), tilt45) / side[k])
    best = min((least_squares(f, [math.log(45e3), 0.45, math.log(s)][: 3 if S0 is None else 2]) for s in (1e3, 3e4, 6e4)), key=lambda r: r.cost)
    return dict(S90=math.exp(best.x[0]), n=float(best.x[1]), S0=S0 if S0 is not None else math.exp(best.x[2]), tilt45=tilt45, rms_log=rmse(best.fun))


def cut_predict(law, fit, a, v, depth=4.5e-3, H=5e9):
    """Side stress and force direction (deg from the snow normal) from a core's strip(): the load that holds a cut of this depth. The tilt table has no 15 deg row."""
    snow = Snow(H=H, S0=fit["S0"], S90=fit["S90"], rate_exp=fit["n"], tilt_deg=((0, 3), (45, math.degrees(fit["tilt45"])), (63, 0), (90, 0)))
    out = []
    for ai, vi in zip(a, v):
        lo, hi = 1.0, 1e6
        for _ in range(60):
            m = math.sqrt(lo * hi)
            lo, hi = (m, hi) if law.strip(ai, m, vi, 0.068, snow)[0] < depth else (lo, m)
        out.append((abs(law.strip(ai, hi, vi, 0.068, snow)[1]) / depth, math.degrees(math.atan2(abs(law.strip(ai, hi, vi, 0.068, snow)[1]), hi))))
    return np.array(out).T


def r2b(ids, core, law):
    a, v, side, up = tada()
    k = a < 0.5
    real = np.degrees(np.arctan2(side[k], up[k]))
    med = lambda s, d: (float(np.median(np.abs(s / side[k] - 1))), float(np.median(np.abs(d - real))))
    free = fit_cut(a, v, side, up)
    got = med(*cut_predict(law, free, a[k], v[k]))
    soft = med(*cut_predict(law, free, a[k], v[k], H=SNOWS["recreational"].H))
    s86 = fit_cut(a, v, side, up, 86e3)
    alt = med(*cut_predict(law, s86, a[k], v[k]))
    c = a > 0.5
    flat = np.full(k.sum(), math.exp(np.mean(np.log(side[c]))))
    err90 = float(np.median(np.abs(cut_model(a, v, s86["S90"], s86["n"], 86e3, s86["tilt45"])[a > 1.5] / side[a > 1.5] - 1)))
    speed = np.polyfit(np.log(v[c]), np.log(side[c]), 1)
    plain = np.full(k.sum(), 15.0)
    dumb = {"constant strength": med(flat, plain), "speed only, no edge angle": med(np.exp(np.polyval(speed, np.log(v[k]))), plain),
            "force along the base normal": med(cut_predict(law, free | dict(tilt45=math.atan(0.0)), a[k], v[k])[0], plain)}
    fitted = [f"S90 = {free['S90']/1e3:.1f} kPa, exponent = {free['n']:.2f}, S0 = {free['S0']/1e3:.1f} kPa, tilt at 45 deg = {math.degrees(free['tilt45']):.1f} deg: the 45 and 90 deg rows"]
    note = ("%d points at 15 deg. With S0 = 86 kPa: strength error %.0f %%, direction %.1f deg, and %.0f %% off at 90 deg on the data it was fitted to. "
            "With H = 0.16 instead of 5 N/mm3 (the cut not fully at its strength): %.0f %%") % (k.sum(), 100 * alt[0], alt[1], 100 * err90, 100 * soft[0])
    i = {"r2b.cut_strength": 0, "r2b.cut_direction": 1}
    return [Result(id, got[i[id]], sha("tada2005.csv"), fitted, {n: x[i[id]] for n, x in dumb.items()}, spread="read by eye, about 4 kPa (15 kPa for vertical stress above 200)",
                   blind_to="other snows, crossing speeds above 5 m/s", note=note, core=core) for id in ids]


def run(ids):
    out = []
    for core, law in laws().items():
        for rung, mine in ((lambda k: [r2a(i, core, law) for i in k], [i for i in ids if i.startswith("r2a")]), (lambda k: r2b(k, core, law), [i for i in ids if i.startswith("r2b")])):
            try:
                out += rung(mine) if mine else []
            except NotInThisCopy as e:  # each half needs its own table
                out += [Result(i, None, note=str(e), core=core) for i in mine]
    return out


# ---------------------------------------------------------------- evidence on S0, not a criterion

FORMS = {  # pressure at depth z below the surface, edge a; free numbers (H, S)
    "min(H z, 0.40 MPa), as the cores": lambda z, a, H, S: np.minimum(H * z, 0.40e6),
    "min(H z, S)": lambda z, a, H, S: np.minimum(H * z, S),
    "min(H z, S (1 + pi/2 - a))": lambda z, a, H, S: np.minimum(H * z, S * (1 + math.pi / 2 - a)),
    "S + H z, as Federolf wrote it": lambda z, a, H, S: S + H * z,
    "H z, no plateau": lambda z, a, H, S: H * z,
    "S alone": lambda z, a, H, S: np.full_like(z, S),
}
FREE = {"min(H z, 0.40 MPa), as the cores": (1, 0), "H z, no plateau": (1, 0), "S alone": (0, 1)}


def plate_runs(fig):
    r = [(x["series"], math.radians(float(x["edge_deg"])), float(x["depth_mm"]) * 1e-3, float(x["force_N"])) for x in table("federolf2005_press.csv") if x["fig"] == fig]
    r = [x for x in r if x[2] > 1e-3]  # below 1 mm the plate's own weight and the first contact dominate
    return np.array([x[0] for x in r]), *np.array([x[1:] for x in r]).T


def plate_force(form, a, D, H, S):
    """Force along the plate's normal at edge depth D: mean pressure over the wetted length D / sin a."""
    u = (np.arange(200) + 0.5) / 200
    z = D[:, None] * u
    return PLATE_L * D / np.sin(a) * form(z, a[:, None], H, S).mean(1)


def fit_plate(name, a, D, F):
    """Relative least squares on a grid, then refined."""
    from scipy.optimize import least_squares

    form, (fh, fs) = FORMS[name], FREE.get(name, (1, 1))
    f = lambda q: plate_force(form, a, D, math.exp(q[0]), math.exp(q[1])) / F - 1
    best = None
    for h in ((17, 19, 21, 23) if fh else (19,)):
        for s in ((11, 13, 14.5) if fs else (13,)):
            r = least_squares(f, [h, s], bounds=([10, 6], [27, 18]))
            best = r if best is None or r.cost < best.cost else best
    return math.exp(best.x[0]), math.exp(best.x[1]), rmse(best.fun)


def evidence():
    """Rows: figure, law, H, S, relative RMSE on the data it saw, relative RMSE on each edge angle left out in turn."""
    rows = []
    for fig in ("68", "40"):
        _, a, D, F = plate_runs(fig)
        for name in FORMS:
            H, S, e = fit_plate(name, a, D, F)
            left = []
            for x in np.unique(a):
                k = a == x
                h, s, _ = fit_plate(name, a[~k], D[~k], F[~k])
                left.append(rmse(plate_force(FORMS[name], a[k], D[k], h, s) / F[k] - 1))
            rows.append((fig, name, H if FREE.get(name, (1, 1))[0] else None, S if FREE.get(name, (1, 1))[1] else None, e, rmse(left)))
    return rows


def plateau_levels():
    """Mean pressure on the base between 3 mm and the deepest point, per run: level at 5 mm and rise per mm, straight-line fit."""
    out = []
    for fig in ("68", "40"):
        n, a, D, F = plate_runs(fig)
        for s in dict.fromkeys(n):
            k = (n == s) & (D > 3e-3)
            p = F[k] * np.sin(a[k]) / (PLATE_L * D[k]) / 1e6
            c = np.polyfit(D[k] * 1e3, p, 1)
            out.append((fig, s, round(math.degrees(a[k][0])), float(np.polyval(c, 5)), float(c[0]), float(D[k].max() * 1e3)))
    return out


# ---------------------------------------------------------------- the filed pressing ceiling against every published test, not a criterion

PRESET = json.loads((ROOT / "validation/predictions/pressing_ceiling.json").read_text())
RIVALS = {"race_plate": "min(H z, S (1 + pi/2 - a))", "0.40 MPa, as the cores": "min(H z, 0.40 MPa), as the cores", "one ceiling, no angle factor": "min(H z, S)", "no ceiling": "H z, no plateau"}


def ceiling(P, edge):
    """Ceiling on the pressure under a base at this edge angle (rad): slip-line theory for a smooth face, as in the cutting term of SPEC 4.2."""
    return P * (1 + math.pi / 2 - edge)


def plate_snow(edge, k=1.0, snow=None):
    """Snow for a core whose edge angle stays near `edge` (rad): the cores know one S0 for all angles, so the angle factor goes into S0 beforehand. At 45 deg base and wall
    have the same ceiling; elsewhere the wall, which should have P (1 + a), gets the base's. k scales hardness and strength together."""
    return replace(snow or Snow(), H=k * PRESET["H_Pa_per_m"], S0=k * ceiling(PRESET["P_Pa"], edge))


def rival_numbers():
    """name -> (form, H, S) for the filed preset and each rival, all fitted on the racing piste and nothing else."""
    _, a, D, F = plate_runs("68")
    fit = {n: (f, *fit_plate(f, a, D, F)[:2]) for n, f in RIVALS.items() if n != "race_plate"}
    return {"race_plate": (RIVALS["race_plate"], PRESET["H_Pa_per_m"], PRESET["P_Pa"])} | fit


def typical(snow):
    """Federolf's straight line for a kind of snow, mean pressure = B + A x depth, as (edge, depth, force on the plate) at 30 and 55 deg and 3, 5, 10 and 15 mm."""
    q = {(r["what"], r["edge_deg"]): float(r["value"]) * 1e6 for r in table("federolf2005_fits.csv")}
    g = [(math.radians(e), d * 1e-3, q[f"B_{snow}", "all"] + q[f"A_{snow}", "<=40" if e <= 40 else ">40"] * d) for e in (30, 55) for d in (3, 5, 10, 15)]
    a, D, p = np.array(g).T
    return a, D, p * PLATE_L * D / np.sin(a)


def slope_19(depth=5e-3):
    """Fig 49, 19 runs on one slope: mean pressure at 5 mm by edge angle. Mean of B plus mean of A x depth, because the paper does not pair them."""
    q = {}
    for r in table("federolf2005_fits.csv"):
        if r["what"] in "AB":
            q.setdefault((r["what"], int(r["edge_deg"])), []).append(float(r["value"]) * 1e6)
    e = sorted({x[1] for x in q})
    p = np.array([np.mean(q["B", x]) + np.mean(q["A", x]) * depth * 1e3 for x in e])
    a, D = np.radians(np.array(e, float)), np.full(len(e), depth)
    return a, D, p * PLATE_L * D / np.sin(a)


def one_factor(model, F):
    """The k that minimises the relative error of k x model."""
    r = model / F
    return float(r.sum() / (r * r).sum())


def fig5_fixed(H, S, name):
    """Fig 5 at 45 deg with nothing fitted: RMSE in N over all 7 loads, side free and held."""
    e, F = fig5(45)
    S0 = {"race_plate": ceiling(S, math.pi / 4), "0.40 MPa, as the cores": 0.40e6, "no ceiling": OFF}.get(name, S)
    law = next(iter(laws().values()))
    return S0, [rmse(press_load(law, e, 45, H, S0, held) - F) for held in (False, True)]


def ceiling_table():
    """Rows of dicts: every published pressing test against the filed preset and its rivals. Protocol: docs/streams/b2-val-snow.md, section 1."""
    law, rows = next(iter(laws().values())), []
    sets = {"C second hard piste, 30 and 55 deg": plate_runs("40")[1:], "D slope, 19 runs, 15 to 70 deg": slope_19(), "D typical average piste": typical("average"), "E indoor hall": typical("neuss")}
    for name, (form, H, S) in rival_numbers().items():
        row = {"law": name, "H": H, "S": S}
        _, a, D, F = plate_runs("68")
        row["A racing piste"] = rmse(plate_force(FORMS[form], a, D, H, S) / F - 1)
        left = []
        for x in np.unique(a):
            k = a == x
            h, s, _ = fit_plate(form, a[~k], D[~k], F[~k])
            left.append(rmse(plate_force(FORMS[form], a[k], D[k], h, s) / F[k] - 1))
        row["A angle left out"] = rmse(left)
        S0, fixed = fig5_fixed(H, S, name)
        row["B H fitted, worse side, N"] = max(x[3] for x in press(law, 45, S0))
        row["B nothing fitted, free / held, N"] = tuple(fixed)
        for n, (a, D, F) in sets.items():
            m = plate_force(FORMS[form], a, D, H, S)
            k = one_factor(m, F)
            row[n] = (rmse(m / F - 1), k, rmse(k * m / F - 1))
        rows.append(row)
    return rows


if __name__ == "__main__":
    for r in run(IDS):
        print(f"{r.id:20s} {r.core or 'law'}  {r.value:.3g}  {r.fitted}  dumb {({k: round(v, 2) for k, v in r.baselines.items()})}  {r.note}")
    print("\nFederolf 2005, base force on a plate. Relative RMS error")
    for fig, n, H, S, e, l in evidence():
        print(f"  fig {fig}  {n:34s} H {'-' if H is None else f'{H/1e9:7.3f}'} N/mm3  S {'-' if S is None else f'{S/1e6:6.3f}'} MPa  fitted {100*e:4.0f} %  edge angle left out {100*l:4.0f} %")
    print("\n  run: mean pressure at 5 mm (MPa), rise (MPa/mm), deepest (mm)")
    for x in plateau_levels():
        print("  fig %s %-5s %d deg  %.2f  %+.3f  %.0f" % x)
    print("\nFiled preset and rivals, all fitted on the racing piste. (nothing fitted, k, with one factor k)")
    for r in ceiling_table():
        print("  " + "  ".join(f"{k}: " + (f"{v:.3g}" if isinstance(v, float) else v if isinstance(v, str) else " / ".join(f"{x:.3g}" for x in v)) for k, v in r.items()))
