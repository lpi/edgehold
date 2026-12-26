"""Search for the ONE gain set. python -m edgehold.sim.skier.tune OUT.json --core fast --gens 60 --workers 10 [--start OTHER.json]

A plain CMA-ES in the logarithm of every gain. The cost is the mean over all styles and start speeds of: falling (dear, cheaper the later it happens), distance
of the body from its planned line and of the trunk from upright, nervous edging, and missing what the style asks for. All of it is our own model: this makes a skier that stands, not evidence."""
import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np

from ...frames import edge_angle
from ..api import Ski
from .body import BODY
from . import BASES, to_motion
from .control import GAINS
from .run import run
from .shape import LIMITS, ONLY_CARVE, shapes, spread

# style, slope deg, start speed m/s, seconds, what else is asked. Only slopes and speeds of shape.TUNE for linked turns; the rest are the steady cases
CASES = [("carve", 8.0, 8.0, 12.0, {}), ("carve", 8.0, 11.0, 11.0, {}), ("carve", 12.0, 8.0, 11.0, {}), ("steep", 12.0, 11.0, 11.0, {}), ("steep", 18.0, 8.0, 11.0, {}), ("steep", 18.0, 14.0, 10.0, {}), ("skid", 8.0, 8.0, 14.0, {}),
         ("skid", 12.0, 14.0, 14.0, {}), ("skid", 18.0, 11.0, 14.0, {}), ("hold", 12.0, 6.0, 8.0, {}), ("wedge", 6.0, 4.5, 7.0, {}), ("wedge", 6.0, 4.5, 6.0, dict(load_bias=0.08)),
         ("steep", 12.0, 11.0, 11.0, dict(edge_loss=0.12)), ("steep", 12.0, 8.0, 12.0, dict(turn_to=1.15)), ("steep", 18.0, 11.0, 10.0, dict(early_release=0.35))]  # with something changed: only staying up counts
SEARCHED = ("roll_p", "roll_d", "pitch_p", "pitch_d", "turn_p", "turn_d", "edge_slow", "edge_fb", "edge_max", "edge_roll", "hold_fb", "bend", "spare", "slide_eps", "feel_tau", "yaw_p", "yaw_d", "steer", "yaw_m", "cop_yaw",
            "edge_y", "edge_yd", "swing", "couple", "share_tau", "edge_tau", "change", "wide", "lost_at", "k_twist", "c_twist",
            "follow", "face_cop", "split", "toe_yaw", "turn_max")


def miss(rows, style):
    """How far the median shape lies from the middle of its limits: 0 within the inner half, 1 at a limit."""
    k = spread(rows, LIMITS)
    J = {}
    for n, (lo, hi) in LIMITS.items():
        if n not in k or n == "boot_lag_size_s" or (n in ONLY_CARVE and style != "carve"):  # the lag is put in from outside, there is nothing to tune
            continue
        J[n] = float(min(max(abs(k[n]["p50"] - (lo + hi) / 2) / ((hi - lo) / 2) - 0.5, 0) * 2, 4))
    return J


def cost(case, gains, core="fast", seed=0, **kw):
    style, slope, speed, T, change = case
    if core == "fast":
        kw = dict(rough=0.35) | kw
    try:
        o, c, b = run(replace(BASES[style][0], noise=0.05, first=1 if seed % 2 == 0 else -1, **change), core=core, speed=speed, slope=slope, T=T, gains=gains, seed=seed, **kw)
    except Exception as e:  # a crash is a fall at once
        return 40.0, dict(fall=repr(e)[:80], t=0.0)
    t, L = o["t"], o["log"]
    m = t > 1.5
    J = 10 + 20 * (1 - t[-1] / T) if o["fall"] else 0.0
    if m.sum() < 100:
        return J, dict(fall=o["fall"], t=float(t[-1]))
    q = o["q"][m][:, 1:]
    th = edge_angle(q, np.broadcast_to(o["n"], q.shape[:-1] + (3,)))
    roll, off = np.degrees(np.sqrt(np.mean(L["rollerr"][m] ** 2))), np.sqrt(np.mean((L["y"] - L["yref"])[m] ** 2))
    jerk = np.sqrt(np.mean((np.diff(th, axis=0) / o["dt"]) ** 2))  # rad/s
    N = np.maximum(o["F"][m] @ o["n"], 0)
    w = N / np.maximum(N.sum(1, keepdims=True), 1)
    away = np.degrees(np.abs(np.abs((o["info"][m][:, :, 1] * w).sum(1)) - np.abs(L["piv"][m]))).mean()  # ski angle that the plan does not have
    twist = np.degrees(np.sqrt(np.mean(L["yawerr"][m] ** 2)))  # trunk against skis; skiers A to C stay within 25 deg for 90 % of the time
    part = dict(roll=roll / 8, twist=twist / 25, off=off / 0.03, jerk=jerk / 2, away=away / 4)
    J += sum(min(x, 4) for x in part.values())
    if BASES[style][0].plan == "turns" and not change:
        rows = shapes(to_motion(o, c, Ski(), dict(kind="simulated", params=dict(body=BODY))))
        s = miss(rows, style)
        J += sum(s.values()) if rows else 6.0
        part |= s | dict(turns=len(rows))
    return float(J), dict(fall=o["fall"], t=float(t[-1]), **{k: round(float(v), 2) for k, v in part.items()})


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
    ap.add_argument("--cases")
    ap.add_argument("--rate", type=float, default=208.0)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    g0 = {**GAINS, **{k: BODY[k] for k in ("k_hip", "c_hip", "c_len", "k_twist", "c_twist", "k_feet", "c_feet")}}
    if a.start:
        g0.update(json.load(open(a.start))["gains"])
    cases = [c for c in CASES if not a.cases or c[0] in a.cases.split(",")]
    names = [k for k in SEARCHED if g0[k] > 0]
    n, rng = len(names), np.random.default_rng(a.seed)
    mean, sig, C, ps, pc = np.zeros(n), a.sigma, np.eye(n), np.zeros(n), np.zeros(n)
    lam, mu = a.pop, a.pop // 2
    w = np.log(mu + 0.5) - np.log(np.arange(1, mu + 1))
    w /= w.sum()
    mueff = 1 / (w**2).sum()
    cs, cc = (mueff + 2) / (n + mueff + 5), (4 + mueff / n) / (n + 4 + 2 * mueff / n)
    c1, cmu = 2 / ((n + 1.3) ** 2 + mueff), min(1 - 2 / ((n + 1.3) ** 2 + mueff), 2 * (mueff - 2 + 1 / mueff) / ((n + 2) ** 2 + mueff))
    damp, chi = 1 + cs, np.sqrt(n) * (1 - 1 / (4 * n) + 1 / (21 * n * n))
    dec = lambda x: {**g0, **{k: float(g0[k] * np.exp(v)) for k, v in zip(names, x)}}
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
            jobs = [(c, dec(x), a.core, a.seed * 1000 + gen, dict(dt=1 / a.rate)) for x in Xs for c in cases]  # one seed for a whole generation, a new one for the next
            r = list(ex.map(_job, jobs, chunksize=1))
            J = np.array([k[0] for k in r]).reshape(lam, -1)
            score = J.mean(1)
            o = np.argsort(score)
            if True:  # seeds change, so costs of different generations do not compare: keep the middle of the cloud, which is the best guess
                best = (score[o[0]], dec(mean))
                json.dump(dict(cost=best[0], gains=best[1], best_of_gen=dec(Xs[o[0]]), core=a.core, cases=cases, gen=gen, per_case={f"{c[0]} {c[1]} {c[2]}": [float(J[o[0], i]), r[o[0] * len(cases) + i][1]] for i, c in enumerate(cases)}), open(a.out, "w"), indent=1)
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
