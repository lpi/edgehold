"""Simulated band levels along the ski: many short pieces of the script in parallel, any amplitude, seed, mesh and rate.

  python -m edgehold.sim.roughness.predict sweep OUT.npz --amp 0.001 0.002 --seeds 0 1 --jobs 10 [--nodes 81] [--rate 1664] [--set leg_k=6000] [--thin 3]
  python -m edgehold.sim.roughness.predict fit SWEEP.npz...         one amplitude from runs 4 and 5, underfoot sensor only
  python -m edgehold.sim.roughness.predict freeze SWEEP.npz...      several seeds, amplitudes on both sides: writes prediction.json, which rung r5a scores

Every piece is PIECE seconds long after SETTLE seconds of run-in, starts on fresh snow, and gives band powers through real.Levels, the code that also reads the real runs."""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import pathlib
import time

import numpy as np

from ..api import SNOWS, SNOWS_SWEEP
from . import SLOPE, Roughness, real

PIECE, SETTLE = 12.0, 1.5
SHORT = 0.6  # s: windows for the question whether skidding shakes more than carving
FILE = pathlib.Path(__file__).with_name("prediction.json")
FIT_WEIGHT = np.array([1 / 4.0, 1 / 3.0, 1 / 3.0])  # each band's error counts against its limit in CRITERIA.md
_bumps = {}


def pieces(thin=1):
    """(run, start) of the pieces of both development scripts; thin = 3 takes every third, spread evenly, for sensitivity work."""
    from .script import Script
    out = [(r, SETTLE + k * PIECE) for r in real.DEV for k in range(int((Script(r).T - SETTLE) // PIECE)) if SETTLE + (k + 1) * PIECE + 0.1 < Script(r).T]
    return out[thin // 2::thin]


def one(job):
    """Simulate one piece and reduce it. job: dict(run, start, amp, seed, core, nodes, rate, rider={}, ski={}, snow=name, script={}, slope=...)"""
    from dataclasses import replace

    from .rider import BONAFIDE, Rider, shake
    from .script import Arc, Script
    key = (job["seed"], job.get("w", SLOPE))
    if key not in _bumps:
        _bumps.clear()
        _bumps[key] = Roughness(0.002, seed=job["seed"], slope=key[1])
    t = time.process_time()
    s = Arc(SETTLE + PIECE + 0.1, **job["arc"]) if "arc" in job else Script(job["run"], job["start"] - SETTLE, job["start"] + PIECE + 0.1, **job.get("script", {}))
    snow = (SNOWS | SNOWS_SWEEP)[job.get("snow", "recreational")]
    base = _bumps[key].scaled(job["amp"])
    ox, oy = 131.7 * job["start"], 57.3 * job["run"] * job["start"]  # every piece meets another part of the surface
    r = shake(job["core"], s, lambda x, y: base(x + ox, y + oy), replace(Rider(), **job.get("rider", {})), replace(BONAFIDE, **job.get("ski", {})), snow, job["nodes"], job["rate"])
    k = round(SETTLE * r["fs"])
    acc = real.clip(r["acc"][k:])
    n, z = real.Levels().add(acc, r["fs"]), real.Levels(signal="z").add(acc, r["fs"])
    w = np.hanning(len(acc))[:, None]
    wide = 2 * np.abs(np.fft.rfft((acc[..., 2] - acc[..., 2].mean(0)) * w, axis=0)) ** 2 / (r["fs"] * (w ** 2).sum())
    f = np.fft.rfftfreq(len(acc), 1 / r["fs"])
    bins = np.arange(0, 401)  # 1 Hz bins for plots above 30 Hz
    wide = np.array([wide[(f >= b) & (f < b + 1)].mean(0) for b in bins])
    foot = r["foot"][k:]
    from ...analysis.filters import bandpass
    m = round(SHORT * r["fs"])
    b = bandpass(acc[:, real.FOOT, 2], r["fs"], 8.5, 35.0)[: len(acc) // m * m].reshape(-1, m)
    mid = job["start"] + (np.arange(len(b)) + 0.5) * SHORT
    return dict(P=np.array(n.P).reshape(-1, 3, 10), Pz=np.array(z.P).reshape(-1, 3, 10), spec=np.array(n.spec), specz=np.array(z.spec), wide=wide, cpu=time.process_time() - t, failed=r["failed"] / r["stages"],
                air=float((foot[:, 5] <= 0).mean()), load=float(foot[:, 5].mean()), depth=float(np.median(foot[:, 6])), clipped=n.clipped(True), short_t=mid, short=(b ** 2).mean(1))


def sweep(cases, jobs=1, say=print):
    """cases: list of dicts for one(). Returns their results in order; a crash is kept as its text."""
    t = time.time()
    with mp.get_context("spawn").Pool(jobs, maxtasksperchild=20) as pool:
        out = []
        for i, r in enumerate(pool.imap(_safe, cases)):
            out.append(r)
            if i % 10 == 0 or isinstance(r, str):
                say(f"{i + 1}/{len(cases)} {time.time() - t:.0f} s " + (r if isinstance(r, str) else f"cpu {r['cpu']:.0f} s, failed stages {r['failed']:.4f}"), flush=True)
    return out


def _safe(job):
    try:
        return one(job)
    except Exception as e:
        return f"CRASH {type(e).__name__}: {e} in {job}"


def level(results, key="P"):
    """dB per band and position over the windows of many pieces."""
    return 10 * np.log10(np.concatenate([r[key] for r in results]).mean(0))


def real_levels(runs, signal="norm"):
    out = {}
    for run in runs:
        t, acc, gyro = real.load(run)
        out[run] = real.Levels(signal=signal)
        for s in real.segments(t):
            out[run].add(acc[s], real.FS, gyro[s], t[s.start])
    return out


def fit(amps, foot_levels, real_foot):
    """Amplitude that brings the three underfoot band levels closest to the development runs. foot_levels: (amplitudes, 3) dB; real_foot: (runs, 3) dB."""
    a = np.log(np.asarray(amps))
    fine = np.linspace(a[0], a[-1], 400)
    model = np.stack([np.interp(fine, a, foot_levels[:, b]) for b in range(3)], 1)
    cost = (((model[:, None] - real_foot[None]) * FIT_WEIGHT) ** 2).sum((1, 2))
    i = int(cost.argmin())
    return float(np.exp(fine[i])), model[i], bool(0 < i < len(fine) - 1)


def noise(total_db, seed=0, seconds=120, fs=real.FS):
    """The dumb model: independent white noise on every axis of every sensor plus 1 g, as strong underfoot (0.5 to 30 Hz) as asked. Returns (levels of |a|, levels of z)."""
    rng = np.random.default_rng(seed)
    x = rng.standard_normal((int(seconds * fs), 10, 3))
    s, up = 1.5, np.array([0, 0, 1.0])
    for _ in range(12):
        L = real.Levels().add(real.clip(s * x + up), fs)
        tot = 10 * np.log10((10 ** (L.level()[:, real.FOOT] / 10)).sum())
        s *= 10 ** ((total_db - tot) / 20)
    return L.level(), real.Levels(signal="z").add(real.clip(s * x + up), fs).level()


def main():
    p = argparse.ArgumentParser(prog="edgehold.sim.roughness.predict")
    sub = p.add_subparsers(dest="do", required=True)
    q = sub.add_parser("sweep")
    q.add_argument("out")
    q.add_argument("--amp", type=float, nargs="+", required=True)
    q.add_argument("--seeds", type=int, nargs="+", default=[0])
    q.add_argument("--core", default="a")
    q.add_argument("--nodes", type=int, default=81)
    q.add_argument("--rate", type=float, default=1664.0)
    q.add_argument("--snow", default="recreational", choices=list(SNOWS | SNOWS_SWEEP))
    q.add_argument("--w", type=float, default=SLOPE)
    q.add_argument("--thin", type=int, default=1)
    q.add_argument("--jobs", type=int, default=1)
    q.add_argument("--set", nargs="*", default=[], help="rider values, or ski.NAME, or script.NAME")
    q = sub.add_parser("arcs", help="steady turns, one edge, radius and speed, more and more skidding")
    q.add_argument("out")
    q.add_argument("--amp", type=float, required=True)
    q.add_argument("--attacks", type=float, nargs="+", default=[0, 5, 10, 20, 30], help="degrees")
    q.add_argument("--edge", type=float, default=25.0)
    q.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3])
    q.add_argument("--jobs", type=int, default=1)
    for name in ("fit", "freeze"):
        sub.add_parser(name).add_argument("files", nargs="+")
    a = p.parse_args()
    if a.do == "sweep":
        extra = {"rider": {}, "ski": {}, "script": {}}
        for kv in a.set:
            k, v = kv.split("=")
            where, k = k.split(".") if "." in k else ("rider", k)
            extra[where][k] = float(v)
        cases = [dict(run=r, start=t, amp=x, seed=s, core=a.core, nodes=a.nodes, rate=a.rate, snow=a.snow, w=a.w, **extra) for x in a.amp for s in a.seeds for r, t in pieces(a.thin)]
        res = sweep(cases, a.jobs)
        np.savez_compressed(a.out, cases=json.dumps(cases), res=np.array(res, dtype=object))
        bad = [r for r in res if isinstance(r, str)]
        print(len(res), "pieces,", len(bad), "crashed")
        return
    if a.do == "arcs":
        cases = [dict(run=4, start=10.0 * (s + 1), amp=a.amp, seed=s, core="a", nodes=81, rate=1664.0, arc=dict(edge=np.radians(a.edge), attack=np.radians(d))) for d in a.attacks for s in a.seeds]
        res = sweep(cases, a.jobs)
        np.savez_compressed(a.out, cases=json.dumps(cases), res=np.array(res, dtype=object))
        return
    cases, res = [], []
    for f in a.files:
        z = np.load(f, allow_pickle=True)
        cases += json.loads(str(z["cases"]))
        res += list(z["res"])
    keep = [i for i, r in enumerate(res) if not isinstance(r, str)]
    print(f"{len(res)} pieces, {len(res) - len(keep)} crashed")
    amps = sorted({c["amp"] for c in cases})
    pick = lambda **k: [res[i] for i in keep if all(cases[i][q] == v for q, v in k.items())]
    dev = real_levels(real.DEV)
    foot = np.array([level(pick(amp=x))[:, real.FOOT] for x in amps])
    truth = np.array([dev[r].level()[:, real.FOOT] for r in real.DEV])
    for x, l in zip(amps, foot):
        print(f"  amplitude {1000 * x:5.2f} mm: underfoot {np.round(l, 1)} dB, minus runs 4 and 5 {np.round(l - truth, 1).tolist()}")
    if len(amps) > 1:
        best, model, inside = fit(amps, foot, truth)
        print(f"fitted amplitude {1000 * best:.2f} mm{'' if inside else ' (AT THE END OF THE GRID)'}, underfoot {np.round(model, 1)}")
    if a.do == "freeze":
        # Same seeds at every amplitude; the levels at the fitted one are read between its two neighbours, linear in dB against log amplitude
        if len(amps) < 2 or not inside:
            p.error("freeze needs amplitudes on both sides of the fitted one")
        seeds = sorted({c["seed"] for c in cases})
        hi = next(i for i, x in enumerate(amps) if x >= best)
        w = np.log(best / amps[hi - 1]) / np.log(amps[hi] / amps[hi - 1])
        mix = lambda key, **k: (1 - w) * level(pick(amp=amps[hi - 1], **k), key) + w * level(pick(amp=amps[hi], **k), key)
        by = np.array([[mix(k, seed=s) for k in ("P", "Pz")] for s in seeds])
        FILE.write_text(json.dumps(dict(amplitude_m=round(best, 6), between_m=amps[hi - 1:hi + 1], slope=cases[0]["w"], seeds=seeds, case={k: v for k, v in cases[0].items() if k not in ("run", "start", "seed", "amp")},
                                        pieces=len(res), crashed=len(res) - len(keep), norm_db=mix("P").round(3).tolist(), z_db=mix("Pz").round(3).tolist(),
                                        seed_sd_norm_db=by[:, 0].std(0, ddof=1).round(3).tolist(), seed_sd_z_db=by[:, 1].std(0, ddof=1).round(3).tolist(),
                                        x_m=real.X_M.tolist(), dev_db={str(r): dev[r].level().round(3).tolist() for r in real.DEV}), indent=1))
        print("wrote", FILE)


if __name__ == "__main__":
    main()
