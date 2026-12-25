"""Leg sensors with video-timed turns: Prochazka & Charvatova, Zenodo 22068548, CC BY 4.0, doi 10.1109/ACCESS.2025.3562686.

One skier, one 2151 m slope, three runs, a WitMotion unit above each ankle, a Garmin watch, and turns timed from a camera. Traps, all handled here:
- "Chip time" is a counter that adds 10 ms per sample. By the host's clock the units run at 99.0 to 99.3 Hz.
- Over Bluetooth (runs 1 and 2) the units also lost 0.1 to 0.5 s of samples a few times, and the counter hides it (found by b1-turns, #328). We find the steps from the
  arrival times and write them as gaps.
- Labels are on the camera's clock, whose offset to the host is not in the files. OFFSET below is our estimate.
- A label "L" is the switch INTO A RIGHT TURN (found by b1-turns, #338, and checked here). dir below is the turn that starts at t.
- Which unit is on which leg is not in the files. See SIDE.
- Only run 1 has a gyro."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .manifest import G, SkrWriter, counts, raw_path, stream_head, write_labels

DIR = "zenodo-22068548/dl"
FILES = {"run1": "Zaznam1BTall.xlsx", "run2": "Zaznam2BTall.xlsx", "run3": "Zaznam3USBall.xlsx"}
# Run 1: the paper's Fig. 3a (right leg, gyro x) is vector graphics; its curve matches unit ca:d6 at one constant lag in ten windows, and e6:a7 in none.
# Run 2: the same two units. Run 3: other names; unit COM4 repeats the acceleration pattern of the right leg, and both have the same tilt signs as in runs 1 and 2.
SIDE = {"ca:d6:8d:98:ee:75": "right", "e6:a7:c1:29:a5:ca": "left", "COM4": "right", "COM10": "left"}
# host time (from the first sample) minus camera time. Run 1: switch times from the roll rate of both legs. Runs 2, 3: run 1's acceleration pattern slid along the run.
# Fitted on all turns: use these to line data up, not to prove timing. Heading from the watch gives the same differences between runs within 0.2 s.
OFFSET = {"run1": 1.9, "run2": -4.1, "run3": -5.9}
OFFSET_ERR = 0.2
SOURCE = "Zenodo 22068548, Prochazka & Charvatova, CC BY 4.0"


def seconds(s):
    h, m, x = str(s).strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(x)


def sample_index(host, least_s=0.08, nominal=0.01):
    """Put lost samples back into the count. Returns index, period and t0: sample k was taken at t0 + index[k] * period on the host clock.

    Arrival is never early, so the smallest arrival still to come bounds the true time from above. That bound follows a straight line and jumps where samples were lost.
    Losses below least_s are not found. A jump is placed after the last sample that arrived too early to belong to the later line; if the radio was stalled just then, the place can be wrong by the stall."""
    n = len(host)
    i = np.arange(n)
    e = host - i * nominal
    w = 200
    lows = np.array([a + np.argmin(e[a:a + w]) for a in range(0, n - w + 1, w)]) if n >= 5 * w else np.array([], int)
    slope = np.median(np.diff(e[lows]) / np.diff(lows)) if len(lows) > 4 else np.polyfit(i, e, 1)[0]
    lost = np.zeros(n, int)
    for _ in range(3):
        period = nominal + slope
        bound = np.minimum.accumulate((e - slope * i)[::-1])[::-1]
        jumps = [k for k in np.flatnonzero(np.diff(bound) > 0.02)]
        groups = []
        for k in jumps:  # one loss may show as two or three rises close together
            if groups and k - groups[-1][-1] < 2 * w:
                groups[-1].append(k)
            else:
                groups.append([k])
        lost[:] = 0
        for g in groups:
            before, after = np.median(bound[max(0, g[0] - 5 * w):g[0] + 1]), np.median(bound[g[-1] + 1:g[-1] + 1 + 5 * w])
            if after - before > least_s and n - g[-1] > w:  # at the very end there is nothing to tell a loss from a late arrival
                lost[g[int(np.argmax([bound[k + 1] - bound[k] for k in g]))] + 1:] += round((after - before) / period)
        index = i + lost
        if len(lows) > 4:  # same slope for all pieces, from the lows, with the losses taken out
            slope = np.polyfit(index[lows], host[lows] - index[lows] * nominal, 1)[0]
    period = nominal + slope
    return index, period, np.percentile(host - index * period, 1)


def blocks(host, least=25, gap=0.005):
    """Split where a radio burst ends, at least `least` samples each: the last sample of a block really arrived at the block's arrival time."""
    ends = np.r_[np.flatnonzero(np.diff(host) > gap) + 1, len(host)]
    out, a = [], 0
    for b in ends:
        if b - a >= least or b == len(host):
            while b - a > 60000:
                out.append((a, a + 60000))
                a += 60000
            if b > a:
                out.append((a, b))
            a = b
    return out


def turns(video, offset):
    """Labels on the host clock. t is the switch, dir the turn it leads into."""
    t = np.array([seconds(x) for x in video.iloc[:, 1]]) + offset
    side = [str(x)[0] for x in video.iloc[:, 0]]
    if (np.diff(t) <= 0).any() or set(side) - {"L", "R"}:
        raise ValueError("turn labels must rise in time and start with L or R")
    return [dict(t=round(float(a), 3), dir={"L": "right", "R": "left"}[s], label=str(n)) for a, s, n in zip(t, side, video.iloc[:, 0])]


def write_run(sheets, name, out):
    """sheets: Acceleration, Garmin, VideoTurns as data frames. Writes NAME.skr and NAME.labels.json, returns facts."""
    acc = sheets["Acceleration"]
    host = acc["Time"].map(seconds).to_numpy()
    zero = host.min()
    col = [c for c in acc if c.startswith("Acceleration")] + [c for c in acc if c.startswith("Angular velocity")]
    if len(col) not in (3, 6):
        raise ValueError(f"expected 3 or 6 signal columns, found {col}")
    units = sorted(acc["Device name"].unique(), key=lambda u: SIDE[u.strip()])
    rate, lost, heads, parts = {}, {}, [], []
    for k, u in enumerate(units):
        m = (acc["Device name"] == u).to_numpy()
        h, x = host[m] - zero, acc.loc[m, col].to_numpy(float)
        chip = pd.to_datetime(acc.loc[m, "Chip Time()"].str.strip().str.replace(r":(\d{3})$", r".\1", regex=True)).astype("datetime64[ms]").astype(np.int64).to_numpy()
        step = np.diff(chip)
        if np.isnan(x).any() or (step <= 0).any() or (step % 10).any():
            raise ValueError(f"{name} {u}: the chip counter does not run in steps of 10 ms")
        index, period, t0 = sample_index(h)
        if (step != 10).any():  # losses the counter does admit to
            raise ValueError(f"{name} {u}: the chip counter skips; not seen in the published files, so not handled")
        side = SIDE[u.strip()]
        rate[side], lost[side] = 1 / period, [[round(float(t0 + period * index[k]), 1), round(float((index[k + 1] - index[k] - 1) * period), 2)] for k in np.flatnonzero(np.diff(index) != 1)]
        hd = stream_head(k, side, 1 / period, "leg", "WitMotion, above the ankle", 16.0, 2000.0 if len(col) == 6 else None)
        heads.append(hd)
        c = counts(x[:, :3] * G, hd["acc"]["scale"])
        if len(col) == 6:
            c = np.c_[c, counts(np.radians(x[:, 3:]), hd["gyro"]["scale"])]
        parts.append((k, h, index, t0, period, c))
    g = sheets["Garmin"]
    gt = pd.to_datetime(g.iloc[:, 0])
    gt = (gt - gt.iloc[0].normalize()).dt.total_seconds().to_numpy() - zero
    keep = np.r_[True, np.diff(gt) > 0]  # the watch repeats a few time stamps
    with SkrWriter(out / f"{name}.skr", dict(format="SKR1", session=name, created_utc=str(g.iloc[0, 0]), source=SOURCE, app="edgehold data convert",
                                              notes="Device time is the host clock, from a line under the arrival times, because the units have no clock of their own. Samples lost by the radio are gaps.",
                                              streams=heads)) as w:
        for k, h, index, t0, period, c in parts:
            cut = np.flatnonzero(np.diff(index) != 1) + 1
            for a, b in blocks(h):
                e = np.r_[a, cut[(cut > a) & (cut < b)], b]
                for p, q in zip(e[:-1], e[1:]):
                    w.imu(k, (t0 + period * index[p]) * 1e9, period * 1e9, c[p:q], int(index[p]), lost=int(index[p] - index[p - 1] - 1) if p else 0, t_host_ns=h[q - 1] * 1e9)
        for t, r in zip(gt[keep], g[keep].itertuples(index=False)):
            w.gnss(t * 1e9, r[1], r[2], alt=r[3], speed=r[6])
    lab = turns(sheets["VideoTurns"], OFFSET[name])
    write_labels(out / f"{name}.labels.json", lab, SOURCE + "; turns timed from video by the authors", clock="host", offset_err_s=OFFSET_ERR, camera_offset_s=OFFSET[name],
                 dir_note="t is the switch, dir the turn it leads into; the file's L is the switch into a right turn")
    return dict(name=name, turns=len(lab), rate_left_hz=round(rate["left"], 3), rate_right_hz=round(rate["right"], 3), gyro=len(col) == 6, seconds=round(float(host.max() - zero), 1), lost_left=lost["left"], lost_right=lost["right"],
                sides="matched to the paper's right-leg plot" if name == "run1" else "same units as run 1" if name == "run2" else "inferred from the signal, not stated by the authors")


def convert(out, locked=False):
    if locked:
        raise ValueError("leg has no locked part; all three runs have been seen")
    return [write_run(pd.read_excel(raw_path(DIR) / f, sheet_name=None, engine="calamine"), n, out) for n, f in FILES.items()]


# ---------------------------------------------------------------- a sensor on each ski boot

BOOTS_DIR = "gh-ski-coach/assets/sample_runs"
BOOTS_FILES = {"run1": "presentation_run_1.json", "run2": "presentation_run_2.json"}
BOOTS_SOURCE = "github.com/footballer10/ski_coach, no licence, local use only"


def write_boots(data, name, out):
    """Set "boots": github.com/footballer10/ski_coach, commit dfa3840. NO LICENCE: local use only, never in git.

    Two runs on snow, one skier, a WitMotion WT9011DCL strapped to each ski boot, over Bluetooth to an iPhone. The only recordings from ski boots we have found. Traps:
    - The app swaps y and z of the RIGHT ACCELEROMETER and leaves the gyro alone. Undone here. Check: on both boots gyro z follows the unit's own yaw angle and the two boots agree
      axis by axis (0.8 to 0.94), so z is up on both; the stored right accelerometer has y up.
    - Samples are stamped on arrival by the phone. The true rate is 24.82 Hz, stamps scatter by 20 ms and are up to 0.27 s late.
    - Turns, "edge angles" and scores in the file come from the app. They are not truth and are not written as labels. Its turn
      directions are the opposite of the measured yaw in all 33 turns. Its edge angle is the unit's own pitch, straight from the chip.
    - Where on the boot the strap sat is not stated; "cuff" in the header is our assumption."""
    r = data["analysisResults"]
    heads, parts, facts = [], [], {}
    stamps = {s: np.array([q["timestamp"] for q in r[f"processed{s}Samples"]], float) / 1000 for s in ("Left", "Right")}
    zero = min(v[0] for v in stamps.values())
    for k, s in enumerate(("Left", "Right")):
        q = r[f"processed{s}Samples"]
        a, g = (np.array([[v[c] for c in cols] for v in q], float) for cols in (("ax", "ay", "az") if s == "Left" else ("ax", "az", "ay"), ("gx", "gy", "gz")))
        h = np.maximum.accumulate(stamps[s] - zero)
        index, period, t0 = sample_index(h, nominal=0.04)
        hd = stream_head(k, s.lower(), 1 / period, "cuff", "WitMotion WT9011DCL", 16.0, 2000.0, resolution_ns=1e6)
        heads.append(hd)
        parts.append((k, h, index, t0, period, np.c_[counts(a * G, hd["acc"]["scale"]), counts(np.radians(g), hd["gyro"]["scale"])]))
        facts[f"rate_{s.lower()}_hz"] = round(1 / period, 3)
    first, last = r["segments"][0]["startIndexLeft"], r["segments"][-1]["endIndexLeft"]
    run = [round(float(stamps["Left"][min(j, len(stamps["Left"]) - 1)] - zero), 2) for j in (first, last)]
    with SkrWriter(out / f"{name}.skr", dict(format="SKR1", session=name, created_utc=r["runStartTime"][:10], source=BOOTS_SOURCE, app="edgehold data convert",
                                              notes="Strapped to the boot; place on the boot not stated. Device time is phone time, from a line under the arrival times.", streams=heads)) as w:
        for k, h, index, t0, period, c in parts:
            cut = np.flatnonzero(np.diff(index) != 1) + 1
            e = np.unique(np.r_[np.arange(0, len(h), 5), cut, len(h)])
            for a, b in zip(e[:-1], e[1:]):
                w.imu(k, (t0 + period * index[a]) * 1e9, period * 1e9, c[a:b], int(index[a]), lost=int(index[a] - index[a - 1] - 1) if a else 0, t_host_ns=h[b - 1] * 1e9)
        w.event(run[0] * 1e9, "run_start")
        w.event(run[1] * 1e9, "run_end")
    return dict(name=name, seconds=round(float(max(v[-1] for v in stamps.values()) - zero), 1), run_times=[run], turns_by_their_app=r["turnCount"], **facts)


def convert_boots(out, locked=False):
    if locked:
        raise ValueError("boots has no locked part")
    return [write_boots(json.loads((raw_path(BOOTS_DIR) / f).read_text()), n, out) for n, f in BOOTS_FILES.items()]
