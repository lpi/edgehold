"""Pictures of tracked runs. python -m edgehold.sim.fullbody.show FILE.pkl OUTDIR   (FILE: {core: {run: [Motion, ...]}})."""
import pickle
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from ...data import gs  # noqa: E402
from ...validate.rungs import r4b_skiing as rung  # noqa: E402

HUE = dict(real="#257de0", a="#f47230", own="#00b894")
NAME = dict(real="real skiers", a="simulated, core A", own="simulated, own edge law")
INK, SOFT = "#2b2b2b", "#6f6f6f"


def _clean(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bdbdbd")
    ax.tick_params(colors=SOFT, length=0, labelsize=9)
    ax.grid(axis="y", color="#ececec", lw=0.8)
    ax.set_axisbelow(True)


def loss(data, path):
    """Snow loss by quarter of the turn, one panel per skier, same turns for real and simulated in the comparison of each core."""
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.9), sharey=True)
    runs = sorted({r for d in data.values() for r in d})
    for ax, k in zip(axes, "ABC"):
        rr = [r for r in runs if r[0] == k]
        real = rung.summary([x for r in rr for x in rung.score(r)["real"]])["quarters"]
        ends = [("real", real)]
        for core, d in data.items():
            c = rung.compare([rung.score(r, d[r]) for r in rr if r in d])[k]
            if c["sim"]:
                ends.append((core, c["sim"]["quarters"]))
        for name, q in ends:
            ax.plot(range(4), q, color=HUE[name], lw=2, marker="o", ms=8, mec="white", mew=1.5, label=NAME[name], zorder=3 if name == "real" else 2)
        ax.axhline(0.054, color="#9a9a9a", lw=1, zorder=1)
        ax.set_title(f"Skier {k}", loc="left", fontsize=11, color=INK)
        ax.set_xticks(range(4), ["1st", "2nd", "3rd", "last"])
        ax.set_xlim(-0.3, 3.3)
        _clean(ax)
    axes[0].set_ylim(0, 0.3)
    axes[0].set_ylabel("snow loss coefficient", color=SOFT, fontsize=9)
    axes[1].set_xlabel("quarter of the turn", color=SOFT, fontsize=9)
    axes[2].text(3.3, 0.049, "glide friction alone", color=SOFT, fontsize=8, ha="right", va="top")
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper right", ncol=3, frameon=False, fontsize=9, labelcolor=INK)
    fig.text(0.01, 0.955, "Where in the turn the energy goes", fontsize=12.5, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(path, dpi=140)
    plt.close(fig)


def follow(pieces, run, path):
    """One run: path seen from above, speed, and heading of travel, real against simulated."""
    m = gs.load_run(run)
    i0, i1 = (int(x * 240) for x in m.meta["skiing"])
    fig, axes = plt.subplots(3, 1, figsize=(10.5, 7.6))
    t = m.t[i0:i1]
    v = gs.derivatives(m.com)[1][i0:i1]
    axes[0].plot(m.com[i0:i1, 0], m.com[i0:i1, 1], color=HUE["real"], lw=2, label="real")
    axes[1].plot(t, np.linalg.norm(v, axis=1), color=HUE["real"], lw=2)
    axes[2].plot(t, np.degrees(np.arctan2(v[:, 1], v[:, 0])), color=HUE["real"], lw=2)
    for j, p in enumerate(pieces):
        ts = p.t + p.meta["t_real0"]
        vp = np.gradient(p.com, p.t, axis=0)
        axes[0].plot(p.com[:, 0], p.com[:, 1], color=HUE["a"], lw=2, label="simulated, piece by piece" if not j else None)
        axes[0].plot(p.com[0, 0], p.com[0, 1], "o", color=HUE["a"], ms=8, mec="white", mew=1.5, label="start of a piece" if not j else None)
        axes[1].plot(ts, np.linalg.norm(vp, axis=1), color=HUE["a"], lw=2)
        axes[2].plot(ts, np.degrees(np.arctan2(vp[:, 1], vp[:, 0])), color=HUE["a"], lw=2)
    for ax, x, y, title in zip(axes, ("distance down the slope, m", "time, s", "time, s"), ("sideways, m", "m/s", "degrees"),
                               ("Path from above (sideways stretched)", "Speed", "Direction of travel, 0 = straight down")):
        ax.set_title(title, loc="left", fontsize=11, color=INK)
        ax.set_xlabel(x, color=SOFT, fontsize=9)
        ax.set_ylabel(y, color=SOFT, fontsize=9)
        _clean(ax)
    axes[0].legend(frameon=False, fontsize=9, labelcolor=INK, loc="upper right", ncol=3, bbox_to_anchor=(1, 1.2))
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)


def main(file, out):
    data = pickle.load(open(file, "rb"))
    loss(data, f"{out}/loss.png")
    core = "a" if "a" in data else "own"
    follow(data[core]["B1"], "B1", f"{out}/follow_B1.png")


if __name__ == "__main__":
    main(*sys.argv[1:3])
