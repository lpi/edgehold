"""Runs the snow cases of LIMITS.md in order, skipping runs already on disk. One call is one turn on the shared GPU: it starts no new run after 12 minutes.

  while ! heavy --gpu newton/.venv/bin/python -W ignore newton/suite.py gate m2 m1 rate trench vary; do :; done      (from the worktree root)
Exit code 0: all done. 3: the turn is over, call again. Numerical settings come from results/settings.json, written once the gate has passed."""
import json, os, sys, time

from mpm import run

T0, TURN = time.time(), 720
R = "newton/results/"
ST = json.load(open(R + "settings.json"))
BASE, FINE, SHORT = ST["base"], {**ST["base"], **ST["fine"]}, {**ST["base"], **ST["short"]}
CUT = dict(test="cut", travel=177.0, toolmu=0.1)
M2 = dict(mu=0.5, tyr=0.2, ys=0.0, hard=5.0, dil=1.0, Jp0=0.975)


def one(name, **kw):
    f = f"{R}{name}.json"
    if not os.path.exists(f):
        if time.time() - T0 > TURN:
            sys.exit(3)
        try:
            run(**kw, out=f)
        except Exception as e:
            json.dump(dict(args=kw, result=dict(error=repr(e)[-600:])), open(f, "w"))
    r = json.load(open(f))["result"]
    show = {k: r.get(k) for k in ("slope", "ratio", "PH_kPa", "PV_kPa", "error", "step_ms", "wall_s", "gpu_MiB") if r.get(k) is not None}
    w = r.get("windows") or {}
    print(name, show, {k: [round(x) for x in v] for k, v in w.items() if v and k in ("45", "75", "150", "200")}, flush=True)
    return r


def at(r):
    """Mean over 25 to 175 mm, from the stored curve so that runs made before this window was added count too."""
    c = [p for s, p, _ in r["curve_mm_kPa"] if 25 < s <= 175]
    return [sum(c) / len(c)]


def fit(tag, key, start, target=67.0, tol=2.0, **fixed):
    """One strength from the 90 deg edge at 3 m/s, mean over 25-175 mm."""
    f = f"{R}{tag}_strength.json"
    if os.path.exists(f):
        return json.load(open(f))["value"]
    s, seen = start, []
    for i in range(1, 11):
        r = one(f"{tag}_fit{i}", **BASE, **CUT, **fixed, angle=90, speed=3, **{key: round(s, 6)})
        P, s = at(r)[0], json.load(open(f"{R}{tag}_fit{i}.json"))["args"][key]      # the strength actually run
        seen.append([s, P])
        if abs(P - target) <= tol:
            break
        if len(seen) > 1 and seen[-1][1] != seen[-2][1]:   # secant on logs, limited
            from math import exp, log
            x, y = [log(a) for a, _ in seen], [log(p) for _, p in seen]                 # straight line through all runs so far, on logs
            mx, my = sum(x) / len(x), sum(y) / len(y)
            g = min(max(sum((a - mx) * (b - my) for a, b in zip(x, y)) / max(sum((a - mx) ** 2 for a in x), 1e-9), 0.2), 1.5)
            s = exp(mx + (log(target) - my) / g)
        else:
            s *= target / P
    best = min(seen, key=lambda x: abs(x[1] - target))
    json.dump(dict(value=best[0], key=key, tried=seen, ok=abs(best[1] - target) <= tol), open(f, "w"))
    return best[0]


def gate():
    for n, s in (("base", BASE), ("fine", FINE), ("short", SHORT)):
        for seed in ((1, 2) if n == "base" else (1,)):
            kw = {**s, "seed": seed}
            one(f"gate_{n}_s{seed}_column", **kw, test="column")
            one(f"gate_{n}_s{seed}_punch", **kw, test="punch", width=16, depth=2, speed=0.1, ys=18000)


def cuts(tag, key, start, **fixed):
    """The cases the verdicts need: fit at 90 deg, then predict."""
    s = {key: fit(tag, key, start, **fixed), **fixed}
    for a in (45, 15):
        one(f"{tag}_{a}", **BASE, **{**CUT, "travel": 207.0 if a == 45 else 177.0}, **s, angle=a, speed=3, frames=1)
    return s


def strength(tag):
    d = json.load(open(f"{R}{tag}_strength.json"))
    return {d["key"]: d["value"], **FIXED[tag]}


FIXED = dict(M1={}, M2=M2, M1R=dict(rate_n=0.47))


def m1():
    cuts("M1", "ys", 18000)


def m2():
    cuts("M2", "py", 1.5e6, **M2)


def rate():
    one("rate_punch_v1", **BASE, test="punch", width=16, depth=2, speed=0.05, ys=60000, rate_n=0.47)
    one("rate_punch_v10", **BASE, test="punch", width=16, depth=2, speed=0.5, ys=60000, rate_n=0.47)
    s = cuts("M1R", "ys", 15000, rate_n=0.47)
    for a, v in ((45, 5), (45, 1), (15, 5), (90, 5)):
        one(f"M1R_{a}_v{v}", **BASE, **CUT, **s, angle=a, speed=v)


def face():
    """The paper's cutters are 40 mm deep along the travel (its Fig. 7), so the sloping face is 40 / cos(edge) long. The main runs use a ski's 62 mm."""
    for tag, angles in (("M1", (15, 45)), ("M2", (15,)), ("M1R", (15,))):
        for a in angles:
            one(f"{tag}_{a}_face40", **BASE, **CUT, **strength(tag), angle=a, speed=3, face=41.4 if a == 15 else 56.6, frames=1)


def vary():
    """Seed, step, cell and a few settings. The cohesive snows cut steadily, so 47 mm of cutting and the 35 to 45 mm window are enough, compared with the same window of
    the base run. Newton's own snow comes off in chunks, so its seeds and step need the whole cut; its fine cell is only affordable over 47 mm."""
    near = {**CUT, "travel": 47.0, "length": 120.0}
    s, r = strength("M1"), strength("M1R")
    for a in (45, 15):
        one(f"M1_{a}_near", **BASE, **near, **s, angle=a, speed=3)                 # the base run on the short bed: what the others are compared with
        one(f"M1R_{a}_near", **BASE, **near, **r, angle=a, speed=3)
        for tag, m in (("M1", s), ("M1R", r)):
            one(f"{tag}_{a}_seed2", **{**BASE, "seed": 2}, **near, **m, angle=a, speed=3)
            one(f"{tag}_{a}_short", **SHORT, **near, **m, angle=a, speed=3)
    one("M1_45_E2", **{**BASE, "E": 2 * BASE["E"]}, **near, **s, angle=45, speed=3)
    one("M1_45_mu0", **BASE, **{**near, "toolmu": 0.0}, **s, angle=45, speed=3)
    one("M1_45_deep3", **BASE, **near, **s, angle=45, speed=3, depth=3)
    for a in (45, 15, 90):
        one(f"M1_{a}_fine", **FINE, **near, **s, angle=a, speed=3)
    one("M1_90_near", **BASE, **near, **s, angle=90, speed=3)
    one("M1R_90_near", **BASE, **near, **r, angle=90, speed=3)
    for a in (90, 45):
        if a == 45:
            one(f"M1R_{a}_fine", **FINE, **near, **r, angle=a, speed=3)
        one(f"M1R_{a}_fine_cell", **FINE, **near, **r, angle=a, speed=3, rate_cell=True)


def late(r, lo=75):
    p = [p for x, p, _ in r["curve_mm_kPa"] if x > lo]
    return sum(p) / len(p)


FACE = {45: dict(face=56.6), 15: dict(face=41.4)}      # the paper's cutters, 40 mm deep


def cell():
    """Addendum 8: does the verdict on cohesive snow depend on the cell? Each cell has its own strength, fitted at 90 deg."""
    bed = {**CUT, "travel": 100.0, "length": 200.0}
    for name, b, k in (("base", BASE, strength("M1")["ys"]), ("fine", FINE, 16300.0)):
        one(f"cell_{name}_90_try1", **b, **bed, ys=k, angle=90, speed=3)
        for a in (45, 15):
            one(f"cell_{name}_{a}", **b, **bed, ys=k, angle=a, speed=3, **FACE[a])


THIRD = {**BASE, "dx": 1 / 3, "dt": 1 / 60, "slice": 4 / 3}


def third():
    """Addendum 9: three cells on one smaller block."""
    one("gate_third_s1_column", **{**THIRD, "seed": 1}, test="column")
    one("gate_third_s1_punch", **{**THIRD, "seed": 1, "height": 20.0}, test="punch", width=8, depth=1, length=60.0, speed=0.1, ys=18000)
    small = {**CUT, "travel": 75.0, "length": 150.0}
    for name, b, k in (("base", BASE, 11355.3), ("fine", FINE, 16300.0), ("third", THIRD, 19000.0)):
        for a in (90, 45, 15):
            one(f"small_{name}_{a}", **{**b, "height": 20.0}, **small, ys=k, angle=a, speed=3, **FACE.get(a, {}))


def others():
    """Addendum 9: the other two snows with 0.5 mm cells. The strength is corrected once from the 90 deg run."""
    bed = {**CUT, "travel": 100.0, "length": 200.0}
    for tag in ("M1R", "M2"):
        m = strength(tag)
        key = "ys" if tag == "M1R" else "py"
        P = late(one(f"cell{tag}_fine_90_try1", **FINE, **bed, **m, angle=90, speed=3))
        if abs(P / 67 - 1) > 0.05:
            m[key] = round(m[key] * 67 / P, 1)
            one(f"cell{tag}_fine_90_try2", **FINE, **bed, **m, angle=90, speed=3)
        for a in (45, 15):
            one(f"cell{tag}_fine_{a}", **FINE, **bed, **m, angle=a, speed=3, **FACE[a])


def vary2():
    m = strength("M2")
    for a in (45, 15):
        one(f"M2_{a}_seed2", **{**BASE, "seed": 2}, **CUT, **m, angle=a, speed=3)
    one("M2_90_seed2", **{**BASE, "seed": 2}, **CUT, **m, angle=90, speed=3)
    one("M2_45_short", **SHORT, **CUT, **m, angle=45, speed=3)
    for a in (45,):
        one(f"M2_{a}_fine", **FINE, **{**CUT, "travel": 47.0, "length": 120.0}, **m, angle=a, speed=3)


def trench():
    mats = {m: strength(m) for m in ("M1", "M2") if os.path.exists(f"{R}{m}_strength.json")}
    T = dict(test="trench", angle=45, depth=4, speed=0.2)
    for m, s in mats.items():
        for n, b in (("", BASE), ("_seed2", {**BASE, "seed": 2}), ("_short", SHORT)):
            for sh in (0, 2) if n == "_short" and m == "M1" else (0,) if n == "_short" else (0, 2, 12):
                one(f"T_{m}_shift{sh}{n}", **b, **T, **s, shift=sh, deeper=2 if sh == 0 else 0)
            if n != "_short":
                one(f"T_{m}_fresh6{n}", **b, **{**T, "depth": 6}, **s, shift=None)


if __name__ == "__main__":
    for x in sys.argv[1:]:
        globals()[x]()
