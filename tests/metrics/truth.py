"""The same metrics computed from what really happened (Motion), to score the pipeline against. Test code: analysis must never see this."""
import numpy as np

from edgehold.analysis import metrics as M
from edgehold.analysis.types import TurnSeg


def switch(t, x, a, b):
    """When x passes the middle between its value extremes in the turn that ends and the one that starts (types.TurnSeg); a..b spans both turns."""
    i, j = np.searchsorted(t, (a, b))
    y = x[i:j]
    p, q = sorted((int(np.argmax(y)), int(np.argmin(y))))
    if q - p < 3:
        return np.nan
    mid, s = (y[p] + y[q]) / 2, np.sign(y[q] - y[p])
    k = p + int(np.argmax((y[p:q + 1] - mid) * s >= 0))
    return t[i + k - 1] + (mid - y[k - 1]) / (y[k] - y[k - 1]) * (t[1] - t[0]) if k > 0 else np.nan


def reference(m, skip=1):
    """(turns, run metrics) from true edge, heading and speed. skip: turns left out at each end."""
    grid = np.arange(m.t[0], m.t[-1], M.DT)
    e, c = np.degrees(m.edge), np.zeros(len(m.t), int)
    tilt = {s: M.on_grid(m.t, e[:, i], c, grid) for i, s in enumerate(("left", "right"))}
    from edgehold.frames import X, qrot
    ax = qrot(m.q, np.broadcast_to(X, m.p.shape))
    psi = np.unwrap(np.arctan2(ax[..., 1], ax[..., 0]), axis=0)
    head = {s: M.on_grid(m.t, psi[:, i], c, grid) for i, s in enumerate(("left", "right"))}
    segs = []
    for k, q in enumerate(m.turns):
        a = m.turns[k - 1]["t0"] if k else q["t0"] - (q["t1"] - q["t0"])
        sw = [switch(grid, tilt[s], a, q["t1"]) for s in ("left", "right")]
        segs.append(TurnSeg(q["t0"], q["t1"], q["dir"], 1.0, float(sw[0] - sw[1]), "" if skip <= k < len(m.turns) - skip else "entry"))
    speed = np.linalg.norm(m.v.mean(1), axis=-1)
    g = np.full((int(m.t[-1] - m.t[0]) + 1, 9), np.nan)
    g[:, 0] = m.t[0] + np.arange(len(g))
    g[:, 4] = np.interp(g[:, 0], m.t, speed)
    turns = M.turn_metrics(segs, tilt, head, grid, M.Track(g, np.empty((0, 3)), m.t[0], m.t[-1]))
    return turns, M.run_metrics(turns)
