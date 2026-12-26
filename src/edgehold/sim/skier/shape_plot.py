"""Edge over one turn, real skiers A to C against runs: python -m edgehold.sim.skier.shape_plot OUT.png "name=RUN.motion.npz" ..."""
import sys

import numpy as np

from ...data import gs
from ...motion import Motion
from .shape import CUT, low, shapes

S = np.linspace(-0.25, 1.25, 151)
COLOURS = ("#257de0", "#f47230", "#1a9c85")


def traces(m):
    """Mean edge of both boots as a share of the turn's peak, against the share of the turn, a quarter turn before and after included."""
    fs = 1 / m.t[1]
    e = low(m.edge, fs, CUT).mean(1)
    out = []
    for r in shapes(m):
        x = np.interp(r["t0"] + S * (r["t1"] - r["t0"]), m.t, e) * (1 if r["dir"] == "right" else -1)
        out.append(x / x[(S >= 0) & (S <= 1)].max())
    return np.array(out)


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#666666", "xtick.color": "#666666", "ytick.color": "#666666"})
    real = np.concatenate([traces(gs.load_run(r)) for r in gs.DEV])
    fig, ax = plt.subplots(figsize=(8, 4.4), layout="constrained")
    ax.fill_between(S, *np.percentile(real, [10, 90], 0), color="#dedede", lw=0, label=f"skiers A to C, 8 of 10 of {len(real)} turns")
    ax.plot(S, np.median(real, 0), color="#191919", lw=1.6, label="skiers A to C, median")
    for a, c in zip(sys.argv[2:], COLOURS):
        name, f = a.split("=", 1)
        x = traces(Motion.load(f))
        ax.plot(S, np.median(x, 0), color=c, lw=2.2, label=f"{name}, median of {len(x)}")
    ax.axhline(0, color="#666666", lw=0.6)
    ax.set(xlabel="share of the turn, from one change of edges to the next", ylabel="edge, share of its peak", xlim=(-0.25, 1.25), ylim=(-1.1, 1.1))
    ax.legend(frameon=False, fontsize=9, loc="lower center")
    fig.savefig(sys.argv[1], dpi=130)


if __name__ == "__main__":
    main()
