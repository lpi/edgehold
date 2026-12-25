#!/usr/bin/env python3
"""Small files written by the Python writer, for the byte comparison in EdgeholdCoreTests. `uv run python ios/make_vectors.py`"""
import pathlib
import struct
import sys
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "firmware")]
import import_frames as imp  # noqa: E402
from edgehold.recording import SkrWriter, stream_head  # noqa: E402

V = ROOT / "ios" / "vectors"


def main():
    V.mkdir(exist_ok=True)
    s = [stream_head(0, "left", 104, device="a \"b\" \\ é  ", error_ppm=40.0), stream_head(3, "right", 99.3, gyro_range_dps=None, acc_range_g=4, bits=12), stream_head(9, "none", 25, "ski", x_m=-0.5, resolution_ns=1e6)]
    with SkrWriter(V / "all_chunks.skr", dict(format="SKR1", session="all", created_utc="2026-12-25T00:00:00Z", source="test", app="edgehold", streams=s, notes="ünïcode\t\x01")) as f:
        f.imu(0, -5, 1e9 / 104, [[1, 2, 3, 4, 5, 6], [-32768, 32767, 0, 0, 0, 1]], 0, epoch=2**32 - 1, temp_c=-3.5, t_host_ns=1_790_000_000_000_000_001)
        f.imu(0, 2**62, 1e9 / 104, [[1, 2, 3, 4, 5, 6]], 2**40, lost=2**32 - 1)
        f.imu(3, 10, 1e9 / 99.3, [[1, 2, 3], [4, 5, 6]], 7, offsets_us=[0, 10070])
        f.imu(9, 10, 4e7, [[1, 2, 3, 4, 5, 6]] * 3, 7, offsets_us=[0, -1, 2**31 - 1], true_times=True)
        f.beat(3, -1, 2**62, 9)
        f.gnss(1, 46.123456789, -7.000001, 2345.6, 12.3, 359.9, 4.0, 6.0, 0.5)
        f.gnss(2, 0.0, 0.0)
        f.baro(3, 78123.4, -12.5)
        f.baro(4, 78123.4)
        f.event(5, "note", text="ünï \"q\"", a=[1, 2.5, None, True, {"z": 1e-7, "b": 1e22}], small=0.0001)
        f.event(-6, "mount_changed")
    g = stream_head(0, "left", 50, device='watch "é"', acc_range_g=8, gyro_range_dps=None, resolution_ns=1e6, error_ppm=40.5)
    with SkrWriter(V / "scratch.skr", dict(format="SKR1", session="s", created_utc="2026-12-25T00:00:00Z", source="device", app="edgehold-ios", streams=[g], notes="a\nb")) as f:
        f.imu(0, 123_456_789, 2e7, [[1, -2, 3], [32767, -32768, 0]], 26, epoch=4_000_000_000, lost=13, temp_c=-5.5, t_host_ns=1_766_620_800_000_000_123)
        f.imu(0, 163_456_789, 2e7, [[7, 8, 9]], 28, epoch=4_000_000_000, offsets_us=[-250], true_times=True)
        f.beat(0, -5, 1_766_620_800_000_000_000, 7)
        f.gnss(5, 46.5, 7.75, speed=12.5)
        f.baro(6, 78000.5)
        f.event(9, "note", text="ü", n=3, x=0.00001)
    # Radio frames, and what the firmware stream's importer makes of them: index and tick wrap, lost frames, a hole, a short frame, a late frame.
    log, boot = b"", 0xDEADBEEF
    rows = [(0xFFFFFD, 0, 13), (0xFFFFFE, 0, 13), (3, 2, 13), (4, 0, 13), (6, 0, 7)]
    for k, (i, lost, n) in enumerate(rows):
        j = (i - 0xFFFFFD) % 2**24
        b = struct.pack("<BBBbIIH", 0x10 | n, 0xD4, 0x10, -61 + k, boot, (0xFFFFF000 + 4096 * j) % 2**32, 20160 + k) + i.to_bytes(3, "little") + lost.to_bytes(3, "little")
        b += struct.pack("<78h", *[(7 * (s * 6 + a) + 1000 * k - 500 * a) for s in range(13) for a in range(6)])
        b += struct.pack("<I", zlib.crc32(b))
        log += struct.pack("<BBHq", 1 + (k == 3), 1, len(b), 1_790_000_000_000_000_000 + 125_000_000 * j) + b
    (V / "frames.rlog").write_bytes(imp.LOG_MAGIC + log)
    imp.main(["-o", str(V / "frames.skr"), "--log", str(V / "frames.rlog")])


if __name__ == "__main__":
    main()
