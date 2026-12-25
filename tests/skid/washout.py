"""How small a washing tail do the boots see? Drawn carves whose tails swing out in the second half, through the Band 10 sensor model with real vibration added.
Two signals: growth of slip from the fit in skid.py (A), and turning beyond what the edge explains, b1-metrics' idea #428 (B).   uv run python tests/skid/washout.py OUT.jsonl [seeds] [procs]"""
import json
import sys
import warnings
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
warnings.filterwarnings("ignore")
SIZES = (0, 5, 10, 15, 25)


def extra_turning(att, T):
    """B, degrees: mean over the second half of the turning since mid-turn that is not v / (sidecut cos(edge)), with v / sidecut taken from the second quarter of the same turn."""
    k = (att.t >= T.t0) & (att.t <= T.t1) & np.isfinite(att.tilt) & np.isfinite(att.heading)
    if k.sum() < 10:
        return np.nan
    t, th = att.t[k], np.abs(att.tilt[k])
    w = np.gradient(att.heading[k], t) * (1 if T.dir == "left" else -1)
    u = (t - T.t0) / (T.t1 - T.t0)
    q0 = np.median((w * np.cos(th))[(u > 0.25) & (u < 0.5)])
    late = u > 0.5
    more = np.cumsum((w - q0 / np.cos(th))[late] * np.gradient(t)[late])
    return float(np.degrees(more[u[late] < 0.9].mean()))


def one(a):
    size, seed, grade, red, style = a
    from edgehold.analysis.attitude import attitude
    from edgehold.analysis.skid import skid
    from edgehold.analysis.types import TurnSeg
    from edgehold.sim.render import render
    from signals import clocks
    from sources import draw, truth
    m = draw(style, np.random.default_rng([seed, 7]), wash=size)
    r = render(m, grade, seed=seed, red=red, chatter=0.5, lowpass=False)
    rng = np.random.default_rng(seed)
    T = [TurnSeg(x["t0"] + rng.normal(0, .05), x["t1"] + rng.normal(0, .05), x["dir"], 0.9) for x in r.motion.turns]
    c = clocks(r.recording)
    A = attitude(r.recording, c)
    out = []
    for x, t, s in zip(r.motion.turns, T, skid(r.recording, c, A, T)):
        o, i = ("right", "left") if t.dir == "left" else ("left", "right")
        out.append(dict(size=size, seed=seed, grade=grade, red=red, style=style, truth=truth(r.motion, x)["growth"], A=s.signals.get("slip_growth_outside_deg", np.nan),
                        A_in=s.signals.get("slip_growth_inside_deg", np.nan), A_sd=s.signals.get("slip_growth_outside_sd_deg", np.nan), B=extra_turning(A[o], t), B_in=extra_turning(A[i], t), slip=s.signals.get("slip_deg", np.nan)))
    return out


def report(rows):
    from labelled import auc
    for style in ("carve", "mixed"):
        for grade, red in sorted({(r["grade"], r["red"]) for r in rows}):
            print(f"\n{style}, {grade}{' + Red' if red else ''}   (swing at its largest | true growth | signal, median and spread over turns | AUC one turn | AUC mean of a run of 6 turns)")
            for name in ("A", "B", "A2", "B2"):  # 2 = mean of both boots
                f = lambda r: (r[name[0]] + r[name[0] + "_in"]) / 2 if name[1:] else r[name]
                S = [r for r in rows if (r["style"], r["grade"], r["red"]) == (style, grade, red)]
                run = lambda z: np.array([np.nanmean([f(r) for r in S if r["size"] == z and r["seed"] == k]) for k in sorted({r["seed"] for r in S})])
                v = lambda z: np.array([f(r) for r in S if r["size"] == z], float)
                print(f"  {name:3s}" + " | ".join(f"{z:2d}: {np.median([r['truth'] for r in S if r['size'] == z]):4.1f} -> {np.nanmedian(v(z)):5.1f} +-{np.nanstd(v(z)):4.1f} AUC {auc(v(0), v(z)):.2f} {auc(run(0), run(z)):.2f}" for z in SIZES))


if __name__ == "__main__":
    out, seeds, procs = sys.argv[1], int((sys.argv[2:] or [12])[0]), int((sys.argv[3:] or [5])[0])
    J = [(z, k, g, red, st) for st in ("carve", "mixed") for k in range(seeds) for z in SIZES for g, red in (("band", False), ("band", True), ("band50", True))]
    rows = []
    with Pool(procs) as p, open(out, "w") as fh:
        for x in p.imap_unordered(one, J):
            rows += x
            fh.writelines(json.dumps(y, default=float) + "\n" for y in x)
    report(rows)
