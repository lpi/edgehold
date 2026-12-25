"""From a raw log and the key to samples, and from samples to .skr. The live tool and later replays use this same path."""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter, deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import wire as w

G = 9.80665
UNITS = {"ns": 1, "us": 1000, "ms": 1_000_000}


@dataclass
class Take:
    """Everything one band sent. One row per sample; accelerometer and gyro kept apart, because nobody has shown that they always come in pairs."""
    acc: np.ndarray  # n x 3 float32, m/s2 as reported by others
    gyr: np.ndarray  # rad/s as inferred by others
    acc_stamp: np.ndarray  # uint64, as sent
    gyr_stamp: np.ndarray
    acc_batch: np.ndarray  # row of `host` this sample came with
    gyr_batch: np.ndarray
    host: np.ndarray  # arrival of each batch, s, this computer's steady clock
    conn: np.ndarray  # connection number of each batch
    host_ns: np.ndarray  # the same, exact
    marks: list = field(default_factory=list)  # (host s, dict)
    count: Counter = field(default_factory=Counter)
    head: dict = field(default_factory=dict)

    def save(self, path):
        np.savez_compressed(path, **{k: getattr(self, k) for k in ARRAYS}, meta=json.dumps(dict(marks=self.marks, count=self.count, head=self.head)))

    @classmethod
    def load(cls, path):
        z = np.load(path, allow_pickle=False)
        m = json.loads(str(z["meta"]))
        return cls(**{k: z[k] for k in ARRAYS}, marks=[tuple(x) for x in m["marks"]], count=Counter(m["count"]), head=m["head"])


ARRAYS = ("acc", "gyr", "acc_stamp", "gyr_stamp", "acc_batch", "gyr_batch", "host", "conn", "host_ns")


def decode(records, key: bytes) -> Take:
    keys, phone, trial = None, None, None
    parts, theirs, recent, last = w.Assembler(), w.Assembler(), deque(maxlen=32), None
    conn, batches, host, conns, marks, count, head = 0, [], [], [], [], Counter(), {}
    for kind, t, data in records:
        if kind == "H":
            head = json.loads(data)
        elif kind == "M":
            marks.append((t * 1e-9, json.loads(data)))
        elif kind == "C":
            conn += 1
            keys, parts, theirs, last = None, w.Assembler(), w.Assembler(), None
            recent.clear()
        elif kind == "D":
            count["disconnects"] += 1
        elif kind == "T":
            for f in theirs.feed(data):
                if f.kind == w.DATA and f.payload[:2] == bytes([1, w.PLAIN]):
                    c = f.payload[2:]
                    if w.get(c, 2) == 26:
                        phone = w.get(c, 3, 30, 1)
                    elif w.get(c, 2) == 27:
                        keys = trial
        elif kind == "R":
            before = parts.bad_crc
            for f in parts.feed(data):
                if f.kind == w.SESSION:
                    last = None
                if f.kind != w.DATA or len(f.payload) < 3:
                    continue
                mark = (f.seq, hashlib.blake2s(f.payload, digest_size=8).digest())
                if mark in recent:
                    count["frames_twice"] += 1
                    continue
                if last is not None and (f.seq - last & 255) < 128:
                    count["frames_missing"] += f.seq - last - 1 & 255
                recent.append(mark)
                last = f.seq
                count["frames"] += 1
                if f.payload[0] & 15 != w.CH_COMMAND:
                    continue
                c = f.payload[2:]
                try:
                    if f.payload[1] == w.PLAIN:
                        n, proof = w.get(c, 3, 31, 1), w.get(c, 3, 31, 2)
                        if w.get(c, 1) == 1 and n and proof and phone:
                            k = w.session_keys(key, phone, n)
                            if w.band_proof(k, phone, n) == proof:
                                trial = k
                    elif keys:
                        c = w.ctr(keys.from_band, c)
                        if w.get(c, 1) == 8 and w.get(c, 2) == 53 and (b := w.read_batch(c)):
                            batches.append(b)
                            host.append(t)
                            conns.append(conn)
                    else:
                        count["not_decoded"] += 1
                except (ValueError, TypeError):
                    count["unreadable"] += 1
            count["bad_crc"] += parts.bad_crc - before

    def rows(which):
        n = [len(getattr(b, which)) for b in batches]
        flat = [s for b in batches for s in getattr(b, which)]
        return (np.array([s[1:] for s in flat], np.float32).reshape(-1, 3), np.array([s[0] for s in flat], np.uint64), np.repeat(np.arange(len(n)), n))

    a, at, ab = rows("acc")
    g, gt, gb = rows("gyro")
    return Take(a, g, at, gt, ab, gb, np.array(host, float) * 1e-9, np.array(conns, int), np.array(host, np.int64), marks, count, head)


def from_phone(path, phases=()):
    """The raw CSV of the iPhone app (arrival_ns, sensor a or g, band_stamp, x, y, z) as a Take. phases: [(name, first s, last s)] counted from the first sample.
    Lost, doubled or damaged frames are the app's business and cannot be seen here."""
    rows = [x.split(",") for x in Path(path).read_text().splitlines()[1:]]
    rows = [r for r in rows if len(r) == 6 and r[1] in "ag"]  # the last line may be torn
    arrival = np.array([int(r[0]) for r in rows], np.int64)
    kind, stamp = np.array([r[1] for r in rows]), np.array([int(r[2]) for r in rows], np.uint64)
    xyz = np.array([[float(v) for v in r[3:]] for r in rows], np.float32).reshape(-1, 3)
    host, batch = np.unique(arrival, return_inverse=True)
    a, g, h = kind == "a", kind == "g", host * 1e-9
    marks = [(h[0] + t, dict(phase=n, edge=e)) for n, t0, t1 in phases for e, t in (("start", t0), ("end", t1))]
    return Take(xyz[a], xyz[g], stamp[a], stamp[g], batch[a], batch[g], h, np.ones(len(h), int), host, marks, Counter(), dict(tool="iPhone app"))


# time -----------------------------------------------------------------------------------------------------------------------------------

@dataclass
class Times:
    """Time of every accelerometer sample on the band's clock."""
    t: np.ndarray  # s
    index: np.ndarray  # sample number, counting the missing ones
    piece: np.ndarray  # rises when the band's clock starts over or the connection changed
    period: float  # s, median
    unit: str
    per_batch: bool  # True: the band stamps batches, not samples
    lost: int
    steps: np.ndarray  # step between samples in periods, without the first of each piece


def find_unit(stamp, batch, host, conn):
    """ns, us or ms: whichever makes the band's clock run at about one second per second."""
    last = np.r_[np.flatnonzero(np.diff(batch)), len(batch) - 1]
    s, h, c = stamp[last].astype(np.int64), host[batch[last]], conn[batch[last]]
    ok = (np.diff(s) > 0) & (np.diff(c) == 0)
    if not ok.any():
        raise ValueError("the band's time stamps do not move")
    rate = np.diff(s)[ok].sum() / max(np.diff(h)[ok].sum(), 1e-9)  # counts per second
    unit = min(UNITS, key=lambda u: abs(np.log(rate * UNITS[u] / 1e9)))
    off = rate * UNITS[unit] / 1e9
    if not 0.5 < off < 2:
        raise ValueError(f"time stamps count {rate:.4g} per second, which is no unit we know")
    return unit


def times(take: Take, unit=None) -> Times:
    st, b = take.acc_stamp.astype(np.int64), take.acc_batch
    if len(st) < 20:
        raise ValueError("too few samples")
    unit = unit or find_unit(st, b, take.host, take.conn)
    t = (st - st[0]) * (UNITS[unit] * 1e-9)
    inside = np.diff(b) == 0
    per_batch = bool(np.mean(np.diff(t)[inside] <= 0) > 0.5)
    c = take.conn[b]
    if per_batch:
        first = np.r_[0, np.flatnonzero(~inside) + 1]
        n = np.diff(np.r_[first, len(b)])
        d = np.diff(t[first]) / n[1:]
        period = float(np.median(d[d > 0]))
        k = np.concatenate([np.arange(m) - (m - 1) for m in n])
        t = t + k * period
    else:
        d = np.diff(t)
        period = float(np.median(d[d > 0]))
    d = np.diff(t)
    new = (d < -period) | (np.diff(c) != 0)
    step = np.where(new, 1, np.maximum(1, np.round(d / period))).astype(np.int64)
    piece = np.r_[0, np.cumsum(new)]
    index = np.r_[0, np.cumsum(step)]
    index = index - index[np.r_[0, np.flatnonzero(new) + 1]][piece]
    return Times(t, index, piece, period, unit, per_batch, int((step - 1).sum()), (d / period)[~new])


def quantum(x: np.ndarray):
    """The step between neighbouring values of one axis, or None. Works on float32 values that are multiples of one step (plus an offset)."""
    u = np.unique(x.astype(np.float64))
    if len(u) < 6:
        return None
    ulp = 2.0 ** -23 * np.maximum(np.abs(u[1:]), 1e-6)
    d = np.diff(u)
    d = d[d > 4 * ulp]
    if len(d) < 5:
        return None
    lo = np.sort(d)[:max(3, len(d) // 20)]
    q = float(np.median(d[d < 1.5 * np.median(lo)]))
    v = u - u[len(u) // 2]
    reach = 20 * q
    for _ in range(40):  # widen step by step, so that the whole-number count stays certain
        m = np.abs(v) <= reach
        k = np.round(v[m] / q)
        if (k * k).sum() == 0:
            return None
        q = float((k * v[m]).sum() / (k * k).sum())
        if m.all():
            break
        reach *= 1.6
    r = v - q * np.round(v / q)
    return q if np.sqrt(np.mean(r * r)) < 0.06 * q else None


def whole_multiple(x, q):
    r = x / q - np.round(x / q)
    return bool(np.sqrt(np.mean(r * r)) < 0.06)


# .skr -----------------------------------------------------------------------------------------------------------------------------------

def _recording():
    try:
        from edgehold import recording
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
        from edgehold import recording
    return recording


def scale_for(x, steps, unit_per_range):
    """(range, scale): the band's own step if all values are multiples of it, otherwise the smallest usual range that holds the peak."""
    q = quantum(np.concatenate([x[:, i] for i in range(3)]))
    peak = float(np.abs(x).max()) if len(x) else 0.0
    if q and whole_multiple(x.astype(float), q) and peak < 32767 * q:
        return 32768 * q / unit_per_range, q
    r = next((s for s in steps if s * unit_per_range * 32767 / 32768 > peak), steps[-1])
    return r, r * unit_per_range / 32768


def write_skr(path, takes, place="cuff", notes=""):
    """takes: {side: Take}. Side is left, right or none. The host clock is this computer's steady clock, the same for both bands."""
    rec = _recording()
    streams, jobs = [], []
    for i, (side, k) in enumerate(takes.items()):
        tm = times(k)
        n = min(len(k.acc), len(k.gyr))
        if not (len(k.acc) == len(k.gyr) and np.array_equal(k.acc_batch, k.gyr_batch)):
            raise ValueError("accelerometer and gyro samples do not come in pairs: look at the raw log first")
        ra, sa = scale_for(k.acc, (8, 16, 32, 64), G)
        rg, sg = scale_for(k.gyr, (500, 1000, 2000, 4000), np.pi / 180)
        h = rec.stream_head(i, side, 1 / tm.period, place=place, device="xiaomi smart band 10", resolution_ns=UNITS[tm.unit])
        h["acc"], h["gyro"] = dict(range_g=float(ra), scale=float(sa)), dict(range_dps=float(rg), scale=float(sg))
        streams.append(h)
        c = np.hstack([np.round(k.acc[:n] / sa), np.round(k.gyr[:n] / sg)]).clip(-32768, 32767).astype(np.int16)
        jobs.append((i, k, tm, c))
    any_head = next(iter(takes.values())).head
    head = dict(format="SKR1", session=any_head.get("session", "desk"), created_utc=any_head.get("created_utc", ""), source="bandtool desk test",
                app="bandtool", notes=notes or "range is a guess unless measured", streams=streams)
    with rec.SkrWriter(path, head) as f:
        for i, k, tm, c in jobs:
            t0 = tm.t[0]
            base = int(k.acc_stamp[0]) * UNITS[tm.unit]
            edge = np.flatnonzero(np.diff(k.acc_batch[:len(c)]) | np.diff(tm.piece[:len(c)])) + 1
            cuts = np.r_[0, edge, len(c)]
            for a, b in zip(cuts[:-1], cuts[1:]):
                off = np.round((tm.t[a:b] - tm.t[a]) * 1e6).astype(np.int64)
                lost = 0 if a == 0 or tm.piece[a] != tm.piece[a - 1] else int(tm.index[a] - tm.index[a - 1] - 1)
                f.imu(i, base + round((tm.t[a] - t0) * 1e9), tm.period * 1e9, c[a:b], int(tm.index[a]), epoch=int(tm.piece[a]) + 1, lost=lost,
                      t_host_ns=round(k.host[k.acc_batch[a]] * 1e9), offsets_us=off)
        for t, m in sorted({(t, json.dumps(m, sort_keys=True)) for k in takes.values() for t, m in k.marks}):
            f.event(round(t * 1e9), "note", text=m)
    return path
