"""Known motion through the sensor model and the whole pipeline, against the same metrics from true motion. Not a pytest file.
python tests/metrics/through_sensor.py gs|drawn|edited SEEDS GRADES...     gs = real giant slalom motion of skiers A to C (derived/gs or $GS_DIR); writes out/ts/*.json"""
import collections
import glob
import json
import os
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from truth import reference  # noqa: E402

from edgehold.analysis import pipeline  # noqa: E402
from edgehold.data import DATA, gs  # noqa: E402
from edgehold.motion import Motion  # noqa: E402
from edgehold.report import to_json  # noqa: E402
from edgehold.sim import scenarios  # noqa: E402
from edgehold.sim.render import render  # noqa: E402

if pathlib.Path("out/gs").exists():  # a copy of derived/gs for machines without the data folder
    gs.OUT = pathlib.Path("out/gs")
HELD = dict(turn_count=1, turn_duration_s=.3, rhythm_cv=.05, edge_travel_deg=4, boot_lag_s=.06, inside_ski_slope=.3, wedge_deg=5, lr_edge_diff_deg=8, speed_mps=1)
GS = os.environ.get("GS_DIR", f"{DATA}/derived/gs")
CASES = [("healthy", "strong"), ("speed_only", "strong"), ("stem", "medium"), ("stem", "strong"), ("flat_inside", "strong"), ("wedge", "medium"), ("safety_wedge", "strong"),
         ("brake_on_purpose", "strong"), ("uneven_rhythm", "strong"), ("asymmetry", "strong")]
OUT = pathlib.Path("out/ts")


def one(job):
    """Three runs of one skier with one mounting, as a day: each run is compared with the ones before it."""
    kind, name, seed, grade, red = job
    f = OUT / ("_".join(str(x).replace("/", "-") for x in (kind, *(name if isinstance(name, tuple) else (name,)), seed, grade, int(red))) + ".json")
    if f.exists():
        return
    rows, hist, setup = [], [], None
    for run in range(3):
        try:
            m = scenarios.make(kind, *name, seed=seed, run=run) if kind != "gs" else Motion.load(f"{GS}/{name}.motion.npz")
            r = render(m, grade, seed=1000 * seed + run, chatter=0.5, session="day", **(dict(red=red, lowpass=False) if setup is None else dict(setup=setup)))
            setup = r.truth["setup"]
            true = reference(r.motion)[1]
            got, msg = pipeline.analyse_bytes(r.skr, hist)
            hist += got
            rows.append(dict(true={k: true[k].value if true[k].valid else None for k in HELD}, msg=msg, reports=[dict(json.loads(to_json(g)), traces=[], turns=[]) for g in got]))
        except Exception as e:
            rows.append(dict(error=f"{type(e).__name__}: {e}"))
        if kind == "gs" and run == 1:
            break
    f.write_text(json.dumps(rows))


def table():
    rows = collections.defaultdict(list)
    for f in sorted(OUT.glob("*.json")):
        kind, *name, seed, grade, red = f.stem.split("_")
        rows[kind, "_".join(name) if kind != "gs" else "ABC", grade, red].append(json.loads(f.read_text()))
    for k, days in rows.items():
        runs = [r for d in days for r in d]
        bad = collections.Counter(r["error"][:60] for r in runs if "error" in r)
        runs = [r for r in runs if "error" not in r]
        one = [r for r in runs if len(r["reports"]) == 1]
        s = [f"{'/'.join(k)}  days {len(days)}, one report in {len(one)}/{len(runs)} {dict(bad) or ''}"]
        for n, h in HELD.items():
            e = [r["reports"][0]["metrics"][n]["value"] - r["true"][n] for r in one if r["reports"][0]["metrics"][n]["valid"] and r["true"][n] is not None]
            if e:
                s.append(f"{n} {np.median(e):+.2g}/{np.percentile(np.abs(e), 90):.2g}{'' if np.percentile(np.abs(e), 90) <= h else '!'} ({len(e) / len(one):.0%})")
        last = [d[-1]["reports"][0] for d in days if d and "error" not in d[-1] and len(d[-1]["reports"]) == 1]
        lv = collections.Counter(n for q in last for n, v in q["levels"].items() if v["state"] == "present")
        ch = collections.Counter(f"{n} {c['state']}" for q in last for n, c in q["changes"].items() if c["state"] in ("up", "down"))
        print("  ".join(s), "| levels", {a: round(b / len(last), 2) for a, b in lv.items()}, "| changes", {a: round(b / len(last), 2) for a, b in ch.items()}, flush=True)


if __name__ == "__main__":
    if sys.argv[1] != "table":
        OUT.mkdir(parents=True, exist_ok=True)
        kind, seeds, grades = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
        names = CASES if kind != "gs" else sorted(pathlib.Path(p).name[:2] for p in glob.glob(f"{GS}/[ABC]*.motion.npz"))
        jobs = [(kind, n, s, g, red) for g in grades for red in (False, True) for s in range(seeds) for n in names]
        with ProcessPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
            list(ex.map(one, jobs))
    print("median error / 90 % of absolute errors, ! = above", HELD)
    table()
