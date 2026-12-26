"""Whole conversations, for swapping with the iPhone app (same layout as its band_session.json).

    python session.py              writes band-desk-session.json: bandtool talking to the pretend band for 6 s
    python session.py same         writes same_file.json: hard streams, and the .skr both programs must make of them
    python session.py THEIRS.json  checks the app's conversation with bandtool's own code
"""
import asyncio
import json
import pathlib
import struct
import sys
import tempfile
import zlib

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from bandtool import decode, rawlog, wire as w  # noqa: E402
from bandtool.allow import Gate  # noqa: E402

IMU = struct.Struct("<BBHIQqdIfq")  # SPEC.md section 5


def talk(band, seconds, nonce):
    """bandtool talking to a pretend band: the raw log's records."""
    from bandtool.keyfile import BandKey
    from bandtool.run import BandRun
    from fakeband.clock import run
    from fakeband.radio import FakeRadio
    with tempfile.TemporaryDirectory() as d:
        log = pathlib.Path(d) / "s.sbrl"

        async def job():
            r = BandRun(FakeRadio(band), BandKey(band.key), "left", rawlog.RawLog(log), lambda s: None, nonce=lambda: nonce, unix=lambda: 1_790_000_000)
            r.begin()
            assert await r.until(lambda s: s.stage == "streaming", 10)
            await asyncio.sleep(seconds)
            await r.end()

        run(job())
        return rawlog.read(log)


def conversation(rec, key, nonce):
    return {"info": [["key", key.hex()], ["phone_nonce", nonce.hex()], ["phone_name", w.COMPANION]],
            "to_phone": [[str(t_), d_.hex()] for k, t_, d_ in rec if k == "R"], "to_band": [[str(t_), d_.hex()] for k, t_, d_ in rec if k == "T"]}


def build():
    from fakeband.band import FakeBand, Sensor
    key, nonce = bytes(range(16)), bytes(range(16, 32))
    rec = talk(FakeBand(key, Sensor(rate=99.4)), 6, nonce)
    t = decode.decode(rec, key)
    bits = lambda x: x.astype("<f4").tobytes().hex()
    v = conversation(rec, key, nonce)
    v["info"].append(["samples", str(len(t.acc))])
    return {**v,
            # one line per sample: stamp, then x y z as 32-bit floats, little endian
            "acc": [[str(s), bits(x)] for s, x in zip(t.acc_stamp, t.acc)], "gyro": [[str(s), bits(x)] for s, x in zip(t.gyr_stamp, t.gyr)]}


def chunk(stream, b):
    """One IMU_ chunk, packed here and not by edgehold's writer."""
    c = b["counts"].astype("<i2")
    p = IMU.pack(stream, 0, len(c), b["epoch"], b["index0"], b["t_dev0_ns"], b["period_ns"], b["lost"], float("nan"), b["t_host_ns"]) + c.tobytes()
    head = b"IMU_" + struct.pack("<I", len(p)) + p
    return head + struct.pack("<I", zlib.crc32(head))


def same_file():
    """Hard streams with bandtool's .skr of each. The iPhone app must write the same bytes from them: SameFileTests.swift."""
    from fakeband.band import FakeBand, Sensor, Trouble
    key, nonce, out = bytes(range(16)), bytes(range(16, 32)), {}
    cases = dict(
        jitter_and_loss=(FakeBand(key, Sensor(rate=104.0, stamp_jitter_ms=4), Trouble(lose_sample=0.015, lose_frame=0.015, repeat_frame=0.02, late_message=0.03), seed=5), 12),
        starts_over_120_hz=(FakeBand(key, Sensor(rate=120.0, stamp_jitter_ms=2), Trouble(session_again_at=1009.0, lose_quietly=0.02), stamp_unit_ns=1, seed=6), 11),
        one_stamp_per_message=(FakeBand(key, Sensor(rate=118.7, message_jitter_ms=1), Trouble(lose_sample=0.01), stamp_unit_ns=1_000_000, stamp_per_batch=True, seed=7), 10))
    for name, (band, seconds) in cases.items():
        rec = talk(band, seconds, nonce)
        take = decode.decode(rec, key)
        with tempfile.TemporaryDirectory() as d:
            p = decode.write_skr(pathlib.Path(d) / "x.skr", {"left": take}, notes=name, session="same", created_utc="2026-12-26T00:00:00Z", source="test", app="both")
            tm = decode.times(take)
            v = conversation(rec, key, nonce)
            v["info"].append(["started", v.pop("to_band")[0][0]])
            out[name] = {**v, "skr": [[p.read_bytes().split(b"EVNT")[0].hex()]],
                         "found": [["samples", str(len(take.acc))], ["lost", str(tm.lost)], ["places", str(tm.losses)], ["rate", f"{1 / tm.period:.3f}"]]}
    return out


def play_to_pretend_band(v):
    """Gives the app's messages to our pretend band, which checks the login proof and every message in its own way. Returns what it understood."""
    from fakeband.band import FakeBand
    info = {a[0]: a[1] for a in v["info"]}
    b = FakeBand(bytes.fromhex(info["key"]))
    back = w.Assembler()
    nonce = next(n for _, h in v["to_phone"] for f in back.feed(bytes.fromhex(h)) if f.kind == w.DATA and f.payload[1] == w.PLAIN and (n := w.get(f.payload[2:], 3, 31, 1)))
    b.dice.randbytes = lambda n: nonce
    b.connect(0.0)
    t0 = int(v["to_band"][0][0])
    for t, h in v["to_band"]:
        now = (int(t) - t0) * 1e-9
        b.live(now)
        b.hear(bytes.fromhex(h), now)
    assert not b.errors, b.errors
    return [x[0] if x[0] == "session" else f"{x[0]}/{x[1]}" for x in b.heard]


def check(v):
    """Returns a dictionary of findings; raises AssertionError where the two programs disagree."""
    info = {a[0]: a[1] for a in v["info"]}
    key = bytes.fromhex(info["key"])
    out, back = [(int(t), "T", bytes.fromhex(h)) for t, h in v["to_band"]], [(int(t), "R", bytes.fromhex(h)) for t, h in v["to_phone"]]
    # The two lists may carry different clocks, so order by meaning: greeting, the band's proof, everything else.
    hello = next(i for i, r in enumerate(out) if r[2][2] == w.DATA) + 1
    proof = next(i for i, r in enumerate(back) if b"\x08\x01\x10\x1a" in r[2]) + 1
    rows = out[:hello] + back[:proof] + out[hello:] + back[proof:]
    take = decode.decode([("C", 0, b"")] + [(k, t, d) for t, k, d in rows], key)
    # would our gate have let the app's messages out?
    g, parts, phone = Gate(), w.Assembler(), None
    answers = w.Assembler()
    for t, k, d in rows:
        if k == "R":
            for f in answers.feed(d):
                if f.kind == w.DATA and f.payload[1] == w.PLAIN and (n := w.get(f.payload[2:], 3, 31, 1)):
                    g.pending, g.nonces = w.session_keys(key, phone, n), (phone, n)
            continue
        for f in parts.feed(d):
            if f.kind == w.DATA and f.payload[1] == w.PLAIN and w.get(f.payload[2:], 2) == 26:
                phone = w.get(f.payload[2:], 3, 30, 1)
            if f.kind == w.DATA and f.payload[1] == w.SEALED:
                g.keys = g.pending
            g.check(w.frame(f.kind, f.seq, f.payload))
    got = dict(frames_out=len(v["to_band"]), samples=len(take.acc), commands=sorted(set(g.sent)))
    if "imu_chunks" in v:
        sa, sg, i = float(info["acc_scale"]), float(info["gyro_scale"]), 0
        for (h,) in v["imu_chunks"]:
            p = bytes.fromhex(h)[8:-4]
            head = IMU.unpack_from(p)
            n = head[2]
            c = np.frombuffer(p, "<i2", n * 6, len(p) - n * 12).reshape(n, 6)
            a, b = np.float64(take.acc[i:i + n]) / sa, np.float64(take.gyr[i:i + n]) / sg
            assert np.abs(c - np.hstack([a, b]).clip(-32768, 32767)).max() <= 0.51, f"samples {i} to {i + n} differ"
            i += n
        got["samples_in_chunks"] = i
        got["chunks_equal_byte_for_byte"] = [chunk(int(info["stream"]), b) for b in decode.blocks(take)] == [bytes.fromhex(h) for (h,) in v["imu_chunks"]]
    return got


if __name__ == "__main__":
    if sys.argv[1:] == ["same"]:
        p = HERE / "same_file.json"
        p.write_text(json.dumps(same_file()) + "\n")
        print("wrote", p, p.stat().st_size, {k: dict(map(tuple, v["found"])) for k, v in json.loads(p.read_text()).items()})
    elif len(sys.argv) > 1:
        theirs = json.loads(pathlib.Path(sys.argv[1]).read_text())
        print(check(theirs))
        print("our pretend band understood:", play_to_pretend_band(theirs))
    else:
        p = HERE / "band-desk-session.json"
        p.write_text(json.dumps(build()) + "\n")
        print("wrote", p, p.stat().st_size)
