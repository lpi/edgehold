"""Error budget of the attitude estimator: travel and peak by motion source, by sensor grade and by Red item. Not a test.
uv run python tests/attitude/study.py items|grades|thin|gnss|spans [seeds]"""
import os
import pathlib
import sys

import numpy as np

D = np.pi / 180
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "src"))
from edgehold.analysis import attitude as A
from edgehold.analysis.align import align
from edgehold.motion import Motion, linked_turns
from edgehold.sim.render import IDEAL, RED_ITEMS, render
from edgehold.validate.rungs.r5e_suit import GS, HARSH, RUNS, peak_errors, travel_errors, turn_peaks

GS = pathlib.Path(os.environ.get("GS_DIR", GS))

def sources():
    yield from ((f"suit {n}", Motion.load(GS / f"{n}.motion.npz")) for n in RUNS)
    for k, (h, e, p, v) in enumerate(((25, 30, 5, 9), (35, 45, 4, 11), (45, 55, 3, 13), (20, 20, 6, 7))):
        yield f"drawn {k}", linked_turns(60.0, 208.0, v, p, np.radians(h), np.radians(e), np.radians(14))


def score(m, grade, seed, **kw):
    r = render(m, grade, seed, **kw)
    rec = r.recording
    att, out, valid = A.attitude(rec, align(rec)), [], []
    for i, s in enumerate(("left", "right")):
        a = att[s]
        p = turn_peaks(a.t, a.tilt, np.interp(a.t, r.motion.t, r.motion.edge[:, i]), r.motion.turns, m.meta.get("skiing", (-1e9, 1e9)))
        out.append((travel_errors(p), peak_errors(p)))
        valid.append(np.mean([q is not None for q in p]))
    return [np.concatenate([o[k] for o in out]) for k in (0, 1)] + [np.mean(valid)]


def plane_across(r, side, i, gnss):
    """Tilt of the fitted snow plane across the slope, deg, against the true snow, at every thinned moment."""
    from edgehold.frames import qaxis, qmul, qrot
    M, rec = r.motion, r.recording
    b, a, out = A.solved(rec, align(rec))[side], A.attitude(rec, align(rec), gnss=gnss)[side], []
    for j, n, k, _, _ in A._planes(b, 0, b.axes[0], rec if gnss else None):
        ns = np.einsum("nji,nj->ni", b.R[j], n)
        h = np.clip(np.searchsorted(M.t, b.t[j]), 0, len(M.t) - 1)
        cuff = qmul(qaxis(np.array([0, 1.0, 0]), M.phi[h, i]), qaxis(np.array([1.0, 0, 0]), M.lam[h, i]))
        nw = qrot(qmul(qmul(M.q[h, i], cuff), np.broadcast_to(r.truth["boots"][side]["q_ci"], (len(h), 4))), ns)
        across = np.cross(M.n[h, i], [0, 0, 1.0])
        out.append(((nw * across).sum(1) / np.linalg.norm(across, axis=1) / D)[k > A.MIN_SWEEP])
    p = turn_peaks(a.t, a.tilt, np.interp(a.t, M.t, M.edge[:, i]), M.turns)
    return np.concatenate(out), travel_errors(p), peak_errors(p)


def gnss_table(seeds, only=None):
    """Drawn turns only: the suit's own reference ASSUMES that snow is level across the track, so it cannot judge a prior that assumes the same."""
    print("median (90 %) deg             plane across the slope      travel         peak")
    for name, red in (("band", None), ("band + Red camber", dict(items=("camber",))), ("band + Red pitch at 90", dict(items=("pitch",), pitch_phase_deg=90)), ("band + all of Red", True))[slice(only, only if only is None else only + 1)]:
        for prior in (0, 0.02, 0.06, 0.2, 0.6):
            A.PRIOR, R = prior, []
            for n, m in sources():
                if n.startswith("drawn"):
                    for seed in range(seeds):
                        r = render(m, "band", seed, red=red, **HARSH)
                        R += [plane_across(r, s, i, prior > 0) for i, s in enumerate(("left", "right"))]
            f = lambda k: (lambda x: f"{np.median(abs(x)):5.1f} ({np.percentile(abs(x), 90):4.1f})")(np.concatenate([q[k] for q in R]))
            print(f"{name:24s} prior {prior:4.2f}   {f(0)}   {f(1)}   {f(2)}", flush=True)


def table(cases, seeds):
    motions = list(sources())
    print(f"{'case':28s} | " + " | ".join(f"{k:^38s}" for k in ("real shins A to C", "drawn turns")))
    print(f"{'':28s} | " + " | ".join("travel med 90% bias   peak med 90%  ok " for _ in range(2)))
    for name, grade, kw in cases:
        row = []
        for src in ("suit", "drawn"):
            T, P, V = [], [], []
            for n, m in motions:
                if n.startswith(src):
                    for seed in range(seeds):
                        t, p, v = score(m, grade, seed, **kw)
                        T.append(t), P.append(p), V.append(v)
            T, P = np.concatenate(T), np.concatenate(P)
            f = lambda x: (np.median(abs(x)), np.percentile(abs(x), 90)) if len(x) else (np.nan, np.nan)
            row.append(f"  {f(T)[0]:5.1f} {f(T)[1]:5.1f} {np.mean(T) if len(T) else np.nan:+5.1f}      {f(P)[0]:5.1f} {f(P)[1]:5.1f} {np.mean(V):4.2f}")
        print(f"{name:28s} | " + " | ".join(row), flush=True)


BAND = "band"
ITEMS = [("ideal sensor, rigid cuff", "g0", dict(only=IDEAL, mount="straight")), ("band without cuff bend", BAND, HARSH | dict(off=("flex",))), ("band", BAND, HARSH),
         *[(f"band + Red {k}", BAND, HARSH | dict(red=dict(items=(k,)))) for k in RED_ITEMS],
         *[(f"band + Red pitch at {p}", BAND, HARSH | dict(red=dict(items=("pitch",), pitch_phase_deg=p))) for p in (0, 30, 60, 90)],
         ("band + 3 deg/s only skiing", BAND, HARSH | dict(chip=dict(gyro_skiing_dps=3))), ("band + all of Red", BAND, HARSH | dict(red=True))]

if __name__ == "__main__":
    what, seeds = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2
    if what == "items":
        table(ITEMS, seeds)
    elif what == "grades":
        table([(g + (" + Red" if red else ""), g, HARSH | dict(red=red)) for red in (None, True) for g in ("g0", "g1", "g2", "g3", "g4", "g5", "band", "band50")], seeds)
    elif what == "thin":
        table([(f"{g}, {n}{', Red' if red else ''}", g, dict(chatter=c, lowpass=lp, red=red)) for g in ("band", "band50", "g5") for c in (0.5, 1.0) for red in (None, True)
               for n, lp in ((f"chatter {c}, filtered", True), (f"chatter {c}, not filtered", False))], seeds)
    elif what == "gnss":
        gnss_table(seeds, int(sys.argv[3]) if len(sys.argv) > 3 else None)
    elif what == "spans":
        for w in map(float, sys.argv[3:]) if len(sys.argv) > 3 else (3.0, 4.0, 5.0, 6.0, 8.0, 12.0):
            A.SPAN = w
            print(f"\nsnow plane bell {w} s")
            table([c for c in ITEMS if c[0] in ("band", "band + Red pitch", "band + Red camber", "band + Red gain", "band + all of Red")], seeds)
