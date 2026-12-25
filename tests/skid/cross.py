"""Library runs (drawn or edited real motion, by b1-scenarios) through sensor model, attitude and skid. One JSON line per run; score.py reads them.
    uv run python tests/skid/cross.py list N DIR            copy N seeds per case and source from the library into DIR, with an index
    uv run python tests/skid/cross.py run DIR OUT.jsonl [procs]"""
import json
import pathlib
import shutil
import sys
import warnings
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent))
warnings.filterwarnings("ignore")
CASES = ("healthy", "speed_only", "brake_on_purpose", "skidded_entry", "stem", "wedge", "safety_wedge", "flat_inside", "uneven_rhythm")
SENSORS = (("band", False), ("band", True), ("band50", True))


WASH = ("washout_edge", "washout_early", "washout_late", "washout_load", "washout_ice")


def pick(n, out, cases=CASES, sources=("drawn", "edited"), strengths=None):
    """n skiers per case, faults at their strongest unless strengths are given, and always the healthy partner."""
    from edgehold.sim.scenarios import ROOT, manifest
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    R = manifest()["runs"]
    by = {r["id"]: r for r in R}
    want = {}
    for src in sources:
        for c in cases:
            for top in strengths or [max(r["strength"] for r in R if r["source"] == src and r["case"] == c)]:
                k = [r for r in R if r["source"] == src and r["case"] == c and r["run"] == 0 and r["strength"] == top]
                for r in k[:: max(1, len(k) // n)][:n]:
                    want[r["id"]] = r
                    if r["healthy"] in by:
                        want[r["healthy"]] = by[r["healthy"]]
    for r in want.values():
        shutil.copy(pathlib.Path(ROOT) / r["path"], out / f"{r['id']}.motion.npz")
    json.dump(list(want.values()), open(out / "index.json", "w"))
    print(len(want), "runs")


def one(a):
    from edgehold.analysis.attitude import attitude
    from edgehold.analysis.skid import run_level, skid
    from edgehold.analysis.types import TurnSeg
    from edgehold.motion import Motion
    from edgehold.sim.render import render
    from signals import clocks
    from sources import truth
    from washout import extra_turning
    path, r, grade, red, seed = a
    row = dict(id=r["id"], source=r["source"], case=r["case"], strength=r["strength"], healthy=r["healthy"], grade=grade, red=red)
    try:
        m = Motion.load(path)
        q = render(m, grade, seed=seed, red=red, chatter=0.5, lowpass=False)
        rng = np.random.default_rng(seed)
        T = [TurnSeg(x["t0"] + rng.normal(0, .05), x["t1"] + rng.normal(0, .05), x["dir"], 0.9) for x in q.motion.turns]
        c = clocks(q.recording)
        A = attitude(q.recording, c)
        S = skid(q.recording, c, A, T)
        L = run_level(S)
        row["run"] = dict(cls=L.cls, conf=L.confidence, **{k: L.signals.get(k) for k in ("slip_deg", "slip_sd_deg", "toe_in_deg", "toe_in_sd_deg")})
        row["turns"] = [dict(truth=truth(q.motion, x), style=x["style"], cls=s.cls, conf=s.confidence, dir=x["dir"], fault=x["fault"], extra=extra_turning(A["right" if x["dir"] == "left" else "left"], t),
                             late_swing=x.get("truth", {}).get("late_swing", float("nan")), **s.signals) for x, s, t in zip(q.motion.turns, S, T)]
    except Exception as e:
        row["error"] = repr(e)
    return row


def run(d, out, procs=5, sensors=SENSORS):
    d = pathlib.Path(d)
    J = [(str(d / f"{r['id']}.motion.npz"), r, g, red, i) for i, r in enumerate(json.load(open(d / "index.json"))) for g, red in sensors]
    done = {(x["id"], x["grade"], x["red"]) for x in map(json.loads, open(out))} if pathlib.Path(out).exists() else set()
    J = [j for j in J if (j[1]["id"], j[2], j[3]) not in done]
    with Pool(int(procs)) as p, open(out, "a") as f:
        for x in p.imap_unordered(one, J):
            f.write(json.dumps(x, default=float) + "\n")
            f.flush()


if __name__ == "__main__":
    what = dict(list=lambda n, d: pick(int(n), d), run=run, washlist=lambda n, d: pick(int(n), d, WASH, strengths=(0.5, 1.0)), washrun=lambda *a: run(*a, sensors=(("band", True),)))
    what[sys.argv[1]](*sys.argv[2:])
