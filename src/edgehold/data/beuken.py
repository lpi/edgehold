"""Ten sensors along the right ski: Beuken et al. 2024, Kaggle leopoldbeuken/distributed-imu-sensors-on-an-alpine-ski, Apache 2.0, doi 10.3390/s24061805.

Runs 4 and 5 of folder 1_23 (one skier, one warm day, one easy slope). Runs 6 to 10 are locked. Traps, all handled here:
- The range is +-32 g and +-250 deg/s, read off the data. The paper says 16 g and 2000 deg/s and that nothing saturates; the gyro does, up to 5 % of the time near the tip.
- FILE ORDER: sensors 1 to 5 run from the binding to the TIP, the reverse of the paper's figures. 6 is underfoot, 7 to 10 run from the binding to the tail.
- Steps between samples alternate between 1.39 and 1.40 ms, and card writes leave gaps of up to 0.37 s. The true sample times are kept.
- Runs 1 to 3 had a loose front half and are left out; they also exist twice in the archive.
- Sensors 1 to 5 have x to the tip, 6 has y to the tip, 7 to 10 have x to the tail. z is up on all of them. to_ski() turns them into ski axes."""
from __future__ import annotations

import io
import zipfile

import numpy as np
import pandas as pd

from .manifest import SkrWriter, counts, raw_path, stream_head

ZIP = "kaggle-beuken/dl/ds.zip"
FOLDER = "Outdoor Testing/Outdoor Testing/1_23"
DEV, LOCKED = (4, 5), (6, 7, 8, 9, 10)
N, FIELDS = 10, 64  # time_us, then gyro xyz (rad/s) and accel xyz (m/s^2) per sensor, then three unused columns
RANGE_G, RANGE_DPS = 32.0, 250.0
# Measured by b1-vibration (#326) from the lab files: a_i - a_6 = dw x r + w x (w x r). Our own fit of the same kind agrees within 0.015 m, and so does the
# spacing in the paper's photo if the ski is 180 cm long. The photo's "10 cm" bar does not agree with either.
X_M = (0.385, 0.508, 0.631, 0.757, 0.880, 0.0, -0.323, -0.446, -0.574, -0.695)
X_ERR = 0.015
_TIP_X, _TIP_Y, _TAIL_X = np.eye(3), np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1.0]]), np.diag([-1.0, -1.0, 1.0])
GAP = 2.5  # a step longer than this many periods means samples are missing


def to_ski(sensor):
    """3 x 3 matrix from the axes of sensor 1..10 to ski axes (x tip, y left, z up). Nominal: small tilts remain, about 12 to 17 degrees at the tip, where the ski curves up."""
    return _TIP_X if sensor <= 5 else _TIP_Y if sensor == 6 else _TAIL_X


def sensor_of(stream):
    """1..10 from a stream of these recordings (its id)."""
    return stream.head["id"] + 1


def parse(raw):
    """bytes -> (time in us, n x 10 x 6 in file units, damaged lines). Lines with a wrong number of fields or with letters in them are dropped."""
    lines = [x for x in raw.replace(b"\r", b"").split(b"\n") if x.strip()]
    good = [x for x in lines if x.count(b",") == FIELDS - 1]
    d = pd.read_csv(io.BytesIO(b"\n".join(good)), header=None, dtype=str if any(c in b"".join(good) for c in b"abcdfghijklmnopqrstuvwxyz") else float)
    a = d.apply(pd.to_numeric, errors="coerce").to_numpy(float)
    a = a[np.isfinite(a).all(1)]
    keep = np.r_[True, a[1:, 0] > np.maximum.accumulate(a[:, 0])[:-1]]
    a = a[keep]
    return a[:, 0].astype(np.int64), a[:, 1:1 + 6 * N].reshape(-1, N, 6), len(lines) - len(a)


def write_run(raw, name, out):
    t, x, bad = parse(raw)
    d = np.diff(t)
    period = float(np.median(d))
    step = np.where(d > GAP * period, np.maximum(2, np.round(d / period)), 1).astype(np.int64)
    index = np.r_[0, np.cumsum(step)]
    rate = 1e6 / np.polyfit(index, t - t[0], 1)[0]
    heads = [stream_head(k, "right", rate, "ski", f"ICM-42688-P, sensor {k + 1} in the file", RANGE_G, RANGE_DPS, resolution_ns=1000.0, x_m=X_M[k]) for k in range(N)]
    # Rounded to 0.01 in the file, and calibrated values go up to 1 % past the range: those are clipped samples and stay at full scale.
    c = np.concatenate([counts(x[:, :, 3:], heads[0]["acc"]["scale"]), counts(x[:, :, :3], heads[0]["gyro"]["scale"])], 2)
    cut = np.unique(np.r_[0, np.flatnonzero(step > 1) + 1, np.arange(0, len(t), 30000), len(t)])
    with SkrWriter(out / f"{name}.skr", dict(format="SKR1", session=name, created_utc="2024-01-24", source="Kaggle leopoldbeuken/distributed-imu-sensors-on-an-alpine-ski, Beuken et al., Apache 2.0",
                                              app="edgehold data convert", notes="Sensor axes differ by position: see edgehold.data.beuken.to_ski. No host clock.", streams=heads)) as w:
        for k in range(N):
            for a, b in zip(cut[:-1], cut[1:]):
                w.imu(k, int(t[a]) * 1000, period * 1000, c[a:b, k], int(index[a]), lost=int(index[a] - index[a - 1] - 1) if a else 0, offsets_us=t[a:b] - t[a], true_times=True)
    lim_a, lim_g = 0.99 * RANGE_G * 9.80665, 0.99 * np.radians(RANGE_DPS)
    pct = lambda v, lim: [round(float(100 * (np.abs(v[:, k]) >= lim).any(1).mean()), 3) for k in range(N)]
    return dict(name=name, seconds=round((t[-1] - t[0]) / 1e6, 1), rate_hz=round(rate, 1), gaps=int((step > 1).sum()), longest_gap_s=round(float(d.max() / 1e6), 3), damaged_lines=bad,
                clipped_acc_percent=pct(x[:, :, 3:], lim_a), clipped_gyro_percent=pct(x[:, :, :3], lim_g), x_m=list(X_M), x_err_m=X_ERR)


def convert(out, locked=False):
    with zipfile.ZipFile(raw_path(ZIP)) as z:
        return [write_run(z.read(f"{FOLDER}/run{k}.txt"), f"run{k}", out) for k in (LOCKED if locked else DEV)]
