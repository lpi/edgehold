"""Figures for newton/README.md from results/.   newton/.venv/bin/python newton/plot.py"""
import json, os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from score import MEAS, cell, fitted, law, load, rate

INK, SOFT, GRID = "#191919", "#666666", "#e4e4e4"
COL = dict(M1="#257de0", M2="#f47230", M1R="#00b894")
NAME = dict(M1="cohesive snow", M2="Newton's own snow", M1R="cohesive, stronger when fast")
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "axes.edgecolor": GRID, "font.family": "DejaVu Sans"})


def bare(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)


def smooth(c, w=10.0):
    s, p = c[:, 0], c[:, 1]
    x = np.arange(w / 2, s[-1] - w / 2, 1.0)
    return x, np.array([p[abs(s - a) <= w / 2].mean() for a in x])


def force():
    fig, axs = plt.subplots(1, 3, figsize=(12, 4.1), constrained_layout=True)
    for ax, a in zip(axs, (90, 45, 15)):
        bare(ax)
        m = MEAS[a, 3][0]
        ax.axvspan(25, 175, color="#f5f5f5", lw=0)
        ax.fill_between([0, 210], m * 0.8, m * 1.2, color=INK, alpha=0.10, lw=0)
        ax.axhline(m, color=INK, lw=2, label="measured, with a band of 20 %")
        for t in COL:
            r = load(fitted(t)[1] if a == 90 and fitted(t)[1] else f"{t}_{a}")
            if r and "error" not in r:
                ax.plot(*smooth(np.array(r["curve_mm_kPa"])), color=COL[t], lw=2, label=NAME[t])
            r = load(f"{t}_15_face40") if a == 15 else None
            if r and "error" not in r:
                ax.plot(*smooth(np.array(r["curve_mm_kPa"])), color=COL[t], lw=1.2, ls=(0, (4, 2)), label="_")
                axs[2].text(0.03, 0.95, "full line: 62 mm face, like a ski\nbroken line: 40 mm cutter, as in the paper", transform=axs[2].transAxes, va="top", fontsize=9, color=SOFT)
        ax.set(xlim=(0, 210), xlabel="cutting distance, mm", ylim=(0, {90: 160, 45: 260, 15: 330}[a]))
        ax.set_title({90: "90° edge (one strength fitted here)", 45: "45° edge (predicted)", 15: "15° edge (predicted)"}[a], loc="left", fontsize=11)
    axs[0].set_ylabel("force against travel, kPa")
    fig.legend(*max((ax.get_legend_handles_labels() for ax in axs), key=lambda h: len(h[1])), loc="outside lower center", ncols=4, frameon=False)
    fig.savefig("newton/results/force_distance.png", dpi=130)


def points():
    rows = [r for r in rate()["rows"] if r["newton"]]
    if not rows:
        return
    fig, ax = plt.subplots(figsize=(7.5, 4), constrained_layout=True)
    bare(ax)
    ax.axhspan(-20, 20, color=INK, alpha=0.07, lw=0)
    ax.axhline(0, color=SOFT, lw=1)
    x = np.arange(len(rows))
    for dx, k, c, n in ((-0.12, "newton_err", COL["M1R"], "Newton, stronger when fast"), (0.12, "law_err", "#6a4ce2", "one-line strip law")):
        y = [100 * r[k] for r in rows]
        ax.vlines(x + dx, 0, y, color=c, lw=2)
        ax.plot(x + dx, y, "o", ms=9, color=c, mec="white", mew=2, label=n)
        for a, b in zip(x + dx, y):
            ax.annotate(f"{b:+.0f}", (a, b), xytext=(0, 8 if b >= 0 else -16), textcoords="offset points", ha="center", fontsize=9)
    ax.set_xticks(x, [f"{r['edge']}°\n{r['speed']} m/s" for r in rows])
    ax.set_ylabel("error of the predicted force, %")
    ax.margins(y=0.2)
    ax.set_title("Both fitted at 90° and 3 m/s only. Grey: within 20 %", loc="left", fontsize=11)
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, -0.16), ncols=2)
    fig.savefig("newton/results/rate_points.png", dpi=130)


def shapes():
    have = [(t, a) for t in COL for a in (45, 15) if os.path.exists(f"newton/results/{t}_{a}.npz")]
    if not have:
        return
    fig, axs = plt.subplots((len(have) + 1) // 2, 2, figsize=(12, 3.3 * ((len(have) + 1) // 2)), constrained_layout=True, squeeze=False)
    fig.suptitle("Snow at the end of the cut. Tool grey, moving right. Lines were level layers 1 mm apart. Millimetres", x=0.01, ha="left", fontsize=11)
    for ax, (t, a) in zip(axs.flat, have):
        z = np.load(f"newton/results/{t}_{a}.npz")
        q, e, y = z["q0"], float(z["d0"]), float(z["y0"])
        top = 30.0
        ax.plot(q[::2, 0] - y, q[::2, 1] - top, ",", color=COL[t], alpha=0.5)
        th = np.radians(a)
        c, s = np.cos(th), np.sin(th)
        box = np.array([[0, 0], [62 * c, 62 * s], [62 * c - 10 * s, 62 * s + 10 * c], [-10 * s, 10 * c]]) + [0, -e]
        ax.fill(*box.T, color="#9c9c9c", lw=0)
        ax.set(xlim=(-45, 75), ylim=(-32, 32), aspect="equal", yticks=[-30, 0, 30])
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_title(f"{NAME[t]}, {a}° edge", loc="left", fontsize=10)
    fig.savefig("newton/results/shapes.png", dpi=130)


def cells():
    """Predicted force against cell size, cohesive snow, small block."""
    c = cell()
    x, rows = [1.0, 0.5, 1 / 3], [c.get(f"M1, small block, {n}") for n in ("1 mm", "0.5 mm", "1/3 mm")]
    if not all(rows):
        return
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.9), constrained_layout=True)
    for ax, a in zip(axs, (45, 15)):
        bare(ax)
        m, y = MEAS[a, 3][0], [r["factor"][a] * 67 for r in rows]
        ax.axhspan(m * 0.8, m * 1.2, color=INK, alpha=0.10, lw=0)
        ax.axhline(m, color=INK, lw=2, label="measured, with a band of 20 %")
        ax.axhline(law(a, 3), color="#6a4ce2", lw=2, label="one-line law")
        ax.plot(x, y, "-o", color=COL["M1"], lw=2, ms=9, mec="white", mew=2, label="Newton, cohesive snow")
        for u, v in zip(x, y):
            ax.annotate(f"{v:.0f}", (u, v), xytext=(0, -17), textcoords="offset points", ha="center", fontsize=9)
        ax.set(xlim=(1.1, 0), ylim=(0, m * 1.35), xlabel="cell size, mm (finer to the right)", ylabel="force against travel, kPa")
        ax.set_xticks([1, 0.5, 1 / 3, 0], ["1", "0.5", "1/3", "0"])
        ax.set_title(f"{a}° edge, strength refitted at 90° for each cell", loc="left", fontsize=11)
    fig.legend(*axs[0].get_legend_handles_labels(), loc="outside lower center", ncols=3, frameon=False)
    fig.savefig("newton/results/cells.png", dpi=120)


def trench():
    have = [m for m in ("M1", "M2") if load(f"T_{m}_shift0") and load(f"T_{m}_shift2") and load(f"T_{m}_fresh6")]
    if not have:
        return
    fig, axs = plt.subplots(len(have), 2, figsize=(11, 3.7 * len(have) + 0.6), constrained_layout=True, squeeze=False)
    for i, m in enumerate(have):
        z, two, new = (load(f"T_{m}_{k}")["segments"] for k in ("shift0", "shift2", "fresh6"))
        for ax, col, t in zip(axs[i], ("vert", "side"), ("upward force", "sideways force")):
            bare(ax)
            ax.plot(new["press"]["depth"], new["press"][col], color="#c9c9c9", lw=5, label="fresh snow, straight to 6 mm", solid_capstyle="round")
            for s, c, n in ((z["press"], "#257de0", "first press to 4 mm"), (z["lift"], "#f47230", "lifting"), (z["again"], "#00b894", "same place again, then deeper"), (z["deeper"], "#00b894", "_"),
                            (two["again"], "#6a4ce2", "again, moved 2 mm sideways")):
                ax.plot(s["depth"], s[col], color=c, lw=2, label=n)
            ax.set(xlim=(0, 6.1), xlabel="depth of the edge, mm", ylabel="N per mm of edge")
            ax.set_title(f"{NAME[m]}: {t}", loc="left", fontsize=11)
    fig.legend(*axs[0, 0].get_legend_handles_labels(), loc="outside lower center", ncols=3, frameon=False)
    fig.savefig("newton/results/trench.png", dpi=110)


if __name__ == "__main__":
    force(), points(), shapes(), trench(), cells()
