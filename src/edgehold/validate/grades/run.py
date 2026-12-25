"""Batches: motion x sensor x Red x strap x seed -> one JSON line per day. Stop it at any time and start it again: finished days are kept.

    python -m edgehold.validate.grades.run grades|sweeps OUT.jsonl [--jobs 5] [--shard 0/4]
"""
import argparse
import collections
import dataclasses
import json
import os
import pathlib
import re
import subprocess
import time
import zlib
from concurrent.futures import ProcessPoolExecutor

from ...grades import BAND10, GRADES
from ...sim.render import IDEAL, render
from .estimators import ESTIMATORS, bridge
from .motions import days, motions
from .score import score

ALL = {**GRADES, **BAND10}
SHAKEN = dict(chatter=0.5, lowpass=False)  # closest to the only real boots on record (b1-sensor-model): half of the ski's vibration reaches the cuff, nothing is filtered in the chip
FILTERED = dict(chatter=0.5, lowpass=True)
FIRST_ONLY = ("red", "mount", "flex", "chip", "lowpass")  # drawn once a day: the sensor stays on the boot between runs


def grade_sets():
    """The main table: every grade, Red off and on, with and without a low pass in the sensor. A hand-made, crooked strap everywhere; Red adds -10 to 20 deg on one boot."""
    return [dict(id=f"{g}|{'red' if red else 'plain'}|{'filtered' if kw is FILTERED else 'raw'}", grade=g, change={}, kw=kw | dict(red=red))
            for kw in (SHAKEN, FILTERED) for red in (None, True) for g in ALL] + [
        dict(id="perfect|plain|filtered", grade="g0", change={}, kw=dict(only=IDEAL, mount="straight")),  # what is left is our method
        dict(id="rigid|red|raw", grade="band", change={}, kw=SHAKEN | dict(red=dict(items=("rate", "desync", "gain", "ringing")), off=("flex",))),  # the band with a poor chip on a boot that does not bend
        dict(id="boot|red|raw", grade="g0", change={}, kw=SHAKEN | dict(red=dict(items=("pitch", "side_flex", "strap_roll", "camber", "asymmetry"))))] + [  # an ideal chip on a boot, slope and strap at their worst
        dict(id=f"{g}|red|raw, short holes filled", grade=g, change={}, kw=SHAKEN | dict(red=True), bridge=True) for g in ("g3", "band", "g4", "band50", "g5")]


SWEEPS = {  # property: values, from good to bad. Everything else stays that of the Band 10 at 100 Hz, not filtered, half vibration, Red off
    "rate": (400, 200, 100, 70, 50, 35, 25, 15, 10), "rate, filtered": (400, 200, 100, 70, 50, 35, 25, 15, 10), "rate, no gyro": (400, 200, 100, 50, 25, 15, 10),
    "acc_range_g": (32, 16, 8, 4, 2), "acc_range_g, all vibration": (32, 16, 8, 4, 2), "gyro_range_dps": (2000, 1000, 500, 250, 125),
    "acc_noise_ug": (0, 200, 1000, 3000, 10000), "gyro_noise_mdps": (0, 10, 50, 200, 1000), "acc_bias_mg": (0, 30, 100, 200, 400), "gyro_bias_dps": (0, 1, 3, 10, 30),
    "gyro_skiing_dps": (0, 1, 3, 6, 10), "gyro_scale_err": (0, .02, .05, .1, .2), "rate_err": (0, .02, .05, .1), "rate_err, nominal stamps": (0, .005, .01, .02, .05),
    "clock_ppm": (0, 60, 200, 1000, 5000), "jitter_ms": (0, 2, 4, 6, 8, 10, 15, 40), "loss": (0, .01, .03, .05, .1, .2, .4), "loss, hidden, nominal stamps": (0, .01, .03, .05, .1),
    "hole_s": (5, 2, 1, .5, .2, .1),
    "loss, short holes filled": (0, .01, .03, .05, .1, .2, .4), "hole_s, short ones filled": (5, 2, 1, .5, .2, .1),
    "outage_s": (0, 5, 10, 20, 40), "vibration": (0, .25, .5, 1), "strap_roll_deg": (0, 5, 10, 20, 30),
}


def sweep_sets():
    out = []
    for name, values in SWEEPS.items():
        for v in values:
            key, kw, change = name.split(",")[0], dict(SHAKEN), {}
            if key == "rate":  # no jitter and no loss: both count in samples (a lost block is 10 samples), so fixed ones would punish the fast sensors
                change = dict(rate_hz=float(v), jitter_ms=0, loss=0, outage_s=0) | (dict(gyro_range_dps=None) if "no gyro" in name else {})
                kw = dict(FILTERED) if "filtered" in name else kw
            elif key == "gyro_skiing_dps":
                kw["chip"] = dict(gyro_skiing_dps=v)
            elif key == "vibration":
                kw["chatter"] = v
            elif key == "hole_s":  # 5 % lost in every case, in fewer and longer holes
                change, kw["burst"] = dict(loss=.05, outage_s=0), v / 0.1
            elif key == "strap_roll_deg":
                kw["red"] = dict(items=("strap_roll",), strap_roll_deg=v, boot="left")
            else:
                change = {key: v}
            if "all vibration" in name:
                kw["chatter"] = 1.0
            if "nominal" in name:
                kw["stamps"] = "nominal"
            if "hidden" in name:
                kw["hide_loss"] = True
            out.append(dict(id=f"{name}={v:g}", grade="band", change=change, kw=kw, bridge="filled" in name))
    return out


def grade_of(c):
    return dataclasses.replace(ALL[c["grade"]], **c["change"])


def seed_of(day, run):
    """The same for every sensor, so that two sensors are compared on the same strap, chip errors and lost blocks as far as possible."""
    return zlib.crc32(repr(day).encode()) % 1_000_000 * 10 + run


_cache = {}


def one(job):
    day, c = job
    try:
        if day not in _cache:
            _cache.clear()
            _cache[day] = motions(day)
        g, rows, hist, setup = grade_of(c), [], collections.defaultdict(list), None
        for run, m in enumerate(_cache[day]):
            t = time.process_time()
            kw = dict(c["kw"]) if setup is None else {k: v for k, v in c["kw"].items() if k not in FIRST_ONLY} | dict(setup=setup)
            r = render(m, g, seed_of(day, run), session="day", **kw)
            setup = r.truth["setup"]
            rec = bridge(r.recording) if c.get("bridge") else r.recording
            got = {n: f(rec, hist[n]) for n, f in ESTIMATORS.items()}
            for n, a in got.items():
                hist[n].append(a)
            rows.append(score(r.motion, got, rows, m) | dict(source=day[0], run=run, cpu=round(time.process_time() - t, 2)))
        return dict(set=c["id"], day=list(day), rows=rows)
    except Exception as e:
        return dict(set=c["id"], day=list(day), rows=[], error=f"{type(e).__name__}: {e}")


def key(d):
    return d["set"], tuple(d["day"])


def read(*paths):
    out = {}
    for p in paths:
        for line in pathlib.Path(p).read_text().splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue  # cut off while writing
            if not d.get("error"):
                out[key(d)] = d
    return out


def commit():
    if os.environ.get("EDGEHOLD_COMMIT"):
        return os.environ["EDGEHOLD_COMMIT"]
    return subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True).stdout.strip()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("what", choices=("grades", "sweeps"))
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--shard", default="0/1")
    p.add_argument("--only", default="", help="regular expression that the id of a set must match")
    a = p.parse_args(argv)
    sets = [c for c in (grade_sets() if a.what == "grades" else sweep_sets()) if re.search(a.only, c["id"])]
    ds = days() if a.what == "grades" else days(drawn=2, edited=3, gs=2, sim=1, cases=("healthy", "brake_on_purpose", "wedge", "stem"))
    i, n = map(int, a.shard.split("/"))
    done = read(a.out) if a.out.exists() else {}
    todo = [(d, c) for k, d in enumerate(ds) if k % n == i for c in sets if (c["id"], d) not in done]
    print(f"{a.what}: {len(ds)} days x {len(sets)} sensors, shard {a.shard}, {len(done)} done, {len(todo)} to do, commit {commit()}", flush=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    bad, t = 0, time.time()
    with ProcessPoolExecutor(a.jobs) as ex, open(a.out, "a") as f:
        step = max(1, len(todo) // 20)
        for k, d in enumerate(ex.map(one, todo, chunksize=max(1, min(11, len(todo) // (4 * a.jobs) + 1)))):
            d["commit"] = commit() if k == 0 else None
            f.write(json.dumps(d, separators=(",", ":")) + "\n")
            f.flush()
            if d.get("error"):
                bad += 1
                print(d["set"], d["day"], d["error"], flush=True)
            if k % step == step - 1:
                print(f"  {k + 1} of {len(todo)}, {time.time() - t:.0f} s, {bad} failed", flush=True)
    return int(bad > 0)


if __name__ == "__main__":
    raise SystemExit(main())
