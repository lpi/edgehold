"""Phone at 10 Hz with hand-labelled turns: github.com/SkiUserAnonymous/SkiTurnDetection, commit 4907976. NO LICENCE: local use only, never in git.

105 short recordings, two phones, winter 2024. A recording is locked if the SHA-256 of its raw file starts with 8 to f. Traps, all handled here:
- Vectors are stored as z, y, x (app/labels_namespace.py). Read as x, y, z they form a left-handed frame: the direction of "up" then turns the wrong way
  against the gyro, and every integrated attitude is wrong. Written here as x, y, z.
- "TotalAcceleration" includes gravity and is what we write. "Accelerometer" in these files has gravity removed.
- Stamps lie on an exact 0.1 s grid, so the author resampled. The true sampling instants are unknown, by up to about 0.1 s.
- It is the phone's own clock, so host time and device time are the same.
- The phone was strapped to the calf (Robak & Turek 2025, doi 10.1007/978-3-031-97567-7_8; Szymocha et al., arXiv 2608.07513). Which leg is not said per file. The header keeps
  place "body", side "none". Labels were set by an instructor from video.
- Style, skill level, slope and skier come from a table in a second repository by the same group (github.com/mszymocha/SkiC-LSTM, MIT). It holds the same 105 recordings, so
  it is not a second data set, and its file names lack our "_sp". Do not open it for tuning: it contains our locked half."""
from __future__ import annotations

import ast
import pathlib

import numpy as np
import pandas as pd

from .manifest import SkrWriter, counts, manifest, raw_path, stream_head, write_labels

SOURCE = "github.com/SkiUserAnonymous/SkiTurnDetection, no licence, local use only"


def is_locked(sha):
    return sha[0] in "89abcdef"


def name_of(rel):
    return "-".join(pathlib.PurePosixPath(rel).parts[-3:])[:-4]


def vectors(column):
    """Text "[z, y, x]" per row -> n x 3 in the order x, y, z; NaN where a row is empty."""
    return np.array([ast.literal_eval(v)[:3] if isinstance(v, str) else [np.nan] * 3 for v in column], float)[:, ::-1]


def styles():
    """{recording name: {style, level, slope, skier}} from the second repository's table."""
    names = {name_of(rel) for rel in manifest()["sets"]["phone"]["files"]}
    d = pd.read_csv(raw_path("phone-styles/all_session_metadata.csv"))
    out = {}
    for r in d.itertuples():
        n = "-".join(r.id.split("turns_labeled/")[1].split("/")[:3])
        n = n if n in names else n + "_sp"
        if n not in names or n in out:
            raise ValueError(f"no single recording for {r.id}")
        out[n] = dict(style=r.STYLE, level=r.SKIER_LEVEL, slope=r.SLOPE, skier=int(r.SKIER_ID))
    return out


def write_run(path, name, out):
    d = pd.read_csv(path)
    t = pd.to_datetime(d["time"])
    ns = (t - t.iloc[0]).dt.total_seconds().to_numpy() * 1e9
    a, g = vectors(d["TotalAcceleration"]), vectors(d["Gyroscope"])
    ok = np.isfinite(a).all(1) & np.isfinite(g).all(1)
    index = np.round(ns / 1e8).astype(np.int64)
    if (np.diff(index) <= 0).any() or np.abs(ns - index * 1e8).max() > 1e6:
        raise ValueError(f"{name}: time stamps are not on the 0.1 s grid")
    h = stream_head(0, "none", 10.0, "body", name.split("-")[0] + " phone", 8.0, 2000.0, resolution_ns=1e8)
    c = np.c_[counts(a, h["acc"]["scale"]), counts(g, h["gyro"]["scale"])]
    k = np.flatnonzero(ok)
    parts = [p for q in np.split(k, np.flatnonzero(np.diff(index[k]) != 1) + 1) for p in np.array_split(q, max(1, len(q) // 10)) if len(p)]
    with SkrWriter(out / f"{name}.skr", dict(format="SKR1", session=name, created_utc="", source=SOURCE, app="edgehold data convert",
                                              notes="Accelerometer includes gravity. Resampled to 0.1 s by the author. Worn on the calf, leg not stated.", streams=[h])) as w:
        for p in parts:
            w.imu(0, index[p[0]] * 1e8, 1e8, c[p], int(index[p[0]]), t_host_ns=index[p[-1]] * 1e8)
    sec = index * 0.1
    turns, open_ = [], None
    for s, side, status in zip(sec, d["Behavior"], d["Status"]):
        if status == "START":
            if side not in ("left", "right"):
                raise ValueError(f"{name}: turn without a side at {s:.1f} s")
            open_ = dict(t=round(float(s), 1), dir=side)
            turns.append(open_)
        elif status == "STOP" and open_ is not None:
            open_["t_end"] = round(float(s), 1)
    write_labels(out / f"{name}.labels.json", turns, SOURCE + "; labelled by hand by the authors", clock="host", offset_err_s=0.1)
    return dict(name=name, turns=len(turns), seconds=round(float(sec[-1]), 1), lost_rows=int((~ok).sum()), clipped_percent=round(float(100 * (np.abs(a[ok]) > 0.99 * 8 * 9.80665).any(1).mean()), 2),
                mean_turn_s=round(float(np.mean(np.diff([x["t"] for x in turns]))), 2) if len(turns) > 1 else None)


def convert(out, locked=False):
    f = manifest()["sets"]["phone"]["files"]
    st = styles()
    return [write_run(raw_path(rel), name_of(rel), out) | st[name_of(rel)] for rel, sha in sorted(f.items()) if is_locked(sha) == locked]
