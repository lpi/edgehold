"""Whole conversations, for swapping with the iPhone app (same layout as its band_session.json).

    python session.py              writes band-desk-session.json: bandtool talking to the pretend band for 6 s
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


def build():
    from bandtool.keyfile import BandKey
    from bandtool.run import BandRun
    from fakeband.band import FakeBand, Sensor
    from fakeband.clock import run
    from fakeband.radio import FakeRadio
    key, nonce = bytes(range(16)), bytes(range(16, 32))
    with tempfile.TemporaryDirectory() as d:
        log = pathlib.Path(d) / "s.sbrl"

        async def job():
            r = BandRun(FakeRadio(FakeBand(key, Sensor(rate=99.4))), BandKey(key), "left", rawlog.RawLog(log), lambda s: None, nonce=lambda: nonce, unix=lambda: 1_790_000_000)
            r.begin()
            assert await r.until(lambda s: s.stage == "streaming", 10)
            await asyncio.sleep(6)
            await r.end()

        run(job())
        rec = rawlog.read(log)
    t = decode.decode(rec, key)
    bits = lambda x: x.astype("<f4").tobytes().hex()
    return {"info": [["key", key.hex()], ["phone_nonce", nonce.hex()], ["phone_name", w.COMPANION], ["samples", str(len(t.acc))]],
            "to_phone": [[str(t_), d_.hex()] for k, t_, d_ in rec if k == "R"], "to_band": [[str(t_), d_.hex()] for k, t_, d_ in rec if k == "T"],
            # one line per sample: stamp, then x y z as 32-bit floats, little endian
            "acc": [[str(s), bits(x)] for s, x in zip(t.acc_stamp, t.acc)], "gyro": [[str(s), bits(x)] for s, x in zip(t.gyr_stamp, t.gyr)]}


def phone_chunks(take, info, sa, sg):
    """The .skr chunks by the iPhone app's rules (board #450), built here from bandtool's decoding: one chunk per batch, epoch = CRC-32 of the phone nonce,
    nominal period 10 ms, fixed scales. Only for a stream without gaps."""
    unit, out, i = decode.UNITS[decode.times(take).unit], [], 0
    epoch = zlib.crc32(bytes.fromhex(info["phone_nonce"]))
    for b, host in enumerate(take.host_ns):
        m = np.flatnonzero(take.acc_batch == b)
        st = take.acc_stamp[m].astype(np.int64) * unit
        c = np.hstack([np.float64(take.acc[m]) / sa, np.float64(take.gyr[m]) / sg])
        c = (np.sign(c) * np.floor(np.abs(c) + 0.5)).clip(-32768, 32767).astype("<i2")
        p = IMU.pack(int(info["stream"]), 1, len(m), epoch, i, int(st[0]), 1e7, 0, float("nan"), int(host)) + ((st - st[0]) // 1000).astype("<i4").tobytes() + c.tobytes()
        chunk = b"IMU_" + struct.pack("<I", len(p)) + p
        out.append(chunk + struct.pack("<I", zlib.crc32(chunk)))
        i += len(m)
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
            if head[1] & 1:
                off = np.frombuffer(p, "<i4", n, IMU.size) / 1e6
                mine = (take.acc_stamp[i:i + n].astype(np.int64) - int(take.acc_stamp[i])) * decode.UNITS[decode.times(take).unit] * 1e-9
                assert np.abs(off - off[0] - mine).max() < 2e-6, f"times at {i} differ"
            i += n
        got["samples_in_chunks"] = i
        got["chunks_equal_byte_for_byte"] = phone_chunks(take, info, sa, sg) == [bytes.fromhex(h) for (h,) in v["imu_chunks"]]
    return got


if __name__ == "__main__":
    if len(sys.argv) > 1:
        theirs = json.loads(pathlib.Path(sys.argv[1]).read_text())
        print(check(theirs))
        print("our pretend band understood:", play_to_pretend_band(theirs))
    else:
        p = HERE / "band-desk-session.json"
        p.write_text(json.dumps(build()) + "\n")
        print("wrote", p, p.stat().st_size)
