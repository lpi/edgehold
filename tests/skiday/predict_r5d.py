"""What rung r5d should read on the first ski day. Real giant slalom motion (skiers A to C, Zenodo 18468439 and 22125670, CC BY 4.0), our own sensor model
for cuff and ski, b1-attitude's estimator. A prediction to be tested on snow, not a result about boots.
Usage: python tests/skiday/predict_r5d.py [suit | k_lat ...]     suit: the cuff bends sideways as the suit measured the shin against the boot sole.
A number: that bend is removed, and the cuff bends by moment / k_lat instead, N m per degree (SPEC.md section 6 assumes 25)."""
import os
import pathlib
import sys

import numpy as np

from edgehold.analysis.attitude import attitude
from edgehold.motion import Motion
from edgehold.sim.render import render
from edgehold.validate.rungs.r5d_cuff import pairs

GS = pathlib.Path(os.environ.get("GS_DIR", pathlib.Path.home() / "ski-coach-data/derived/gs"))


def tilt(rec, side, span):
    a = attitude(rec)[side]
    m = (a.t >= span[0]) & (a.t <= span[1])
    return a.t[m], a.tilt[m]


def main(ks):
    for k in ks:
        D = {}
        for f in sorted(GS.glob("[ABC]?.motion.npz")):
            m = Motion.load(f)
            if k != "suit":
                m.lam = np.zeros_like(m.lam)
            span = m.meta["skiing"]
            ski = render(m, "g1", seed=1, off=("flex",)).recording  # another crooked mounting, no cuff bend: a sensor on the ski
            cuff = render(m, "g1", seed=2, flex=None if k == "suit" else dict(k_lat_Nm_per_deg=float(k))).recording
            for side in ("left", "right"):
                t, x = tilt(ski, side, span)
                tc, y = tilt(cuff, side, span)
                p = pairs(t, x, np.interp(t, tc, y))
                if len(p) >= 4:
                    D[f.name[:2], side] = p[:, 1] - p[:, 0]
        means = np.array([d.mean() for d in D.values()])
        by_leg = [np.std([d.mean() for (r, s), d in D.items() if r[0] == who and s == side], ddof=1) for who in "AB" for side in ("left", "right") if sum(r[0] == who and s == side for r, s in D) > 1]
        print(f"sideways bend {k}: {len(D)} legs, {sum(map(len, D.values()))} turn pairs. median |cuff - ski| {np.median(np.abs(np.concatenate(list(D.values())))):.1f} deg, "
              f"mean {means.mean():+.1f}, by leg {np.round(means, 1).tolist()}, run-to-run SD of one leg {np.round(by_leg, 1).tolist()}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:] or ["suit", "25"])
