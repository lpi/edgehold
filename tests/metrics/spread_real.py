"""How often does the comparison between two runs cry 'changed' when the skier did the same thing? Real data, not a pytest file.
python tests/metrics/spread_real.py scores | leg      (needs the open data; prints a table for docs/streams/b1-metrics.md)
scores: Zenodo 23233863 (CC BY 4.0), 10 skiers x 9 runs behind an instructor. Commercial per-turn scores: repeatability only, not truth.
leg: Zenodo 22068548 (CC BY 4.0), turn times read from video, three runs by one skier."""
import itertools
import sys

import numpy as np

from edgehold.analysis import metrics as M
from edgehold.data import DATA as FOLDER
from edgehold.report import METRICS, Metric, RunReport

DATA = f"{FOLDER}/"


def rep(i, name, m):
    return RunReport(str(i), "", 60, 1, "boot", True, {name: m})


def tally(name, runs, boost=0.0):
    """Share of ordered pairs called changed, by the table's limit alone, by the spread alone and by both (which is what we use)."""
    lim, c = METRICS[name][1], np.zeros(4)
    for a, b in itertools.permutations(range(len(runs)), 2):
        now = rep(1, name, Metric(runs[a].value + boost, n=runs[a].n, sd=runs[a].sd))
        q = M.change(name, now, [rep(0, name, runs[b])])
        METRICS[name] = (METRICS[name][0], 1e-9, *METRICS[name][2:])
        spread = M.change(name, now, [rep(0, name, runs[b])]).limit
        METRICS[name] = (METRICS[name][0], lim, *METRICS[name][2:])
        c += [abs(q.delta) > lim, abs(q.delta) > spread, q.state != "same", 1]
    return c


def travel(e):
    """Per-turn travel as the pipeline defines it: mean with the turn before and the turn after."""
    p = (e[1:] + e[:-1]) / 2
    return np.r_[p[0], (p[1:] + p[:-1]) / 2, p[-1]]


def scores():
    import pandas as pd
    d = pd.read_excel(DATA + "zenodo-23233863/dl/CARV_DATA.xlsx", sheet_name="Podaci (1-10)", header=None, engine="calamine")
    d.columns = [str(c).strip() for c in d.iloc[0]]
    d = d.iloc[1:].copy()
    d["e"] = pd.to_numeric(d["Edge Angle"], errors="coerce")
    d = d[d.e > 0]
    print("edge travel, 10 skiers, 9 runs each; share of same-skier pairs called changed")
    print("turns per run | 4 deg alone | spread alone | both (used) | worst skier | found if travel really rises by 6 / 8 deg | run-to-run SD, within-run SD")
    for n in (10, 15, 20, 30, 40):
        tot, worst, hit, sb, sw = np.zeros(4), 0, [np.zeros(4), np.zeros(4)], [], []
        for _, s in d.groupby("ID"):
            runs = []
            for _, r in s.groupby(["MEASUREMENT", "FORMATION POSITION (1-10)"]):
                e = r.e.to_numpy(float)
                for k in range(0, max(1, len(e) - n + 1), n) if len(e) >= n else ():
                    x = travel(e[k:k + n])
                    runs.append(Metric(x.mean(), n=n, sd=x.std(ddof=1)))
                    break  # first n turns of each run
            c = tally("edge_travel_deg", runs)
            tot, worst = tot + c, max(worst, c[2] / c[3])
            hit = [h + tally("edge_travel_deg", runs, b) for h, b in zip(hit, (6, 8))]
            sb.append(np.std([q.value for q in runs], ddof=1))
            sw.append(np.mean([q.sd for q in runs]))
        print(f"{n:13d} | {tot[0]/tot[3]:.3f} | {tot[1]/tot[3]:.3f} | {tot[2]/tot[3]:.3f} | {worst:.3f} | {hit[0][2]/tot[3]:.2f} / {hit[1][2]/tot[3]:.2f} | {np.sqrt(np.mean(np.square(sb))):.1f}, {np.mean(sw):.1f}")


def blocks(d, n):
    out = {"rhythm_cv": [], "turn_duration_s": []}
    for k in range(0, len(d) - n + 1, n):
        x = d[k:k + n]
        out["rhythm_cv"].append(Metric(x.std(ddof=1) / x.mean(), n=n))
        out["turn_duration_s"].append(Metric(x.mean(), n=n, sd=x.std(ddof=1)))
    return out


def leg():
    import pandas as pd
    print("turn times from video, one skier, blocks of n turns; share of pairs called changed, by limit alone, spread alone, both; values")
    runs = {}
    for k in ("1BTall", "2BTall", "3USBall"):
        v = pd.read_pickle(DATA + f"zenodo-22068548/cache/{k}/VideoTurns.pkl").iloc[1:]
        x = np.diff(pd.to_timedelta(v[1].astype(str)).dt.total_seconds().values)
        runs[k] = x[(x > .5) & (x < 5)]
    for n in (15, 20, 30):
        for name in ("rhythm_cv", "turn_duration_s"):
            same, all_ = np.zeros(4), []
            for x in runs.values():
                b = blocks(x, n)[name]
                same += tally(name, b)
                all_ += b
            c = tally(name, all_)
            print(f"n={n} {name:16s} within one recording {np.round(same[:3] / same[3], 3)}  across recordings {np.round(c[:3] / c[3], 3)}  values {np.round([q.value for q in all_], 2)}")


if __name__ == "__main__":
    globals()[sys.argv[1]]()
