"""SKR1: the one device-neutral recording format, and the only thing estimators may read. Byte layout: SPEC.md section 5.

A file is an 8-byte magic, then chunks: type (4 ASCII), payload length u32, payload, CRC-32 of the three. Little endian, append only.
A file cut off mid-write loses only its last chunk. Missing samples stay missing: the reader starts a new segment and never fills in.
"""
from __future__ import annotations

import json
import struct
import zlib
from dataclasses import dataclass, field

import numpy as np

MAGIC = b"SKR1\r\n\x1a\n"
IMU_HDR = struct.Struct("<BBHIQqdIfq")  # stream flags n epoch index0 t_dev0_ns period_ns lost temp_c t_host_ns
BEAT = struct.Struct("<B3xIqq")  # stream epoch t_dev_ns t_host_ns
GNSS = struct.Struct("<qdd6f")  # t_host_ns lat lon alt speed course_deg h_acc v_acc speed_acc
BARO = struct.Struct("<qff")  # t_host_ns pressure_pa temp_c
F_TIMES = 1  # flag: one i32 microsecond offset per sample follows the header. The reader treats them as time STAMPS with jitter and smooths them
F_TRUE = 2  # flag, with F_TIMES: the offsets are real, uneven sampling instants; the reader leaves them alone
GAP = 3.0  # a step this many periods away from the expected one is a gap even if the index runs on (devices without a true sample counter)
SMOOTH_S = 10.0  # window for fitting sample times
NO_HOST = -(2**63)
MAX_CHUNK = 1 << 20
TYPES = (b"HEAD", b"IMU_", b"CLKB", b"GNSS", b"BARO", b"EVNT")
HEAD_KEYS = {"format", "session", "created_utc", "source", "app", "streams", "notes"}
STREAM_KEYS = {"id", "side", "place", "device", "rate_hz", "acc", "gyro", "clock"}
SIDES, PLACES = {"left", "right", "none"}, {"cuff", "shell", "ski", "leg", "body"}  # "none": worn once, such as a phone in a pocket


def check_head(h):
    """Unknown keys are refused, so truth (mounting, seed, fault) cannot leak to an estimator through the header."""
    if h.get("format") != "SKR1":
        raise ValueError("format must be SKR1")
    if extra := set(h) - HEAD_KEYS:
        raise ValueError(f"header keys not allowed: {sorted(extra)}")
    ids = set()
    for s in h["streams"]:
        if set(s) - {"x_m"} != STREAM_KEYS:
            raise ValueError(f"stream keys must be {sorted(STREAM_KEYS)}, and x_m only for a sensor on a ski")
        if "x_m" in s and (s["place"] != "ski" or not -1.5 < s["x_m"] < 1.5):
            raise ValueError("x_m (metres in front of the boot centre) is only for a sensor on a ski; where a boot sensor sits is truth, not header")
        if s["side"] not in SIDES or s["place"] not in PLACES or s["id"] in ids or not 0 <= s["id"] < 256:
            raise ValueError(f"bad side, place or id in stream {s['id']}")
        ids.add(s["id"])
        if not s["rate_hz"] > 0:
            raise ValueError("rate_hz must be positive")
        for k, keys in (("acc", {"range_g", "scale"}), ("gyro", {"range_dps", "scale"})):
            if s[k] is None and k == "gyro":
                continue
            if set(s[k]) != keys or min(s[k].values()) <= 0:
                raise ValueError(f"{k} needs exactly {sorted(keys)}, all positive")
        if set(s["clock"]) != {"resolution_ns", "error_ppm"}:
            raise ValueError("clock needs resolution_ns and error_ppm (null if unknown)")
    return h


def stream_head(id, side, rate_hz, place="cuff", device="unknown", acc_range_g=16.0, gyro_range_dps=2000.0, bits=16,
                resolution_ns=1000.0, error_ppm=None, x_m=None):
    """Stream description with full scale mapped onto a signed integer of `bits`. gyro_range_dps=None means no gyro."""
    n = 2 ** (bits - 1)
    return dict(**({} if x_m is None else dict(x_m=float(x_m))), id=id, side=side, place=place, device=device, rate_hz=float(rate_hz),
                acc=dict(range_g=float(acc_range_g), scale=acc_range_g * 9.80665 / n),
                gyro=None if gyro_range_dps is None else dict(range_dps=float(gyro_range_dps), scale=float(np.radians(gyro_range_dps) / n)),
                clock=dict(resolution_ns=float(resolution_ns), error_ppm=error_ppm))


class SkrWriter:
    """Append-only writer. Use as a context manager."""

    def __init__(self, path, head):
        self.head = check_head(dict(head))
        self._s = {s["id"]: s for s in head["streams"]}
        self.f = open(path, "wb")
        self.f.write(MAGIC)
        self._chunk(b"HEAD", json.dumps(self.head, sort_keys=True, separators=(",", ":")).encode())

    def _chunk(self, kind, payload):
        if len(payload) > MAX_CHUNK:
            raise ValueError("chunk too large")
        b = kind + struct.pack("<I", len(payload)) + payload
        self.f.write(b + struct.pack("<I", zlib.crc32(b)))

    def imu(self, stream, t_dev0_ns, period_ns, counts, index0, epoch=1, lost=0, temp_c=np.nan, t_host_ns=None, offsets_us=None, true_times=False):
        """counts: n x 6 (accel xyz, gyro xyz) or n x 3 (accel only), signed 16-bit."""
        c = np.asarray(counts)
        axes = 3 if self._s[stream]["gyro"] is None else 6
        if c.ndim != 2 or c.shape[1] != axes or not 0 < len(c) < 65536:
            raise ValueError(f"stream {stream} needs n x {axes} counts")
        if np.abs(c.astype(np.int64)).max() > 32768 or c.max() > 32767:
            raise ValueError("counts do not fit 16 bits")
        p = IMU_HDR.pack(stream, (F_TIMES | (F_TRUE if true_times else 0)) if offsets_us is not None else 0, len(c), epoch, index0, int(t_dev0_ns), float(period_ns), lost,
                         temp_c, NO_HOST if t_host_ns is None else int(t_host_ns))
        if offsets_us is not None:
            if len(offsets_us) != len(c):
                raise ValueError("one offset per sample")
            p += np.asarray(offsets_us, "<i4").tobytes()
        self._chunk(b"IMU_", p + c.astype("<i2").tobytes())

    def beat(self, stream, t_dev_ns, t_host_ns, epoch=1):
        self._chunk(b"CLKB", BEAT.pack(stream, epoch, int(t_dev_ns), int(t_host_ns)))

    def gnss(self, t_host_ns, lat, lon, alt=np.nan, speed=np.nan, course_deg=np.nan, h_acc=np.nan, v_acc=np.nan, speed_acc=np.nan):
        self._chunk(b"GNSS", GNSS.pack(int(t_host_ns), lat, lon, alt, speed, course_deg, h_acc, v_acc, speed_acc))

    def baro(self, t_host_ns, pressure_pa, temp_c=np.nan):
        self._chunk(b"BARO", BARO.pack(int(t_host_ns), pressure_pa, temp_c))

    def event(self, t_host_ns, type, **data):
        self._chunk(b"EVNT", json.dumps(dict(t_host_ns=int(t_host_ns), type=type, **data), sort_keys=True).encode())

    def close(self):
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


@dataclass
class ImuStream:
    """One sensor, decoded to SI units. t is the DEVICE clock in seconds; two sensors' clocks are unrelated until aligned with beats."""
    head: dict
    t: np.ndarray  # sample times with stamp jitter smoothed out inside each segment: use this
    t_raw: np.ndarray  # as stamped by the device
    acc: np.ndarray  # specific force, m/s^2: a sensor at rest reads +9.8 along up
    gyro: np.ndarray | None  # rad/s
    index: np.ndarray
    epoch: np.ndarray
    segment: np.ndarray  # rises by one at every gap or restart; never integrate or filter across a change
    clipped: np.ndarray  # any axis within 1 % of full scale
    temp_c: np.ndarray
    host_pairs: np.ndarray  # rows (epoch, t_dev s, t_host s): block arrivals and clock beats; arrival is always late, never early

    @property
    def side(self):
        return self.head["side"]

    def segments(self):
        """Slices without a gap."""
        if len(self.t) == 0:
            return []
        c = np.flatnonzero(np.diff(self.segment)) + 1
        return [slice(a, b) for a, b in zip(np.r_[0, c], np.r_[c, len(self.t)])]


@dataclass
class Recording:
    head: dict
    streams: list
    gnss: np.ndarray  # columns: t_host s, lat, lon, alt, speed, course_deg, h_acc, v_acc, speed_acc
    baro: np.ndarray  # columns: t_host s, pressure Pa, temp C
    events: list = field(default_factory=list)
    bad_bytes: int = 0  # bytes skipped because a chunk was torn or corrupt

    def stream(self, side, place="cuff", x_m=0.0):
        """The stream at that place. With several sensors along a ski, the one nearest to x_m."""
        m = [s for s in self.streams if s.side == side and s.head["place"] == place]
        if not m:
            raise KeyError(f"no {place} stream on the {side}")
        return min(m, key=lambda s: abs(s.head.get("x_m", 0.0) - x_m))


def _chunks(b):
    """Yield valid chunks; after damage, search on for the next one that checks out. Finally yield (None, bytes skipped)."""
    i, bad, n = len(MAGIC), 0, len(b)
    while i < n:
        ok = False
        if b[i:i + 4] in TYPES and i + 12 <= n:
            m = struct.unpack_from("<I", b, i + 4)[0]
            e = i + 8 + m
            if m <= MAX_CHUNK and e + 4 <= n and struct.unpack_from("<I", b, e)[0] == zlib.crc32(b[i:e]):
                yield b[i:i + 4], b[i + 8:e]
                i, ok = e + 4, True
        if not ok:
            i, bad = i + 1, bad + 1
    yield None, bad


def read_skr(path_or_bytes):
    b = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) else open(path_or_bytes, "rb").read()
    b = bytes(b)
    if b[:8] != MAGIC:
        raise ValueError("not an SKR1 file")
    head, blocks, beats, gnss, baro, events, bad = None, {}, {}, [], [], [], 0
    for kind, p in _chunks(b):
        if kind is None:
            bad = p
        elif kind == b"HEAD":
            if head is None:
                head = check_head(json.loads(p))
        elif kind == b"IMU_":
            blocks.setdefault(p[0], []).append(p)
        elif kind == b"CLKB":
            s, ep, td, th = BEAT.unpack(p)
            beats.setdefault(s, []).append((ep, td * 1e-9, th * 1e-9))
        elif kind == b"GNSS":
            v = GNSS.unpack(p)
            gnss.append((v[0] * 1e-9, *v[1:]))
        elif kind == b"BARO":
            v = BARO.unpack(p)
            baro.append((v[0] * 1e-9, *v[1:]))
        else:
            events.append(json.loads(p))
    if head is None:
        raise ValueError("header chunk missing or corrupt")
    return Recording(head, [_decode(s, blocks.get(s["id"], []), beats.get(s["id"], [])) for s in head["streams"]],
                     np.array(gnss, float).reshape(-1, 9), np.array(baro, float).reshape(-1, 3), events, bad)


def _sample_times(t, idx):
    """Straight line of time against sample index, plus a slow correction (moving mean over SMOOTH_S) for clocks that drift."""
    if len(t) < 3:
        return t
    i, t0 = (idx - idx[0]).astype(float), t[0]
    k = np.polyfit(i, t - t0, 1)
    r = t - t0 - np.polyval(k, i)
    half = min(max(1, round(SMOOTH_S / 2 / k[0])), len(t)) if k[0] > 0 else 1
    c, j = np.r_[0.0, np.cumsum(r)], np.arange(len(t))
    lo, hi = np.maximum(0, j - half), np.minimum(len(t), j + half + 1)
    return t0 + np.polyval(k, i) + (c[hi] - c[lo]) / (hi - lo)


def _decode(h, blocks, beats):
    ax = 3 if h["gyro"] is None else 6
    seen, parts, pairs = set(), [], [tuple(x) for x in beats]
    for order, p in enumerate(blocks):
        _, fl, n, ep, i0, t0, per, lost, temp, th = IMU_HDR.unpack_from(p)
        if (ep, i0) in seen:  # a resent block
            continue
        seen.add((ep, i0))
        o = IMU_HDR.size
        off = np.arange(n) * per
        if fl & F_TIMES:
            off = np.frombuffer(p, "<i4", n, o) * 1e3
            o += 4 * n
        parts.append((order, ep, i0, t0 * 1e-9 + off * 1e-9, np.frombuffer(p, "<i2", n * ax, o).reshape(n, ax), temp, per * 1e-9, bool(fl & F_TRUE)))
        if th != NO_HOST:
            pairs.append((ep, parts[-1][3][-1], th * 1e-9))
    first = {}
    for q in parts:
        first.setdefault(q[1], q[0])
    parts.sort(key=lambda q: (first[q[1]], q[2]))  # restarts in the order seen, blocks by sample index
    if not parts:
        e = np.empty
        return ImuStream(h, e(0), e(0), e((0, 3)), None if ax == 3 else e((0, 3)), e(0, int), e(0, int), e(0, int), e(0, bool), e(0), np.array(pairs, float).reshape(-1, 3))
    cat = lambda f: np.concatenate([f(q) for q in parts])
    t, c = cat(lambda q: q[3]), cat(lambda q: q[4])
    idx, ep = cat(lambda q: q[2] + np.arange(len(q[3]), dtype=np.int64)), cat(lambda q: np.full(len(q[3]), q[1], np.int64))
    per = cat(lambda q: np.full(len(q[3]), q[6]))
    true = cat(lambda q: np.full(len(q[3]), q[7]))
    # Late or early STAMPS are not gaps: with a running index only a step far from the expected one is.
    brk = (np.diff(ep) != 0) | (np.diff(idx) != 1) | (np.abs(np.diff(t) - per[1:]) > GAP * per[1:]) | (true[1:] & (np.diff(t) <= 0))
    seg, raw = np.r_[0, np.cumsum(brk)], t
    t = raw.copy()
    cut = np.r_[0, np.flatnonzero(brk) + 1, len(t)]
    for a, b in zip(cut[:-1], cut[1:]):
        if not true[a:b].any():
            t[a:b] = _sample_times(raw[a:b], idx[a:b])
    lim = [0.99 * h["acc"]["range_g"] * 9.80665 / h["acc"]["scale"]] * 3
    if ax == 6:
        lim += [0.99 * np.radians(h["gyro"]["range_dps"]) / h["gyro"]["scale"]] * 3
    return ImuStream(h, t, raw, c[:, :3] * h["acc"]["scale"], None if ax == 3 else c[:, 3:] * h["gyro"]["scale"], idx, ep,
                     seg, (np.abs(c.astype(float)) >= np.array(lim)).any(1),
                     cat(lambda q: np.full(len(q[3]), q[5])), np.array(pairs, float).reshape(-1, 3))
