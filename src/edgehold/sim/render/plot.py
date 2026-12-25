"""One picture per rendered recording: what a perfect sensor on the same boot would have read, and what this one wrote down."""
from __future__ import annotations

import numpy as np

from ...frames import qrot
from ...grades import BAND10, GRADES
from .body import at_sensor

LEFT, RIGHT, TRUE, INK, SOFT = "#257de0", "#f47230", "#9c9c9c", "#191919", "#666666"


def figure(r, path, window=8.0):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.signal import welch
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": "#d0d0d0", "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "axes.titlecolor": INK,
                         "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 10, "axes.titlelocation": "left"})
    m, rec, tr = r.motion, r.recording, r.truth
    b0, s0 = tr["boots"]["left"], rec.streams[0]
    f, w = at_sensor(m, 0, np.array(b0["r_m"]), np.array([1.0, 0, 0, 0]))  # in cuff axes, bend included, no chip
    host = lambda s, b: np.concatenate([np.interp(s.t[s.epoch == p["epoch"]], p["t_device"], p["t_host"]) for p in b["clock"]["parts"]])
    th = host(s0, b0)
    back = lambda x: qrot(np.array(b0["q_ci"]), x)  # undo the mounting, for the picture only
    go = np.linalg.norm(m.v, axis=-1).mean(1) > 2
    a = m.t[go][0] if go.any() else m.t[0]
    a = min(max(a, m.t[0]) + 0.35 * max(0, m.t[-1] - a), max(m.t[0], m.t[-1] - window))
    if b0["missing"]:  # show a gap if there is one
        a = max(m.t[0], min(b0["missing"][len(b0["missing"]) // 2][0] - window / 2, m.t[-1] - window))
    fig, ax = plt.subplots(2, 2, figsize=(11.5, 6.6), layout="constrained", width_ratios=(1.5, 1))
    i, j = (m.t >= a) & (m.t <= a + window), (th >= a) & (th <= a + window)
    dots = dict(ls="", marker="o", ms=3.0 if j.sum() < 900 else 1.4, color=LEFT, mec="none")
    for k, (name, unit, truth, seen) in enumerate((("Roll rate about the boot's long axis", "deg/s", np.degrees(w[:, 0]), None if s0.gyro is None else np.degrees(back(s0.gyro)[:, 0])),
                                                   ("Acceleration up the leg", "g", f[:, 2] / 9.81, back(s0.acc)[:, 2] / 9.81))):
        x = ax[k, 0]
        x.plot(m.t[i], truth[i], color=TRUE, lw=2, label="perfect sensor on the same boot")
        if seen is None:
            x.text(0.5, 0.05, "no gyro at this grade", transform=x.transAxes, ha="center", color=INK)
        else:
            x.plot(th[j], seen[j], **dots, label="recorded")
        for n, (p, q) in enumerate(b0["missing"]):
            if q > a and p < a + window:
                x.axvspan(max(p, a), min(q, a + window), color="#ececec", lw=0)
        x.set(title=f"{name}, left boot, {unit}", xlim=(a, a + window))
        x.margins(y=0.18)
        x.grid(axis="y", color="#eeeeee")
    ax[1, 0].set_xlabel("time, s (grey bands: samples lost for good)")
    ax[1, 0].legend(loc="upper left", ncols=2, frameon=False, labelcolor=INK)
    x = ax[0, 1]
    rate = 1 / (m.t[1] - m.t[0])
    n = max(s0.segments(), key=lambda s: s.stop - s.start)
    for y, fs, c, lab in ((f, rate, TRUE, "perfect sensor"), (back(s0.acc)[n], b0["rate_true_hz"], LEFT, "recorded")):
        q, p = welch(y / 9.81, fs, nperseg=min(len(y), int(8 * fs)), axis=0)
        x.loglog(q[1:], np.sqrt(p.sum(1))[1:], color=c, lw=2, label=lab)
    top = max(ln.get_ydata().max() for ln in x.lines)
    x.set(title="Acceleration spectrum, all axes, g/√Hz", xlabel="frequency, Hz", xlim=(0.12, 250), ylim=(3e-5, 3 * top))
    x.grid(color="#eeeeee")
    x.legend(frameon=False, labelcolor=INK, loc="lower left")
    x = ax[1, 1]
    for s, b, c in zip(rec.streams, tr["boots"].values(), (LEFT, RIGHT)):
        h = s.host_pairs
        late = np.concatenate([h[h[:, 0] == p["epoch"], 2] - np.interp(h[h[:, 0] == p["epoch"], 1], p["t_device"], p["t_host"]) for p in b["clock"]["parts"]])
        at = np.concatenate([h[h[:, 0] == p["epoch"], 2] for p in b["clock"]["parts"]])
        x.plot(at, np.maximum(late, 1e-4) * 1e3, ls="", marker="o", ms=2.5, mec="none", color=c, label=f"{s.side} boot")
    x.set(title="How late data reach the phone, ms", xlabel="arrival time, s", yscale="log", ylim=(1, 3e4))
    x.grid(axis="y", color="#eeeeee")
    x.legend(frameon=False, labelcolor=INK, markerscale=3, ncols=2, loc="upper left")
    g, red = tr["setup"]["grade"], tr["setup"]["red"]
    note = {**GRADES, **BAND10}[g].note if g in {**GRADES, **BAND10} else "own grade"
    b = list(tr["boots"].values())
    fig.suptitle(f"{g}: {note}{'' if red is None else ', with Red'}.  True rate {b[0]['rate_true_hz']:.1f} / {b[1]['rate_true_hz']:.1f} Hz, "
                 f"received {100 * b[0]['received'] / b[0]['samples']:.1f} / {100 * b[1]['received'] / b[1]['samples']:.1f} % (left / right)", x=0.01, ha="left", color=INK, fontsize=11)
    fig.savefig(path, dpi=100)
    plt.close(fig)
