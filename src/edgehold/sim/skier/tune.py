"""Search for the ONE gain set. python -m edgehold.sim.skier.tune OUT.json --core fast --gens 60 --workers 10 [--start OTHER.json]

A plain CMA-ES in the logarithm of every gain. The cost is the mean over all styles and start speeds of: falling (dear, cheaper the later it happens), distance
of the body from its planned line and of the trunk from upright, nervous edging, and missing what the style asks for. All of it is our own model: this makes a skier that stands, not evidence."""
import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from ...frames import edge_angle
from ..api import Ski
from .body import BODY
from .control import D, GAINS, Intent
from .run import run

STYLES = dict(
    carve=(Intent(), 7.0),
    steep=(Intent(), 12.0),
    skid=(Intent(pivot=18 * D, radius=11.0, lean_max=35 * D), 10.0),
    hold=(Intent(plan="traverse", heading=55 * D, pivot=20 * D), 12.0),
    wedge=(Intent(plan="straight", toe=14 * D, wedge_edge=14 * D, stance=0.5), 6.0),
    wturn=(Intent(plan="straight", toe=14 * D, wedge_edge=14 * D, stance=0.5, load_bias=0.08), 6.0),
)
UNIT = ("yaw_feet", "hold_at")  # shares, at most 1
CASES = [("carve", 6.5, 14.0), ("carve", 8.0, 15.0), ("carve", 9.5, 15.0), ("carve", 7.5, 13.0), ("steep", 8.0, 16.0), ("skid", 6.0, 15.0), ("skid", 8.5, 15.0), ("hold", 6.0, 15.0)]  # style, start speed, sidecut


def cost(case, gains, core="fast", T=14.0, **kw):
    style, speed, sidecut = case
    intent, slope = STYLES[style]
    try:
        o, c, b = run(intent, core=core, speed=speed, slope=slope, T=T, gains=gains, ski=Ski(sidecut=sidecut), **kw)
    except Exception as e:  # a crash is a fall at once
        return 26.0, dict(fall=repr(e)[:80], t=0.0)
    t, L = o["t"], o["log"]
    m = t > 1.5
    J = 0.0
    if o["fall"]:
        J += 6 + 20 * (1 - t[-1] / T)
    if m.sum() < 100:
        return J, dict(fall=o["fall"], t=float(t[-1]))
    q = o["q"][m][:, 1:]
    th = edge_angle(q, np.broadcast_to(o["n"], q.shape[:-1] + (3,)))
    err = np.sqrt(np.mean(L["rollerr"][m] ** 2)) / 2 + np.sqrt(np.mean((L["y"] - L["yref"])[m] ** 2))
    jerk = np.sqrt(np.mean((np.diff(th, axis=0) / o["dt"]) ** 2))  # rad/s
    at = o["info"][m][:, :, 1]
    N = np.maximum(o["F"][m] @ o["n"], 0)
    w = N / np.maximum(N.sum(1, keepdims=True), 1)
    mis = 0.0
    if style == "carve":
        mis = np.degrees(np.mean((np.abs(at) * w).sum(1))) / 2
    elif style in ("skid", "hold"):
        a = (np.abs(at) * w).sum(1)
        mis = np.degrees(abs(a.mean() - intent.pivot) + a.std()) / 6
    J += min(err / 0.08, 5) + min(jerk / 1.5, 5) + min(mis, 5) + 0.5 * np.std(o["F"][m].sum(1) @ o["n"]) / 300
    return J, dict(fall=o["fall"], t=float(t[-1]), err=float(err), jerk=float(jerk), mis=float(mis))


def _job(a):
    return cost(*a[:-1], **a[-1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--core", default="fast")
    ap.add_argument("--gens", type=int, default=60)
    ap.add_argument("--pop", type=int, default=20)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--start")
    ap.add_argument("--sigma", type=float, default=0.35)
    ap.add_argument("--T", type=float, default=12.0)
    ap.add_argument("--cases")
    ap.add_argument("--rate", type=float, default=416.0)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    g0 = {**GAINS, **{k: BODY[k] for k in ("k_hip", "c_hip", "c_len", "k_twist", "c_twist", "k_feet", "c_feet")}}
    if a.start:
        g0.update(json.load(open(a.start))["gains"])
    cases = [c for c in CASES if not a.cases or c[0] in a.cases.split(",")]
    names = [k for k in g0 if g0[k] > 0]  # a gain of zero stays zero
    n, rng = len(names), np.random.default_rng(a.seed)
    mean, sig, C, ps, pc = np.zeros(n), a.sigma, np.eye(n), np.zeros(n), np.zeros(n)
    lam, mu = a.pop, a.pop // 2
    w = np.log(mu + 0.5) - np.log(np.arange(1, mu + 1))
    w /= w.sum()
    mueff = 1 / (w**2).sum()
    cs, cc = (mueff + 2) / (n + mueff + 5), (4 + mueff / n) / (n + 4 + 2 * mueff / n)
    c1, cmu = 2 / ((n + 1.3) ** 2 + mueff), min(1 - 2 / ((n + 1.3) ** 2 + mueff), 2 * (mueff - 2 + 1 / mueff) / ((n + 2) ** 2 + mueff))
    damp, chi = 1 + cs, np.sqrt(n) * (1 - 1 / (4 * n) + 1 / (21 * n * n))
    dec = lambda x: {**g0, **{k: float(min(g0[k] * np.exp(v), 1.0) if k in UNIT else g0[k] * np.exp(v)) for k, v in zip(names, x)}}
    best = (np.inf, None)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with ProcessPoolExecutor(a.workers) as ex:
        for gen in range(a.gens):
            ev, B = np.linalg.eigh(C)
            ev = np.sqrt(np.maximum(ev, 1e-12))
            Z = rng.standard_normal((lam, n))
            Yy = (Z * ev) @ B.T
            Xs = mean + sig * Yy
            if gen == 0:
                Xs[0] = Yy[0] = 0
            jobs = [(c, dec(x), a.core, a.T, dict(dt=1 / a.rate)) for x in Xs for c in cases]
            r = list(ex.map(_job, jobs, chunksize=1))
            J = np.array([k[0] for k in r]).reshape(lam, -1)
            score = J.mean(1)
            o = np.argsort(score)
            if score[o[0]] < best[0]:
                best = (score[o[0]], dec(Xs[o[0]]))
                json.dump(dict(cost=best[0], gains=best[1], core=a.core, cases=cases, gen=gen, per_case={f"{c[0]} {c[1]}": [float(J[o[0], i]), r[o[0] * len(cases) + i][1]] for i, c in enumerate(cases)}), open(a.out, "w"), indent=1)
            y = w @ Yy[o[:mu]]
            mean = mean + sig * y
            ps = (1 - cs) * ps + np.sqrt(cs * (2 - cs) * mueff) * (B @ ((B.T @ y) / ev))
            hs = np.linalg.norm(ps) / np.sqrt(1 - (1 - cs) ** (2 * gen + 2)) < (1.4 + 2 / (n + 1)) * chi
            pc = (1 - cc) * pc + hs * np.sqrt(cc * (2 - cc) * mueff) * y
            C = (1 - c1 - cmu) * C + c1 * np.outer(pc, pc) + cmu * (Yy[o[:mu]].T * w) @ Yy[o[:mu]]
            sig *= np.exp((cs / damp) * (np.linalg.norm(ps) / chi - 1))
            falls = sum(k[1]["fall"] is not None for k in r[o[0] * len(cases):(o[0] + 1) * len(cases)])
            print(f"gen {gen} best {score[o[0]]:.2f} median {np.median(score):.2f} sigma {sig:.2f} falls of best {falls}/{len(cases)}", flush=True)


if __name__ == "__main__":
    main()
