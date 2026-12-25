"""Look at a run: python -m edgehold.sim.skier.plot OUT.png CASE [--core a] [--strength .5] [--seed 0] [--speed V] [--duration 14] [--motion FILE.motion.npz]"""
import argparse

import numpy as np

from ...frames import X, qrot
from ...motion import HINGE_IN_SKI, Motion

INK, SOFT, GRID, SIDE = "#191919", "#666666", "#e6e6e6", (("left ski", "#257de0"), ("right ski", "#f47230"))


def plot(m, path, title=""):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": SOFT, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "axes.spines.top": False, "axes.spines.right": False})
    n = m.n[0, 0]
    down = np.array([1.0, 0, 0])
    down = down - down @ n * n
    down /= np.linalg.norm(down)
    left = np.cross(n, down)
    sole = m.p - qrot(m.q, np.broadcast_to(HINGE_IN_SKI, m.p.shape))
    o = sole[0].mean(0)
    u, d = (sole - o) @ left, (sole - o) @ down
    ax_ski = qrot(m.q, np.broadcast_to(X, m.p.shape))
    k = max(1, round(0.25 / m.t[1]))
    fig = plt.figure(figsize=(11, 6.4), facecolor="white")
    g = fig.add_gridspec(4, 2, width_ratios=[1, 1.7], hspace=0.28, wspace=0.18, left=0.06, right=0.985, top=0.88, bottom=0.08)
    a = fig.add_subplot(g[:, 0])
    for b, (name, col) in enumerate(SIDE):
        a.plot(u[:, b], d[:, b], color=col, lw=0.9)
        for i in range(0, len(m.t), k):
            s = ax_ski[i, b] * 0.8
            a.plot([u[i, b] - s @ left, u[i, b] + s @ left], [d[i, b] - s @ down, d[i, b] + s @ down], color=col, lw=2, solid_capstyle="round")
    a.set_aspect("equal", "datalim")
    a.invert_yaxis()
    a.set_xlabel("m to the skier's left"), a.set_ylabel("m down the hill")
    a.set_title("Tracks from above, a ski every 0.25 s", loc="left", fontsize=9, color=SOFT)
    N = np.einsum("tbi,tbi->tb", m.snow_force, m.n) / (m.meta["mass_kg"] * 9.81)
    sm = lambda y: np.stack([np.convolve(y[:, b], np.ones(21) / 21, "same") for b in range(2)], 1)
    rows = [("edge, deg", np.degrees(m.edge)), ("ski to travel, deg", np.degrees(m.attack)), ("load, body weights", sm(N)), ("speed, m/s", np.linalg.norm(m.v, axis=2).mean(1)[:, None])]
    first = None
    for r, (lab, y) in enumerate(rows):
        x = fig.add_subplot(g[r, 1], sharex=first)
        first = first or x
        x.grid(axis="y", color=GRID, lw=0.7)
        x.axhline(0, color=SOFT, lw=0.7)
        for j in range(y.shape[1]):
            x.plot(m.t, y[:, j], color=SIDE[j][1] if y.shape[1] == 2 else INK, lw=1.4, label=SIDE[j][0])
        x.set_title(lab, loc="left", fontsize=9, color=SOFT, pad=2)
        if r == 0:
            x.legend(loc="upper right", ncol=2, frameon=False, fontsize=8, bbox_to_anchor=(1, 1.3))
        if r < 3:
            x.tick_params(labelbottom=False)
        for t in m.turns:
            if len(m.turns) > 1:
                x.axvline(t["t0"], color=SOFT, lw=0.6, ls=":")
                if r == 3:
                    x.annotate(t["style"], (max(t["t0"], 0) + 0.08, 0.04), xycoords=("data", "axes fraction"), fontsize=8, color=SOFT)
    x.set_xlabel("s")
    fall = m.meta.get("fall")
    fig.suptitle(title or f"{m.meta.get('case')}: {m.meta.get('source')}, {m.meta.get('slope_deg', 0):g} deg slope" + (f". FELL at {fall['t']:.1f} s ({fall['reason']})" if fall else ""), x=0.06, ha="left", fontsize=11)
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    from . import simulate
    p = argparse.ArgumentParser()
    p.add_argument("out"), p.add_argument("case")
    p.add_argument("--core", default="a"), p.add_argument("--strength", type=float, default=0.5), p.add_argument("--seed", type=int, default=0)
    p.add_argument("--speed", type=float), p.add_argument("--duration", type=float, default=14.0), p.add_argument("--save"), p.add_argument("--motion")
    a = p.parse_args()
    m = Motion.load(a.motion) if a.motion else simulate(a.case, a.strength, a.seed, a.core, speed=a.speed, duration=a.duration)
    if a.save:
        m.save(a.save)
    plot(m, a.out)
    print(m.meta["fall"], *m.turns, sep="\n")


if __name__ == "__main__":
    main()
