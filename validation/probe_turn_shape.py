"""Where in the turn the edge peaks, and for how much of the turn it stays near the peak: true motion of the runs that `python -m edgehold endtoend` left in a folder. No limit.
Below that, the whole shape of the turns against the limits taken from skiers A to C (edgehold.sim.skier.shape, docs/streams/b2-skier-sim.md).

    python validation/probe_turn_shape.py out/endtoend"""
import pathlib
import sys

import numpy as np

from edgehold.motion import Motion
from edgehold.sim.skier.shape import LIMITS, shapes, spread

for f in sorted(pathlib.Path(sys.argv[1]).glob("*.motion.npz")):
    m, at, wide = Motion.load(f), [], []
    for t in m.turns[1:-1]:
        k = (m.t >= t["t0"]) & (m.t <= t["t1"])
        e = np.abs(np.degrees(m.edge[k])).mean(1)
        at.append(e.argmax() / (len(e) - 1))
        wide.append((e >= 0.8 * e.max()).mean())
    if at:
        print(f"{f.name.split('.')[0]:10s} {len(at):2d} turns: edge peaks at {np.median(at):.2f} of the turn, above 80 % of its peak for {np.median(wide):.2f} of the turn")
    k = spread(shapes(m), LIMITS)
    if k:
        print(" " * 11 + ", ".join(f"{n} {v['p50']:.2f}{'' if LIMITS[n][0] <= v['p50'] <= LIMITS[n][1] else ' OUTSIDE'}" for n, v in k.items()))
