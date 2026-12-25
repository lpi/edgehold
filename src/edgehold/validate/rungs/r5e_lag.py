"""Rung r5e.boot_lag: a known lag between the boots must survive the sensors' clocks.

Two motion sources: drawn linked turns, and the real giant slalom boots of skiers A to C with the right boot replaced by the left one, played LAG later. So the true
lag is known exactly, at every switch. One sensor's clock is stepped by 50 ms in mid-run, and each clock runs at its own rate. The clock step is not announced.
Verification: the sensor model is ours.
"""
from dataclasses import fields, replace

import numpy as np

from ...analysis.align import align, boots
from ...analysis.turns import find_turns
from ...motion import linked_turns
from ..api import Result

IDS = ["r5e.boot_lag"]
LAGS = (-0.08, 0.03, 0.12)
GRADES = ("g2", "g3", "g4", "g5")


def lagged(m, lag):
    """The same boot twice, the right one `lag` seconds later. Rounded to the time step; the second value is the lag really used."""
    k = int(round(lag / (m.t[1] - m.t[0])))
    n = len(m.t) - abs(k)
    a, b = max(0, k), max(0, -k)  # first sample of the left and of the right boot
    new = {}
    for f in fields(m):
        x = getattr(m, f.name)
        if isinstance(x, np.ndarray) and x.ndim > 1 and x.shape[1] == 2:
            new[f.name] = np.stack([x[a:a + n, 0], x[b:b + n, 0]], 1)
    new["p"][:, 1] -= [0, 0.3, 0]
    return replace(m, t=m.t[:n], com=None, turns=[], **new), k * (m.t[1] - m.t[0])


def sources():
    from ...data.manifest import DATA
    from ...motion import Motion
    out = {"drawn": linked_turns(60.0, 208.0), "drawn short": linked_turns(60.0, 208.0, period=2.6, heading=0.5, edge=0.6)}
    for p in sorted((DATA / "derived/gs").glob("[ABC]*.motion.npz")):
        out[p.name.split(".")[0]] = Motion.load(p)
    return out


def errors(motion, lag, grade, seed, red, clocks=align):
    from ...sim.render import render
    m, true = lagged(motion, lag)
    rec = render(m, grade, seed=seed, red=red).recording
    turns = [q for q in find_turns(rec, clocks(rec)) if q.excluded == ""]
    return [q.lag_s + true for q in turns if np.isfinite(q.lag_s)], len(turns)  # lag_s = left minus right, and the right one is later


def arrival_only(rec):
    """Dumb clock: trust the first arrival and nothing else."""
    from ...analysis.types import ClockFit
    return [ClockFit(s.side, int(e), float(p[0, 2] - p[0, 1]), 1.0, 0.01) for s in boots(rec) for e in dict.fromkeys(s.epoch.tolist())
            for p in [s.host_pairs[s.host_pairs[:, 0] == e]]]


def table(grades=GRADES, seeds=2, red=None, clocks=align):
    """-> dict grade -> (errors of single switches, errors of run medians, share of switches given a lag)"""
    red = red or dict(items=("desync",))
    src, out = sources(), {}
    for g in grades:
        single, whole, asked = [], [], 0
        for i, m in enumerate(src.values()):
            for j, lag in enumerate(LAGS):
                for s in range(seeds):
                    e, n = errors(m, lag, g, 1000 * i + 10 * j + s, red, clocks)
                    single += e
                    asked += n
                    if len(e) >= 3:
                        whole.append(np.median(e))
        out[g] = np.array(single), np.array(whole), len(single) / max(asked, 1)
    return out, list(src)


def p95(x):
    return float(np.quantile(np.abs(x), 0.95)) if len(x) else float("nan")


def run(ids):
    tab, names = table()
    dumb, _ = table(seeds=1, clocks=arrival_only)
    hard, _ = table(seeds=1, red=True)
    both = lambda t, i: np.concatenate([v[i] for v in t.values()])  # noqa: E731
    note = "single switches, p95 ms: " + ", ".join(f"{g} {1000 * p95(v[0]):.0f}" for g, v in tab.items())
    note += "; lag given for " + ", ".join(f"{g} {100 * v[2]:.0f} %" for g, v in tab.items()) + " of switches, else withheld because of a gap or unsure clocks"
    note += f"; run medians, p95 ms: {1000 * p95(both(tab, 1)):.0f} ({', '.join(f'{g} {1000 * p95(v[1]):.0f}' for g, v in tab.items())})"
    note += f"; with the whole Red perturbation: single {1000 * p95(both(hard, 0)):.0f}, run medians {1000 * p95(both(hard, 1)):.0f}. Sources: {', '.join(names)}"
    return [Result("r5e.boot_lag", p95(both(tab, 0)), data="drawn turns; giant slalom A to C (Zenodo 18468439, 22125670)", fitted=[],
                   baselines={"first arrival": p95(both(dumb, 0))}, spread=f"{len(both(tab, 1))} runs, lags {LAGS}, two seeds each",
                   blind_to="a delay that is the same for a whole recording on one boot; anything the sensor model leaves out", note=note)]
