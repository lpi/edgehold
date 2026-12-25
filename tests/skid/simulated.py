"""Third source: b1-skier-sim's skier on core A.   uv run python tests/skid/simulated.py make DIR [procs]    |    score DIR
Falls are kept: the motion ends before the fall and the turns finished until then are scored."""
import collections
import pathlib
import sys
import warnings
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent))
warnings.filterwarnings("ignore")
CASES = ("carve", "skid", "speed_only", "brake_on_purpose", "wedge_turn")


def make(a):
    from edgehold.sim.skier import simulate
    d, case, seed = a
    try:
        m = simulate(case, strength=0.5, seed=seed, core="a", duration=11.0)
        m.save(pathlib.Path(d) / f"{case}-{seed}.motion.npz")
        return case, seed, len(m.turns), m.meta["fall"]
    except Exception as e:
        return case, seed, 0, repr(e)


def score(d):
    from edgehold.analysis.attitude import attitude
    from edgehold.analysis.skid import skid
    from edgehold.analysis.types import TurnSeg
    from edgehold.motion import Motion
    from edgehold.sim.render import render
    from signals import clocks
    from sources import truth
    E, C = [], collections.Counter()
    for f in sorted(pathlib.Path(d).glob("*.motion.npz")):
        m = Motion.load(f)
        line = []
        if m.t[-1] > 4:
            r = render(m, "band", seed=1, red=True, chatter=0.5, lowpass=False)
            c = clocks(r.recording)
            T = [TurnSeg(x["t0"], x["t1"], x["dir"], 0.9) for x in r.motion.turns]
            for x, s in zip(r.motion.turns, skid(r.recording, c, attitude(r.recording, c), T)):
                q = truth(r.motion, x)
                read = s.signals.get("slip_deg", np.nan)
                C[x["style"], s.cls] += 1
                E.append((q["slip"], read))
                line.append(f"{x['style']} true {q['slip']:.0f} read {read:.0f}+-{s.signals.get('slip_sd_deg', np.nan):.0f} {s.cls}")
        print(f.stem[:-7], f"{m.t[-1]:.1f} s", "fell" if m.meta["fall"] else "stood", "|", "; ".join(line))
    e = np.array([x for x in E if np.isfinite(x[1])])
    print(dict(C))
    if len(e) > 3:
        print(f"{len(e)} turns: error {np.mean(e[:, 1] - e[:, 0]):+.1f} +- {np.std(e[:, 1] - e[:, 0]):.1f} deg, r {np.corrcoef(e.T)[0, 1]:.2f}")


if __name__ == "__main__":
    if sys.argv[1] == "make":
        pathlib.Path(sys.argv[2]).mkdir(parents=True, exist_ok=True)
        with Pool(int((sys.argv[3:] or [5])[0])) as p:
            for x in p.imap_unordered(make, [(sys.argv[2], c, s) for s in range(4) for c in CASES]):
                print(*x, flush=True)
    else:
        score(sys.argv[2])
