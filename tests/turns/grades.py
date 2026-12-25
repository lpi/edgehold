"""Table by sensor grade for docs/streams/b1-turns.md:   uv run python tests/turns/grades.py [seeds]

Turn count: precision and recall at half a turn. Switch time: error against the truth. Rhythm: error of the spread (sd / mean) of turn times over one run.
Without a gyro the direction is not scored, because it cannot be known. Only stretches that some boot recorded count; `covered` says how much that is."""
import sys

import numpy as np

from edgehold.analysis.align import align
from edgehold.analysis.turns import _load, find_turns
from edgehold.motion import Motion
from edgehold.sim import scenarios
from edgehold.sim.render import render

TURNS = ("healthy", "wedge", "safety_wedge", "skidded_entry", "brake_on_purpose", "stem")
NONE = ("glide", "traverse", "stand", "chairlift", "surface_lift", "skating")
GRADES = ("g0", "g1", "g2", "g3", "g4", "g5", "g6", "g7")


def tilt_switches(m):
    """The definition in analysis/types.py, applied to the true edge: per boot the middle between the two extremes, then the mean of both boots."""
    e, sw = m.edge, []
    for q in m.turns:
        i, j = np.searchsorted(m.t, [q["t0"], q["t1"]])
        s = 1 if q["dir"] == "right" else -1
        sw.append((q, [i + int(np.argmax(s * e[i:j, b])) for b in (0, 1)]))
    out = []
    for (_, p), (q, r) in zip(sw[:-1], sw[1:]):
        x = []
        for b in (0, 1):
            y = e[p[b]:r[b] + 1, b]
            h = y - (y[0] + y[-1]) / 2
            k = np.flatnonzero(h[:-1] * h[1:] <= 0)
            x.append(m.t[p[b] + k[len(k) // 2]] if len(k) else np.nan)
        out.append((float(np.mean(x)), q["dir"]))
    return [x for x in out if np.isfinite(x[0])]


def one(m, grade, seed, red):
    r = render(m, grade, seed=seed, red=red)
    rec, mt = r.recording, r.motion
    c = align(rec)
    x = [q for q in find_turns(rec, c) if q.excluded != "low_confidence"]
    if not mt.turns:
        return dict(minutes=mt.t[-1] / 60, false=sum(q.excluded == "" for q in x))
    true = every = tilt_switches(mt)
    bs, t0, _ = _load(rec, c)
    ok = np.any([b.ok for b in bs], 0)
    seen = lambda t: ok[max(0, int((t - t0 - 0.6) * 50)):int((t - t0 + 0.6) * 50)].all()  # noqa: E731
    cover = np.mean([seen(t) for t, _ in true])
    true = [q for q in true if seen(q[0])]
    half = 0.5 * float(np.median(np.diff([t for t, _ in true]))) if len(true) > 2 else 1.0
    lo, hi = true[0][0] - half, true[-1][0] + half
    est = [(q.t0, q.dir) for q in x if lo < q.t0 < hi and seen(q.t0)]
    free, err = list(est), []
    for t, d in true:
        k = [q for q in free if abs(q[0] - t) < half and (bs[0].gyro is False or q[1] == d)]
        if k:
            q = min(k, key=lambda q: abs(q[0] - t))
            free.remove(q)
            err.append(q[0] - t)
    cv = lambda v: np.std(v) / np.mean(v)  # noqa: E731
    clean = [q for q in x if q.excluded == ""]
    full = [q.t1 - q.t0 for q in clean]
    tt = np.diff([t for t, _ in every if clean and clean[0].t0 - half < t < clean[-1].t1 + half])
    return dict(hit=len(err), true=len(true), found=len(est), err=err, cover=cover, rhythm=abs(cv(full) - cv(tt)) if len(full) > 5 and len(tt) > 5 else np.nan)


def row(motions, grade, seeds, red):
    R = [one(m, grade, 100 * i + s, red) for i, m in enumerate(motions) for s in range(seeds)]
    if "minutes" in R[0]:
        return f"{sum(r['false'] for r in R) / sum(r['minutes'] for r in R):.2f}/min"
    s = lambda k: sum(r[k] for r in R)  # noqa: E731
    e = np.concatenate([r["err"] for r in R]) if s("hit") else np.array([np.nan])
    rh = [r["rhythm"] for r in R if np.isfinite(r["rhythm"])]
    return (f"{s('hit') / s('true'):.2f} / {s('hit') / max(s('found'), 1):.2f}; {1000 * np.nanmedian(e):+.0f}, {1000 * np.nanquantile(np.abs(e), 0.9):.0f} ms; "
            f"{np.quantile(rh, 0.9) if rh else np.nan:.2f}")


def main():
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    from edgehold.data.manifest import DATA
    gs = [Motion.load(p) for p in sorted((DATA / "derived/gs").glob("[ABC]*.motion.npz"))]
    sets = {"real giant slalom, A to C": gs}
    sets |= {f"drawn {c}": [scenarios.make("drawn", c, "strong", seed=s) for s in range(4)] for c in TURNS}
    sets |= {f"no turns: {c}": [scenarios.make("drawn", c, seed=s) for s in range(2)] for c in NONE}
    print("recall / precision; switch error median, 90 %; 90 % rhythm error. Or false turns a minute.")
    for red in (None, True):
        print("\nRed perturbation", "on" if red else "off")
        print("| | " + " | ".join(GRADES) + " |\n|" + "---|" * (len(GRADES) + 1))
        for name, m in sets.items():
            print(f"| {name} | " + " | ".join(row(m, g, seeds if len(m) > 2 else 1, red) for g in GRADES) + " |", flush=True)


if __name__ == "__main__":
    main()
