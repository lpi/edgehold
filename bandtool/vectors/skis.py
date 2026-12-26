"""Two pretend bands on drawn skis: a recording is felt by both bands, with jittery stamps and true losses, and goes through login, encryption and radio pieces.

    python skis.py IN.skr FOLDER [--jitter 4] [--message 0.03] [--sample 0]      writes python.skr, and radio.json for the iPhone app's test (EDGEHOLD_RADIO_IN)

Pretend bands only: it shows that our own parts fit together.
"""
import argparse
import asyncio
import json
import pathlib
import sys
import tempfile

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1] / "src"), str(HERE)]
import session  # noqa: E402
from bandtool import decode, rawlog  # noqa: E402
from bandtool.keyfile import BandKey  # noqa: E402
from bandtool.run import BandRun  # noqa: E402
from fakeband.band import FakeBand, Sensor, Trouble  # noqa: E402
from fakeband.clock import run  # noqa: E402
from fakeband.radio import FakeRadio  # noqa: E402

START = 1004.0  # s on the loop's clock (it begins at 1000), when the skiing begins; before and after it the band lies still


def felt(stream):
    """The recorded sensor as a function of time, on the clock both boots share."""
    pairs = stream.host_pairs
    host = stream.t + np.min(pairs[:, 2] - pairs[:, 1])

    def motion(t):
        s = t - START + host[0]
        a, g = (np.stack([np.interp(s, host, x[:, i]) for i in range(3)], 1) for x in (stream.acc, stream.gyro))
        g[(s < host[0]) | (s > host[-1])] = 0
        return a.astype(np.float32), g.astype(np.float32)
    return motion, host[-1] - host[0]


def ski(skr, jitter=4.0, seed=5, **trouble):
    """({side: Take}, {side: raw log records}) of two bands that felt this recording."""
    streams, nonce = decode._recording().read_skr(skr).streams, bytes(range(16, 32))
    bands, length = {}, 0
    for i, s in enumerate(streams):
        motion, seconds = felt(s)
        length = max(length, seconds)
        bands[s.side] = FakeBand(bytes([i] * 16), Sensor(rate=(99.4, 100.7)[i], clock_ppm=(30, -40)[i], stamp_jitter_ms=jitter, motion=motion, seed=seed + i), Trouble(**trouble), seed=seed + i,
                                 boot_ns=10 ** 14 * (i + 1))
    with tempfile.TemporaryDirectory() as d:
        async def job():
            runs = [BandRun(FakeRadio(b), BandKey(b.key), s, rawlog.RawLog(pathlib.Path(d) / s, side=s), lambda x: None, nonce=lambda: nonce) for s, b in bands.items()]
            for r in runs:
                r.begin()
            await asyncio.sleep(START - 1000 + length + 2)
            await asyncio.gather(*(r.end() for r in runs))
        run(job())
        logs = {s: rawlog.read(pathlib.Path(d) / s) for s in bands}
    return {s: decode.decode(r, bands[s].key) for s, r in logs.items()}, {s: session.conversation(r, bands[s].key, nonce) for s, r in logs.items()}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("skr")
    p.add_argument("folder", type=pathlib.Path)
    p.add_argument("--jitter", type=float, default=4)
    p.add_argument("--message", type=float, default=0.03)
    p.add_argument("--sample", type=float, default=0)
    a = p.parse_args()
    takes, talks = ski(a.skr, a.jitter, lose_frame=a.message, lose_sample=a.sample)
    decode.write_skr(a.folder / "python.skr", takes, notes="PRETEND BANDS on drawn skis")
    (a.folder / "radio.json").write_text(json.dumps(talks))
    for s, t in takes.items():
        tm = decode.times(t)
        print(f"{s}: {len(t.acc)} samples, {tm.lost} lost = {100 * tm.lost / (tm.lost + len(t.acc)):.2f} %, jitter {tm.jitter * 1e3:.2f} ms, {1 / tm.period:.2f} a second")
