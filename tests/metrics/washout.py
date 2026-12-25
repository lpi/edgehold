"""The fault we try to find first: 'tails wash out' when it gets steeper. Two gentle healthy runs, then one steep run, healthy or with a wash-out, same skier, same mounting,
all through the band and the pipeline. Not a pytest file.   python tests/metrics/washout.py drawn|edited SKIERS [JOBS]      python tests/metrics/washout.py table"""
import collections
import json
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from edgehold.analysis import pipeline
from edgehold.data import gs
from edgehold.sim import scenarios
from edgehold.sim.render import render

OUT = pathlib.Path("out/wash")
if pathlib.Path("out/gs").exists():  # a copy of derived/gs for machines without the data folder
    gs.OUT = pathlib.Path("out/gs")
NAMES = ("slip_growth_deg", "extra_turning_deg", "skid_index", "edge_travel_deg", "edge_build_frac", "boot_lag_s", "inside_ski_slope", "rhythm_cv")
LAST = ["healthy", "washout_edge", "washout_early", "washout_late", "washout_load", "washout_ice"]


def one(job):
    source, seed, last = job
    f = OUT / f"{source}-{last}-{seed}.json"
    if f.exists():
        return
    hist, rows, setup = [], [], None
    try:
        for run, (case, cond) in enumerate((("healthy", "normal"), ("healthy", "normal"), (last, "steep"))):
            m = scenarios.make(source, case, 1.0, seed=seed, run=run, conditions=cond)
            r = render(m, "band", seed=100 * seed + run, chatter=0.5, session="day", **(dict(lowpass=False) if setup is None else dict(setup=setup)))
            setup = r.truth["setup"]
            got, msg = pipeline.analyse_bytes(r.skr, hist)
            hist += got
            rows.append(dict(msg=msg, truth=m.meta["truth"], reports=[dict(json.loads(pipeline.to_json(g)), turns=[], traces=[]) for g in got]))
    except Exception as e:
        rows = [dict(error=f"{type(e).__name__}: {e}")]
    f.write_text(json.dumps(rows, default=float))


def table():
    d = collections.defaultdict(list)
    for f in sorted(OUT.glob("*.json")):
        d[tuple(f.stem.split("-")[:2])].append(json.loads(f.read_text()))
    for k, days in d.items():
        ok = [x for x in days if len(x) == 3 and all(len(r.get("reports", [])) == 1 for r in x)]
        st = {n: collections.Counter(x[2]["reports"][0]["steeper"].get(n, {}).get("state") for x in ok) for n in NAMES}
        diff = {n: [x[2]["reports"][0]["steeper"][n]["delta"] for x in ok if x[2]["reports"][0]["steeper"].get(n, {}).get("delta") is not None] for n in NAMES[:3]}
        val = lambda i, n: [x[i]["reports"][0]["metrics"][n]["value"] for x in ok if x[i]["reports"][0]["metrics"][n]["valid"]]
        open_ = np.mean([bool(x[2]["reports"][0]["steeper"]["edge_travel_deg"]["reason"]) for x in ok]) if ok else np.nan
        print("/".join(k), f"days {len(ok)}/{len(days)}", {n: {a: b for a, b in c.items() if a != "same"} for n, c in st.items()}, f"skid index gentle {np.median(val(0, 'skid_index') or [np.nan]):.2f} steep {np.median(val(2, 'skid_index') or [np.nan]):.2f}",
              {n: np.percentile(g or [np.nan], (10, 50, 90)).round(2).tolist() for n, g in diff.items()}, f"speed or size moved too {open_:.0%}", {x[0]["error"][:80] for x in days if "error" in x[0]} or "")


if __name__ == "__main__":
    if sys.argv[1] != "table":
        OUT.mkdir(parents=True, exist_ok=True)
        with ProcessPoolExecutor(int(sys.argv[3]) if len(sys.argv) > 3 else 5) as ex:
            list(ex.map(one, [(sys.argv[1], s, c) for s in range(int(sys.argv[2])) for c in LAST]))
    table()
