#!/usr/bin/env python3
"""Rehearsal of the first goal without a band: drawn turns -> two pretend bands with 4 ms of jitter and 3 % of true loss -> login, encryption -> .skr -> run report.
The same radio pieces go through bandtool (Python) and through the app's own code (Swift); both files must hold the same samples and show the drawn turns.
Needs `swift` on the PATH (otherwise only the Python half runs) and bandtool/.venv.

    uv run python ios/rehearse.py [MOTION.motion.npz]       without a file: 60 s of drawn turns

It shows that our own parts fit together. It does not show that a real band behaves like the made-up one.
"""
import os
import pathlib
import shutil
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
    a = out / "direct.skr"
    a.write_bytes(direct.skr)
    files = [a]
    for name, loss in (("messages", ["--message", "0.03"]), ("samples", ["--message", "0", "--sample", "0.03"])):  # 3 % lost, as whole messages or one by one inside them
        d = out / name
        d.mkdir(exist_ok=True)
        print(f"\n3 % lost as {name}:")
        subprocess.run([ROOT / "bandtool/.venv/bin/python", ROOT / "bandtool/vectors/skis.py", a, d, *loss], check=True)
        files.append(d / "python.skr")
        if shutil.which("swift"):
            subprocess.run(["swift", "test", "--package-path", str(ROOT / "ios/EdgeholdCore"), "--scratch-path", str(ROOT / "ios/build/spm"), "--filter", "testTwoBandsOnSkis"],
                           env={**os.environ, "EDGEHOLD_RADIO_IN": str(d / "radio.json"), "EDGEHOLD_SKI_PYTHON": str(d / "python.skr"), "EDGEHOLD_SKI_OUT": str(d / "swift.skr")}, check=True, stdout=subprocess.DEVNULL)
            files.append(d / "swift.skr")
            print("the app's code wrote the same samples")
        else:
            print("no swift here: only the Python half")
    for p in files:
        reports, message = pipeline.analyse_bytes(p.read_bytes())
        print("\n==", p.relative_to(out), message)
        for r in reports:
            print(pipeline.text(r))


if __name__ == "__main__":
    main(sys.argv[1:])
