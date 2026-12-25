#!/usr/bin/env python3
"""Recordings for the engine test, in out/engine/ (not in git), and what desktop Python answers for each: NAME.expect.json.

    uv run python webengine/test/make_recordings.py [REAL.skr ...]

Drawn turns are not skiing. Real recordings given on the command line are used in place, never copied into git.
"""
import json
import os
import pathlib
import subprocess
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # long filters otherwise spin on a busy machine
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "webengine")]
from edgehold.motion import linked_turns  # noqa: E402
from edgehold.sim.render import render  # noqa: E402

import bridge  # noqa: E402

OUT = ROOT / "out" / "engine"


def drawn(name, seconds, grade):
    """Drawn turns through the sensor model, noise and loss included. Perfect recordings are bad test material: their attitude fit has several equally good
    answers up to 0.06 degrees apart, and even on the desk the type of processor decides which one comes out."""
    p = OUT / f"{name}.skr"
    p.write_bytes(render(linked_turns(duration=seconds, rate=400.0 if grade == "band" else 832.0), grade, seed=5, chatter=0.5).skr)
    return p


def main(argv):
    OUT.mkdir(parents=True, exist_ok=True)
    fx = (ROOT / "fixtures/linked_turns.skr").read_bytes()
    a = drawn("run3min_band", 180.0, "band")
    drawn("run3min_416", 180.0, "g1")
    b = a.read_bytes()
    (OUT / "linked_turns.skr").write_bytes(fx)
    (OUT / "bad_empty.skr").write_bytes(b"")
    (OUT / "bad_other.skr").write_bytes(b"GIF89a not a recording at all" * 50)
    (OUT / "bad_magic_only.skr").write_bytes(fx[:8])
    (OUT / "bad_head_only.skr").write_bytes(fx[:fx.index(b"IMU_")])
    (OUT / "cut_mid_chunk.skr").write_bytes(b[:len(b) // 2 + 7])
    hurt = bytearray(b)
    hurt[len(b) // 3:len(b) // 3 + 3000] = bytes(3000)
    (OUT / "hurt_middle.skr").write_bytes(hurt)
    for i, r in enumerate(argv):
        (OUT / f"real{i}.skr").write_bytes(pathlib.Path(r).read_bytes())
    for p in sorted(OUT.glob("*.skr")):
        r = json.loads(bridge.analyse_bytes(p.read_bytes(), p.name))
        p.with_suffix(".expect.json").write_text(json.dumps(r))
        print(f"{p.name:22s} {p.stat().st_size / 1e6:6.2f} MB  " + (f"{len(r['reports'])} runs, {sum(len(x['turns']) for x in r['reports'])} turns {r['message']}" if r["ok"] else r["error"]))


if __name__ == "__main__":
    subprocess.run([sys.executable, str(ROOT / "webengine/pack.py")], check=True)
    main(sys.argv[1:])
