"""Run one style over slopes and start speeds and score the turn shape. python -m edgehold.sim.skier.grid carve,skid --set tune --core fast --workers 4 [--gains FILE] [--out OUT.json]"""
import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import BASES
from .run import run
from .shape import CHECK, LIMITS, TUNE, shapes, spread, verdicts


def one(job):
    """One run: its turns with shape and measured style, how it ended, speeds."""
    style, slope, speed, seed, core, T, gains, change = job
    from dataclasses import replace

    from ..api import Ski
    from . import SETTLE, to_motion
    from .body import BODY
    from .control import GAINS
    intent = replace(BASES[style][0], noise=0.05, first=1 if seed % 2 == 0 else -1, **(change or {}))
    row = dict(style=style, slope=slope, speed=speed, seed=seed)
    try:
        o, c, b = run(intent, core=core, speed=speed, slope=slope, T=T, seed=seed, gains=gains)
        m = to_motion(o, c, Ski(), dict(kind="simulated", params=dict(body=BODY, gains=GAINS)))
    except RuntimeError as e:
        return row | dict(fall=str(e), t=0.0, turns=[])
    turns = shapes(m)
    for r in turns:  # the measured style of the turn that overlaps most
        k = max(m.turns, key=lambda k: min(k["t1"], r["t1"]) - max(k["t0"], r["t0"]), default=None)
        r.update({n: k[n] for n in ("style", "slip_deg", "radius_ratio", "attack_deg", "radius")} if k else dict(style=None))
    v = np.linalg.norm(m.v.mean(1), axis=1)
    return row | dict(fall=o["fall"], t=float(o["t"][-1]), stopped=m.meta["stopped"], v_end=float(v[-1]), v_mean=float(v.mean()), fails=int(b.fails), turns=turns)


def sweep(style, where, core="fast", seeds=1, T=16.0, workers=4, gains=None, change=None):
    jobs = [(style, a, v, s, core, T, gains, change) for a, v in where for s in range(seeds)]
    if workers == 1:
        return [one(j) for j in jobs]
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(one, jobs))


def table(rows, style):
    """Text: one line per condition, then the shape against the limits."""
    out = []
    for r in rows:
        k = spread(r["turns"])
        g = lambda n: k[n]["p50"] if n in k else float("nan")
        kinds = "".join((x["style"] or "?")[0] for x in r["turns"])
        out.append(f"{r['slope']:4.0f} deg {r['speed']:5.1f} m/s s{r['seed']}: {len(r['turns']):2d} turns {kinds:12s} T {g('turn_s'):.2f} peak {g('peak_at'):.2f} held {g('held'):.2f} sw {g('switch_share'):.2f} lag {g('boot_lag_size_s'):.3f} "
                   f"edge {g('peak_edge_deg'):3.0f} spare {g('spare_deg'):5.1f} out {g('outside_share'):.2f} v {r.get('v_mean', 0):4.1f}->{r.get('v_end', 0):4.1f}" + (f"  FALL {r['fall']} at {r['t']:.1f}" if r["fall"] else "") + ("  stopped" if r.get("stopped") else ""))
    every = [t for r in rows for t in r["turns"]]
    out.append(f"{style}: {len(every)} turns, {sum(bool(r['fall']) for r in rows)} falls in {len(rows)} runs; " + ", ".join(f"{k} {v:.2f} {'hit' if ok else 'MISS'}" for k, (v, ok) in verdicts(every, "skid" if style != "carve" else "carve").items()))
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("styles")
    p.add_argument("--set", default="tune", choices=("tune", "check"))
    p.add_argument("--core", default="fast"), p.add_argument("--workers", type=int, default=4), p.add_argument("--seeds", type=int, default=1), p.add_argument("--duration", type=float, default=16.0)
    p.add_argument("--gains"), p.add_argument("--change"), p.add_argument("--out")
    a = p.parse_args()
    res = {}
    for s in a.styles.split(","):
        res[s] = sweep(s, TUNE if a.set == "tune" else CHECK, a.core, a.seeds, a.duration, a.workers, json.loads(a.gains) if a.gains else None, json.loads(a.change) if a.change else None)
        print(table(res[s], s), flush=True)
        if a.out:
            os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
            json.dump(res, open(a.out, "w"), default=float)


if __name__ == "__main__":
    main()
