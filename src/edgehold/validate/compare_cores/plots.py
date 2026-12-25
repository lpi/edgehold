"""Figures of docs/streams/b1-core-compare: python -m edgehold.validate.compare_cores.plots ab|grid|rank ... Light surface, one idea per figure."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

INK, SOFT, GRID = "#191919", "#666666", "#e4e4e4"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"


def frame(w, h, **k):
    plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": INK, "axes.edgecolor": GRID})
    fig, ax = plt.subplots(figsize=(w, h), layout="constrained", **k)
    for a in np.ravel(ax):
        a.spines[["top", "right"]].set_visible(False)
        a.grid(axis="x", color=GRID, lw=0.6)
        a.set_axisbelow(True)
    return fig, ax


def ab_figure(path, names, columns, limit, title):
    """columns: label -> (colour, list of differences in %, None where not scored). One row per case, one dot per comparison."""
    fig, ax = frame(8.5, 0.24 * len(names) + 1.4)
    y = np.arange(len(names))[::-1]
    for k, (lab, (c, v)) in enumerate(columns.items()):
        x = np.array([np.nan if u is None else max(u, 0.01) for u in v], float)
        ax.scatter(x, y + 0.18 * (k - (len(columns) - 1) / 2), s=34, color=c, edgecolor="white", linewidth=1, label=lab, zorder=3)
    ax.axvline(limit, color=INK, lw=1)
    ax.text(limit, len(names) - 0.3, f" limit {limit:g} %", va="bottom", color=INK)
    ax.set_xscale("log")
    ax.set_yticks(y, names)
    ax.set_xlabel("difference, % (logarithmic; 0.01 stands for less)")
    ax.set_title(title, loc="left", color=INK, pad=16)
    ax.set_ylim(-0.8, len(names) + 0.4)
    fig.legend(*ax.get_legend_handles_labels(), loc="outside lower right", ncols=3, frameon=False)
    fig.savefig(path, dpi=130)
    plt.close(fig)


def grid_figure(path, spacing_mm, series, title):
    """series: label -> (colour, depths in mm at each spacing)."""
    fig, ax = frame(6.5, 3.6)
    ax.grid(axis="y", color=GRID, lw=0.6)
    for lab, (c, d) in series.items():
        d = np.array([np.nan if v is None else v for v in d], float)
        ax.plot(spacing_mm, d, "-o", color=c, lw=2, ms=7, mec="white")
        k = np.flatnonzero(np.isfinite(d))[-1]
        ax.annotate(lab, (spacing_mm[k], d[k]), xytext=(8, 0), textcoords="offset points", va="center")
    ax.set_xscale("log")
    ax.invert_xaxis()
    ax.set_xticks(spacing_mm, [f"{s:g}" for s in spacing_mm])
    ax.minorticks_off()
    ax.set_xlim(right=min(spacing_mm) / 2.6)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("spacing of the snow strips along the ski, mm (finer to the right)")
    ax.set_ylabel("depth under the boot, mm")
    ax.set_title(title, loc="left", color=INK)
    fig.savefig(path, dpi=130)
    plt.close(fig)


def rank_figure(path, panels, title):
    """panels: result -> list of (input, smallest change, largest change, unit). Bars from the lowest to the highest value found over the range."""
    fig, axs = frame(13.5, 5.2, ncols=len(panels))
    for ax, (name, rows) in zip(np.ravel(axs), panels.items()):
        y = np.arange(len(rows))[::-1]
        for yy, (lab, lo, hi, mine) in zip(y, rows):
            ax.barh(yy, hi - lo, left=lo, height=0.6, color=ORANGE if mine else BLUE)
        ax.axvline(0, color=INK, lw=0.8)
        ax.set_yticks(y, [r[0] for r in rows])
        ax.set_title(name, loc="left", color=INK, fontsize=9.5)
        lo, hi = min(r[1] for r in rows), max(r[2] for r in rows)
        ax.set_xlim(lo - 0.08 * (hi - lo), hi + 0.08 * (hi - lo))
    fig.suptitle(title, x=0.01, ha="left")
    hs = [plt.Rectangle((0, 0), 1, 1, color=c) for c in (BLUE, ORANGE)]
    fig.legend(hs, ["snow, ski and law (SPEC 4.6 ranges)", "what the skier does, for scale"], loc="outside lower left", ncols=2, frameon=False)
    fig.savefig(path, dpi=130)
    plt.close(fig)


def rows(path):
    import csv
    return list(csv.DictReader(open(path)))


def num(v):
    return float(v) if v not in ("", "-", "None", None) else None


INPUTS = {"H": ("H, N/mm3", 0), "S0": ("S0, MPa", 0), "plateau off": ("plateau off", 0), "S90": ("S90", 0), "speed exponent": ("speed exponent", 0), "force tilt ±3 deg": ("force tilt table", 0),
          "tilt = friction only": ("tilt = friction only", 0), "join sum / scale": ("join", 0), "Ku": ("Ku, MPa/mm", 0), "glide friction mu": ("mu", 0), "EI x0.5 to 2": ("EI (GJ fixed)", 0), "GJ x0.5 to 2": ("GJ", 0),
          "camber 0 to 12 mm": ("camber, mm (mine)", 0), "sidecut 13 to 17 m": ("sidecut, m (mine)", 0), "edge ±4 deg": ("edge (mine)", 1), "attack ±4 deg": ("attack (mine)", 1), "load ±20 %": ("load (mine)", 1),
          "speed ±20 %": ("speed (mine)", 1), "fore-aft ±5 cm": ("fore-aft, cm (mine)", 1)}


def main(folder):
    """Draw all figures from the tables beside them."""
    r = rows(folder / "first_comparison.csv")
    rel = lambda a, b: None if a is None or b is None else 100 * abs(a - b) / min(abs(a), abs(b))
    d = lambda q, x, y: [rel(num(v[f"{x}_{q}"]), num(v[f"{y}_{q}"])) for v in r]
    names = [v["case"].replace(" cop +0.00", "") for v in r]
    ab_figure(folder / "first_depth.png", names, {"core A against core B": (ORANGE, d("depth_mm", "A", "B")), "core A against reference": (BLUE, d("depth_mm", "A", "ref")),
                                                  "core B against reference": (AQUA, d("depth_mm", "B", "ref"))}, 3, "First comparison: depth under the boot. Skids agree, light carves do not")
    g = rows(folder / "grid.csv")
    cols = [c for c in g[0] if c != "case"]
    colour = dict(zip([v["case"] for v in g], (BLUE, ORANGE, AQUA, "#6a4ce2")))
    grid_figure(folder / "grid.png", [float(c) for c in cols], {v["case"]: (colour[v["case"]], [num(v[c]) for c in cols]) for v in g}, "Light carves need fine snow strips; heavy ones do not (reference)")
    s = [v for v in rows(folder / "sensitivity.csv") if v["snow"] == "recreational"]
    panels = {}
    for title, col, n in (("braking in a skid, %", "skid braking", 8), ("grip, degrees of lean", "grip angle", 8), ("radius of a carve, %", "radius", 8), ("depth under boot, %", "depth", 8)):
        out = []
        for lab, (key, mine) in INPUTS.items():
            v = [num(x[col]) for x in s if x["input"] == key]
            v = [x for x in v if x is not None] + [0.0]
            out.append((lab, min(v), max(v), mine))
        panels[title] = sorted(out, key=lambda x: x[1] - x[2])[:n]
    rank_figure(folder / "ranking.png", panels, "What a simulated ski listens to: change over the range of each input, recreational snow (core A)")


if __name__ == "__main__":
    import pathlib
    import sys
    main(pathlib.Path(sys.argv[1]))
