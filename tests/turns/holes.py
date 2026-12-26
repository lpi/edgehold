"""What does carrying a hole cost? Not a pytest file.
python tests/turns/holes.py curve     holes cut into real gyro signals at random moments of movement: rotation lost, by length and by how the curve across is drawn (needs the open data)
python tests/turns/holes.py chain     holes placed where they hurt, at 40 % of the switches, on both boots or on the left one only, in runs that lost nothing: run values with and without carrying,
                                      against the same run without holes and against the truth. Edited giant slalom and drawn runs, Red on, 100 and 50 Hz. About 25 minutes on 5 cores"""
import copy
import pathlib
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "metrics"))
OUT = pathlib.Path("out/holes")
CASES = [(s, c, k) for s in ("edited", "drawn") for c in ("healthy", "stem", "flat_inside") for k in range(6)]
KEYS = ("boot_lag_s", "inside_ski_slope", "edge_travel_deg", "rhythm_cv")
CARRY = (0.0, 0.32, 0.55, 0.8)


def linear(x, y, q):
    a, b = np.flatnonzero(x < 0)[-1], np.flatnonzero(x > 0)[0]
    u = ((q - x[a]) / (x[b] - x[a]))[:, None]
    return y[a] * (1 - u) + y[b] * u


def poly(order, reach):
    def f(x, y, q):
        k = (x > q[0] - reach) & (x < q[-1] + reach)
        c = np.polyfit(x[k] / reach, y[k], order)
        return np.stack([np.polyval(v, q / reach) for v in c.T], 1)
    return f


def curve():
    from edgehold.data import DATA
    from edgehold.frames import qconj, qrot
    from edgehold.motion import Motion
    from edgehold.recording import read_skr
    sig = {}
    for f in ("leg/run1", "boots/run1", "boots/run2", "hrasko/bez-izolacie"):
        for s in read_skr(DATA / f"derived/{f}.skr").streams[:2]:
            i = s.segment == np.bincount(s.segment).argmax()
            sig[f.split("/")[0], f, s.side] = np.degrees(s.gyro[i]), 1 / np.median(np.diff(s.t[i]))
    for p in sorted((DATA / "derived/gs").glob("[ABC]*.motion.npz")):
        m = Motion.load(p)
        k = max(1, int(1 / (m.t[1] - m.t[0]) / 50))
        sig["giant slalom", p.name, ""] = np.degrees(qrot(qconj(m.q[:, 0]), m.w[:, 0]))[::k], 1 / (m.t[1] - m.t[0]) / k
    rng = np.random.default_rng(0)
    how = {"straight": linear, "cubic, 0.3 s": poly(3, .3), "quadratic, 0.15 s": poly(2, .15)}
    print("hole s | set | rms deg about one axis:", ", ".join(how))
    for h in (.03, .1, .2, .3, .4, .6):
        for name in ("leg", "boots", "hrasko", "giant slalom"):
            err = {k: [] for k in how}
            for (n, *_), (w, fs) in sig.items():
                if n != name:
                    continue
                m, r = max(1, round(h * fs)), int(.7 * fs)
                go = np.convolve(np.linalg.norm(w, axis=1), np.ones(int(2 * fs)) / int(2 * fs), "same") > 30
                ok = np.flatnonzero(go[r:-r - m]) + r
                for i in rng.choice(ok, min(80, len(ok)), replace=False):
                    j, mid = np.r_[i - r:i, i + m:i + m + r], i + (m - 1) / 2
                    q = (np.arange(i, i + m) - mid) / fs
                    for k, f in how.items():
                        err[k].append(np.linalg.norm(f((j - mid) / fs, w[j], q).sum(0) - w[i:i + m].sum(0)) / fs)
            print(f"{h:4.2f} | {name:12s} | " + ", ".join(f"{np.sqrt(np.mean(np.square(e)) / 3):5.2f}" for e in err.values()), flush=True)


def make(job):
    from truth import reference

    from edgehold.sim import scenarios
    from edgehold.sim.render import render
    from edgehold.validate.rungs.r6_coach import RED_SENSOR, _ensure_gs_path
    _ensure_gs_path()
    s, c, k = job
    f = OUT / f"{s}-{c}-{k}.pkl"
    if not f.exists():
        m = scenarios.make(s, c, 0.0 if c == "healthy" else 1.0, k, 0, rate=104.0)
        r = render(m, "band" if k % 2 else "g4", seed=500 + k, session="d", red=dict(items=list(RED_SENSOR)), off=("loss", "outage"), chatter=0.5)
        f.write_bytes(pickle.dumps((r.skr, {n: v.value if v.valid else None for n, v in reference(r.motion)[1].items()}, [t["t0"] for t in r.motion.turns])))
    return f


def punch(rec, clocks, at, h, how, rng):
    from edgehold.analysis import align
    out = []
    for s in rec.streams:
        th, _ = align.to_host(clocks, s)
        keep = np.ones(len(s.t), bool)
        for t0 in at:
            if (how == "left" and s.side != "left") or rng.random() > .4:
                continue
            c = t0 + rng.uniform(-.1, .1)
            keep &= ~((th > c - h / 2) & (th < c + h / 2))
        q = {n: getattr(s, n)[keep] for n in ("t", "t_raw", "acc", "gyro", "index", "epoch", "clipped", "temp_c", "segment")}
        q["segment"] = np.r_[0, np.cumsum((np.diff(q["index"]) > 1) | (np.diff(q["segment"]) != 0))]
        out.append(replace(s, **q))
    rec = copy.copy(rec)
    rec.streams = out
    return rec


def analysed(job):
    from edgehold.analysis import align, pipeline
    from edgehold.recording import read_skr
    f, how, h = job
    skr, true, at = pickle.loads(f.read_bytes())
    rec = read_skr(skr)
    ck, out = align.align(rec), {}
    rec = punch(rec, ck, at, h, how, np.random.default_rng(sum(map(ord, f.stem)))) if h else rec
    for c in CARRY if h else (CARRY[1],):
        align.CARRY = c
        g = max(pipeline.analyse(rec), key=lambda q: len(q.turns), default=None)
        out[c] = {k: (g.metrics[k].value, g.metrics[k].n) if g and g.metrics[k].valid else None for k in KEYS}
    return f.stem, how, h, true, out


def chain():
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(5) as ex:
        fs = list(ex.map(make, CASES))
        res = list(ex.map(analysed, [(f, "", 0) for f in fs] + [(f, how, h) for f in fs for how in ("switch", "left") for h in (.1, .26, .52, .78)]))
    full = {r[0]: r[4][CARRY[1]] for r in res if not r[2]}
    rms = lambda v: np.sqrt(np.mean(np.square(v))) if v else np.nan  # noqa: E731
    print("holes on, length | carried up to | value: % of runs given, rms change against the run without holes, rms error against the truth (the same runs without holes)")
    for how in ("switch", "left"):
        for h in (.1, .26, .52, .78):
            for c in CARRY:
                o = []
                for k in KEYS:
                    R = [(r[4][c][k], full[r[0]][k], r[3][k]) for r in res if r[1:3] == (how, h) and full[r[0]][k] and r[3][k] is not None]
                    G = [x for x in R if x[0]]
                    o.append(f"{k} {100 * len(G) / max(len(R), 1):.0f} %, {rms([x[0][0] - x[1][0] for x in G]):.3f}, {rms([x[0][0] - x[2] for x in G]):.3f} ({rms([x[1][0] - x[2] for x in G]):.3f})")
                print(f"{how:6s} {h:.2f} s | {c:.2f} s | " + " | ".join(o), flush=True)


if __name__ == "__main__":
    globals()[sys.argv[1]]()
