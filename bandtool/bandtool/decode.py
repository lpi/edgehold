"""From a raw log and the key to samples, and from samples to .skr. The live tool and later replays use this same path."""
from __future__ import annotations

import hashlib
import json
import math
import sys
import zlib
from collections import Counter, deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import wire as w
from .timeline import Timeline, impossible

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
    missing: np.ndarray = None  # radio messages missing just before each batch, by their running number; other messages than motion are counted too
    marks: list = field(default_factory=list)  # (host s, dict)
    count: Counter = field(default_factory=Counter)
    head: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.missing is None:
            self.missing = np.zeros(len(self.host_ns), int)

    def save(self, path):
        np.savez_compressed(path, **{k: getattr(self, k) for k in ARRAYS}, meta=json.dumps(dict(marks=self.marks, count=self.count, head=self.head)))

    @classmethod
    def load(cls, path):
        z = np.load(path, allow_pickle=False)
        m = json.loads(str(z["meta"]))
        old = dict(missing=np.zeros(len(z["host"]), int))  # files written before 27 December 2026
        return cls(**{k: z[k] if k in z else old[k] for k in ARRAYS}, marks=[tuple(x) for x in m["marks"]], count=Counter(m["count"]), head=m["head"])


ARRAYS = ("acc", "gyr", "acc_stamp", "gyr_stamp", "acc_batch", "gyr_batch", "host", "conn", "host_ns", "missing")


class Repeats:
    """The band may send one motion message twice under two numbers. Same rule in BandLink.swift: a message equal to one of the last eight is dropped and counted."""

    def __init__(self):
        self.recent = deque(maxlen=8)

    def seen(self, acc):
        if acc and acc in self.recent:
            return True
        self.recent.append(acc)
        return False


def decode(records, key: bytes) -> Take:
    keys, phone, trial = None, None, None
    parts, theirs, recent, last = w.Assembler(), w.Assembler(), deque(maxlen=32), None
    conn, batches, host, conns, marks, count, head = 0, [], [], [], [], Counter(), {}
    missing, hole, repeats, first_nonce = [], 0, Repeats(), None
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
                        first_nonce = first_nonce or phone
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
                if last is not None and 0 < (f.seq - last & 255) < 128:
                    count["frames_missing"] += f.seq - last - 1 & 255
                    hole += f.seq - last - 1 & 255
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
                            if repeats.seen(b.acc):
                                count["batches_twice"] += 1
                                continue
                            batches.append(b)
                            host.append(t)
                            conns.append(conn)
                            missing.append(hole)
                            hole = 0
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
    if first_nonce:
        head = dict(head, epoch=zlib.crc32(first_nonce))
    return Take(a, g, at, gt, ab, gb, np.array(host, float) * 1e-9, np.array(conns, int), np.array(host, np.int64), np.array(missing, int), marks, count, head)


def from_phone(path, phases=()):
    """The raw CSV of the iPhone app (arrival_ns, sensor a or g, band_stamp, x, y, z) as a Take. phases: [(name, first s, last s)] counted from the first sample.
    Doubled or damaged frames are the app's business and cannot be seen here; a message that came twice is dropped as in the app."""
    rows = [x.split(",") for x in Path(path).read_text().splitlines()[1:]]
    rows = [r for r in rows if len(r) == 6 and r[1] in "ag"]  # the last line may be torn
    groups, count, repeats = {}, Counter(), Repeats()
    for r in rows:  # a message that brings samples again under the same arrival time would be two messages in one radio packet: rare, and then taken as one
        groups.setdefault(int(r[0]), {"a": [], "g": []})[r[1]].append((int(r[2]), *map(float, r[3:])))
    for h in [h for h, x in groups.items() if repeats.seen(x["a"])]:
        count["batches_twice"] += 1
        del groups[h]
    host = np.array(list(groups), np.int64)

    def flat(k):
        x = [v for g in groups.values() for v in g[k]]
        return (np.array([v[1:] for v in x], np.float32).reshape(-1, 3), np.array([v[0] for v in x], np.uint64), np.repeat(np.arange(len(groups)), [len(g[k]) for g in groups.values()]))

    a, at, ab = flat("a")
    g, gt, gb = flat("g")
    h = host * 1e-9
    marks = [(h[0] + t, dict(phase=n, edge=e)) for n, t0, t1 in phases for e, t in (("start", t0), ("end", t1))]
    return Take(a, g, at, gt, ab, gb, h, np.ones(len(h), int), host, np.zeros(len(h), int), marks, count, dict(tool="iPhone app"))


# time -----------------------------------------------------------------------------------------------------------------------------------

@dataclass
class Times:
    """Number and time of every accelerometer sample on the band's clock. How: timeline.py."""
    t: np.ndarray  # s since the first sample, jitter taken out
    index: np.ndarray  # sample number, counting the missing ones; starts at 0 in every piece
    piece: np.ndarray  # rises when the band's clock starts over
    period: float  # s
    unit: str
    per_batch: bool  # True: the band stamps messages, not samples
    lost: int  # samples, silences of more than a second not included
    losses: int  # in so many places
    longest: int  # samples
    silences: list  # s: stretches of more than a second without a sample
    jitter: float  # s, standard deviation of the stamps round the fitted line
    placed: list  # one timeline.Placed per batch with accelerometer samples; its tag is the batch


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
    if (old := getattr(take, "_times", None)) and unit in (None, old.unit):
        return old  # the report asks several times
    if len(take.acc_stamp) < 20:
        raise ValueError("too few samples")
    unit = unit or find_unit(take.acc_stamp, take.acc_batch, take.host, take.conn)
    ns, cut = [int(v) * UNITS[unit] for v in take.acc_stamp], np.r_[0, np.flatnonzero(np.diff(take.acc_batch)) + 1, len(take.acc_batch)]
    bad = [int(take.acc_batch[a]) for a, b in zip(cut[:-1], cut[1:]) if impossible(ns[a:b])]
    if bad:  # one such message must not cost the whole report
        a, g = ~np.isin(take.acc_batch, bad), ~np.isin(take.gyr_batch, bad)
        take.acc, take.acc_stamp, take.acc_batch = take.acc[a], take.acc_stamp[a], take.acc_batch[a]
        take.gyr, take.gyr_stamp, take.gyr_batch = take.gyr[g], take.gyr_stamp[g], take.gyr_batch[g]
        take.count["impossible_stamps"] += len(bad)
        return times(take, unit)
    which = take.acc_batch[cut[:-1]].tolist()
    line, placed, hole, k = Timeline(), [], 0, 0
    for a, b, i in zip(cut[:-1].tolist(), cut[1:].tolist(), which):
        hole += int(take.missing[k:i + 1].sum())  # also those before a message without accelerometer samples
        k = i + 1
        placed += line.add(i, ns[a:b], hole)
        hole = 0
    placed += line.finish()
    t = np.array([v for p in placed for v in p.t_ns], np.int64)
    late = np.array([v for p in placed for v in p.late_ns], float)
    one = [len(p.t_ns) > 1 and len(p.late_ns) == 1 for p in placed]
    silences = [(b.t_ns[0] - a.t_ns[-1]) * 1e-9 for a, b in zip(placed, placed[1:]) if b.after_pause]
    take._times = Times((t - t[0]) * 1e-9, np.array([v for p in placed for v in p.index], np.int64), np.repeat([p.epoch for p in placed], [len(p.t_ns) for p in placed]),
                        line.period * 1e-9, unit, bool(np.mean(one) > 0.5), line.lost, line.losses, line.longest, silences, float(late.std() * 1e-9), placed)
    return take._times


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


# The iPhone app writes while it receives, so it cannot wait for the largest value. These are the file's ranges, NOT the band's: wide enough not to clip before the sensor.
ACC_G, GYRO_DPS = 32.0, 4000.0
ACC_SCALE, GYRO_SCALE = ACC_G * G / 32768, GYRO_DPS * math.pi / 180 / 32768
DECLARED = (25.0, 50.0, 100.0, 104.0, 120.0, 200.0, 208.0, 400.0, 416.0)


def declared_rate(period_ns):
    """`rate_hz` of the header: the nearest usual rate, so that it does not change with every start. The measured period stands in every block."""
    hz = 1e9 / period_ns
    return min(DECLARED, key=lambda r: max(r / hz, hz / r))


def counts(xyz, scale):
    c = np.asarray(xyz, float) / scale
    return (np.sign(c) * np.floor(np.abs(c) + 0.5)).clip(-32768, 32767).astype(np.int16)


def pairs(ta, tg, period_ns):
    """For every accelerometer sample of one message the gyro sample that belongs to it, or -1. Same number of both: one to one. Otherwise the nearest stamp, at most one period away."""
    if len(ta) == len(tg):
        return list(range(len(ta)))
    out = []
    for t in ta:
        j = min(range(len(tg)), key=lambda i: abs(tg[i] - t), default=-1)
        out.append(j if j >= 0 and abs(tg[j] - t) <= period_ns else -1)
    return out


def blocks(take: Take):
    """The IMU_ blocks of one band, one per message or more where samples are missing inside it. BandLink.swift makes the same ones from the same stream, bit for bit:
    vectors/same_file.json. An accelerometer sample without a gyro sample is left out and counted as missing, never filled in."""
    tm, out, end, base = times(take), [], None, int(take.head.get("epoch", 1))
    unit = UNITS[tm.unit]
    ca, cg = counts(take.acc, ACC_SCALE), counts(take.gyr, GYRO_SCALE)
    a0, g0 = np.searchsorted(take.acc_batch, np.arange(len(take.host) + 1)), np.searchsorted(take.gyr_batch, np.arange(len(take.host) + 1))
    for p in tm.placed:
        i, j, j1 = int(a0[p.tag]), int(g0[p.tag]), int(g0[p.tag + 1])
        n = len(p.index)
        mate = pairs([int(v) * unit for v in take.acc_stamp[i:i + n]], [int(v) * unit for v in take.gyr_stamp[j:j1]], p.period_ns)
        if end is not None and end[0] != p.epoch:
            end = None
        k = 0
        while k < n:
            if mate[k] < 0:
                k += 1
                continue
            m = k + 1
            while m < n and mate[m] >= 0 and p.index[m] == p.index[m - 1] + 1:
                m += 1
            out.append(dict(t_dev0_ns=p.t_ns[k], period_ns=p.period_ns, counts=np.hstack([ca[i + k:i + m], cg[[j + q for q in mate[k:m]]]]), index0=p.index[k], epoch=(base + p.epoch) & 0xFFFFFFFF,
                            lost=0 if end is None else min(p.index[k] - end[1] - 1, 0xFFFFFFFF), t_host_ns=int(take.host_ns[p.tag])))
            end = (p.epoch, p.index[m - 1])
            k = m
    return out


def stream_head(take: Take, id, side, place="cuff"):
    tm = times(take)
    first = tm.placed[0].period_ns
    return dict(id=id, side=side, place=place, device="xiaomi smart band 10", rate_hz=declared_rate(first), acc=dict(range_g=ACC_G, scale=ACC_SCALE), gyro=dict(range_dps=GYRO_DPS, scale=GYRO_SCALE),
                clock=dict(resolution_ns=float(UNITS[tm.unit]), error_ppm=None))


def write_skr(path, takes, place="cuff", notes="", **head):
    """takes: {side: Take}. Side is left, right or none. The host clock is this computer's steady clock, the same for both bands."""
    rec, first = _recording(), next(iter(takes.values())).head
    jobs = [(i, stream_head(t, i, side, place), blocks(t)) for i, (side, t) in enumerate(takes.items())]
    for i, h, bs in jobs:
        if not bs:
            raise ValueError(f"{h['side']}: accelerometer and gyro samples do not come together in one message, look at the raw log first")
    head = dict(format="SKR1", session=first.get("session", "desk"), created_utc=first.get("created_utc", ""), source="bandtool desk test", app="bandtool",
                notes=notes or "32 g and 4000 deg/s are the file's range, not the band's", streams=[h for _, h, _ in jobs]) | head
    with rec.SkrWriter(path, head) as f:
        for i, _, bs in jobs:
            for b in bs:
                f.imu(i, **b)
        for t, m in sorted({(t, json.dumps(m, sort_keys=True)) for k in takes.values() for t, m in k.marks}):
            f.event(round(t * 1e9), "note", text=m)
    return path
