"""Pictures of runs, to be looked at by a person: edges of both skis, attack, speed and the path."""
import numpy as np


def sheet(motions, path, window=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(len(motions), 3, figsize=(17, 2.5 * len(motions)), width_ratios=(3, 2, 1.1), squeeze=False)
    for a, m in zip(ax, motions):
        t, d = m.t, 57.29578
        a[0].plot(t, m.edge[:, 0] * d, color="#0b5fa5", lw=1, label="left edge")
        a[0].plot(t, m.edge[:, 1] * d, color="#c8551b", lw=1, label="right edge")
        a[0].axhline(0, color="k", lw=.4)
        for x in m.turns:
            a[0].axvline(x["t0"], color="#999999", lw=.4)
            a[0].text((x["t0"] + x["t1"]) / 2, a[0].get_ylim()[1], x["style"][0], ha="center", va="top", fontsize=7, clip_on=True)
        for s in m.meta.get("segments", []):
            if s["kind"] != "turns":
                a[0].axvspan(s["t0"], s["t1"], color="#dddddd", alpha=.4, lw=0)
                a[0].text(s["t0"], a[0].get_ylim()[0], s["kind"], fontsize=6, clip_on=True)
        a[0].set_title(f"{m.meta.get('case')}  {m.meta.get('named') or ''} {m.meta.get('amount') if m.meta.get('amount') is None else round(m.meta['amount'], 3)}  {m.meta.get('base') or ''}", fontsize=8, loc="left")
        a[0].set_ylabel("deg", fontsize=7)
        sp = np.linalg.norm(m.v, axis=-1).mean(1)
        at = np.where(sp[:, None] > 1, m.attack * d, np.nan)
        a[1].plot(t, at[:, 0], color="#0b5fa5", lw=.8)
        a[1].plot(t, at[:, 1], color="#c8551b", lw=.8)
        a[1].plot(t, sp, color="k", lw=.8)
        a[1].set_title("attack, deg (blue left, orange right); speed, m/s (black)", fontsize=8, loc="left")
        a[2].plot(m.p[:, :, 1].mean(1), -m.p[:, :, 0].mean(1), "k", lw=.8)
        a[2].set_aspect("equal", "datalim")
        a[2].set_title("path from above, m", fontsize=8, loc="left")
        for b in a:
            b.tick_params(labelsize=6)
        if window:
            a[0].set_xlim(*window), a[1].set_xlim(*window)
    ax[0, 0].legend(fontsize=6, loc="lower right")
    fig.tight_layout()
    fig.savefig(path, dpi=75)
    plt.close(fig)
