#!/usr/bin/env python3
"""Rehearsal of the first goal without a band: simulated motion -> two made-up bands -> login, encryption and recorder in Swift -> .skr -> run report.
Compares the report with the one from the same samples written directly by Python. Needs `swift` on the PATH.

    uv run python ios/rehearse.py [MOTION.motion.npz]       without a file: 60 s of drawn turns

It shows that our own parts fit together. It does not show that a real band behaves like the made-up one.
"""
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from edgehold.analysis import pipeline  # noqa: E402
from edgehold.motion import Motion, linked_turns  # noqa: E402
from edgehold.sim.render import EFFECTS, GROUPS, render  # noqa: E402


OFF = tuple(n for n in ("loss", "outage", "gaps", "jitter", "rate", "clock", "drift") if n in {*EFFECTS, *GROUPS})


def main(argv):
    out = ROOT / "out" / "rehearse"
    out.mkdir(parents=True, exist_ok=True)
    m = Motion.load(argv[0]) if argv else linked_turns(duration=60.0, rate=400.0)
    direct = render(m, "band", seed=3, off=OFF)
    a, b = out / "direct.skr", out / "through_bands.skr"
    a.write_bytes(direct.skr)
    subprocess.run(["swift", "test", "--package-path", str(ROOT / "ios/EdgeholdCore"), "--scratch-path", str(ROOT / "ios/build/spm"), "--filter", "testTwoBandsOnSkis"],
                   env={**os.environ, "EDGEHOLD_SKI_IN": str(a), "EDGEHOLD_SKI_OUT": str(b)}, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for p in (a, b):
        reports, message = pipeline.analyse_bytes(p.read_bytes())
        print("\n==", p.name, message)
        for r in reports:
            print(pipeline.text(r))


if __name__ == "__main__":
    main(sys.argv[1:])
