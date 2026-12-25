"""Motion > sensor model > align > attitude > turns, scored against r.motion. Not a test: python tests/render/chain.py  (about 5 minutes; needs the giant slalom motion files)."""
import sys

import numpy as np

from edgehold.analysis.align import align
from edgehold.analysis.attitude import attitude
from edgehold.analysis.turns import find_turns
from edgehold.data import DATA
from edgehold.motion import Motion, linked_turns
from edgehold.sim import scenarios
from edgehold.sim.render import IDEAL, RED_ITEMS, render

GS = f"{DATA}/derived/gs/%s.motion.npz"
REAL = dict(chatter=0.5, lowpass=False)
SETS = {"ideal": ("g0", dict(only=IDEAL, mount="straight")), "band": ("band", {}), "band, Red": ("band", dict(red=True)), "band, shaken": ("band", REAL),
        "band, shaken, Red": ("band", dict(red=True, **REAL)), "band50, shaken": ("band50", REAL), "band50a, shaken": ("band50a", REAL)}


def travel_error(m, att, boot):
    """Median error of edge travel per turn pair, deg, and the share of turns with a value."""
    seen, true = [], []
    for t in m.turns:
        s = 1 if t["dir"] == "right" else -1
        i, j = (att.t >= t["t0"]) & (att.t <= t["t1"]), (m.t >= t["t0"]) & (m.t <= t["t1"])
        x = att.tilt[i]
        seen.append(s * np.max(s * x) if len(x) > 7 and np.isfinite(x).all() else np.nan)
        true.append(s * np.max(s * m.edge[j, boot]))
    e = np.degrees(np.abs(np.abs(np.diff(seen)) - np.abs(np.diff(true))) / 2)
    return np.nanmedian(e) if np.isfinite(e).any() else np.nan, np.isfinite(seen).mean()


def score(m, grade, kw, seed=1):
    r = render(m, grade, seed, **kw)
    rec = r.recording
    clocks = align(rec)
    att = attitude(rec, clocks) if rec.streams[0].gyro is not None else None
    a = np.array([t.t0 for t in find_turns(rec, clocks, att)])
    b = np.array([t["t0"] for t in m.turns])
    off = np.abs(b[:, None] - a).min(1) if len(a) else np.full(len(b), np.inf)
    ends = np.r_[b, m.turns[-1]["t1"]]
    tr = [travel_error(r.motion, att[s], i) for i, s in enumerate(("left", "right"))] if att else []
    return (off < 0.3).mean(), np.mean([np.abs(ends - x).min() < 0.3 for x in a]) if len(a) else np.nan, tr


if __name__ == "__main__":
    runs = {"linked": linked_turns(60.0), "healthy": scenarios.make("drawn", "healthy", seed=3, run=0), "wedge": scenarios.make("drawn", "wedge", "strong", seed=3, run=0),
            **{k: Motion.load(GS % k) for k in ("A1", "B1", "C1")}}
    if sys.argv[1:] == ["items"]:
        sets = {i: ("band", dict(red=dict(items=(i,)))) for i in RED_ITEMS}
        runs = {k: runs[k] for k in ("healthy", "wedge", "A1", "C1")}
    else:
        sets = SETS
    print("run | sensor | share of switches found within 0.3 s | share of found ones that are real | travel error deg (share of turns with a value), left, right")
    for n, m in runs.items():
        for k, (g, kw) in sets.items():
            found, real, tr = score(m, g, kw)
            print(f"{n:8s}| {k:18s}| {found:.2f} | {real:.2f} | " + ", ".join(f"{e:.1f} ({c:.1f})" for e, c in tr), flush=True)
