"""Has a core converged? Free carve through trial() and commit(), smooth and rough snow, step and nodes halved one at a time.

python -m edgehold.validate.compare_cores.converge run DIR --core a [--jobs 10]
python -m edgehold.validate.compare_cores.converge table DIR

Rough snow: edgehold.sim.roughness, 1.5 mm rms (not a fitted value), 5 seeds. The rig is probes.Rig: edge held, all else free, recreational snow, 50 deg, 1000 N, 10 m/s."""
from __future__ import annotations

import argparse
import multiprocessing as mp
import pathlib

import numpy as np

from ...sim.api import SNOWS, Ski, Terrain
from . import ab, probes

RATES, NODES, SEEDS = (208, 416, 832, 1664, 3328), (21, 41, 81, 161), (1, 2, 3, 4, 5)
T0, T1 = 1.0, 2.0  # settle, record, s


def one(job):
    path, who, snow, edge, load, nodes, rate, seed = job
    if path.exists():
        return
    ter = Terrain()
    if seed:
        from ...sim.roughness import Roughness
        ter = Terrain(bump=Roughness(0.0015, seed))
    try:
        rig = probes.Rig(ab.core(who, steady=False).make(Ski(), SNOWS[snow], ter, nodes), np.radians(edge), load, 10.0, terrain=ter)
        rig.run(T0, 1 / rate, 1.0)
        n = len(rig.log)
        L = rig.run(T1, 1 / rate, 1.0)[n:]
        np.savez(path, t=L[:, 0], s=L[:, 1:6], u=L[:, 6:11], a=L[:, 11:16], f=L[:, 16:19], depth=L[:, 19], slip=L[:, 20], hard=rig.hard + rig.lost)
    except Exception as e:
        np.savez(path, error=repr(e)[:300])


def jobs(out, who, snows=("recreational",)):
    for snow in snows:
        for seed in (0, *SEEDS):
            grid = {(41, r) for r in RATES} | {(81, r) for r in RATES[1:]} | {(n, 1664) for n in NODES}
            for n, r in sorted(grid, key=lambda x: x[0] * x[1]):
                yield out / f"{who}_{snow}_n{n}_r{r}_s{seed}.npz", who, snow, 50.0, 1000.0, n, r, seed


def low(x, t, hz):
    """Low-pass by cutting the spectrum, on a 0.25 s cosine taper; returns the signal at 100 even times inside the record."""
    n = len(x)
    w = np.minimum(1, np.minimum(np.arange(n), np.arange(n)[::-1]) * (t[1] - t[0]) / 0.25)
    X = np.fft.rfft((x - x.mean()) * (0.5 - 0.5 * np.cos(np.pi * w)))
    f = np.fft.rfftfreq(n, t[1] - t[0])
    X[f > hz] = 0
    return np.interp(np.linspace(T0 + 0.3, T0 + T1 - 0.3, 400), t, np.fft.irfft(X, n))


def numbers(p):
    d = np.load(p)
    if "error" in d:
        return None
    v = np.hypot(d["u"][:, 0], d["u"][:, 1])
    k = np.abs(d["u"][:, 3])
    up = d["a"][:, 2]
    return dict(radius=float(v.mean() / k.mean()), depth=float(d["depth"].mean()), impulse=float(d["f"][:, 2].mean()), rms35=float(low(up, d["t"], 35).std()), low=low(up, d["t"], 10), vib=low(up, d["t"], 35), hard=int(d["hard"]))


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("what", choices=["run", "table"])
    a.add_argument("dir", type=pathlib.Path)
    a.add_argument("--core", default="a")
    a.add_argument("--jobs", type=int, default=4)
    a = a.parse_args(argv)
    if a.what == "run":
        a.dir.mkdir(parents=True, exist_ok=True)
        js = list(jobs(a.dir, a.core))
        one(js[0])
        with mp.Pool(a.jobs) as p:
            for i, _ in enumerate(p.imap_unordered(one, js)):
                print(i + 1, len(js), flush=True)
        return
    R = {tuple(p.stem.split("_")): numbers(p) for p in a.dir.glob(f"{a.core}_*.npz")}
    get = lambda n, r, s: R.get((a.core, "recreational", f"n{n}", f"r{r}", f"s{s}"))
    print("smooth snow: nodes, steps/s, radius, depth mm, mean normal force, unsolved steps")
    for (_, _, n, r, s), v in sorted(R.items(), key=lambda x: (x[0][2], int(x[0][3][1:]))):
        if s == "s0":
            print(n, r, "failed" if v is None else f"{v['radius']:.3f} {v['depth']*1e3:.3f} {v['impulse']:.1f} {v['hard']}")
    rms = lambda x: float(np.sqrt((x**2).mean()))
    print("rough snow: change against the finer run, mean over seeds (worst seed)")
    pairs = [((41, r), (41, 2 * r)) for r in RATES[:-1]] + [((81, r), (81, 2 * r)) for r in RATES[1:-1]] + [((n, 1664), (2 * n - 1, 1664)) for n in NODES[:-1]]
    for (n, r), (n2, r2) in pairs:
        o = []
        for s in SEEDS:
            x, y = get(n, r, s), get(n2, r2, s)
            if x and y:
                o.append([abs(x["radius"] / y["radius"] - 1), abs(x["impulse"] / y["impulse"] - 1), abs(x["depth"] / y["depth"] - 1), rms(x["low"] - y["low"]) / rms(y["low"]), rms(x["vib"] - y["vib"]) / rms(y["vib"])])
        if o:
            o = np.array(o)
            print(f"{n} nodes {r}/s -> {n2} nodes {r2}/s, {len(o)} seeds: " + ", ".join(f"{k} {100*m:.2f} ({100*w:.2f}) %" for k, m, w in zip(("radius", "impulse", "depth", "acc <10 Hz", "acc <35 Hz"), o.mean(0), o.max(0))))


if __name__ == "__main__":
    main()
