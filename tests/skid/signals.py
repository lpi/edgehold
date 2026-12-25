"""Every candidate skid signal on the same runs: how far apart are the styles, and what else moves them?   uv run python tests/skid/signals.py [n]
Uses the full sensor model and the real attitude module. The motions are drawn, so this compares signals; it does not prove that any works on snow."""
import sys
import warnings
from multiprocessing import Pool

import numpy as np

from edgehold.analysis.attitude import attitude
from edgehold.analysis.skid import skid
from edgehold.analysis.types import ClockFit, TurnSeg
from edgehold.sim.render import render

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from sources import draw, truth  # noqa: E402
from washout import extra_turning  # noqa: E402

deg = np.degrees
warnings.filterwarnings("ignore")
SENSORS = (("g1", False), ("band", False), ("band", True), ("band50", True), ("g5", True))
SIGNALS = ("slip fit", "curve ratio, sidecut known", "curve ratio, 15 m assumed", "yaw while flat", "energy loss", "toe-in", "toe closing", "roll apart, no flat ref", "slip growth", "extra turning")


def clocks(rec):
    """Stand-in for align.align: the earliest arrival after a line through the pairs."""
    out = []
    for s in rec.streams:
        for e in np.unique(s.epoch):
            p = s.host_pairs[s.host_pairs[:, 0] == e][:, 1:]
            if len(p) < 3:
                continue
            k = np.polyfit(p[:, 0], p[:, 1], 1)[0]
            k = 1.0 if abs(k - 1) > 1e-3 else k
            out.append(ClockFit(s.side, int(e), float(np.percentile(p[:, 1] - k * p[:, 0], 5)), float(k), 0.02))
    return out


def signals(m, rec, rng, jitter=0.04):
    """Per turn: truth and the value of each signal. m must be the motion that was rendered."""
    c = clocks(rec)
    turns = [TurnSeg(x["t0"] + rng.normal(0, jitter), x["t1"] + rng.normal(0, jitter), x["dir"], 0.9) for x in m.turns]
    att = attitude(rec, c)
    res = skid(rec, c, att, turns)
    g = rec.gnss
    com = m.com if m.com is not None else m.p.mean(1)
    fs = 1 / (m.t[1] - m.t[0])
    vc = np.gradient(com, 1 / fs, axis=0)
    out = []
    for T, r, x in zip(turns, res, m.turns):
        q = truth(m, x)
        s = r.signals
        o, i = ("right", "left") if T.dir == "left" else ("left", "right")
        a = att[o]
        k = (a.t >= T.t0) & (a.t <= T.t1) & np.isfinite(a.tilt)
        extra = extra_turning(a, T)
        row = dict.fromkeys(SIGNALS, np.nan)
        row["slip fit"] = s.get("slip_deg", np.nan)
        row["slip growth"] = s.get(f"slip_growth_outside_deg", np.nan)
        row["toe-in"], row["toe closing"] = s.get("toe_in_deg", np.nan), s.get("toe_closing_deg", np.nan)
        row["extra turning"] = extra
        if k.sum() > 6 and len(g) > 2:
            t, th, ps = a.t[k], np.abs(a.tilt[k]), a.heading[k]
            om = np.abs(np.gradient(ps, t))
            mid = (t > T.t0 + (T.t1 - T.t0) / 4) & (t < T.t1 - (T.t1 - T.t0) / 4)
            v = np.interp(t[mid].mean() + 0.6, g[:, 0], g[:, 4]) / 0.97
            C = v / (np.median(om[mid]) * np.median(np.cos(th[mid])))
            row["curve ratio, sidecut known"] = C / m.meta.get("sidecut", np.nan)
            row["curve ratio, 15 m assumed"] = C / 15
            row["yaw while flat"] = np.sum(om[th < 0.35 * th.max()] * np.gradient(t)[th < 0.35 * th.max()]) / max(np.sum(om * np.gradient(t)), 1e-3)
            b = att[i]
            kb = (b.t >= T.t0) & (b.t <= T.t1) & np.isfinite(b.tilt)
            if kb.sum() > 6:
                L, R = (a, b) if o == "left" else (b, a)
                kl, kr = (k, kb) if o == "left" else (kb, k)
                row["roll apart, no flat ref"] = float(deg(np.mean(L.tilt[kl]) - np.mean(R.tilt[kr])))
        # energy from phone speed and air pressure; 0.5 m of height error between two switches is assumed (no phone data yet)
        e = []
        for z in (T.t0, T.t1):
            j = np.searchsorted(m.t, z).clip(0, len(m.t) - 1)
            e.append(0.5 * (np.linalg.norm(vc[j]) + rng.normal(0, 0.77))**2 + 9.81 * (com[j, 2] + rng.normal(0, 0.5 / np.sqrt(2))))
        n = (m.t > T.t0) & (m.t < T.t1)
        row["energy loss"] = (e[0] - e[1]) / max(1.0, 9.81 * 1.3 * np.linalg.norm(vc[n], axis=1).sum() / fs)
        out.append((q, row, r.cls))
    return out


def one(a):
    style, k, grade, red, kw = a
    m = draw(style, np.random.default_rng([k, len(style)]), **kw)
    r = render(m, grade, seed=k, red=red, chatter=0.5, lowpass=False)
    m.meta["sidecut"] = kw.get("sidecut", m.meta["sidecut"])
    r.motion.meta["sidecut"] = m.meta["sidecut"]
    try:
        return a, signals(r.motion, r.recording, np.random.default_rng(k))
    except Exception as e:  # a crash is a result too
        return a, repr(e)


def auc(a, b):
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    return np.nan if min(len(a), len(b)) < 5 else float(np.mean(a[:, None] < b) + 0.5 * np.mean(a[:, None] == b))


def col(rows, name):
    return np.array([r[1][name] for _, x in rows if not isinstance(x, str) for r in x], float)


def main(n=10):
    jobs = [(s, k, g, red, {}) for s in ("carve", "mixed", "skid", "wedge") for k in range(n) for g, red in SENSORS]
    jobs += [(s, k, "band", False, dict(speed=v, sidecut=16.0, amp=40.0, **b)) for s, b in (("carve", dict(beta=0.5)), ("skid", dict(beta=22.0, period=2.4))) for k in range(100, 100 + n) for v in (7.0, 12.0)]
    with Pool(5) as p:
        res = p.map(one, jobs, chunksize=2)
    bad = [x for _, x in res if isinstance(x, str)]
    if bad:
        print("crashed:", len(bad), bad[:3])
    pick = lambda f: [r for r in res if f(r[0])]
    f = lambda sig, st, g, red: col(pick(lambda a: a[0] == st and a[2] == g and a[3] == red and not a[4]), sig)
    sp = lambda sig, st, v: col(pick(lambda a: a[0] == st and a[4].get("speed") == v), sig)
    names = [g + ("+Red" if r else "") for g, r in SENSORS]
    print("Medians with the Band 10; AUC per turn; speed: move of the median from 7 to 12 m/s as a share of the carve-skid gap; Red: move of the median of all turns, same share")
    print("| signal | carve / skid / wedge | AUC carve-skid " + ", ".join(names) + " | AUC skid-wedge " + ", ".join(names[1:3]) + " | speed: carve, skid | Red: carve, skid | turns without a value " + ", ".join(names[2:]) + " |\n|---|---|---|---|---|---|---|")
    for s in SIGNALS:
        md = [np.nanmedian(f(s, st, "band", False)) for st in ("carve", "skid", "wedge")]
        gap = md[1] - md[0]
        two = lambda a, b: max(auc(a, b), 1 - auc(a, b))
        A = [two(f(s, "carve", g, r), f(s, "skid", g, r)) for g, r in SENSORS]
        B = [two(f(s, "skid", g, r), f(s, "wedge", g, r)) for g, r in SENSORS[1:3]]
        d = [(np.nanmedian(sp(s, st, 12.0)) - np.nanmedian(sp(s, st, 7.0))) / gap for st in ("carve", "skid")]
        e = [(np.nanmedian(f(s, st, "band", True)) - m) / gap for st, m in zip(("carve", "skid"), md)]
        lost = [np.mean(~np.isfinite(np.r_[f(s, "carve", g, r), f(s, "skid", g, r)])) for g, r in SENSORS[2:]]
        j = lambda v, k: ", ".join(format(x, k) for x in v)
        print(f"| {s} | " + " / ".join(f"{x:.2f}" for x in md) + f" | {j(A, '.2f')} | {j(B, '.2f')} | {j(d, '+.2f')} | {j(e, '+.2f')} | {j(lost, '.0%')} |")


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
