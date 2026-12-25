"""The skier's multibody part (b1-skier-sim, commit 198351f) with the snow removed. Runs in the MAIN environment and writes the reference for skier_newton.py.
  PYTHONPATH=src .venv/bin/python newton/skier_ref.py"""
import json, sys

import numpy as np

sys.path.insert(0, "tests/skier")
from test_skier import Air, command, flying

from edgehold.sim.skier.body import Body, params, rot


def main():
    P, out = params(CdA=0.0), []
    for seed in range(5):
        u = command()
        b = flying(P, seed)
        for _ in range(67):                 # settle the start-up step, then freeze a common start state
            b.step(1 / 6656, u)
        s = [x.copy() for x in (b.p, b.q, b.v, b.w, b.a, b.dw)]
        runs = {}
        for hz in (416, 832, 1664, 6656):
            c = Body([Air(), Air()], P, *s[:4])
            c.a, c.dw = s[4].copy(), s[5].copy()
            tr = []
            for i in range(hz + 1):
                if i % (hz // 104) == 0:
                    tr.append([c.p.tolist(), c.q.tolist()])
                if i < hz:
                    c.step(1 / hz, u)
            runs[hz] = tr
        out.append(dict(seed=seed, start=[x.tolist() for x in s[:4]], runs=runs))
        print(seed, "worst residual", c.worst, flush=True)
    cmd = {k: (np.asarray(v).tolist()) for k, v in command()._asdict().items()}
    json.dump(dict(P=P._asdict(), cmd=cmd, cases=out), open("out/skier_ref.json", "w"))


main()
