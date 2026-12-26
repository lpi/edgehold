"""A sensor on each ski and phone GPS: github.com/RichardHrasko/ski-imu-analysis. NO LICENCE: local use only, never in git.

Session BEZ IZOLACIE (nine runs, one skier) was open from the start. S IZOLACIOU was locked and scored once; since then it is seen data. What we found out about the files:
- Sample times in the CSV files are row number x 0.005 or 0.01 s, not measured. Checked against GPS: yaw rate against heading change in nine runs over 42 minutes gives
  100.00 +- 0.01 Hz for the gyro on both skis. The files are an uncut stretch of the raw recording, not resampled.
- YQR is the left ski and JOR the right one (the author's code and folder names).
- The left sensor runs a steady 0.13 s behind the right one (yaw rate of both skis, SD 0.025 s over nine runs; impacts say 0.02 to 0.08 s). That looks like a clock offset. It is NOT
  removed, because it cannot be told from a true lag: do not measure left against right timing here.
- The gyro scale is the author's, 1000 deg/s full range. b1-attitude checked it against GPS course (#415): right in yaw within a few percent on the left unit. The right unit reads
  about 3.3 deg/s wrong while skiing, always the same way, though its bias at rest is steady.
- Turn bounds in the files come from the author's algorithm. They are not labels, so there is no labels.json. Run starts and ends are his too, and are written as events.
- Two of the eleven intervals of S IZOLACIOU are not runs with turns: see not_a_run()."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .manifest import SkrWriter, raw_path, stream_head

SIDES = {"left": "YQR", "right": "JOR"}
SESSIONS = {"bez-izolacie": "hrasko/prep", "s-izolaciou": "hrasko/locked-s-izolaciou"}
SOURCE = "github.com/RichardHrasko/ski-imu-analysis, no licence, local use only"
CLOCK_NOTE = "Beats state the author's assumption that both sensors and GPS start together. In truth the left ski is about 0.13 s late, and GPS is known to about 1 s."
BLOCK = 100


def _table(path, sep):
    d = pd.read_csv(path, sep=sep)
    return d.to_numpy(float)


def half_rate(acc):
    """200 Hz counts -> 100 Hz at the instants of the gyro samples, weights 1 2 1, so without delay."""
    p = np.r_[acc[:1], acc, acc[-1:]]
    return np.round((p[:-2] + 2 * p[1:-1] + p[2:]) / 4)[::2].astype(np.int32)


STILL_DPS = 1.0  # a ski that is skied turns at 50 deg/s and more (rms); one that lies in the snow at under 0.1


def not_a_run(row, gps_end_s, spin_dps):
    """Why an interval of the author's list holds no skied run with turns, or "". It uses the author's files only: the GPS track, his own turn count and the spread of the raw
    gyro. Nothing that we estimate goes in, so leaving such an interval out cannot flatter an estimator. row: a row of run_intervals.csv; spin_dps: rms of each gyro about its mean."""
    why = []
    if row.tStart < 0 or row.tStop > gps_end_s:
        why.append("it lies outside the GPS track")
    if max(spin_dps) < STILL_DPS:
        why.append("both sensors lie still")
    if getattr(row, "turnCount", None) == 0:
        why.append("the author's own detector found no turn")
    return "; ".join(why)


def write_session(folder, name, out):
    """folder holds JOR-Acc.csv, JOR-Gyro.csv, YQR-..., gps.track and run_intervals.csv."""
    heads = [stream_head(k, side, 100.0, "ski", f"unit {u}", 16.0, 1000.0, resolution_ns=1e7) for k, (side, u) in enumerate(SIDES.items())]
    track = np.genfromtxt(folder / "gps.track", delimiter=",", comments="#", ndmin=2)
    runs = pd.read_csv(folder / "run_intervals.csv")
    facts, spin = dict(name=name), []
    with SkrWriter(out / f"{name}.skr", dict(format="SKR1", session=name, created_utc=str(pd.to_datetime(track[0, 0], unit="ms")), source=SOURCE, app="edgehold data convert", notes=CLOCK_NOTE, streams=heads)) as w:
        for k, (side, u) in enumerate(SIDES.items()):
            a, g = _table(folder / f"{u}-Acc.csv", ";"), _table(folder / f"{u}-Gyro.csv", ";")
            if abs(np.median(np.diff(a[:, 0])) - 0.005) > 1e-6 or abs(np.median(np.diff(g[:, 0])) - 0.01) > 1e-6 or abs(len(a) - 2 * len(g)) > 2:
                raise ValueError(f"{name} {u}: expected 200 Hz acceleration beside 100 Hz gyro")
            a = half_rate(a[:, 1:])
            n = min(len(a), len(g))
            c = np.clip(np.c_[a[:n], g[:n, 1:]], -32768, 32767).astype(np.int32)
            for i in range(0, n, BLOCK):
                w.imu(k, i * 1e7, 1e7, c[i:i + BLOCK], i)
                w.beat(k, i * 1e7, i * 1e7)
            facts[f"seconds_{side}"] = n / 100
            rate = g[:, 1:] * 1000 / 32768
            spin.append([float(np.sqrt(rate[round(r.tStart * 100):round(r.tStop * 100)].var(0).sum())) for r in runs.itertuples()])
        t = (track[:, 0] - track[0, 0]) * 1e6
        for x, r in zip(t, track):  # time ms, lat, lon, altitude, accuracy, bearing, speed
            w.gnss(x, r[1], r[2], alt=r[3], h_acc=r[4], course_deg=r[5], speed=r[6])
        why = [not_a_run(r, t[-1] * 1e-9, s) for r, s in zip(runs.itertuples(), zip(*spin))]
        for r, no in zip(runs.itertuples(), why):
            if no:
                w.event(r.tStart * 1e9, "note", text=f"not a run: {no}")
                continue
            w.event(r.tStart * 1e9, "run_start")
            w.event(r.tStop * 1e9, "run_end")
    facts |= dict(runs=why.count(""), not_runs=why)  # not_runs goes with run_times, one entry each: "" or the reason
    facts["run_times"] = [[round(float(a), 2), round(float(b), 2)] for a, b in zip(runs.tStart, runs.tStop)]
    return facts


def convert(out, locked=False):
    name = "s-izolaciou" if locked else "bez-izolacie"
    return [write_session(raw_path(SESSIONS[name]), name, out)]
