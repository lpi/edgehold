"""Spectra and levels along the ski, real beside simulated.  python -m edgehold.sim.roughness.plots SWEEP.npz [FINER.npz] --out docs/streams/b1-vibration
Real curves come from the development runs 4 and 5 only."""
import argparse
import json
import pathlib

import numpy as np

from . import real
from .predict import level, real_levels

REAL, SIM, FINE, INK, SOFT = "#257de0", "#f47230", "#6a4ce2", "#191919", "#666666"


def wide_real(runs=real.DEV):
    """Vertical spectrum up to 350 Hz in 1 Hz bins over gap-free stretches, g^2/Hz; mean over the moving windows."""
    out = []
    for run in runs:
        t, acc, _ = real.load(run)
        n = round(real.FS)
        w = np.hanning(n)[:, None]
        rows = []
        for s in real.segments(t):
            z = acc[s][..., 2]
            for i in range(0, len(z) - n, n // 2):
                x = z[i:i + n] - z[i:i + n].mean(0)
                p = 2 * np.abs(np.fft.rfft(x * w, axis=0)) ** 2 / (real.FS * (w ** 2).sum())
                if np.sqrt(p[3:30, real.FOOT].sum() * real.FS / n) > real.MOVING_G:
                    rows.append(p)
        out.append(np.mean(rows, 0))
    return np.arange(out[0].shape[0]) * real.FS / n, np.array(out)


def load(path):
    z = np.load(path, allow_pickle=True)
    return json.loads(str(z["cases"])), [r for r in z["res"] if not isinstance(r, str)]


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#cccccc")
    ax.grid(True, which="major", color="#eeeeee", lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=SOFT, labelsize=9)
    ax.xaxis.label.set_color(SOFT)
    ax.yaxis.label.set_color(SOFT)


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    p = argparse.ArgumentParser()
    p.add_argument("sweep")
    p.add_argument("finer", nargs="?")
    p.add_argument("--out", default="docs/streams/b1-vibration")
    a = p.parse_args()
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cases, sim = load(a.sweep)
    fine = load(a.finer)[1] if a.finer else None
    dev, devz = real_levels(real.DEV), real_levels(real.DEV, "z")
    order = np.argsort(real.X_M)
    f, W = wide_real()

    # 1: spectra at four places, square to the ski
    fig, axs = plt.subplots(1, 4, figsize=(15, 4.2), sharey=True)
    for ax, k in zip(axs, (9, real.FOOT, 1, 4)):
        ax.fill_between(f[1:], W[:, 1:, k].min(0), W[:, 1:, k].max(0), color=REAL, alpha=0.25, lw=0)
        ax.plot(f[1:], W[:, 1:, k].mean(0), color=REAL, lw=1.8, label="real, runs 4 and 5")
        w = np.nanmean([r["wide"] for r in sim], 0)
        ax.plot(np.arange(1, len(w)), w[1:, k], color=SIM, lw=1.8, label="simulated, 7 mm roughness")
        if fine:
            v = np.nanmean([r["wide"] for r in fine], 0)
            ax.plot(np.arange(1, len(v)), v[1:, k], color=FINE, lw=1.2, ls="--", label="same, element and step halved")
        ax.axvspan(30, 350, color="#000000", alpha=0.035, lw=0)
        ax.set(xscale="log", yscale="log", xlim=(1, 350), xlabel="frequency, Hz")
        ax.set_title({9: "tail", 5: "under the boot", 1: "front, middle", 4: "tip"}[k] + f"  ({real.X_M[k]:+.2f} m)", fontsize=10, color=INK, loc="left")
        ax.set_xticks([1, 3, 10, 30, 100, 300], ["1", "3", "10", "30", "100", "300"])
        style(ax)
    axs[0].set_ylabel("acceleration square to the ski, g²/Hz")
    axs[0].legend(frameon=False, fontsize=9, labelcolor=INK, loc="lower left")
    fig.text(0.995, 0.01, "grey: above 30 Hz, not scored", ha="right", fontsize=8, color=SOFT)
    fig.tight_layout()
    fig.savefig(out / "spectra.png", dpi=130)

    # 2: level along the ski, relative to the boot
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.2))
    x = real.X_M[order]
    rel = lambda L: (L[2] - L[2, real.FOOT])[order]
    ax = axs[0]
    for i, r in enumerate(real.DEV):
        ax.plot(x, rel(devz[r].level()), "o-", color=REAL, lw=2, ms=6, mec="white", label="real, runs 4 and 5" if i == 0 else None)
    ax.plot(x, rel(level(sim, "Pz")), "s-", color=SIM, lw=2, ms=6, mec="white", label="simulated, 7 mm roughness")
    if fine:
        ax.plot(x, rel(level(fine, "Pz")), "--", color=FINE, lw=1.5, label="same, element and step halved")
    ax.set(xlabel="position, m in front of the boot", ylabel="10 to 30 Hz level minus underfoot, dB")
    ax.set_title("Along the ski, square to it (nothing fitted)", fontsize=10, loc="left", color=INK)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK)
    style(ax)
    ax = axs[1]
    names = ["0.5 to 3 Hz", "3 to 10 Hz", "10 to 30 Hz"]
    for i, r in enumerate(real.DEV):
        ax.plot(range(3), dev[r].level()[:, real.FOOT], "o", color=REAL, ms=9, mec="white", label="real, runs 4 and 5" if i == 0 else None)
    ax.plot(range(3), level(sim)[:, real.FOOT], "s", color=SIM, ms=9, mec="white", label="simulated, 7 mm roughness")
    ax.set_xticks(range(3), names)
    ax.set(xlim=(-0.5, 2.5), ylabel="level of |a|, dB re 1 g²")
    ax.set_title("Under the boot (one amplitude fitted here)", fontsize=10, loc="left", color=INK)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK, loc="lower right")
    style(ax)
    fig.tight_layout()
    fig.savefig(out / "levels.png", dpi=130)


if __name__ == "__main__":
    main()
