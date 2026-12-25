"""Rung r5d: edge travel from the boot cuff against edge travel from a sensor on the ski of the same leg (docs/first-ski-day.md).

Both signals go through the same estimator, so what is left is what the boot adds: cuff bend, strap, leg. Data: one folder per ski day in DAYS, as
checked by `python -m edgehold.data.skiday check`. Without such days the rung reports NO DATA.

Rules fixed on 25 December 2026, before any ski day:
- One value per pair of linked turns: (highest - lowest tilt) / 2, both sensors over the same stretch of time, cut where the SKI passes the middle.
- cuff_travel is the median size of (cuff - ski) over all pairs, but a run counts only with 6 pairs or more. It needs 2 runs.
- cuff_steady is the SD of the run means of (cuff - ski). It needs 5 runs, because with 2 runs a true SD of 4 deg would pass 38 times in 100.
- Days 1 and 2 of the first skier are scored. Day 3 and every other skier are locked: they are counted, not opened, until validation/locklog/skiday.md
  names the commit and the fitted values. They are then scored alone, once. Checking a locked day's files is allowed; the checker shows no angles.
- Dumb model: always 45 deg. If it passes too, all runs were alike and the verdict is WEAK. That is why turns of different size are on the plan."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
from dataclasses import replace

import numpy as np

from ...data import DATA, skiday
from ...recording import Recording
from .. import api
from ..api import Result

IDS = ("r5d.cuff_travel", "r5d.cuff_steady")
DAYS = DATA / "skidays"
MIN_PAIRS, MIN_RUNS, MIN_RUNS_SD = 6, 2, 5
SWING = np.radians(10)  # a turn is counted when the ski goes at least this far past the middle
BLIND = "the skier's other boots, other skiers, a gyro scale error shared by both sensors, anything that bends ski and cuff alike"


def _alone(run, key):
    """A recording with one sensor, already on host time, as the estimator would get it from a boot."""
    t, s = run["S"][key]
    r = run["rec"]
    return Recording(r.head, [replace(s, t=t, host_pairs=np.empty((0, 3)))], r.gnss, r.baro, [e for e in r.events if e.get("type") != "mount_changed"])


def tilts(day, side):
    """run name -> (time, ski tilt, cuff tilt) in rad on the ski's time base, or None where the estimator withholds edge travel. Runs with the same `mount` in runs.csv
    share one mounting of each sensor."""
    from ...analysis.attitude import attitude, learn_mount
    use = {k: r for k, r in day["runs"].items() if r["span"] and (side, "ski") in r["S"] and (side, "cuff") in r["S"]}
    out = {}
    known = {}
    for k, r in use.items():
        tag = r["row"].get("mount", "")
        for place in ("ski", "cuff"):
            if (place, tag) not in known:
                known[place, tag] = learn_mount([_alone(x, (side, place)) for x in use.values() if x["row"].get("mount", "") == tag])
        a = {p: attitude(_alone(r, (side, p)), mount=known[p, tag])[side] for p in ("ski", "cuff")}
        if any("edge_travel_deg" in x.quality.get("withheld", ()) for x in a.values()):  # the estimator itself does not stand behind this run
            out[k] = None
            continue
        late = skiday.offset_between(r["S"], [(side, "ski"), (side, "cuff")], r["start"]) or 0.0
        t, m = a["ski"].t, (a["ski"].t >= r["span"][0]) & (a["ski"].t <= r["span"][1])
        c = a["cuff"]
        y = np.interp(t[m] + late, c.t, c.tilt)  # nan stays nan on either side of a hole
        hole = np.searchsorted(c.t, t[m] + late)
        hole = c.t[np.minimum(hole, len(c.t) - 1)] - c.t[np.maximum(hole - 1, 0)] > 0.1
        out[k] = (t[m], a["ski"].tilt[m], np.where(hole, np.nan, y))
    return out


def pairs(t, ski, cuff):
    """(ski travel, cuff travel) in deg for every pair of linked turns without a hole."""
    ok = np.isfinite(ski)
    if ok.sum() < 10:
        return np.empty((0, 2))
    x = ski - np.nanmedian([np.nanpercentile(ski, 5), np.nanpercentile(ski, 95)])
    sw, side = [], 0
    last = 0
    for i in np.flatnonzero(ok):  # a switch counts when both turns beside it go past SWING, so shaking near the middle does not
        now = 1 if x[i] > SWING else -1 if x[i] < -SWING else 0
        if now and now != side:
            if side:
                z = last + np.flatnonzero(np.sign(x[last:i + 1]) == now)
                sw.append(int(z[0]))
            side = now
        if now:
            last = i
    out = []
    for a, b in zip(sw[:-2], sw[2:]):
        s, c = ski[a:b], cuff[a:b]
        if np.isfinite(s).all() and np.isfinite(c).all() and np.diff(t[a:b]).max() < 0.1 and t[b] - t[a] < 15:
            out.append([np.degrees(np.ptp(s)) / 2, np.degrees(np.ptp(c)) / 2])
    return np.array(out).reshape(-1, 2)


def score_days(folders):
    """All runs of these days: {"run name": pairs}, the cuff's degrees per degree of ski in each, and the names of runs that could not be used."""
    P, gains, left_out = {}, [], []
    for d in folders:
        day = skiday.check_day(d)
        for side in ("left", "right"):
            for k, v in tilts(day, side).items():
                if v is None or len(p := pairs(*v)) < MIN_PAIRS:
                    left_out.append(f"{d.name}/{k}/{side}")
                else:
                    t, s, c = v
                    P[f"{d.name}/{k}/{side}"] = p
                    m = np.isfinite(s) & np.isfinite(c)
                    gains.append(np.polyfit(s[m], c[m], 1)[0])
    return P, gains, left_out


def _open(name):
    """The locked days open once validation/locklog/skiday.md is committed with 'commit:' and 'fitted:' lines and src/ has not changed since."""
    p = api.LOCKLOG / f"{name}.md"
    text = p.read_text() if p.exists() else ""
    m = re.search(r"^commit: ([0-9a-f]{7,40})$", text, re.M)
    if not m or not re.search(r"^fitted: \S", text, re.M) or api._git("status", "--porcelain", "--", "src", "validation").stdout.strip():
        return False
    return api._git("diff", "--quiet", m[1], "HEAD", "--", "src", "validation/criteria.json").returncode == 0


def _folders(root):
    """(development days, locked days). The first skier is the one whose day 1 is the earliest."""
    days = []
    for d in sorted(p for p in root.iterdir() if (p / "day.csv").exists()) if root.exists() else []:
        i = {r.get("key"): r.get("value", "") for r in skiday.read_sheets(d)["day.csv"]}
        days.append((i.get("date", ""), i.get("skier", ""), skiday._num(i.get("day_number")), d))
    first = min(((a, s) for a, s, n, _ in days if n == 1), default=(None, None))[1]
    dev = [d for _, s, n, d in days if s == first and n in (1, 2)]
    return dev, [d for *_, d in days if d not in dev]


def _hashes(folders):
    return "; ".join(f"{f.parent.name}/{f.name} {hashlib.sha256(f.read_bytes()).hexdigest()[:12]}" for d in folders for f in sorted(d.glob("*.skr")))


def run(ids, root=None):
    dev, locked = _folders(root or DAYS)
    note, use = "", dev
    if locked:
        if _open("skiday"):
            use, note = locked, "LOCKED DAYS, scored alone. "
            old = api.RECORD / "r5d.cuff_travel.json"
            if old.exists() and "LOCKED DAYS" in json.loads(old.read_text())["note"]:
                raise api.LockedError("the locked ski days have been scored already")
        else:
            note = f"{len(locked)} locked day(s) present and not opened. "
    if not use:
        why = note + ("No ski day has been recorded" if not locked else "No development day has been recorded") + ". Protocol: docs/first-ski-day.md."
        return [Result(i, None, data="none", blind_to=BLIND, note=why) for i in ids]
    P, gains, left_out = score_days(use)
    if left_out:
        note += f"{len(left_out)} run(s) not usable (edge travel withheld or under {MIN_PAIRS} pairs): {', '.join(left_out)}. "
    n, k = sum(map(len, P.values())), len(P)
    if not k:
        return [Result(i, None, data=_hashes(use), blind_to=BLIND, note=note + "No run has both sensors, both stomp routines and 6 linked turn pairs.") for i in ids]
    d = {r: p[:, 1] - p[:, 0] for r, p in P.items()}
    means = np.array([x.mean() for x in d.values()])
    ski = {r: p[:, 0] for r, p in P.items()}
    rng = np.random.default_rng(0)
    names = list(d)
    boot = [np.median(np.abs(np.concatenate([d[names[i]] for i in rng.integers(0, k, k)]))) for _ in range(2000)]
    about = (f"{note}{k} runs, {n} turn pairs; cuff minus ski {means.mean():+.1f} deg on average, cuff moves {np.median(gains):.2f} deg per degree of ski. "
             "One skier and one boot model unless the data line names more")
    out = []
    if "r5d.cuff_travel" in ids:
        v = float(np.median(np.abs(np.concatenate(list(d.values())))))
        out.append(Result("r5d.cuff_travel", v if k >= MIN_RUNS else None, _hashes(use), baselines={"always 45 deg": float(np.median(np.abs(45 - np.concatenate(list(ski.values())))))},
                          spread=f"95 % interval over runs {np.percentile(boot, 2.5):.1f} to {np.percentile(boot, 97.5):.1f} deg", blind_to=BLIND,
                          note=about + ("" if k >= MIN_RUNS else f". Needs {MIN_RUNS} runs; so far {v:.1f} deg")))
    if "r5d.cuff_steady" in ids:
        v = float(means.std(ddof=1)) if k > 1 else float("nan")
        out.append(Result("r5d.cuff_steady", v if k >= MIN_RUNS_SD else None, _hashes(use), baselines={"always 45 deg": float(np.std([x.mean() for x in ski.values()], ddof=1)) if k > 1 else float("nan")},
                          spread=f"run means {np.round(means, 1).tolist()} deg", blind_to=BLIND, note=about + ("" if k >= MIN_RUNS_SD else f". Needs {MIN_RUNS_SD} runs; so far SD {v:.1f} deg")))
    return out
