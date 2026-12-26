"""Random search (evolution strategy with a diagonal spread) over the controller's gains, on skiers A to C. What it rewards: staying up, a trunk and boots close to the suit,
joints inside their limits. The energy loss is not computed here, on purpose.

    python -m edgehold.sim.fullbody.tune OUT.jsonl --seed 1 --core own --pop 12 --minutes 100 --start 'ky=1200,slack_twist=12'

Every generation writes one line with the best and the mean setting; a restart with the same file goes on from the last line. Pieces are dealt into groups that take turns."""
import argparse
import json
import multiprocessing as mp
import os
import time

import numpy as np

from . import reduced, study

# name: (low, high, on a log scale)
SPACE = dict(share=(.6, .85, 0), k_share=(.3, 5, 1), d_share=(.1, 1.5, 1), k_y=(2, 12, 1), k_edge=(.03, .25, 1), i_edge=(.05, 1.5, 1), tilt0=(-.3, .15, 0), tilt1=(.03, .35, 1), k_path=(.1, 3, 1),
             k_clock=(.1, 5, 1), push=(50, 2500, 1), k_push=(.3, 8, 1), d_push=(.05, 1.5, 1), k_fore=(.3, 6, 1), tau=(.01, .05, 1), kf=(1000, 12000, 1), cop=(.15, .35, 0), ky=(150, 6000, 1), kr=(2000, 14000, 1),
             kt=(8, 120, 1), kh=(8000, 50000, 1), steer_torque=(.1, 2, 1), free_fore=(3, 120, 1), free_side=(15, 400, 1), free_ankle=(20, 300, 1), free_twist=(1, 30, 1), slack=(2, 30, 1), slack_twist=(4, 40, 1),
             slack_boot=(1, 15, 1), free_boot=(8, 80, 1), held_ease=(0, 1, 0), lag0=(0, .15, 0), lag1=(.08, 1.2, 1), held_speed=(.5, 8, 1), inside_max=(.5, .95, 0), side_cap=(.05, 1.5, 1), k_upper=(4, 60, 1), free_spine=(10, 150, 1), edge_for_side=(-.3, .6, 0))
NAMES = list(SPACE)


def encode(kw):
    p = reduced.Params(**kw)
    out = []
    for n, (a, b, lg) in SPACE.items():
        x = min(b, max(a, getattr(p, n)))
        out.append(np.log(x / a) / np.log(b / a) if lg else (x - a) / (b - a))
    return np.array(out)


def decode(z):
    return {n: float(a * (b / a) ** u if lg else a + (b - a) * u) for (n, (a, b, lg)), u in zip(SPACE.items(), np.clip(z, 0, 1))}


def reward(d):
    """One piece. 0 for an early fall, about 2 for a piece that is skied to its end with a quiet body."""
    if "follow" not in d:
        return -1.0
    F, w = d["follow"], d["follow"]["share"][60:]
    if len(w) < 60:
        return -1.0
    end = -200 if not d["finished"] else None  # the body on the ground says nothing about its attitude while skiing
    cut = slice(60, end) if len(F["tilt"]) > 400 else slice(60, None)
    w = F["share"][cut]
    rms = lambda k: float(np.sqrt((w * F[k][cut] ** 2).sum(1).mean()))
    tw = np.abs(F["twist"][cut])
    bad = .012 * np.median(tw) + .004 * np.percentile(tw, 95) + .006 * np.percentile(F["tilt"][cut], 95) + .02 * rms("edge") + .03 * rms("heading") + .7 * d["limits"]["any"]
    up = 1.0 if d["finished"] else min(1, d["seconds"] / d["wanted"])
    return up + d["finished"] - min(1.0, bad) * (.3 + .7 * up)


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--core", default="own")
    a.add_argument("--pop", type=int, default=12)
    a.add_argument("--minutes", type=float, default=100)
    a.add_argument("--workers", type=int, default=5)
    a.add_argument("--spread", type=float, default=.12)
    a.add_argument("--start", default="")
    a.add_argument("--parts", type=int, default=2, help="pieces are dealt into this many groups, one group per generation")
    a.add_argument("--fixed", default="hip_range=.7,upper=.016,replan=.2")
    o = a.parse_args(argv)
    study.init()
    fixed = study.settings(o.fixed)
    W = [(r, w) for r in study.gs.DEV for w in reduced.cut(r)]
    m, s, n = encode(study.settings(o.start)), o.spread, len(NAMES)
    C, ps, g0 = np.ones(n), np.zeros(n), 0
    if os.path.exists(o.out) and os.path.getsize(o.out):
        L = json.loads(open(o.out).read().splitlines()[-1])
        m, s, C, ps, g0 = np.array(L["m"]), L["s"], np.array(L["C"]), np.array(L["ps"]), L["gen"] + 1
    mu = o.pop // 2
    wt = np.log(mu + .5) - np.log(np.arange(1, mu + 1))
    wt /= wt.sum()
    eff = 1 / (wt ** 2).sum()
    cs, cc = (eff + 2) / (n + eff + 5), .15
    reduced.track("A2", o.core, reduced.Params(), (12.0, 12.1))
    rng = np.random.default_rng(1000 * o.seed + g0)
    t0 = time.time()
    with mp.get_context("fork").Pool(o.workers, study.init) as pool:
        g = g0
        while time.time() - t0 < 60 * o.minutes:
            t = time.time()
            Z = [m] + [np.clip(m + s * np.sqrt(C) * rng.standard_normal(n), 0, 1) for _ in range(o.pop - 1)]
            part = W[g % o.parts::o.parts]
            J, ok = np.zeros(len(Z)), np.zeros(len(Z), int)
            jobs = [(i, {**decode(z), **fixed}, r, w, o.core) for i, z in enumerate(Z) for r, w in part]
            for i, _, _, d in pool.imap_unordered(study.piece, jobs):
                J[i] += reward(d) / len(part)
                ok[i] += d["finished"]
            best = np.argsort(-J)[:mu]
            new = sum(a * Z[i] for a, i in zip(wt, best))
            y = (new - m) / s
            ps = (1 - cs) * ps + np.sqrt(cs * (2 - cs) * eff) * y / np.sqrt(C)
            C = np.clip((1 - cc) * C + cc * sum(a * ((Z[i] - m) / s) ** 2 for a, i in zip(wt, best)), .05, 10)
            s = float(np.clip(s * np.exp(.3 * (np.linalg.norm(ps) / np.sqrt(n) - 1)), .02, .25))
            m = new
            with open(o.out, "a") as f:
                f.write(json.dumps(dict(gen=g, part=g % o.parts, of=len(part), centre=round(float(J[0]), 3), centre_ok=int(ok[0]), best=round(float(J[best[0]]), 3), best_ok=int(ok[best[0]]), seconds=round(time.time() - t), s=s,
                                        kw=decode(Z[best[0]]), mean=decode(m), m=m.tolist(), C=C.tolist(), ps=ps.tolist())) + "\n")
            g += 1


if __name__ == "__main__":
    main()
