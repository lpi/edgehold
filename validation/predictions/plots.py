"""Figures for docs/streams/b1-val-snow.md and b2-val-snow.md. python validation/predictions/plots.py plate | grooves DATE"""
import csv
import math
import pathlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
INK, SOFT, LINE = "#191919", "#666666", ("#257de0", "#f47230", "#00b894")
plt.rcParams.update({"font.size": 9, "axes.edgecolor": "#cccccc", "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": "#eeeeee", "axes.axisbelow": True, "text.color": INK})


def plate():
    from edgehold.validate.rungs import r2_snow as r

    s, a, D, F = r.plate_runs("68")
    show = {"min(H z, 0.40 MPa), as the cores": "ceiling 0.40 MPa, as the simulator", "min(H z, S)": "ceiling fitted", "H z, no plateau": "no ceiling"}
    fit = {n: r.fit_plate(n, a, D, F) for n in show}
    fig, ax = plt.subplots(2, 3, figsize=(9.5, 5.6), sharex=True, sharey=True, layout="constrained")
    for x, q in zip(np.unique(a), ax.flat):
        for run in dict.fromkeys(s[a == x]):
            k = s == run
            q.plot(1e3 * D[k], F[k] / 1e3, "o", ms=4, color="#9a9a9a", mec="white", mew=0.5, label="measured" if run == dict.fromkeys(s[a == x]).__iter__().__next__() else None)
        d = np.linspace(1e-4, D[a == x].max() * 1.05, 80)
        for c, (n, label) in zip(LINE, show.items()):
            H, S, _ = fit[n]
            q.plot(1e3 * d, r.plate_force(r.FORMS[n], np.full(80, x), d, H, S) / 1e3, color=c, lw=2, label=label if n != "min(H z, S)" else f"ceiling fitted: {S/1e6:.1f} MPa")
        q.set_title(f"{math.degrees(x):.0f}° edge", loc="left", fontsize=10)
        q.set_ylim(0, 3)
    fig.supxlabel("depth of the edge, mm", color=SOFT, fontsize=9)
    fig.supylabel("force along the base normal, kN (plate 0.10 m long)", color=SOFT, fontsize=9)
    fig.legend(*ax[0, 0].get_legend_handles_labels(), loc="outside upper center", ncols=4, frameon=False, title="Hard racing piste, Federolf 2005: the pressure under a ski base has a ceiling, but a higher one than ours")
    fig.savefig(HERE / "plate_evidence.png", dpi=130)


def grooves(date):
    files = [c for c in "ab" if (HERE / f"grooves_{c}_{date}.csv").exists()]
    snows, names = ("race", "recreational", "spring"), {"plateau": "ceiling as in the simulator", "filed": "ceiling from plate tests", "none": "no ceiling"}
    fig, ax = plt.subplots(len(files), 3, figsize=(9.5, 3.4 * len(files) + 0.6), squeeze=False, sharex=True, layout="constrained")
    for i, c in enumerate(files):
        rows = list(csv.DictReader(l for l in open(HERE / f"grooves_{c}_{date}.csv") if l[0] != "#"))
        for j, s in enumerate(snows):
            for col, (r, label), dx in zip(LINE, names.items(), (-0.8, 0, 0.8)):
                g = [x for x in rows if x["snow"] == s and x["reading"] == r and x["load_N"] == "900" and x["depth_mm"]]
                e, m, lo, hi = np.array([[float(x[k]) for k in ("edge_deg", "depth_mm", "low_mm", "high_mm")] for x in g]).T
                ax[i, j].errorbar(e + dx, m, (m - lo, hi - m), color=col, lw=2, marker="o", ms=5, elinewidth=1, label=label)
            ax[i, j].set_title(f"{s}, core {c.upper()}", loc="left", fontsize=10)
            ax[i, j].set_ylim(0)
    fig.supxlabel("edge angle, degrees", color=SOFT, fontsize=9)
    fig.supylabel("groove depth under the boot, mm", color=SOFT, fontsize=9)
    fig.legend(*ax[0, 0].get_legend_handles_labels(), loc="outside upper center", ncols=3, frameon=False, title="Predicted depth of a carved groove, 900 N on one ski. Bars: snow and stiffness halved or doubled")
    fig.savefig(HERE / f"grooves_{date}.png", dpi=130)


if __name__ == "__main__":
    {"plate": plate, "grooves": grooves}[sys.argv[1]](*sys.argv[2:])
