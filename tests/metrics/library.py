"""What the metrics say about runs with a known fault, from the TRUE tilt of the scenario library (no sensor). Not a pytest file.
python tests/metrics/library.py edited|drawn [N]      N runs per case and strength; prints values and decisions against three healthy runs of the same skier"""
import collections
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from truth import reference  # noqa: E402

from edgehold.analysis import metrics as M  # noqa: E402
from edgehold.data import DATA  # noqa: E402
from edgehold.motion import Motion  # noqa: E402
from edgehold.report import RunReport  # noqa: E402

LIB = DATA / "derived/runs"
SHOW = ("boot_lag_s", "inside_ski_slope", "wedge_deg", "lr_edge_diff_deg", "edge_travel_deg", "rhythm_cv")


def report(e):
    q = reference(Motion.load(LIB / e["path"]))[1]
    return RunReport(e["id"], "", 60, 1, "flat", True, q, mount_id="day", slope_deg=None)


def main(source, n=24):
    runs = [e for e in json.loads((LIB / "manifest.json").read_text())["runs"] if e["source"] == source]
    done, get = {}, lambda e: done.setdefault(e["id"], None) or done.__setitem__(e["id"], report(e)) or done[e["id"]]
    healthy = collections.defaultdict(list)
    for e in runs:
        if e["case"] == "healthy":
            healthy[e["skier"], e["conditions"]].append(e)
    cells = collections.defaultdict(list)
    for e in runs:
        cells[e["case"], e["strength"], e["conditions"]].append(e)
    for (case, strength, cond), es in sorted(cells.items(), key=str):
        val, dec, lev, k = collections.defaultdict(list), collections.Counter(), collections.Counter(), 0
        days = collections.defaultdict(list)
        for e in es:
            days[e["skier"]].append(e)
        for skier, day in list(days.items())[:max(1, n // 3)]:
            try:
                now = [get(e) for e in day[:3]]
                base = [get(e) for e in healthy[skier, cond][:3]]
            except Exception as x:
                dec[f"{type(x).__name__}"] += 1
                continue
            for q in now:
                for m in SHOW:
                    if q.metrics[m].valid:
                        val[m].append(q.metrics[m].value)
            k += 1
            last = M.against(now[-1], [b for b in base if b.run_id != now[-1].run_id])
            dec.update(f"{m} {c.state}" for m, c in last.changes.items() if c.state in ("up", "down") and m not in ("speed_mps", "turn_duration_s", "edge_travel_deg"))
            lev.update(m for m, v in M.against(now[-1], now[:-1]).levels.items() if v.state == "present")
        t = "  ".join(f"{m[:10]} {np.median(v):.2f} [{np.percentile(v, 5):.2f} {np.percentile(v, 95):.2f}]" for m, v in val.items())
        print(f"{case} {strength} {cond} skiers {k}: {t} | changed {dict(dec)} | level {dict(lev)}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], *(int(x) for x in sys.argv[2:]))
