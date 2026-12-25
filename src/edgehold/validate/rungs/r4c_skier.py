"""Rung 4c: can one free skier with one gain set carve, and hold a steady skid? Verification of our own model, not of real skiing.

Fixed before the first scoring: start speeds, slope, snow and duration below, no turn-to-turn noise, every complete turn counts and the WORST one is the score.
The first half turn out of the straight glide and the unfinished last turn are left out. A fall in a carving run scores 99."""
import importlib.util
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from ...sim.api import CORES, Ski
from ..api import Result

IDS = ("r4c.carve_radius", "r4c.carve_slip", "r4c.skid_hold")
CARVE_SPEEDS, SKID_SPEEDS, DURATION = (6.5, 8.0, 9.5), (4.0, 6.0, 8.0), 14.0
FALSE_CARVE = 1 / 0.41  # docs/background.md: an early low-slip turn followed 41 % of the curvature its sidecut asks for; its tail slipped 0.6 deg


def outside_band(ratio, lo=0.60, hi=1.15):
    return max(lo - ratio, ratio - hi, 0.0)


def hold_time(t, attack_deg, t0=1.5, band=5.0):
    """Longest stretch after t0 in which the attack angle stays within the band around the mean of that stretch, and that mean."""
    a, best = attack_deg[t >= t0], (0.0, float("nan"))
    if len(a) < 2:
        return best
    dt, i = t[1] - t[0], 0
    for j in range(1, len(a) + 1):
        while i < j and np.abs(a[i:j] - a[i:j].mean()).max() > band:
            i += max(1, (j - i) // 50)
        if (j - i) * dt > best[0]:
            best = ((j - i) * dt, float(a[i:j].mean()))
    return best


def _one(job):
    core, style, speed = job
    from ...sim.skier import BASES
    from ...sim.skier.measure import turn_table
    from ...sim.skier.run import run
    intent, slope, _ = BASES[style]
    o, c, b = run(intent, core=core, speed=speed, slope=slope, T=DURATION)
    row = dict(core=core, speed=speed, fall=o["fall"], t=float(o["t"][-1]), worst=float(b.worst), unsolved=int(b.fails))
    if style == "carve":
        row["turns"] = [k for k in turn_table(o, c, Ski()) if not k["partial"]]
    else:
        N = np.maximum(o["F"] @ o["n"], 0)
        at = np.degrees((np.abs(o["info"][:, :, 1]) * N).sum(1) / np.maximum(N.sum(1), 1))
        row["hold"] = hold_time(o["t"], at)
    return row


def score(core, ids):
    jobs = [(core, "carve", v) for v in CARVE_SPEEDS if set(ids) & set(IDS[:2])] + [(core, "hold", v) for v in SKID_SPEEDS if IDS[2] in ids]
    with ProcessPoolExecutor(min(len(jobs), int(os.environ.get("R4C_WORKERS", 3)))) as ex:
        rows = list(ex.map(_one, jobs))
    carve, skid = [r for r in rows if "turns" in r], [r for r in rows if "hold" in r]
    out = []
    if carve:
        turns = [k for r in carve for k in r["turns"]]
        fell = [f"{r['speed']} m/s: {r['fall']} at {r['t']:.1f} s" for r in carve if r["fall"]]
        bad = bool(fell) or any(not r["turns"] for r in carve)
        per = "; ".join(f"{r['speed']} m/s: " + " ".join(f"{k['radius_ratio']:.2f}/{k['slip_deg']:.1f}" for k in r["turns"]) for r in carve)
        common = dict(data="none", core=core, spread=f"radius ratio/tail slip deg per turn. {per}", blind_to="real snow; whether real skiers move like this")
        note = f"{len(turns)} complete turns from {len(carve)} start speeds" + (", FALLS " + "; ".join(fell) if fell else ", no fall")
        if IDS[0] in ids:
            out.append(Result(IDS[0], 99.0 if bad else max(outside_band(k["radius_ratio"]) for k in turns), baselines={"early false carve": outside_band(FALSE_CARVE)}, note=note, **common))
        if IDS[1] in ids:
            out.append(Result(IDS[1], 99.0 if bad else max(k["slip_deg"] for k in turns), note=note + ". The false carve passes this row (0.6 deg) and misses carve_radius", **common))
    if skid:
        ok = [r["hold"][0] if 10 <= r["hold"][1] <= 40 else 0.0 for r in skid]
        per = "; ".join(f"{r['speed']} m/s: {r['hold'][0]:.1f} s at {r['hold'][1]:.0f} deg" + (f", {r['fall']} at {r['t']:.1f} s" if r["fall"] else "") for r in skid)
        out.append(Result(IDS[2], min(ok), data="none", core=core, spread=per, blind_to="real snow", note=f"diagonal sideslip; runs last {DURATION:g} s, so {DURATION - 1.5:g} s is the most possible"))
    return out


def run(ids):
    """Core A in full. Core B runs under the same skier (tests/skier/test_skier.py, first 0.1 s) but costs hundreds of CPU seconds per simulated second, and these
    rows need 84 s of skiing; set R4C_CORES=ab to try."""
    out = []
    for c in ("a", "b"):
        if not importlib.util.find_spec(CORES[c]):
            continue
        if c in os.environ.get("R4C_CORES", "a"):
            out += score(c, ids)
        else:
            out += [Result(i, None, core=c, note=f"core {c} is too slow for 14 s runs of the skier; only its wiring is tested") for i in ids]
    return out or [Result(i, None, note="no core in this tree") for i in ids]
