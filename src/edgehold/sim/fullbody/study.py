"""Many settings on all pieces of skiers A to C, and what the body did: falls, trunk, boots, joints. It never computes the energy loss, so that nobody can tune on it.

    python -m edgehold.sim.fullbody.study run OUT.pkl --core own 'base:' 'soft:kt=20,push=600'     pieces of every named setting, kept in OUT.pkl (a restart goes on)
    python -m edgehold.sim.fullbody.study table OUT.pkl                                            the comparison, without any loss
    python -m edgehold.sim.fullbody.study falls OUT.pkl NAME                                        what went wrong first before every fall
    python -m edgehold.sim.fullbody.study loss OUT.pkl NAME                                         rung r4b for ONE setting, after it was chosen

EDGEHOLD_GS_CACHE may name a pickle of the loaded suit data (inputs._cache), for machines that do not hold the raw files. Every `run` adds its settings to the log file
named by --log, so that the settings tried can be counted afterwards."""
import argparse
import json
import multiprocessing as mp
import os
import pathlib
import pickle
import time

import numpy as np

from ...data import gs
from ...frames import X, Z, edge_angle, qmul, qnormalise, qrot
from . import inputs, plan, reduced

KEEP = "t x v q snow joint ctl share fore tau slip attack depth cut pack glide margin upper".split()


def settings(text):
    """'a=1,b=.2' as a dict; the last value of a name counts."""
    return {k.strip(): eval(v, {}) for k, _, v in (z.partition("=") for z in text.split(",") if z.strip())}


def init():
    c = os.environ.get("EDGEHOLD_GS_CACHE")
    if c and not inputs._cache:
        inputs._cache.update(pickle.load(open(c, "rb")))
        reduced._runs.update({k: v[0] for k, v in inputs._cache.items()})
        gs.load_run = lambda r, seen=False: inputs._cache[r][0]


def follow(T, R):
    """Simulated trunk and boots against the suit at the same pose time, per step, in degrees: dict of arrays."""
    k = np.minimum((R["tau"] * 240).astype(int), len(T.t) - 1)
    N = len(k)
    want = qmul(np.broadcast_to(T.terrain.q_ws, (N, 4)), qnormalise(T.q_trunk[k]))
    ax = lambda q, e: qrot(q, np.broadcast_to(e, q.shape[:-1] + (3,)))
    n = T.terrain.normal
    S = np.stack([qrot(T.terrain.q_ws, e) for e in np.eye(3)])
    q = R["q"]
    f, g, up = ax(q[:, 0], X), ax(want, X), ax(want, Z)
    ang = lambda a, b, n: np.degrees(np.arctan2((np.cross(a, b) * n).sum(-1), (a * b).sum(-1)))
    boots = ax(q[:, 1:], X) @ S.T
    psi = np.arctan2(boots[..., 1], boots[..., 0])
    w = np.maximum(R["snow"] @ n, 1.0)
    w = w / w.sum(1, keepdims=True)
    mean = np.arctan2((w * np.sin(psi)).sum(1), (w * np.cos(psi)).sum(1))
    tf = f @ S.T
    yaw = np.arctan2(tf[:, 1], tf[:, 0])
    turn = lambda x: np.degrees((x + np.pi) % (2 * np.pi) - np.pi)
    # whole angle between simulated and suit trunk, its part about the suit's long axis, and the tilt
    d = np.abs((q[:, 0] * want).sum(1)).clip(0, 1)
    return dict(whole=np.degrees(2 * np.arccos(d)), twist=ang(g, f, up), tilt=np.degrees(np.arccos(np.clip((ax(q[:, 0], Z) * up).sum(1), -1, 1))),
                hip=turn(yaw - mean), heading=turn(psi - T.heading[k]), edge=np.degrees(edge_angle(q[:, 1:], n) - T.edge[k]), share=w, upper=np.degrees(R["upper"][:, 0]))


SIGNS = dict(trunk="trunk turned more than 60 deg against the boots", inside="body more than 0.15 m too far inside the turn", outside="body more than 0.15 m too far outside",
             light="legs carry under 15 % of body weight", boots="boots more than 20 deg off the suit (edge or heading)", tilt="trunk tilted more than 30 deg off the suit", snow="snow gave back more than 5 J within 0.1 s")


def causes(d, back=2.5, hold=0.05):
    """What went wrong first before a fall. A sign counts if it lasts `hold` s; from the fall one goes back to the last moment without any sign, at most `back` s.
    Returns (first sign, seconds before the fall, all signs in order, energy the snow gave back up to the first sign in J)."""
    R, F = d["R"], d["follow"]
    t = R["t"]
    n = max(1, int(hold * 416))
    x = R["x"]
    w = F["share"]
    xk = qrot(R["q"][:, 1:].astype(float), np.broadcast_to(X, (len(t), 2, 3)))
    boot = (w[..., None] * xk).sum(1)
    leg = x[:, :3] - (w[..., None] * np.stack([x[:, 6:9], x[:, 12:15]], 1)).sum(1)
    left = np.cross(np.array([0.0, 0, 1]), boot)
    side = np.sign((leg * left).sum(1))
    em = (w * R["ctl"][:, :, 2]).sum(1) * side
    back_W = np.minimum(R["pack"].sum(1), 0) / 416
    c = np.concatenate([[0], np.cumsum(-back_W)])
    k = np.arange(len(t))
    given = c[k + 1] - c[np.maximum(0, k + 1 - 42)]
    lasting = lambda b, n: np.convolve(np.r_[np.zeros(n - 1), b], np.ones(n), "valid") >= n - 0.5  # true at the end of a stretch of n samples
    weight = d["mass"] * 9.81
    sign = dict(trunk=lasting(np.abs(F["hip"]) > 60, n), inside=lasting(em > 0.15, n), outside=lasting(em < -0.15, n), light=lasting(R["joint"][:, :, 2].sum(1) < 0.15 * weight, n),
                boots=lasting((w * np.maximum(np.abs(F["edge"]), np.abs(F["heading"]))).sum(1) > 20, n), tilt=lasting(F["tilt"] > 30, n), snow=given > 5)
    any_ = np.any(list(sign.values()), 0)
    lo = max(0, len(t) - int(back * 416))
    calm = np.convolve(np.r_[np.zeros(103), ~any_], np.ones(104), "valid") >= 103.5  # a quarter of a second without a sign
    i = np.flatnonzero(calm[lo:])
    start = lo + (i[-1] + 1 if len(i) else 0)
    first = {k: int(np.flatnonzero(b[start:])[0]) + start for k, b in sign.items() if b[start:].any()}
    order = sorted(first, key=first.get)
    if not order:
        return "none seen", 0.0, [], float(c[-1])
    return order[0], float(t[-1] - t[first[order[0]]]), [(k, round(float(t[-1] - t[first[k]]), 2)) for k in order], float(c[first[order[0]]])


def piece(job):
    name, kw, run, w, core = job
    t = time.process_time()
    try:
        p = reduced.Params(**kw)
        t0, t1 = w
        T = inputs.targets(run, t0, t1, **{"lean_from_edge": p.lean_from_edge, "share": p.share, "tilt": p.lean_tilt, **p.target})
        R, rep = reduced.simulate(T, core, p, skier=plan.Skier(T, p) if p.plan else None)
        m = reduced.to_motion(R, rep, T, p, core, dict(pose_misfit_deg=reduced.misfit(R, rep, T)))
        fo = {k: v.astype(np.float32) for k, v in follow(T, R).items()}
        small = {k: np.asarray(R[k], np.float32) for k in KEEP if k in R}
        return name, run, w, dict(motion=m, follow=fo, R=small, finished=rep["finished"], why=rep["why"], seconds=rep["seconds"], wanted=rep["wanted"], limits=m.meta["limits"], mass=T.mass, cpu=time.process_time() - t)
    except Exception as e:  # noqa: BLE001  a crash is a result too
        import traceback
        return name, run, w, dict(error=traceback.format_exc(limit=4), finished=False, why=repr(e), seconds=0.0, wanted=w[1] - w[0], cpu=0)


def run(out, cases, core, runs=gs.DEV, workers=5, pick=None, lean=False):
    init()
    out = pathlib.Path(out)
    D = pickle.loads(out.read_bytes()) if out.exists() else {}
    jobs = [(n, kw, r, w, core) for n, kw in cases.items() for r in runs for i, w in enumerate(reduced.cut(r)) if pick is None or (r, i) in pick]
    jobs = [j for j in jobs if (j[0], j[2], j[3]) not in D]
    reduced.track("A2", core, reduced.Params(), (12.0, 12.1))  # compile once
    with mp.get_context("fork").Pool(workers, init) as pool:
        for i, (n, r, w, d) in enumerate(pool.imap_unordered(piece, jobs)):
            if lean:
                d = {k: v for k, v in d.items() if k not in ("motion", "R")}
            D[n, r, w] = d
            if i % 8 == 7 or i == len(jobs) - 1:
                tmp = out.with_suffix(".tmp")
                tmp.write_bytes(pickle.dumps(D))
                tmp.rename(out)
    return D


def line(rows):
    """Blind summary of one setting: list of (run, window, dict)."""
    ok = [d for _, _, d in rows if "follow" in d]
    if not ok:
        return "all crashed: " + rows[0][2]["why"]
    cat = lambda k: np.concatenate([d["follow"][k][100:] for d in ok])
    for d in ok:
        d["follow"].setdefault("upper", np.zeros_like(d["follow"]["hip"]))
    tw, hip, tilt = np.abs(cat("twist")), np.abs(cat("hip")), cat("tilt")
    per = lambda f: {s: f(np.concatenate([np.abs(d["follow"]["twist"][100:]) for r, _, d in rows if r[0] == s and "follow" in d])) for s in sorted({r[0] for r, _, _ in rows})}
    N = cat("share")
    rms = lambda k: np.sqrt((N * cat(k) ** 2).sum(1).mean())
    L = [d["limits"] for d in ok]
    up = np.mean([min(1, d["seconds"] / d["wanted"]) if not d["finished"] else 1 for _, _, d in rows])
    return (f"falls {sum(not d['finished'] for _, _, d in rows):2d}/{len(rows)} up {up:.2f} | twist " + " ".join(f"{s}{v:.0f}" for s, v in per(np.median).items()) + f" med {np.median(tw):.0f} 95% {np.percentile(tw, 95):.0f}"
            f" | upper {np.percentile(np.abs(cat('upper')), 95):.0f} | tilt {np.median(tilt):.0f}/{np.percentile(tilt, 95):.0f} | hip {np.median(hip):.0f}/{np.percentile(hip, 95):.0f} | boots head {rms('heading'):.1f} edge {rms('edge'):.1f}"
            f" | at limit {np.mean([x['any'] for x in L]):.3f} " + " ".join(f"{k}:{np.mean([x['share'][k] for x in L]):.3f}" for k in L[0]["share"]) + f" | cpu {np.mean([d['cpu'] for d in ok]):.0f}")


def turns_finished(rows):
    """Share of the real turns that the simulated skier finished, per skier, by the rung's own rule. Nothing about the loss is looked at."""
    from ...validate.rungs import r4b_skiing as S
    init()
    out = {}
    runs = sorted({r for r, _, _ in rows})
    if sum(len(reduced.cut(r)) for r in runs) > len(rows):
        return out  # some pieces are missing, so the share would mean nothing
    for run in runs:
        W = S.real_windows(gs.load_run(run))
        done = np.zeros(len(W), bool)
        for r, _, d in rows:
            if r == run and "motion" in d:
                m = d["motion"]
                done |= [x is not None for x in S.match(m, S.book(m), W)]
        a = out.setdefault(run[0], [0, 0])
        a[0], a[1] = a[0] + int(done.sum()), a[1] + len(W)
    return out


def table(D):
    for n in dict.fromkeys(k[0] for k in D):
        rows = [(r, w, d) for (m, r, w), d in sorted(D.items(), key=lambda z: (z[0][1], z[0][2])) if m == n]
        done = turns_finished(rows) if any("motion" in d for _, _, d in rows) else {}
        print(f"{n:22s} {line(rows)}" + "".join(f" | turns {k} {a}/{b}={a / b:.2f}" for k, (a, b) in done.items()))


def falls(D, name):
    """First cause of every fall of one setting, and the count."""
    count = {}
    for (m, r, w), d in sorted(D.items(), key=lambda z: (z[0][1], z[0][2])):
        if m != name or d["finished"] or "R" not in d:
            continue
        d.setdefault("mass", gs.MASS[r[0]])
        k, s, order, J = causes(d)
        count[k] = count.get(k, 0) + 1
        print(f"  {r} from {w[0]:.1f} s fell after {d['seconds']:.1f} s; first {k} {s:.2f} s before; snow had given back {J:.0f} J; " + " ".join(f"{a}:{b}" for a, b in order))
    print(name, "first causes:", dict(sorted(count.items(), key=lambda z: -z[1])))
    return count


def loss(D, name):
    from ...validate.rungs import r4b_skiing as S
    init()
    runs = [r for r in dict.fromkeys(k[1] for k in D)]
    sc = [S.score(r, [d["motion"] for (n, q, w), d in sorted(D.items(), key=lambda z: z[0][2]) if n == name and q == r and "motion" in d]) for r in runs]
    c = S.compare(sc)
    print(name, {k[4:]: None if v is None else round(v, 3) for k, v in S.headline(c).items()})
    for k, u in c.items():
        for q in ("real", "sim"):
            if u[q]:
                b = u[q]["booked"]
                print(f"  {k} {q:4s} finished {u['completed']:.2f} turns {u[q]['turns']} total {u[q]['total']:.3f} quarters", np.round(u[q]["quarters"], 3), f"peak {u[q]['peak_load']:.2f} g tilt {u[q]['peak_tilt']:.0f} v {u[q]['speed']:.1f}",
                      "" if b is None else "cut " + str(np.round(b["cut"], 3)) + " pack " + str(np.round(b["pack"], 3)))
    return c


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("what", choices=["run", "table", "falls", "loss"])
    a.add_argument("out")
    a.add_argument("cases", nargs="*")
    a.add_argument("--core", default="own")
    a.add_argument("--workers", type=int, default=5)
    a.add_argument("--runs", default=",".join(gs.DEV))
    a.add_argument("--pick", help="run:index,run:index ... pieces only")
    a.add_argument("--lean", action="store_true", help="keep no motion")
    a.add_argument("--log")
    a.add_argument("--seen", action="store_true", help="skiers D and E (runs D1, E1, E2, E3) in place of A to C: data already seen, for one check at the end, never for tuning")
    o = a.parse_intermixed_args(argv)
    if o.seen:
        o.runs = "D1,E1,E2,E3"
        for r in o.runs.split(","):
            reduced._runs[r] = gs.load_run(r, seen=True)
            inputs._load(r)
    if o.what == "run":
        cases = {}
        for c in o.cases or ["base:"]:
            n, _, kw = c.partition(":")
            cases[n] = settings(kw)
        if o.log:
            with open(o.log, "a") as f:
                for n, kw in cases.items():
                    f.write(json.dumps(dict(when=time.strftime("%F %H:%M"), core=o.core, name=n, pick=o.pick, change=kw)) + "\n")
        pick = None if not o.pick else {(p.split(":")[0], int(p.split(":")[1])) for p in o.pick.split(",")}
        table(run(o.out, cases, o.core, tuple(o.runs.split(",")), o.workers, pick, o.lean))
    elif o.what == "table":
        table(pickle.loads(pathlib.Path(o.out).read_bytes()))
    elif o.what == "falls":
        falls(pickle.loads(pathlib.Path(o.out).read_bytes()), o.cases[0])
    else:
        loss(pickle.loads(pathlib.Path(o.out).read_bytes()), o.cases[0])


if __name__ == "__main__":
    main()
