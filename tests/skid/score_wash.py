"""Washing tails from the library: turn by turn against the healthy partner run (same skier, same draws).   uv run python tests/skid/score_wash.py FILE.jsonl"""
import json
import sys

import numpy as np

from labelled import auc


def main(path):
    R = [json.loads(x) for x in open(path)]
    print(len(R), "runs, crashed", sum("error" in r for r in R))
    R = [r for r in R if "error" not in r]
    by = {(r["id"], r["grade"], r["red"]): r for r in R}
    A = lambda t: t.get("slip_growth_outside_deg", np.nan)
    B = lambda t: t["extra"]
    print("source, cause | washed turns, true growth of slip over the partner | rise of A, B | one turn, washed against every healthy turn: AUC A, B | same turns of the partner, A, B | runs: AUC of the mean over washed turns A, B")
    for src in ("drawn", "edited"):
        H = [t for r in R if r["source"] == src and r["case"] == "healthy" for t in r["turns"]]
        for case in ("washout_edge", "washout_early", "washout_late", "washout_load", "washout_ice"):
            for strength in (0.5, 1.0):
                P = []
                for r in R:
                    h = by.get((r["healthy"], r["grade"], r["red"]))
                    if (r["source"], r["case"], r["strength"]) == (src, case, strength) and h and len(h["turns"]) == len(r["turns"]):
                        P.append([(a, b) for a, b in zip(h["turns"], r["turns"]) if b["fault"]])
                Q = [q for p in P for q in p]
                if not Q:
                    continue
                g = lambda f, i: np.array([f(q[i]) for q in Q], float)
                true = np.median([b["truth"]["growth"] - a["truth"]["growth"] for a, b in Q])
                h = lambda f: np.array([f(t) for t in H], float)
                m = lambda f, i: np.array([np.nanmean([f(q[i]) for q in p]) for p in P if p])
                print(f"{src:6s} {case[8:]:5s} {strength} | {len(Q):3d} turns {true:+5.1f} | {np.nanmedian(g(A, 1) - g(A, 0)):+5.1f} {np.nanmedian(g(B, 1) - g(B, 0)):+5.1f} | {auc(h(A), g(A, 1)):.2f} {auc(h(B), g(B, 1)):.2f} | {auc(g(A, 0), g(A, 1)):.2f} {auc(g(B, 0), g(B, 1)):.2f} | {auc(m(A, 0), m(A, 1)):.2f} {auc(m(B, 0), m(B, 1)):.2f}")
        t, a, b = (np.array(v, float) for v in zip(*[(x["truth"]["growth"], A(x), B(x)) for x in H]))
        c = lambda v: np.corrcoef(t[np.isfinite(v)], v[np.isfinite(v)])[0, 1]
        print(f"{src} healthy turns: A {np.nanmedian(a):+.1f} +- {np.nanstd(a):.1f}, B {np.nanmedian(b):+.1f} +- {np.nanstd(b):.1f}, true {np.median(t):+.1f} +- {t.std():.1f}; follows the truth with r {c(a):+.2f} (A) {c(b):+.2f} (B)")


if __name__ == "__main__":
    main(sys.argv[1])
