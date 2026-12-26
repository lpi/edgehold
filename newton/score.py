"""Scores results/ against LIMITS.md. Writes results/summary.json and prints it.   newton/.venv/bin/python newton/score.py"""
import glob, json, math, os

import numpy as np

R = "newton/results/"
WIN = ("long", "150", "45", "75", "100", "200")
# data/digitised/tada2005.csv, square cuts: (edge deg, speed) -> PH, PV in kPa, read by eye, +-4 (+-15 for PV above 200)
MEAS = {(90, 3): (67, 15), (45, 1): (90, 67), (45, 3): (145, 115), (45, 5): (182, 151), (15, 3): (205, 430), (15, 5): (225, 505), (90, 5): (108, 15)}


def load(n):
    f = f"{R}{n}.json"
    return json.load(open(f))["result"] if os.path.exists(f) else None


def law(a, v, S90=None):
    """One-line strip law, fitted at the single 90 deg, 3 m/s point unless S90 (Pa at 1 m/s) is given."""
    f = 1 + math.pi / 2 - math.radians(a)
    return (67 * f * (v / 3) ** 0.47) if S90 is None else S90 / 1e3 * f * v**0.47


up = lambda h, v: math.degrees(math.atan2(v, h))
rel = lambda x, m: x / m - 1


def cut(n, w="long"):
    """PH, PV in kPa. "long" is the mean over 25 to 175 mm, with the scatter of its mean from five blocks of 30 mm as a third number."""
    r = load(n)
    if w == "long":
        if not r or "error" in r or r["curve_mm_kPa"][-1][0] < 170:
            return None
        c = np.array([x for x in r["curve_mm_kPa"] if 25 < x[0] <= 175])
        return [float(c[:, 1].mean()), float(c[:, 2].mean()), float(np.std([b[:, 1].mean() for b in np.array_split(c, 5)], ddof=1) / 5**0.5)]
    return None if not r or "error" in r or not r["windows"].get(w) else r["windows"][w]


def fitted(tag):
    f = f"{R}{tag}_strength.json"
    if not os.path.exists(f):
        return None, None
    d = json.load(open(f))
    k = min(range(len(d["tried"])), key=lambda i: abs(d["tried"][i][1] - 67))
    return d, f"{tag}_fit{k + 1}"


def material(tag):
    d, base = fitted(tag)
    if not d:
        return None
    o = dict(strength=d, windows={}, points={})
    for w in WIN:
        b = cut(base, w)
        row = {90: b}
        for a in (45, 15):
            row[a] = cut(f"{tag}_{a}", w)
        o["windows"][w] = {a: x and dict(PH=x[0], PV=x[1], up=up(*x[:2]), se=x[2] if len(x) > 2 else None, err=rel(x[0], MEAS[a, 3][0]), err_if_refitted=b and rel(x[0] / b[0] * 67, MEAS[a, 3][0])) for a, x in row.items()}
    v = o["verdicts"] = {}
    p = o["windows"]["long"]
    if p[45] and p[15] and p[90]:
        ok = lambda x, k: all(abs(x[a][k]) <= 0.2 for a in (45, 15))
        v["B1 within 20 % at 45 and 15, long"] = ok(p, "err")
        v["B1 same, 125-175 mm, scaled"] = ok(o["windows"]["150"], "err_if_refitted")
        v["B2 direction minus measured, deg (limit 10)"] = {a: round(p[a]["up"] - up(*MEAS[a, 3]), 1) for a in (45, 15)}
        v["B3 beats the one-line law at both"] = all(abs(p[a]["err"]) < abs(rel(law(a, 3), MEAS[a, 3][0])) for a in (45, 15))
        v["B5 B1 in each window, scaled"] = {w: ok(x, "err_if_refitted") for w, x in o["windows"].items() if x[45] and x[15] and x[90]}
    for a in (15, 45):
        x = cut(f"{tag}_{a}_face40")
        if x:
            w = cut(f"{tag}_{a}_face40", "150")
            o.setdefault("paper's 40 mm cutter", {})[a] = dict(PH=x[0], err=rel(x[0], MEAS[a, 3][0]), up=up(*x[:2]), PH_150=w[0], err_150=rel(w[0], MEAS[a, 3][0]))
    if o["windows"]["200"][45] and o["windows"]["75"][45]:
        v["B6 steady: 45 deg force at 200 mm / 75 mm"] = o["windows"]["200"][45]["PH"] / o["windows"]["75"][45]["PH"]
    var = o["variation"] = {}
    for a in (45, 15, 90):
        for k in ("seed2", "short"):
            x = cut(f"{tag}_{a}_{k}") if tag == "M2" else None
            if x and p[a]:
                var[f"{a} {k}, long"] = rel(x[0], p[a]["PH"])
        for k in ("near", "seed2", "short", "E2", "mu0", "deep3", "fine", "fine_cell"):
            if tag == "M2" and k in ("seed2", "short"):
                continue
            r, whole = load(f"{tag}_{a}_{k}"), load(base if a == 90 else f"{tag}_{a}")
            q = whole if k == "near" or tag == "M2" else load(f"{tag}_{a}_near")
            if r and q and r.get("primary") and q.get("primary"):
                var[f"{a} {k}, 35-45 mm"] = rel(r["primary"][0], q["primary"][0])
    if var:
        v["B4 every variation within 15 %"] = max(abs(x) for k, x in var.items() if not k.startswith("90") and "cell" not in k and "mu0" not in k and "deep" not in k)
    return o


def rate():
    pts, rows = [(90, 5), (45, 1), (45, 3), (45, 5), (15, 3), (15, 5)], []
    for a, s in pts:
        x = cut(f"M1R_{a}" if s == 3 else f"M1R_{a}_v{s}")
        m = MEAS[a, s][0]
        rows.append(dict(edge=a, speed=s, measured=m, newton=x and x[0], newton_err=x and rel(x[0], m), newton_se=x and x[2], law=law(a, s), law_err=rel(law(a, s), m), spec_law_err=rel(law(a, s, 45e3), m)))
    o = dict(rows=rows)
    p1, p10 = load("rate_punch_v1"), load("rate_punch_v10")
    if p1 and p10:
        o["A3 punch at 10x speed / exact 10^0.47"] = p10["pressure_kPa"] / p1["pressure_kPa"] / 10**0.47
    if all(r["newton"] for r in rows):
        med = lambda k: float(np.median([abs(r[k]) for r in rows]))
        o.update(median_newton=med("newton_err"), median_law=med("law_err"), median_spec_law=med("spec_law_err"))
        n15, l15 = ([abs(r[k]) for r in rows if r["edge"] == 15] for k in ("newton_err", "law_err"))
        o["verdicts"] = {"C1 median within 20 %": med("newton_err") <= 0.2, "C2 both 15 deg points within 20 %": max(n15) <= 0.2,
                         "C3 worth its cost": med("newton_err") <= med("law_err") - 0.05 and all(a <= b for a, b in zip(n15, l15))}
    return o


def cell():
    """Addenda 8 and 9. Each cell has its own strength; the 45 and 15 deg forces are scaled so that the 90 deg run of the same cell is exactly 67."""
    o = {}
    for title, pre, lo in (("M1, 200 mm bed", "cell_base", 75), ("M1, 200 mm bed, 0.5 mm cell", "cell_fine", 75), ("M1R, 200 mm bed, 0.5 mm cell", "cellM1R_fine", 75), ("M2, 200 mm bed, 0.5 mm cell, mean over 25 to 100 mm because it comes in bursts", "cellM2_fine", 25),
                           ("M1, small block, 1 mm", "small_base", 50), ("M1, small block, 0.5 mm", "small_fine", 50), ("M1, small block, 1/3 mm", "small_third", 50)):
        m = {}
        for a in (90, 45, 15):
            r = next((x for x in (load(f"{pre}_{a}{t}") for t in ("_try2", "_try1", "")) if x and "error" not in x), None)
            if r:
                p = np.array([[x, h, v] for x, h, v in r["curve_mm_kPa"] if x > lo])
                m[a] = [float(p[:, 1].mean()), float(p[:, 2].mean())]
        if len(m) == 3:
            e = {a: rel(m[a][0] / m[90][0] * 67, MEAS[a, 3][0]) for a in (45, 15)}
            o[title] = dict(kPa={a: x[0] for a, x in m.items()}, factor={a: m[a][0] / m[90][0] for a in e}, err=e, within_20=all(abs(x) <= 0.2 for x in e.values()),
                            up_minus_measured={a: up(*m[a]) - up(*MEAS[a, 3]) for a in e}, strength=load_args(f"{pre}_45"))
    return o


def load_args(n):
    a = json.load(open(f"{R}{n}.json"))["args"]
    return a["ys"] or a["py"]


def trench(m, n=""):
    g = lambda k: (load(f"T_{m}_{k}{n}") or {}).get("segments")
    same, side, clear, fresh = g("shift0"), g("shift2"), g("shift12"), g("fresh6")
    if n == "_short":                      # only run for the first two; the others are taken from the base step
        side = side or (load(f"T_{m}_shift2") or {}).get("segments")
        clear, fresh = ((load(f"T_{m}_{k}") or {}).get("segments") for k in ("shift12", "fresh6"))
    if not all((same, side, clear, fresh)):
        return None
    a = lambda s, k: np.array(s[k])
    at = lambda s, d, k="vert": float(np.mean([x for x, z in zip(s[k], s["depth"]) if abs(z - d) <= 0.1]))
    P, A, L = same["press"], same["again"], same["lift"]
    peak = at(P, 3.95)
    work = lambda s: float(np.trapezoid(a(s, "vert"), a(s, "depth")))
    lo = lambda s, top: float(a(s, "vert")[a(s, "depth") <= top].max())
    gone = next((4 - d for d, f in zip(L["depth"], L["vert"]) if f < 0.1 * peak), None)
    every = np.concatenate([a(s, "vert") for t in (same, side, clear, fresh) for s in t.values()])
    r = dict(peak_N_per_mm=peak)
    r["D1 lowest force / peak"] = float(every.min() / peak), bool(every.min() >= -0.02 * peak)
    r["D2 mm of lift until 10 % is left"] = gone, bool(gone is not None and gone <= 0.5)
    r["D3 same place: most force before 75 % depth, then at old depth"] = (lo(A, 3.0) / peak, at(A, 3.95) / peak), bool(lo(A, 3.0) <= 0.1 * peak and at(A, 3.95) >= 0.8 * peak)
    r["note: force at exactly the old depth / peak there"] = A["vert"][-1] / P["vert"][-1], None
    r["note: moved 2 mm, depth of first contact, mm (rule 2.0)"] = next((d for d, f in zip(side["again"]["depth"], side["again"]["vert"]) if f > 0.02 * peak), None), None
    r["D4 work of pressing again / first"] = work(A) / work(P), bool(work(A) <= 0.1 * work(P))
    x = at(same["deeper"], 5.95) / at(fresh["press"], 5.95)
    r["D5 2 mm deeper / fresh"] = x, bool(abs(x - 1) <= 0.2)
    q = lambda s: abs(at(s, 3.95, "side")) / at(s, 3.95)
    v = at(side["again"], 3.95) / peak
    r["D6 moved 2 mm: side/vertical fresh, side/vertical moved, vertical moved/fresh"] = (q(P), q(side["again"]), v), bool(q(P) < 0.15 and q(side["again"]) > 0.5 and 0.35 <= v <= 0.75)
    x = at(clear["again"], 3.95) / peak
    r["D7 moved clear / fresh"] = x, bool(abs(x - 1) <= 0.2)
    return r


def main():
    s = dict(gate={os.path.basename(f)[5:-5]: {k: json.load(open(f))["result"].get(k) for k in ("slope", "ratio") if json.load(open(f))["result"].get(k)} for f in sorted(glob.glob(R + "gate_*_s?_*.json"))},
             law_err={a: rel(law(a, 3), MEAS[a, 3][0]) for a in (45, 15)}, **{m: material(m) for m in ("M1", "M2", "M1R")}, rate=rate(), cell=cell(),
             trench={m + n: trench(m, n) for m in ("M1", "M2") for n in ("", "_seed2", "_short")},
             failed=[os.path.basename(f) for f in glob.glob(R + "*.json") if isinstance(json.load(open(f)), dict) and "error" in json.load(open(f)).get("result", {})])
    json.dump(s, open(R + "summary.json", "w"), indent=1)
    print(json.dumps(s, indent=1, default=str))


if __name__ == "__main__":
    main()
