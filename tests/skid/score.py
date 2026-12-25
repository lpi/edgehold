"""Score of cross.py output.   uv run python tests/skid/score.py FILE.jsonl"""
import collections
import json
import sys

import numpy as np

from labelled import auc

g = lambda T, k: np.array([x.get(k, np.nan) for x in T], float)


def main(path):
    R = [json.loads(x) for x in open(path)]
    bad = [r for r in R if "error" in r]
    print(len(R), "runs,", len(bad), "crashed", bad[0]["error"] if bad else "")
    R = [r for r in R if "error" not in r]
    for src in ("drawn", "edited"):
        for grade, red in sorted({(r["grade"], r["red"]) for r in R}):
            S = [r for r in R if (r["source"], r["grade"], r["red"]) == (src, grade, red)]
            if not S:
                continue
            T = [dict(t, tr=t["truth"]["slip"], toe=t["truth"]["toe"], case=r["case"]) for r in S for t in r["turns"]]
            P = [t for t in T if t["style"] != "wedge"]
            e, sd = g(P, "slip_deg") - g(P, "tr"), g(P, "slip_sd_deg")
            ok = np.isfinite(e)
            z = e[ok] / sd[ok]
            print(f"\n{src} {grade}{' + Red' if red else ''}: {len(S)} runs, {len(T)} turns")
            print(f"  slip error per turn, parallel turns: mean {e[ok].mean():+.1f}, median size {np.median(abs(e[ok])):.1f}, 90 % {np.percentile(abs(e[ok]), 90):.1f} deg, claimed sd {np.median(sd[ok]):.1f}, |z|>2 {np.mean(abs(z) > 2):.0%}, no value {1 - ok.mean():.0%};"
                  f" correlation with truth {np.corrcoef(g(P, 'slip_deg')[ok], g(P, 'tr')[ok])[0, 1]:.2f}, slope {np.polyfit(g(P, 'tr')[ok], g(P, 'slip_deg')[ok], 1)[0]:.2f}")
            rs = [(np.mean([t["truth"]["slip"] for t in r["turns"]]), r["run"]["slip_deg"]) for r in S if r["run"].get("slip_deg") is not None and "wedge" not in r["case"]]
            d = np.array([b - a for a, b in rs], float)
            print(f"  slip error per run: mean {np.nanmean(d):+.1f}, median size {np.nanmedian(abs(d)):.1f}, 90 % {np.nanpercentile(abs(d), 90):.1f} deg over {len(d)} runs")
            c = collections.Counter((t["style"], t["cls"]) for t in T)
            for st in ("carve", "mixed", "skid", "wedge"):
                n = sum(v for (a, _), v in c.items() if a == st)
                if n:
                    print(f"  {st:6s} n {n:4d}: " + ", ".join(f"{k} {c[st, k] / n:.0%}" for k in ("carved", "mixed", "skidded", "wedge", "unknown")))
            a = [t for t in T if t["style"] == "wedge"]
            if a:
                print(f"  angle between the skis: wedge true {np.median(g(a, 'toe')):.0f}, read {np.nanmedian(g(a, 'toe_in_deg')):.0f}; parallel read {np.nanmedian(g(P, 'toe_in_deg')):.0f} +- {np.nanstd(g(P, 'toe_in_deg')):.0f}; AUC {auc(g(P, 'toe_in_deg'), g(a, 'toe_in_deg')):.2f}; closing AUC stem {auc(g([t for t in T if t['case'] == 'healthy'], 'toe_closing_deg'), g([t for t in T if t['case'] == 'stem'], 'toe_closing_deg')):.2f}")
            by = {r["id"]: r for r in S}
            for case in ("speed_only", "brake_on_purpose"):
                f, pairs = collections.Counter(), []
                move = []
                for r in S:
                    h = by.get(r["healthy"])
                    if r["case"] != case or h is None:
                        continue
                    f[h["run"]["cls"], r["run"]["cls"]] += 1
                    pairs += [(a["cls"], b["cls"]) for a, b in zip(h["turns"], r["turns"])]
                    if None not in (h["run"].get("slip_deg"), r["run"].get("slip_deg")):
                        move.append((r["run"]["slip_deg"] - h["run"]["slip_deg"], np.mean([t["truth"]["slip"] for t in r["turns"]]) - np.mean([t["truth"]["slip"] for t in h["turns"]])))
                m = np.array(move)
                if len(m) and case == "speed_only":
                    sw, un = (np.mean([k(*x) for x in pairs]) for k in (lambda a, b: a != b and "unknown" not in (a, b), lambda a, b: a != b))
                    print(f"  speed_only, turn by turn ({len(pairs)}): another class {sw:.1%}; moved to or from unknown {un - sw:.0%}")
                if len(m):
                    print(f"  {case}: healthy -> changed class of run {dict(f)}; slip moves by {np.median(m[:, 0]):+.1f} (true {np.median(m[:, 1]):+.1f})")


if __name__ == "__main__":
    main(sys.argv[1])
