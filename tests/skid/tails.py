"""How much do the two washing-tail signals wander on REAL turns that nobody labelled? That spread is what a washing tail has to beat.   uv run python tests/skid/tails.py"""
import sys
import warnings

import numpy as np

from edgehold.analysis.attitude import attitude
from edgehold.analysis.skid import skid
from edgehold.analysis.types import TurnSeg
from edgehold.data import DATA
from edgehold.motion import Motion
from edgehold.sim.render import render

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from labelled import recordings  # noqa: E402
from real import hrasko, simple_clocks, tilt_turns  # noqa: E402
from signals import clocks  # noqa: E402
from washout import extra_turning  # noqa: E402

warnings.filterwarnings("ignore")


def rows(rec, c, a, T):
    out = []
    for t, s in zip(T, skid(rec, c, a, T)):
        o, i = ("right", "left") if t.dir == "left" else ("left", "right")
        o, i = (o, i) if o in a and len(a) == 2 else ("right", "right")
        out.append((s.signals.get("slip_growth_outside_deg", s.signals.get("slip_growth_inside_deg", np.nan)), s.signals.get("slip_growth_inside_deg", np.nan), extra_turning(a[o], t), extra_turning(a[i], t), s.signals.get("slip_deg", np.nan)))
    return out


def show(name, R):
    R = np.array(R, float)
    ok = np.isfinite(R[:, [0, 2]]).all(1)
    R = R[ok]
    q = lambda x: f"{np.median(x):+.1f} (10 to 90 %: {np.percentile(x, 10):+.1f} to {np.percentile(x, 90):+.1f})"
    both = np.isfinite(R[:, [1, 3]]).all(1) & (R[:, 1] != R[:, 0])
    c = lambda a, b: f"{np.corrcoef(a[both], b[both])[0, 1]:+.2f}" if both.sum() > 8 else "-"
    print(f"{name:22s} n {len(R):3d} | A {q(R[:, 0])}, two boots agree r {c(R[:, 0], R[:, 1])} | B {q(R[:, 2])}, two boots r {c(R[:, 2], R[:, 3])} | A with B r {np.corrcoef(R[:, 0], R[:, 2])[0, 1]:+.2f}", flush=True)


def main():
    R = []
    for name in ("A1", "A2", "A3", "B1", "B2", "C1"):
        m = Motion.load(f"{DATA}/derived/gs/{name}.motion.npz")
        r = render(m, "band", seed=1, chatter=0.5, lowpass=False)
        c = clocks(r.recording)
        R += rows(r.recording, c, attitude(r.recording, c), [TurnSeg(x["t0"], x["t1"], x["dir"], 1.0) for x in m.turns][1:-1])
    show("giant slalom A to C", R)
    R = []
    for _, rec, (lo, hi) in hrasko():
        c = simple_clocks(rec)
        a = attitude(rec, c)
        R += rows(rec, c, a, tilt_turns(a, lo, hi))
    show("Hrasko, sensor on ski", R)
    G = {}
    for _, kind, _, rec, c, a, _ in recordings():
        A = a["right"]
        if np.isfinite(A.tilt).any():
            G.setdefault(kind, []).extend(rows(rec, c, a, tilt_turns(dict(left=A, right=A))))
    for k, v in G.items():
        show(f"calf, {k}", v)


if __name__ == "__main__":
    main()
