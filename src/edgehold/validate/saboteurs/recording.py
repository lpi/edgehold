"""Recording-level saboteurs: .skr bytes (or path) in -> broken .skr bytes out.

Covers the recording-modifying saboteurs from CRITERIA.md section 5 and SPEC.md section 6:
  S5   quarter_cycle_shift : circular shift of IMU samples by a quarter turn cycle (preserves spectrum & histogram)
  S6   delayed_signal      : shifts all host timestamps late by 50-150 ms (default 100 ms)
  S9   gyro_gain           : scales gyro counts by a factor (default 1.10 = +10% gain error)
  S10  wrong_rate          : 5% sample-rate error against host time while declared rate_hz is unchanged
       clock_step          : unannounced mid-run device-clock jump (default +50 ms) without incrementing epoch
       restart             : mid-run sensor reboot (new epoch, reset device clock & index0, brief outage)
       swapped_boots       : swaps left and right boot stream labels in HEAD
       gaps                : removes or inserts an unbridged signal gap (supports up to 5 min = 300 s)
  S11  clipped_recording   : saturates a fraction of samples at full scale (>1% clipping limit)
"""
from __future__ import annotations

import copy
import io
import json
import pathlib
import struct
import zlib

import numpy as np

from ...recording import (
    BARO,
    BEAT,
    F_TIMES,
    F_TRUE,
    GNSS,
    IMU_HDR,
    MAGIC,
    NO_HOST,
    _chunks,
    check_head,
    read_skr,
)


def _as_bytes(skr: bytes | bytearray | str | pathlib.Path) -> bytes:
    if isinstance(skr, (bytes, bytearray)):
        return bytes(skr)
    return pathlib.Path(skr).read_bytes()


def _parse_raw(skr: bytes | bytearray | str | pathlib.Path):
    """Parse an SKR1 byte stream into (head_dict, list_of_(kind, decoded_dict_or_bytes))."""
    b = _as_bytes(skr)
    if b[:8] != MAGIC:
        raise ValueError("not an SKR1 file")
    head = None
    chunks = []
    for kind, payload in _chunks(b):
        if kind is None:
            continue
        if kind == b"HEAD":
            if head is None:
                head = check_head(json.loads(payload))
        elif kind == b"IMU_":
            stream, flags, n, ep, i0, t0, per, lost, temp, th = IMU_HDR.unpack_from(payload)
            off = IMU_HDR.size
            offsets_us = None
            if flags & F_TIMES:
                offsets_us = np.frombuffer(payload, "<i4", n, off).copy()
                off += 4 * n
            ax = 3 if head["streams"][stream]["gyro"] is None else 6
            # Match stream id safely even if stream ids are non-contiguous
            s_meta = next(s for s in head["streams"] if s["id"] == stream)
            ax = 3 if s_meta["gyro"] is None else 6
            counts = np.frombuffer(payload, "<i2", n * ax, off).reshape(n, ax).copy()
            chunks.append((b"IMU_", dict(
                stream=stream, flags=flags, n=n, epoch=ep, index0=i0,
                t_dev0_ns=t0, period_ns=per, lost=lost, temp_c=temp,
                t_host_ns=th, offsets_us=offsets_us, counts=counts,
            )))
        elif kind == b"CLKB":
            stream, ep, td, th = BEAT.unpack(payload)
            chunks.append((b"CLKB", dict(stream=stream, epoch=ep, t_dev_ns=td, t_host_ns=th)))
        elif kind == b"GNSS":
            vals = list(GNSS.unpack(payload))
            chunks.append((b"GNSS", vals))
        elif kind == b"BARO":
            vals = list(BARO.unpack(payload))
            chunks.append((b"BARO", vals))
        elif kind == b"EVNT":
            chunks.append((b"EVNT", json.loads(payload)))
        else:
            chunks.append((kind, payload))
    if head is None:
        raise ValueError("SKR1 header missing")
    return head, chunks


def _emit_chunk(buf: io.BytesIO, kind: bytes, payload: bytes) -> None:
    b = kind + struct.pack("<I", len(payload)) + payload
    buf.write(b + struct.pack("<I", zlib.crc32(b)))


def _serialize_raw(head: dict, chunks: list) -> bytes:
    """Serialize (head, chunks) back into valid CRC-checked SKR1 bytes."""
    check_head(head)
    buf = io.BytesIO()
    buf.write(MAGIC)
    _emit_chunk(buf, b"HEAD", json.dumps(head, sort_keys=True, separators=(",", ":")).encode())
    for kind, data in chunks:
        if kind == b"IMU_":
            counts = np.asarray(data["counts"], dtype="<i2")
            flags = int(data["flags"])
            if data["offsets_us"] is not None:
                flags |= F_TIMES
            else:
                flags &= ~(F_TIMES | F_TRUE)
            p = IMU_HDR.pack(
                int(data["stream"]),
                flags,
                len(counts),
                int(data["epoch"]),
                int(data["index0"]),
                int(data["t_dev0_ns"]),
                float(data["period_ns"]),
                int(data["lost"]),
                float(data["temp_c"]),
                int(data["t_host_ns"]),
            )
            if data["offsets_us"] is not None:
                p += np.asarray(data["offsets_us"], dtype="<i4").tobytes()
            p += counts.tobytes()
            _emit_chunk(buf, b"IMU_", p)
        elif kind == b"CLKB":
            _emit_chunk(buf, b"CLKB", BEAT.pack(
                int(data["stream"]), int(data["epoch"]), int(data["t_dev_ns"]), int(data["t_host_ns"])
            ))
        elif kind == b"GNSS":
            _emit_chunk(buf, b"GNSS", GNSS.pack(int(data[0]), *data[1:]))
        elif kind == b"BARO":
            _emit_chunk(buf, b"BARO", BARO.pack(int(data[0]), *data[1:]))
        elif kind == b"EVNT":
            _emit_chunk(buf, b"EVNT", json.dumps(data, sort_keys=True).encode())
        else:
            _emit_chunk(buf, kind, data)
    return buf.getvalue()


def _target_stream_ids(head: dict, side: str) -> set[int]:
    if side == "both" or side == "all":
        return {s["id"] for s in head["streams"]}
    ids = {s["id"] for s in head["streams"] if s["side"] == side}
    if not ids:
        raise ValueError(f"no stream with side={side!r} in recording")
    return ids


def _estimate_cycle_period_s(rec) -> float:
    """Estimate dominant full L+R turn-cycle period (s) via FFT of the first non-empty stream."""
    for s in rec.streams:
        if len(s.t) < 32:
            continue
        dt = float(np.median(np.diff(s.t)))
        if not np.isfinite(dt) or dt <= 0:
            continue
        sig = s.gyro if s.gyro is not None else s.acc
        sig = sig - np.mean(sig, axis=0, keepdims=True)
        n = len(sig)
        freqs = np.fft.rfftfreq(n, d=dt)
        psd = np.sum(np.abs(np.fft.rfft(sig, axis=0)) ** 2, axis=1)
        band = (freqs >= 0.08) & (freqs <= 1.0)
        if np.any(band):
            f_peak = float(freqs[band][np.argmax(psd[band])])
            if f_peak > 0:
                return 1.0 / f_peak
    return 4.0  # fallback: 4 s L+R cycle (2 s per turn)


def _stream_time_bounds_ns(chunks: list, sid: int) -> tuple[int, int]:
    """Return (first_t_dev_ns, last_t_dev_ns) across IMU_ chunks of stream sid."""
    ts = []
    for kind, d in chunks:
        if kind == b"IMU_" and d["stream"] == sid:
            ts.append(int(d["t_dev0_ns"]))
            ts.append(int(d["t_dev0_ns"] + round(d["n"] * d["period_ns"])))
    if not ts:
        raise ValueError(f"stream {sid} has no IMU chunks")
    return min(ts), max(ts)


# ---------------------------------------------------------------- S5: quarter-cycle shift

def quarter_cycle_shift(skr: bytes | bytearray | str | pathlib.Path, period_s: float | None = None, side: str = "both") -> bytes:
    """S5: Circularly shift IMU waveform samples by a quarter of a full turn cycle (period_s / 4).

    Timestamps, beats, sample rate, power spectrum (for uniform streams), and marginal distributions
    are preserved, while every turn event moves by period_s / 4 (half a single turn).
    """
    raw = _as_bytes(skr)
    head, chunks = _parse_raw(raw)
    if period_s is None:
        period_s = _estimate_cycle_period_s(read_skr(raw))
    shift_s = float(period_s) / 4.0
    targets = _target_stream_ids(head, side)

    for sid in targets:
        s_meta = next(s for s in head["streams"] if s["id"] == sid)
        imu_idxs = [i for i, (k, d) in enumerate(chunks) if k == b"IMU_" and d["stream"] == sid]
        if not imu_idxs:
            continue
        all_counts = np.concatenate([chunks[i][1]["counts"] for i in imu_idxs], axis=0)
        shift_n = int(round(shift_s * s_meta["rate_hz"]))
        if len(all_counts) > 0 and shift_n != 0:
            rolled = np.roll(all_counts, shift_n, axis=0)
            pos = 0
            for i in imu_idxs:
                n = len(chunks[i][1]["counts"])
                chunks[i][1]["counts"] = rolled[pos:pos + n].copy()
                pos += n
    return _serialize_raw(head, chunks)


# ---------------------------------------------------------------- S6: constant delay (50-150 ms)

def delayed_signal(skr: bytes | bytearray | str | pathlib.Path, delay_s: float = 0.100) -> bytes:
    """S6: Shift every host timestamp later by delay_s (default 100 ms, within the 50-150 ms range).

    Relative inter-boot timing and internal waveforms stay unchanged; everything arrives delay_s late
    against external wall-clock / video labels.
    """
    head, chunks = _parse_raw(skr)
    delta_ns = int(round(float(delay_s) * 1e9))
    for kind, d in chunks:
        if kind == b"IMU_":
            if d["t_host_ns"] != NO_HOST:
                d["t_host_ns"] += delta_ns
        elif kind == b"CLKB":
            d["t_host_ns"] += delta_ns
        elif kind in (b"GNSS", b"BARO"):
            d[0] += delta_ns
        elif kind == b"EVNT":
            d["t_host_ns"] += delta_ns
    return _serialize_raw(head, chunks)


# ---------------------------------------------------------------- S9 / S10: gyro gain error

def gyro_gain(skr: bytes | bytearray | str | pathlib.Path, factor: float = 1.10, side: str = "both") -> bytes:
    """Scale gyro counts by `factor` (default 1.10 = +10% gyro gain error), clipping to signed 16-bit.

    Accelerometer counts and HEAD scales stay untouched, mimicking an uncalibrated gyro sensitivity error.
    """
    head, chunks = _parse_raw(skr)
    targets = _target_stream_ids(head, side)
    f = float(factor)
    for kind, d in chunks:
        if kind == b"IMU_" and d["stream"] in targets and d["counts"].shape[1] == 6:
            c = d["counts"].astype(np.float64)
            c[:, 3:6] = np.clip(np.rint(c[:, 3:6] * f), -32768, 32767)
            d["counts"] = c.astype("<i2")
    return _serialize_raw(head, chunks)


# ---------------------------------------------------------------- S10a: wrong sample rate

def wrong_rate(skr: bytes | bytearray | str | pathlib.Path, factor: float = 1.05, side: str = "both") -> bytes:
    """S10: Inject a true sample-rate error (`factor`, default 1.05 = +5%) while keeping declared rate_hz fixed.

    If host arrival pairs exist, host timestamps of the targeted stream(s) scale by 1/factor around their
    start so true rate = factor * declared_rate while the device still stamps nominal periods. If no host
    pairs exist, device timestamps scale by 1/factor directly.
    """
    head, chunks = _parse_raw(skr)
    targets = _target_stream_ids(head, side)
    inv = 1.0 / float(factor)

    for sid in targets:
        host_ts = []
        dev_ts = []
        for kind, d in chunks:
            if kind == b"IMU_" and d["stream"] == sid:
                dev_ts.append(d["t_dev0_ns"])
                if d["t_host_ns"] != NO_HOST:
                    host_ts.append(d["t_host_ns"])
            elif kind == b"CLKB" and d["stream"] == sid:
                dev_ts.append(d["t_dev_ns"])
                host_ts.append(d["t_host_ns"])
        if host_ts:
            h0 = min(host_ts)
            for kind, d in chunks:
                if kind == b"IMU_" and d["stream"] == sid and d["t_host_ns"] != NO_HOST:
                    d["t_host_ns"] = h0 + int(round((d["t_host_ns"] - h0) * inv))
                elif kind == b"CLKB" and d["stream"] == sid:
                    d["t_host_ns"] = h0 + int(round((d["t_host_ns"] - h0) * inv))
        elif dev_ts:
            d0 = min(dev_ts)
            for kind, d in chunks:
                if kind == b"IMU_" and d["stream"] == sid:
                    d["t_dev0_ns"] = d0 + int(round((d["t_dev0_ns"] - d0) * inv))
                    d["period_ns"] = float(d["period_ns"]) * inv
                    if d["offsets_us"] is not None:
                        d["offsets_us"] = np.rint(d["offsets_us"] * inv).astype("<i4")
    return _serialize_raw(head, chunks)


# ---------------------------------------------------------------- S10b: unannounced clock step

def clock_step(skr: bytes | bytearray | str | pathlib.Path, step_s: float = 0.050, side: str = "right", at_frac: float = 0.5) -> bytes:
    """S10: Inject an unannounced device-clock jump (`step_s`, default +50 ms) mid-run on one boot.

    Device timestamps (`t_dev0_ns`, `CLKB.t_dev_ns`) jump by `step_s` after `at_frac` of the recording
    while `epoch` stays unchanged and host arrival times remain continuous.
    """
    head, chunks = _parse_raw(skr)
    targets = _target_stream_ids(head, side)
    step_ns = int(round(float(step_s) * 1e9))

    for sid in targets:
        t0, t1 = _stream_time_bounds_ns(chunks, sid)
        t_cut = t0 + int(round((t1 - t0) * float(at_frac)))
        for kind, d in chunks:
            if kind == b"IMU_" and d["stream"] == sid and d["t_dev0_ns"] >= t_cut:
                d["t_dev0_ns"] += step_ns
            elif kind == b"CLKB" and d["stream"] == sid and d["t_dev_ns"] >= t_cut:
                d["t_dev_ns"] += step_ns
    return _serialize_raw(head, chunks)


# ---------------------------------------------------------------- S10c: mid-run sensor restart

def restart(skr: bytes | bytearray | str | pathlib.Path, side: str = "right", at_frac: float = 0.5, gap_s: float = 2.0) -> bytes:
    """S10: Inject a mid-run sensor reboot on one boot: brief outage (`gap_s`), new epoch, reset clock & index0."""
    head, chunks = _parse_raw(skr)
    targets = _target_stream_ids(head, side)
    gap_ns = int(round(float(gap_s) * 1e9))

    new_chunks = list(chunks)
    for sid in targets:
        t0, t1 = _stream_time_bounds_ns(new_chunks, sid)
        dur = t1 - t0
        g_ns = min(gap_ns, max(0, dur // 4))
        t_cut = t0 + int(round(dur * float(at_frac)))
        t_res = t_cut + g_ns

        # Find first surviving IMU block after t_res to anchor the rebooted clock & index0
        post_imu = [d for k, d in new_chunks if k == b"IMU_" and d["stream"] == sid and d["t_dev0_ns"] >= t_res]
        if not post_imu:
            raise ValueError(f"restart gap {gap_s} s leaves no samples after cut for stream {sid}")
        reboot_dev0 = min(d["t_dev0_ns"] for d in post_imu)
        reboot_idx0 = min(d["index0"] for d in post_imu)
        reboot_base_ns = 1_000_000_000  # fresh boot starts at 1.0 s device time

        filtered = []
        for kind, d in new_chunks:
            if kind == b"IMU_" and d["stream"] == sid:
                if t_cut <= d["t_dev0_ns"] < t_res:
                    continue
                if d["t_dev0_ns"] >= t_res:
                    d = dict(d)
                    d["epoch"] = int(d["epoch"]) + 1
                    d["index0"] = int(d["index0"] - reboot_idx0)
                    d["t_dev0_ns"] = int(d["t_dev0_ns"] - reboot_dev0 + reboot_base_ns)
                    d["lost"] = 0
                filtered.append((kind, d))
            elif kind == b"CLKB" and d["stream"] == sid:
                if t_cut <= d["t_dev_ns"] < t_res:
                    continue
                if d["t_dev_ns"] >= t_res:
                    d = dict(d)
                    d["epoch"] = int(d["epoch"]) + 1
                    d["t_dev_ns"] = int(d["t_dev_ns"] - reboot_dev0 + reboot_base_ns)
                filtered.append((kind, d))
            else:
                filtered.append((kind, d))
        new_chunks = filtered
    return _serialize_raw(head, new_chunks)


# ---------------------------------------------------------------- S10d: swapped boots

def swapped_boots(skr: bytes | bytearray | str | pathlib.Path) -> bytes:
    """S10: Swap left and right boot stream labels in HEAD (left sensor reads as right, right as left)."""
    head, chunks = _parse_raw(skr)
    head = copy.deepcopy(head)
    swapped = 0
    for s in head["streams"]:
        if s["side"] == "left":
            s["side"] = "right"
            swapped += 1
        elif s["side"] == "right":
            s["side"] = "left"
            swapped += 1
    if swapped < 2:
        raise ValueError("swapped_boots requires both a 'left' and a 'right' stream")
    return _serialize_raw(head, chunks)


# ---------------------------------------------------------------- S10e: signal gaps (up to 5 min)

def gaps(
    skr: bytes | bytearray | str | pathlib.Path,
    gap_s: float = 3.0,
    side: str = "right",
    at_frac: float = 0.5,
    mode: str = "auto",
) -> bytes:
    """S10: Introduce an unbridged signal gap of `gap_s` seconds on `side`.

    mode="drop"   : drops IMU_ and CLKB chunks inside [t_cut, t_cut + gap_s].
    mode="insert" : inserts an empty `gap_s` stretch at `at_frac` by shifting all post-cut
                    timestamps (and advancing index0 on the gapped stream), enabling e.g.
                    a true 300 s (5-minute) gap even on a short 16 s fixture.
    mode="auto"   : uses "drop" if `gap_s` fits inside half the recording, else "insert".
    """
    head, chunks = _parse_raw(skr)
    targets = _target_stream_ids(head, side)
    gap_ns = int(round(float(gap_s) * 1e9))

    # Determine whether drop fits cleanly for all targeted streams
    durations = [(_stream_time_bounds_ns(chunks, sid)[1] - _stream_time_bounds_ns(chunks, sid)[0]) * 1e-9 for sid in targets]
    min_dur = min(durations)
    use_mode = ("drop" if float(gap_s) <= 0.5 * min_dur else "insert") if mode == "auto" else mode
    if use_mode not in ("drop", "insert"):
        raise ValueError(f"unknown gap mode {mode!r}; use 'auto', 'drop', or 'insert'")

    if use_mode == "drop":
        new_chunks = list(chunks)
        for sid in targets:
            t0, t1 = _stream_time_bounds_ns(new_chunks, sid)
            t_cut = t0 + int(round((t1 - t0) * float(at_frac)))
            t_end = t_cut + gap_ns
            lost_n = 0
            filtered = []
            for kind, d in new_chunks:
                if kind == b"IMU_" and d["stream"] == sid:
                    if t_cut <= d["t_dev0_ns"] < t_end:
                        lost_n += d["n"]
                        continue
                    if lost_n > 0 and d["t_dev0_ns"] >= t_end:
                        d = dict(d)
                        d["lost"] = int(d["lost"]) + lost_n
                        lost_n = 0
                    filtered.append((kind, d))
                elif kind == b"CLKB" and d["stream"] == sid and t_cut <= d["t_dev_ns"] < t_end:
                    continue
                else:
                    filtered.append((kind, d))
            new_chunks = filtered
        return _serialize_raw(head, new_chunks)

    # mode == "insert": shift post-cut chunks forward by gap_ns on host & device clocks,
    # and advance index0 on the gapped stream(s) so read_skr flags an unbridged segment break.
    # Anchor cut on host time if available, else device time of the first target stream.
    sid0 = min(targets)
    t0, t1 = _stream_time_bounds_ns(chunks, sid0)
    t_cut_dev = t0 + int(round((t1 - t0) * float(at_frac)))
    # Find matching host cut time if host timestamps exist
    post_hosts = [d["t_host_ns"] for k, d in chunks if k == b"IMU_" and d["stream"] == sid0 and d["t_dev0_ns"] >= t_cut_dev and d["t_host_ns"] != NO_HOST]
    t_cut_host = min(post_hosts) if post_hosts else None

    cut_dev_by_sid = {}
    for s in head["streams"]:
        s_t0, s_t1 = _stream_time_bounds_ns(chunks, s["id"])
        cut_dev_by_sid[s["id"]] = s_t0 + int(round((s_t1 - s_t0) * float(at_frac)))

    rate_by_sid = {s["id"]: s["rate_hz"] for s in head["streams"]}
    lost_inserted = {sid: int(round(float(gap_s) * rate_by_sid[sid])) for sid in targets}
    added_lost = set()

    out = []
    for kind, d in chunks:
        if kind == b"IMU_":
            sid = d["stream"]
            after = (d["t_host_ns"] >= t_cut_host) if (t_cut_host is not None and d["t_host_ns"] != NO_HOST) else (d["t_dev0_ns"] >= cut_dev_by_sid[sid])
            if after:
                d = dict(d)
                d["t_dev0_ns"] += gap_ns
                if d["t_host_ns"] != NO_HOST:
                    d["t_host_ns"] += gap_ns
                if sid in targets:
                    d["index0"] += lost_inserted[sid]
                    if sid not in added_lost:
                        d["lost"] = int(d["lost"]) + lost_inserted[sid]
                        added_lost.add(sid)
            out.append((kind, d))
        elif kind == b"CLKB":
            sid = d["stream"]
            after = (d["t_host_ns"] >= t_cut_host) if t_cut_host is not None else (d["t_dev_ns"] >= cut_dev_by_sid[sid])
            if after:
                d = dict(d)
                d["t_dev_ns"] += gap_ns
                d["t_host_ns"] += gap_ns
            out.append((kind, d))
        elif kind in (b"GNSS", b"BARO"):
            if t_cut_host is not None and d[0] >= t_cut_host:
                d = list(d)
                d[0] += gap_ns
            out.append((kind, d))
        elif kind == b"EVNT":
            if t_cut_host is not None and d["t_host_ns"] >= t_cut_host:
                d = dict(d)
                d["t_host_ns"] += gap_ns
            out.append((kind, d))
        else:
            out.append((kind, d))
    return _serialize_raw(head, out)


# ---------------------------------------------------------------- S11: clipped recording

def clipped_recording(skr: bytes | bytearray | str | pathlib.Path, frac: float = 0.05, side: str = "left") -> bytes:
    """S11: Saturate `frac` (default 5%, exceeding the 1% scoring limit) of accel/gyro samples at full scale."""
    head, chunks = _parse_raw(skr)
    targets = _target_stream_ids(head, side)
    for sid in targets:
        imu_idxs = [i for i, (k, d) in enumerate(chunks) if k == b"IMU_" and d["stream"] == sid]
        total = sum(len(chunks[i][1]["counts"]) for i in imu_idxs)
        to_clip = max(1, int(round(total * float(frac))))
        rem = to_clip
        for i in imu_idxs:
            if rem <= 0:
                break
            c = chunks[i][1]["counts"].copy()
            k = min(rem, len(c))
            c[:k, 0] = 32767
            if c.shape[1] == 6:
                c[:k, 3] = 32767
            chunks[i][1]["counts"] = c
            rem -= k
    return _serialize_raw(head, chunks)
