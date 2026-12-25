#!/usr/bin/env python3
"""Turn 180-byte boot recorder frames into one .skr file. Layouts and rules: PROTOCOL.md.

  import_frames.py -o day.skr --left left.bin --right right.bin     frames in a row, or a copy of the boot's whole flash
  import_frames.py -o day.skr --log phone.rlog                      radio log with both boots, arrival times and beats

Gaps, restarts and lost counts are kept; nothing is filled in. A recording made with different sensor settings goes to a file of its own (day.2.skr).
Radio log: b"RLOG1\\r\\n\\n", then records: kind u8 (1 LIVE, 2 STORED, 3 BEAT, 4 CONTROL reply), side u8 (1 left, 2 right), length u16, arrival i64 ns, payload.
SPDX-License-Identifier: Apache-2.0
"""
import argparse
import datetime
import math
import os
import struct
import sys
import zlib

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from edgehold.recording import SkrWriter  # noqa: E402

SIZE, N = 180, 13
HEAD = struct.Struct("<BBBbIIH3s3s")
LOG_MAGIC = b"RLOG1\r\n\n"
RATE = {3: 52, 4: 104, 5: 208, 6: 416}
ACC = {0: (2, 0.061), 1: (16, 0.488), 2: (4, 0.122), 3: (8, 0.244)}  # range g, mg per count (datasheet table 3)
GYRO = {0: (245, 8.75), 1: (500, 17.5), 2: (1000, 35.0), 3: (2000, 70.0)}  # range dps, mdps per count: NOT range / 32768
PERIOD_NS = 1e9 / (32768 * 64)  # exact in a double
SIDES = {1: "left", 2: "right"}


def tick_ns(tick):
    return (tick * 1953125 + 32) // 64


def near(value, expected, bits):
    """value plus the multiple of 2**bits that brings it nearest to expected."""
    m = 1 << bits
    return value + m * round((expected - value) / m)


def parse_frame(b):
    """Fields of one frame, or None if it does not check out. Samples keep the frame's order, gyro first."""
    if len(b) != SIZE or b[0] >> 4 != 1 or not 1 <= b[0] & 15 <= N or struct.unpack_from("<I", b, 176)[0] != zlib.crc32(b[:176]):
        return None
    v, cfg, fl, temp, boot, tick, period, index, lost = HEAD.unpack_from(b)
    if cfg & 15 not in RATE or period == 0:
        return None
    return dict(n=v & 15, cfg=cfg, flags=fl >> 4, clip=fl & 15, temp=temp, boot=boot, tick=tick, period=period, index=int.from_bytes(index, "little"),
                lost=int.from_bytes(lost, "little"), s=np.frombuffer(b, "<i2", 6 * (v & 15), 20).reshape(-1, 6))


def frames_in(data):
    """All valid frames in a plain file or a flash copy, in file order, and the number of bytes that belong to none (blank flash not counted)."""
    out, i, bad = [], 0, 0
    if data[:4] == b"SKB1" or (len(data) and len(data) % 4096 == 0 and any(data[k:k + 4] == b"SKB1" for k in range(0, len(data), 4096))):
        secs = []
        for k in range(0, len(data), 4096):
            h = data[k:k + 16]
            if h[:4] == b"SKB1" and struct.unpack_from("<I", h, 12)[0] == zlib.crc32(h[:12]):
                secs.append((struct.unpack_from("<I", h, 4)[0], k))
        for _, k in sorted(secs):  # in the order written
            for j in range(22):
                b = data[k + 16 + j * SIZE:k + 16 + (j + 1) * SIZE]
                f = parse_frame(b)
                if f:
                    out.append(f)
                elif b.count(b"\xff") != SIZE:
                    bad += SIZE
        return out, bad
    while i < len(data):
        f = parse_frame(data[i:i + SIZE])
        if f:
            out.append(f)
            i += SIZE
        else:
            i, bad = i + 1, bad + (data[i] != 0xFF)
    return out, bad


def log_in(data):
    """Records of a radio log: (kind, side, arrival ns, payload). A torn last record is dropped."""
    i, out = len(LOG_MAGIC), []
    while i + 12 <= len(data):
        kind, side, n, t = struct.unpack_from("<BBHq", data, i)
        if i + 12 + n > len(data):
            break
        out.append((kind, side, t, data[i + 12:i + 12 + n]))
        i += 12 + n
    return out


class Boot:
    """Everything received from one restart of one boot, with the counter wraps removed as it comes in."""

    def __init__(self):
        self.frames, self.beats, self.last = {}, [], None  # last: index, tick, period

    def add(self, f, host=None):
        if self.last is None:
            i, t = f["index"], f["tick"]
        else:
            i0, t0, p = self.last
            i = near(f["index"], i0, 24)
            t = near(f["tick"], t0 + (i - i0) * N * p / 64, 32)
        self.last = i, t, f["period"]
        old = self.frames.get(i)
        if old is None or (old[2] is None and host is not None):
            self.frames[i] = (f, t, host)
        return old is None

    def beat(self, tick, host):
        if self.last is None:  # no frame yet: hold it back until there is one to compare with
            self.beats.append((tick, host, False))
        else:
            self.beats.append((near(tick, self.last[1], 32), host, True))

    def done(self):
        """Frames sorted by index, and beats; whole wraps are added so that no index is negative."""
        k = sorted(self.frames)
        up = max(0, -(k[0] // (1 << 24))) << 24 if k else 0
        first = self.frames[k[0]][1] if k else 0
        return [(i + up, *self.frames[i]) for i in k], [(t if ok else near(t, first, 32), h) for t, h, ok in self.beats]


def stream(sid, side, cfg):
    (g, mg), (d, md) = ACC[cfg >> 4 & 3], GYRO[cfg >> 6 & 3]
    return dict(id=sid, side=side, place="cuff", device="boot recorder, LSM6DS3TR-C", rate_hz=float(RATE[cfg & 15]),
                acc=dict(range_g=float(g), scale=mg * 9.80665e-3), gyro=dict(range_dps=float(d), scale=math.radians(md * 1e-3)),
                clock=dict(resolution_ns=1e9 / 32768, error_ppm=None))


def convert(sources, out, order=None, session="import", created=None, source="boot recorder frames"):
    """sources: {side: {boot_id: Boot}}; order: {side: [boot_id, oldest first]}. Returns [(path, report)], one file per sensor setting."""
    cfgs = []
    for boots in sources.values():
        for b in boots.values():
            for f, *_ in b.frames.values():
                if f["cfg"] not in cfgs:
                    cfgs.append(f["cfg"])
    if not cfgs:
        raise SystemExit("no valid frame found")
    made = []
    for k, cfg in enumerate(cfgs):
        path = out if k == 0 else f"{os.path.splitext(out)[0]}.{k + 1}.skr"
        rep = dict(frames=0, samples=0, restarts=0, gaps=0, lost=0, missing=0, beats=0)
        sides = [s for s in ("left", "right") if s in sources]
        head = dict(format="SKR1", session=session, created_utc=created or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    source=source, app="firmware/import_frames.py", notes="", streams=[stream(i, s, cfg) for i, s in enumerate(sides)])
        with SkrWriter(path, head) as w:
            for sid, side in enumerate(sides):
                known = [b for b in (order or {}).get(side, []) if b in sources[side]]
                ids = known + [b for b in sources[side] if b not in known]
                n_boot = 0
                for boot in ids:
                    frames, beats = sources[side][boot].done()
                    frames = [x for x in frames if x[1]["cfg"] == cfg]
                    if not frames:
                        continue
                    n_boot += 1
                    prev = None
                    for i, f, t, host in frames:
                        gap = f["lost"] if prev is None else i - prev - 1
                        lost = min(f["lost"], gap)  # some 'lost' frames may have arrived live although the flash refused them
                        rep["gaps"] += prev is not None and gap > 0
                        rep["lost"] += lost * N
                        rep["missing"] += (gap - lost) * N
                        prev = i
                        w.imu(sid, tick_ns(t), f["period"] * PERIOD_NS, f["s"][:, [3, 4, 5, 0, 1, 2]], index0=i * N, epoch=boot, lost=lost * N,
                              temp_c=25 + f["temp"] / 2, t_host_ns=host)
                        rep["frames"] += 1
                        rep["samples"] += f["n"]
                    for t, h in beats:
                        w.beat(sid, tick_ns(t), h, epoch=boot)
                        rep["beats"] += 1
                rep["restarts"] += max(0, n_boot - 1)
        made.append((path, rep))
    return made


def from_files(files):
    """{side: path} -> sources and the number of bytes that were no frame."""
    src, bad = {}, 0
    for side, path in files.items():
        with open(path, "rb") as fh:
            fs, b = frames_in(fh.read())
        bad += b
        src[side] = {}
        for f in fs:
            src[side].setdefault(f["boot"], Boot()).add(f)
    return src, bad


def from_log(data):
    src, order, bad = {}, {}, 0
    if data[:8] != LOG_MAGIC:
        raise SystemExit("not a radio log")
    for kind, side, host, p in log_in(data):
        side = SIDES.get(side)
        if side is None:
            bad += len(p)
            continue
        boots = src.setdefault(side, {})
        if kind in (1, 2):
            f = parse_frame(p)
            if f is None:
                bad += len(p)
            else:
                boots.setdefault(f["boot"], Boot()).add(f, host if kind == 1 else None)
        elif kind == 3 and len(p) == 16:
            boot, tick = struct.unpack_from("<II", p)
            boots.setdefault(boot, Boot()).beat(tick, host)
        elif kind == 4 and p[:1] == b"\x81":
            seen = order.setdefault(side, [])
            new = [struct.unpack_from("<I", p, 2 + 10 * i)[0] for i in range(p[1])]
            order[side] = [b for b in seen if b not in new] + new
    return src, order, bad


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("-o", "--out", required=True)
    a.add_argument("--left")
    a.add_argument("--right")
    a.add_argument("--log")
    a.add_argument("--session", default="import")
    o = a.parse_args(argv)
    if bool(o.log) == bool(o.left or o.right):
        a.error("give either --log or --left / --right")
    if o.log:
        with open(o.log, "rb") as fh:
            src, order, bad = from_log(fh.read())
    else:
        (src, bad), order = from_files({s: p for s, p in (("left", o.left), ("right", o.right)) if p}), None
    for path, r in convert(src, o.out, order, o.session):
        print(f"{path}: {r['samples']} samples in {r['frames']} frames, {r['restarts']} restarts, {r['gaps']} gaps, "
              f"{r['lost']} samples never stored, {r['missing']} not received, {r['beats']} beats")
    if bad:
        print(f"{bad} bytes were not part of any valid frame")


if __name__ == "__main__":
    main()
