"""Which causes of a washing tail look alike from the boots?

    python -m edgehold.sim.skier.washout OUT.json [--core a] [--seeds 3] [--workers 5]    # runs
    python -m edgehold.sim.skier.washout --read OUT.json [MORE.json]                      # table, and which causes can be told apart

The default steep skier pivots on entry. Use --base carve to check for release after a clean entry on gentle ground.
Every fault is put on the same skier on the same slope, one number changed at a time (FAULTS in __init__.py). From each finished turn we take what
happened (tail slip) and what two boot sensors could in principle see (edge of both boots, turning of the boots, timing), all from the true motion, so
sensor errors come on top. This is our own model on core A: it can show that two causes give the same boot motion, not that real skiers do these things."""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

CASES = ("steep", "carve", "washout_edge", "washout_early", "washout_late", "washout_ahead", "washout_inside", "speed_only")
# These use ideal attitude and known turn boundaries. The half-turn edge
# means and extra_turn_deg below use snow load, unavailable to a boot.
SEEN = ("edge_peak_at", "inside_over_outside", "turn_s", "boot_turn_deg", "edge_jerk")
TRUE = ("slip_first_deg", "slip_second_deg", "slip_growth_deg", "slip_from", "slide_deg")


def features(m, turn):
    """One turn. Halves are halves of its duration; slip is the tail's angle to its own edge on the outside ski."""
    a, b = (m.t >= turn["t0"]) & (m.t < (turn["t0"] + turn["t1"]) / 2), (m.t >= (turn["t0"] + turn["t1"]) / 2) & (m.t < turn["t1"])
    w = a | b
    out = 1 if turn["dir"] == "left" else 0
    sp = np.linalg.norm(m.v, axis=2)
    slip = np.degrees(np.arctan2(m.slip[:, out], np.maximum(sp[:, out], 0.5)))
    N = np.maximum(np.einsum("tbi,tbi->tb", m.snow_force, m.n), 1.0)
    edge = np.abs(np.degrees(m.edge))
    yaw = np.abs(np.einsum("ti,ti->t", m.w[:, out], m.n[:, out]))
    mean = lambda x, k, b=out: float((x[k] * N[k, b]).sum() / N[k, b].sum())
    share = (m.t[w] - turn["t0"]) / (turn["t1"] - turn["t0"])
    gone = np.flatnonzero((slip[w] > 5) & (N[w, out] > 150))
    # turning beyond what edge and speed explain (#428): turn rate x cos(edge) stays level in a carve; its excess in the second half, in degrees
    q = yaw * np.cos(np.radians(edge[:, out]))
    q0 = np.median(q[a & (N[:, out] > 200)]) if (a & (N[:, out] > 200)).any() else np.nan
    extra = np.degrees(((yaw - q0 / np.cos(np.radians(edge[:, out])))[b]).sum() * m.t[1])
    rate = np.diff(m.edge[w, out]) / m.t[1]
    slide = np.convolve(np.degrees(np.abs(m.ski_attack[b, out])), np.ones(20) / 20, "valid")  # largest angle between outside ski and travel in the second half, over 50 ms
    return dict(slip_first_deg=mean(slip, a), slip_second_deg=mean(slip, b), slip_growth_deg=mean(slip, b) - mean(slip, a), slip_from=float(share[gone[0]]) if len(gone) else None,
                extra_turn_deg=float(extra), edge_first_deg=mean(edge[:, out], a), edge_second_deg=mean(edge[:, out], b), edge_peak_at=float(share[np.argmax(edge[w, out])]),
                inside_over_outside=float(edge[b, 1 - out].mean() / max(edge[b, out].mean(), 1)), turn_s=float(turn["t1"] - turn["t0"]), boot_turn_deg=float(np.degrees(yaw[w].sum() * m.t[1])), edge_jerk=float(np.degrees(rate.std())), slide_deg=float(slide.max()) if len(slide) else float("nan"), speed=mean(sp[:, out], w))


def tell_apart(rows, a, b, keys=SEEN):
    """How well do runs of cause a and cause b separate on what boots can see? Each run is the mean of its turns; every seed is held out once, the others give means and a
    pooled spread, and the held-out runs go to the nearer mean. Returns (share right, runs). 0.5 is a coin."""
    X, y, g = [], [], []
    for r in rows:
        if r["case"] in (a, b) and r["turns"]:
            X.append([np.mean([t[k] for t in r["turns"]]) for k in keys])
            y.append(r["case"] == b)
            g.append(r["seed"])
    X, y, g = np.array(X), np.array(y), np.array(g)
    if not len(y):
        return float("nan"), 0
    right = np.full(len(y), np.nan)
    for s in set(g):
        tr = g != s
        if min((y[tr]).sum(), (~y[tr]).sum()) < 2:
            continue
        A, B = X[tr & ~y], X[tr & y]
        S = np.cov(np.r_[A - A.mean(0), B - B.mean(0)].T) 
        S = 0.5 * S + 0.5 * np.diag(np.diag(S)) + 1e-9 * np.eye(len(keys))  # few runs: half of the way to no correlation
        w = np.linalg.solve(S, B.mean(0) - A.mean(0))
        right[~tr] = ((X[~tr] - (A.mean(0) + B.mean(0)) / 2) @ w > 0) == y[~tr]
    ok = np.isfinite(right)
    if not np.any(ok & y) or not np.any(ok & ~y):
        return float("nan"), 0
    return float(np.mean([right[ok & (y == c)].mean() for c in (False, True) if (ok & (y == c)).any()])), int(ok.sum())


def report(rows):
    out = ["| Cause | Strength | Slip 1st half | Slip 2nd half | Worst turn | Largest slide, median / worst | Edge 1st / 2nd | Peak at | Turn s | Speed | Turns | Falls |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    baseline = {r.get("base", "steep") for r in rows} or {"steep"}
    if len(baseline) != 1:
        raise ValueError("Compare runs from one baseline at a time")
    base = baseline.pop()
    kinds = sorted({(r["case"], r["strength"]) for r in rows}, key=lambda k: (CASES.index(k[0]), k[1]))
    for c, s in kinds:
        R = [r for r in rows if (r["case"], r["strength"]) == (c, s)]
        T = [t for r in R for t in r["turns"]]
        m = lambda k, f=np.mean: f([t[k] for t in T]) if T else float("nan")
        out.append(f"| {c} | {s} | {m('slip_first_deg'):.1f} | {m('slip_second_deg'):.1f} | {m('slip_second_deg', max) if T else 0:.1f} | {m('slide_deg', np.median):.0f} / {m('slide_deg', max) if T else 0:.0f} | {m('edge_first_deg'):.0f} / {m('edge_second_deg'):.0f} | "
                   f"{m('edge_peak_at'):.2f} | {m('turn_s'):.2f} | {m('speed'):.1f} | {len(T)} | {sum(bool(r['fall']) for r in R)} of {len(R)} |")
    out += ["", "Check the event before comparing causes. A first half within 2° of zero passes only the slip screen. A carve also needs the right radius. Late onset means the first sample above 5° with more than 150 N on the outside ski falls in the second half.",
            "", "| Case | Strength | Turns | First half within ±2° | Slip grew | First half within ±2° and late onset |",
            "|---|---|---|---|---|---|"]
    for c, strength in kinds:
        turns = [t for r in rows if (r["case"], r["strength"]) == (c, strength) for t in r["turns"]]
        low = [t for t in turns if abs(t["slip_first_deg"]) <= 2]
        late = sum(t["slip_from"] is not None and t["slip_from"] >= .5 for t in low)
        grew = sum(t["slip_growth_deg"] > 0 for t in turns)
        out.append(f"| {c} | {strength} | {len(turns)} | {len(low)} | {grew} | {late} |")
    out += ["", "Slip and edge means use simulated snow loads. Separation below uses only ideal attitudes and known turn boundaries. Each cell gives balanced accuracy (runs scored). A dash means insufficient runs in one or both classes."]

    def cell(group, left, right):
        score, count = tell_apart(group, left, right)
        return f"{score:.2f} ({count})" if count else "–"

    names = [c for c in CASES if any(r["case"] == c for r in rows)]
    for s in sorted({r["strength"] for r in rows if r["case"] != base}):
        R = [r for r in rows if r["strength"] == s or r["case"] == base]
        out += ["", f"Strength {s}: share of runs put with the right cause of two, with ideal boot attitudes", "", "| | " + " | ".join(names[1:]) + " |", "|---|" + "---|" * (len(names) - 1)]
        for i, a in enumerate(names[:-1]):
            out.append(f"| {a} | " + " | ".join("" if j <= i else cell(R, a, b) for j, b in enumerate(names[1:], 1)) + " |")
    return "\n".join(out)


def one(job):
    from . import simulate
    case, s, seed, core, T, base = job
    row = dict(case=case, strength=s, seed=seed, base=base)
    try:
        m = simulate(case, s, seed, core, duration=T, base=base)
    except RuntimeError as e:
        return row | dict(fall=str(e), turns=[])
    return row | dict(fall=m.meta["fall"], turns=[features(m, k) | dict(style=k["style"], slip_deg=k["slip_deg"]) for k in m.turns if not k["partial"]])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", nargs="+"), p.add_argument("--read", action="store_true")
    p.add_argument("--core", default="a"), p.add_argument("--seeds", type=int, default=3), p.add_argument("--workers", type=int, default=5), p.add_argument("--duration", type=float, default=14.0)
    p.add_argument("--base", choices=("steep", "carve"), default="steep")
    p.add_argument("--strengths", default="0.3,0.8")
    p.add_argument("--first-seed", type=int, default=0), p.add_argument("--cases")
    a = p.parse_args()
    if a.read:
        print(report([r for f in a.out for r in json.load(open(f))]))
        return
    cases = a.cases.split(",") if a.cases else (a.base, *CASES[2:])
    if set(cases) - {a.base, *CASES[2:]}:
        p.error("use the chosen baseline and its fault or speed cases only")
    S = [float(x) for x in a.strengths.split(",")]
    jobs = [(c, s, k, a.core, a.duration, a.base) for k in range(a.first_seed, a.first_seed + a.seeds) for c in cases for s in (S if c != a.base else [0.0])]
    rows = []
    with ProcessPoolExecutor(a.workers) as ex:
        for f in as_completed([ex.submit(one, j) for j in jobs]):
            rows.append(f.result())
            json.dump(rows, open(a.out[0], "w"))
            print(json.dumps(rows[-1]), flush=True)


if __name__ == "__main__":
    main()
