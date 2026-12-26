"""Everything the referee asks of the two cores, through their public functions only: the 32 frozen cases, the path vectors, leaving the trench, and the small probes.
Slow: use `cloud run`. python -m edgehold.validate.compare_cores.referee OUT.json [--jobs 5] [--cores ab]. Answers are kept, so it can be stopped and started again.
Then: ... referee OUT.json --table [ARBITER.json] prints markdown."""
import argparse
import json
import multiprocessing
import pathlib
import time
import traceback

import numpy as np

from ...sim.api import SNOWS
from . import ab, probes

ROOT = ab.ROOT


def _small(mod, what):
    if what == "paths":
        return probes.paths(mod, ROOT)
    if what.startswith("leaving"):
        return probes.leaving(mod, ROOT, (int(what.split()[1]),))
    if what == "press_down":
        return {f"{n} {d}": probes.press_down(mod, np.radians(d), SNOWS[n]) for n in ("recreational", "race") for d in (20, 45, 65)}
    if what == "cycles":
        return {f"{n} {d}": probes.cycles(mod, np.radians(d), SNOWS[n], side=2e-3, n=100).tolist() for n in ("recreational", "race") for d in (20, 45)}
    if what == "glide":
        return {f"{n} {d}": probes.straight_glide(mod, np.radians(d), snow=SNOWS[n], dt=1 / 416, nodes=41) for n in ("recreational", "race") for d in (10, 23)}
    if what == "bend":
        return probes.bend_test(mod, 100)["height"] - probes.bend_test(mod, 300)["height"]
    if what == "tangents":
        return {str(k): v for n in ("recreational", "race") for k, v in probes.tangents(mod, snow=SNOWS[n]).items()}


SMALL = ("paths", "leaving 416", "leaving 1664", "leaving 6656", "press_down", "cycles", "glide", "bend", "tangents")


def one(job):
    key, letter, c = job
    t = time.time()
    try:
        mod = ab.core(letter)
        r = _small(mod, c) if isinstance(c, str) else ab.answer(mod, c)
    except Exception:
        r = dict(failed=traceback.format_exc()[-600:])
    return key, r, time.time() - t


def table(got, arb):
    """Frozen cases, worst first: relative differences of the cores, and of each core against the reference."""
    cs = [c for c in ab.cases() if all(isinstance(got.get(f"{x} {ab.name(c)}"), dict) and "failed" not in got[f"{x} {ab.name(c)}"] for x in "ab")]
    A, B = ([got[f"{x} {ab.name(c)}"] for c in cs] for x in "ab")
    print("| Rung | Worst | Median | Case |\n|---|---|---|---|")
    for i, (w, name, d) in ab.compare(A, B, cs).items():
        print(f"| `{i}` | {w:.4f} | {np.median([x for x, _ in d]):.4f} | {name} |")
    print("\n| Case | depth A | depth B | depth ref | radius or brake A | B | ref |\n|---|---|---|---|---|---|---|")
    for c, a, b in sorted(zip(cs, A, B), key=lambda x: -ab.rel(x[1]["depth"], x[2]["depth"])):
        k, r = ("radius" if c["kind"] == "carve" else "brake"), arb.get("2.3 " + ab.name(c), {})
        f = lambda v, m=1: "" if v is None else f"{v * m:.3f}"
        print(f"| {ab.name(c)} | {a['depth']*1e3:.3f} | {b['depth']*1e3:.3f} | {f(r.get('depth'), 1e3)} | {a[k]:.3f} | {b[k]:.3f} | {f(r.get(k))} |")


if __name__ == "__main__":
    q = argparse.ArgumentParser()
    q.add_argument("out", type=pathlib.Path)
    q.add_argument("--jobs", type=int, default=5)
    q.add_argument("--cores", default="ab")
    q.add_argument("--table", nargs="?", const="", default=None)
    a = q.parse_args()
    got = json.loads(a.out.read_text()) if a.out.exists() else {}
    if a.table is not None:
        table(got, json.loads(pathlib.Path(a.table).read_text()) if a.table else {})
        raise SystemExit
    jobs = [(f"{x} {n}", x, c) for x in a.cores for n, c in [(s, s) for s in SMALL] + [(ab.name(c), c) for c in ab.cases()]]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with multiprocessing.Pool(a.jobs) as p:
        for k, r, t in p.imap_unordered(one, [j for j in jobs if j[0] not in got]):
            got[k] = r
            a.out.write_text(json.dumps(got, indent=1))
            print(k, f"{t:.0f} s", str(r)[:300], flush=True)
