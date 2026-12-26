"""Rung 4b: does a simulated skier lose energy like real giant slalom skiers, and in the right part of the turn?

One function, `score`, does the sums for real runs, simulated runs and dumb models. All of it comes from the path of the centre of mass and of the ankles:

    loss coefficient = energy lost / integral of m |a - g| ds        e = v^2/2 + g z of the centre of mass, s = path of the midpoint of the ankles
    snow loss        = the same with the work of the air taken off   air = 1/2 rho CdA v^3, CdA 0.31 m^2, rho 1.13 kg/m^3
    quarters         = quarters of the time between two changes of the sign of the sideways acceleration

What a simulated skier hands in: a list of Motion pieces for one real run, each with com, snow_force, cut_W, pack_W, glide_W and
    meta["mass_kg"], meta["t_real0"]    time of the real run (clock of derived/gs/RUN.motion.npz) at which this piece's t = 0 lies
    meta["helper_W"]                    one number per sample: power of any force or torque that is not gravity, air or snow, or the word "none"
    meta["fell_at"]                     time of the fall on the piece's own clock, or leave it out
    meta["saturated_share"]             share of steps with a joint at its limit, or leave it out
    meta["pose_misfit_deg"]             dict with trunk_twist, trunk_twist95, trunk_tilt, heading, edge: distance from the suit, printed beside the result
edgehold.sim.fullbody.pieces(run, snow="race", core="a") must return that list; it is also called with the cases of SWEEP.
Two targets, and the worse error counts (26 December 2026). The mass centre in the files is that of the body WITHOUT skis and boots, although the paper adds them to the feet; the simulated skier's mass
centre includes its own. `with_gear` puts them back. Until that date rows were scored against the files as they are; both errors are printed, so no row got easier.
Pieces need not cover the whole run, but every turn of the run that no piece finishes counts as not finished.

    python -m edgehold.validate.rungs.r4b_skiing targets     real numbers and dumb models for skiers A to C
    python -m edgehold.validate.rungs.r4b_skiing seen        skiers D and E, seen data since their one locked scoring: detail page only, no rows
    python -m edgehold.validate.rungs.r4b_skiing plot        loss by quarter, to validation/results/r4b.loss_by_quarter.png
"""
from __future__ import annotations

import dataclasses
import functools
import importlib.util
import multiprocessing as mp
import pickle
import sys

import numba
import numpy as np

from ...data import gs
from ...frames import G, Z
from ...motion import Motion
from ..api import RECORD, ROOT, SCRATCH, LockedError, Result, git_state, unlocked

IDS = ("r4b.loss_total", "r4b.loss_early", "r4b.loss_late", "r4b.loss_contrast", "r4b.helper_work", "r4b.completed", "r4b.cut_share", "r4b.peak_load", "r4b.force_tilt")
CDA, RHO, MU = 0.31, 1.13, 0.054
CDA_BAND = (0.2, 0.31, 0.5)
TURN_S = (1.2, 2.8)  # s: real turns that are scored
LOCKED_RUNS = ("D1", "E1", "E2", "E3")  # D2 and D3 have no usable right leg (CRITERIA.md section 2, rung 4)
MU_BAND = (0.023, 0.054)  # range measured on snow, printed beside the result; scoring stays at MU
SKI_KG_M, SKI_M, BOOT_SHARE = 2.18, 1.85, 0.029  # the paper's rules: kg per metre of ski, boot mass over body mass. The length of the skis is not given: ASSUMED
EDGE_S = 0.3  # s: next to the ends of a piece the low-pass filter bends force and path differently, so the force check leaves that out
FORCE_GAP = 0.05  # g: larger unexplained force on the body means helper work was not declared


# ---------------------------------------------------------------- one book for everybody

def book(m, cda=CDA, rho=RHO):
    """Running totals along a Motion, per kg of skier. Signals that were not low-passed at 2.04 Hz before are low-passed here, so every signal sees the filter once."""
    if m.com is None:
        raise ValueError("the loss rungs need Motion.com")
    fs = 1 / (m.t[1] - m.t[0])
    lp = lambda x, done: x if done == gs.FC_TRACK else gs.lowpass(x, gs.FC_TRACK, fs)
    com, v, a = gs.derivatives(lp(m.com, m.meta.get("com_lowpass_hz")), fs)
    feet, vf, af = gs.derivatives(lp(m.p.mean(1), m.meta.get("track_lowpass_hz")), fs)
    n = gs.unit(m.n.mean(1))
    f = a + G * Z
    speed, vfeet, load = (np.linalg.norm(x, axis=1) for x in (v, vf, f))
    side = gs.unit(np.cross(n, vf))
    run = lambda x: np.concatenate([[0], np.cumsum((x[1:] + x[:-1]) / 2)]) / fs
    air = 0.5 * rho * cda / m.meta["mass_kg"] * speed ** 3
    out = dict(t=m.t, fs=fs, energy=0.5 * speed ** 2 + G * com[:, 2], air=run(air), work=run(load * vfeet), load=load / G, speed=speed,
               tilt=np.degrees(np.arctan2(np.abs((f * side).sum(1)), (f * n).sum(1))), side_acc=(af * side).sum(1), feet=feet,
               at_ski=run(-(f * vf).sum(1) - air * (v * vf).sum(1) / np.maximum(speed, 1e-6) ** 2), f=f, v=v)
    kg = m.meta["mass_kg"]
    for k in ("cut_W", "pack_W", "glide_W"):
        x = getattr(m, k)
        out[k] = None if x is None else run(x.sum(1) / kg)
    h = m.meta.get("helper_W")
    out["helper"] = np.zeros(len(m.t)) if isinstance(h, str) and h == "none" else None if h is None else run(np.abs(np.asarray(h, float)) / kg)
    if m.snow_force is not None:  # Newton's law for the whole skier: whatever is left over pushed from outside without being declared
        drag = -0.5 * rho * cda * speed[:, None] * v
        out["gap"] = np.linalg.norm(f - (gs.lowpass(m.snow_force.sum(1), gs.FC_TRACK, fs) + drag) / kg, axis=1) / G
    return out


def per_turn(b, windows):
    """One row per window (t0, t1); None stays None. Quarters are quarters of time."""
    out = []
    for w in windows:
        if w is None:
            out.append(None)
            continue
        e = np.linspace(w[0], w[1], 5)
        at = lambda k: np.interp(e, b["t"], b[k])
        d = lambda k: np.diff(at(k))
        s = (b["t"] >= w[0]) & (b["t"] <= w[1])
        r = dict(lost=-d("energy"), air=d("air"), work=d("work"), at_ski=d("at_ski"), peak_load=b["load"][s].max(), peak_tilt=b["tilt"][s].max(), seconds=w[1] - w[0], speed=b["speed"][s].mean())
        r |= {k: None if b[k] is None else d(k) for k in ("cut_W", "pack_W", "glide_W", "helper")}
        inner = s & (b["t"] >= b["t"][0] + EDGE_S) & (b["t"] <= b["t"][-1] - EDGE_S)
        r["gap"] = float(np.sqrt((b["gap"][inner] ** 2).mean())) if "gap" in b and inner.any() else None
        out.append(r)
    return out


def summary(rows):
    """Coefficients over a list of turns: sums over sums, so that no turn is divided by a small number."""
    rows = [r for r in rows if r is not None]
    if not rows:
        return None
    S = lambda k: None if any(r[k] is None for r in rows) else np.sum([r[k] for r in rows], 0)
    lost, air, work = S("lost"), S("air"), S("work")
    q = (lost - air) / work
    booked = [S(k) for k in ("cut_W", "pack_W", "glide_W")]
    known = all(x is not None for x in booked)
    gap = [r["gap"] for r in rows if r["gap"] is not None]
    return dict(turns=len(rows), total=float(lost.sum() / work.sum()), snow=float((lost - air).sum() / work.sum()), quarters=q, early=float(q[:2].mean()), late=float(q[3]),
                contrast=float(q[:2].mean() - q[3]), at_ski=S("at_ski") / work, helper=None if S("helper") is None else float(S("helper").sum() / work.sum()),
                peak_load=float(np.median([r["peak_load"] for r in rows])), peak_tilt=float(np.median([r["peak_tilt"] for r in rows])),
                seconds=float(np.median([r["seconds"] for r in rows])), speed=float(np.mean([r["speed"] for r in rows])),
                booked={k: x / work for k, x in zip(("cut", "pack", "glide"), booked)} if known else None,
                cut_share=float(booked[0].sum() / sum(x.sum() for x in booked)) if known else None, gap=max(gap) if gap else None)


def with_gear(m, kg=None):
    """A real run with the mass of skis and boots at the ankles. In the files the mass centre is 1 to 2 cm from that of the bare body of de Leva 1996 and 10 to 12 cm from where the gear would put it."""
    M = m.meta["mass_kg"]
    kg = 2 * SKI_KG_M * SKI_M + 2 * BOOT_SHARE * M if kg is None else kg
    return dataclasses.replace(m, com=(M * m.com + kg * m.p.mean(1)) / (M + kg), meta=m.meta | dict(mass_kg=M + kg, gear_kg=kg))


TARGETS = {"as in the files": lambda m: m, "gear added": with_gear}


def worse(a, b):
    """Of two sets of headline numbers the one further from passing, row by row. None stays None."""
    from ..api import CRITERIA
    return {i: None if a[i] is None or b[i] is None else (max if CRITERIA[i]["op"] == "<=" else min)(a[i], b[i]) for i in a}


# ---------------------------------------------------------------- which turns

def real_windows(m):
    """Scored turns of a real run: (t0, t1, direction)."""
    return [(t["t0"], t["t1"], t["dir"]) for t in m.turns if TURN_S[0] < t["t1"] - t["t0"] < TURN_S[1]]


def match(piece, b, real):
    """Window of the piece for each real turn, or None. A turn is finished if the skier is still up and made a turn to the same side
    whose start and end both lie within half a turn time of the real ones. The start of a piece counts as a change of turn unless one follows within 0.4 s.
    Let a piece run on for half a second after its last turn, or that turn has no end."""
    t0, end = piece.meta["t_real0"], min(piece.meta.get("fell_at") or np.inf, b["t"][-1])
    cut = [b["t"][i] for i in gs.switches(b["side_acc"], b["fs"])]
    if not cut or cut[0] > 0.4:
        cut = [b["t"][0], *cut]
    turns = []
    for p, q in zip(cut[:-1], cut[1:]):
        s = (b["t"] >= p) & (b["t"] <= q)
        if q <= end and s.sum() > 2:
            turns.append((p, q, "left" if b["side_acc"][s].mean() > 0 else "right"))
    out = []
    for p, q, d in real:
        tol = (q - p) / 2
        ok = [(abs(x + t0 - p) + abs(y + t0 - q), (x, y)) for x, y, e in turns if e == d and abs(x + t0 - p) < tol and abs(y + t0 - q) < tol]
        out.append(min(ok)[1] if ok else None)
    return out


def score(run, pieces=None, windows=None, cda=CDA, real=None):
    """Real run against its simulated pieces, turn by turn. windows: known windows of a single piece, for models that stay on the real path.
    Returns dict(real=rows of all scored turns, sim=rows, None where not finished)."""
    m = real or gs.load_run(run)
    W = real_windows(m)
    out = dict(run=run, real=per_turn(book(m, cda), [w[:2] for w in W]))
    if pieces is not None:
        sim = [None] * len(W)
        for p in pieces:
            b = book(p, cda)
            for i, r in enumerate(per_turn(b, windows if windows is not None else match(p, b, W))):
                sim[i] = sim[i] or r
        out["sim"] = sim
    return out


def compare(scores):
    """Per skier: simulated and real summary over the SAME turns, and the share finished. A skier's runs are pooled."""
    out = {}
    for k in dict.fromkeys(s["run"][0] for s in scores):
        pairs = [(a, b) for s in scores if s["run"][0] == k for a, b in zip(s["real"], s["sim"])]
        done = [(a, b) for a, b in pairs if b is not None]
        out[k] = dict(completed=len(done) / len(pairs), real=summary([a for a, _ in done]), sim=summary([b for _, b in done]))
    return out


def headline(cmp):
    """The numbers of CRITERIA.md, worst skier."""
    done = [c for c in cmp.values() if c["sim"]]
    gap = lambda k: max(abs(c["sim"][k] - c["real"][k]) for c in done)
    if len(done) < len(cmp):
        return {i: None for i in IDS} | {"r4b.completed": 0.0}
    helper = [c["sim"]["helper"] for c in done]
    share = [c["sim"]["cut_share"] for c in done]
    return {"r4b.loss_total": gap("total"), "r4b.loss_early": gap("early"), "r4b.loss_late": gap("late"), "r4b.loss_contrast": min(c["sim"]["contrast"] for c in done),
            "r4b.helper_work": None if None in helper else max(helper), "r4b.completed": min(c["completed"] for c in done),
            "r4b.cut_share": None if None in share else min(share), "r4b.peak_load": gap("peak_load"), "r4b.force_tilt": gap("peak_tilt")}


# ---------------------------------------------------------------- dumb models

@numba.njit(cache=True)
def _slide(K, T, ratio, v2, mu, drag, ds=0.05):
    """Square of the speed along a path with curvature vectors K and tangents T, in steps of ds."""
    out = np.empty(len(T))
    out[0] = v2
    acc = 0.0
    for i in range(len(T) - 1):
        F = np.sqrt((v2 * K[i, 0] + acc * T[i, 0]) ** 2 + (v2 * K[i, 1] + acc * T[i, 1]) ** 2 + (v2 * K[i, 2] + acc * T[i, 2] + G) ** 2)
        acc = -G * T[i, 2] - mu * F * ratio[i] - drag * v2
        v2 = max(v2 + 2 * acc * ds, 1.0)
        out[i + 1] = v2
    return out


def on_real_path(run, mu, cda=CDA, start_factor=1.0, real=None):
    """A point mass that slides along the real path of the centre of mass with friction mu |a - g|, plus air. Returns (Motion, windows of the real turns)."""
    m = real or gs.load_run(run)
    i0, i1 = (int(round(x / (m.t[1] - m.t[0]))) for x in m.meta["skiing"])
    c, f = m.com[i0:i1 + 1], m.p.mean(1)[i0:i1 + 1]
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))])
    sf = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(f, axis=0), axis=1))])
    g = np.arange(0, s[-1], 0.05)
    from scipy.interpolate import make_interp_spline
    spline = make_interp_spline(s, c, k=5)
    T, K = spline.derivative(1)(g), spline.derivative(2)(g)
    ratio = np.gradient(np.interp(g, s, sf), g)
    drag = 0.5 * RHO * cda / m.meta["mass_kg"]
    v2 = _slide(K, T, ratio, (start_factor * np.linalg.norm(c[1] - c[0]) / (m.t[1] - m.t[0])) ** 2, mu, drag)
    t = np.concatenate([[0], np.cumsum(0.05 / np.sqrt((v2[1:] + v2[:-1]) / 2))])
    tt = np.arange(0, t[-1], 1 / gs.FS)
    at = make_interp_spline(t, g, k=3)(tt)
    com = spline(at)
    feet = make_interp_spline(s, f, k=5)(at)
    n = np.stack([np.interp(at, s, m.n[i0:i1 + 1, 0, j]) for j in range(3)], -1)
    two = lambda x: np.stack([x, x], 1)
    o = np.zeros((len(tt), 2, 3))
    d = Motion(tt, two(feet), two(np.broadcast_to([1.0, 0, 0, 0], (len(tt), 4))), o, o, o, o, two(n), com=com,
               meta=dict(kind="analytic", source=f"point mass on the path of {run}, friction {mu:.4f}", mass_kg=m.meta["mass_kg"], t_real0=m.meta["skiing"][0], helper_W="none",
                         com_lowpass_hz=gs.FC_TRACK, track_lowpass_hz=gs.FC_TRACK))
    when = lambda x: float(np.interp(np.interp(x - m.t[i0], np.arange(len(s)) / gs.FS, s), g, t))
    return d, [(when(a), when(b)) for a, b, _ in real_windows(m)]


def dumb(runs, mu, target=TARGETS["as in the files"]):
    out = []
    for r in runs:
        m = target(gs.load_run(r))
        d, w = on_real_path(r, mu, real=m)
        out.append(score(r, [d], windows=w, real=m))
    return out


@functools.lru_cache(maxsize=1)
def tuned_friction():
    """Friction of the point mass that gives skiers A to C their mean total loss. Never fitted on D or E."""
    miss = lambda mu: np.mean([c["sim"]["total"] - c["real"]["total"] for c in compare(dumb(gs.DEV, mu)).values()])
    a, b = 0.10, 0.20
    fa, fb = miss(a), miss(b)
    for _ in range(4):
        c = a - fa * (b - a) / (fb - fa)
        a, fa, b, fb = b, fb, c, miss(c)
    return float(b)


def baselines(runs):
    return {n: worse(*(headline(compare(dumb(runs, mu, f))) for f in TARGETS.values())) for n, mu in (("glide friction only", MU), ("point mass, tuned friction", tuned_friction()))}


def friction_range(cmp, runs):
    """Rows for the friction band: errors of pure gliding, and of the simulated skier if its booked glide loss were smaller and all else the same."""
    out = ["| friction | who | total | first half | last quarter | contrast |", "|---|---|---|---|---|---|"]
    show = lambda h: " | ".join("-" if h[i] is None else f"{h[i]:.3f}" for i in IDS[:4])
    for mu in MU_BAND:
        out.append(f"| {mu} | glide friction only | {show(headline(compare(dumb(runs, mu))))} |")
        new = {}
        for k, c in cmp.items():
            u = c["sim"]
            if not u or not u["booked"]:
                break
            less = u["booked"]["glide"] * (1 - mu / MU)
            q = u["quarters"] - less
            new[k] = c | dict(sim=u | dict(total=u["total"] - float(less.mean()), quarters=q, early=float(q[:2].mean()), late=float(q[3]), contrast=float(q[:2].mean() - q[3])))
        else:
            out.append(f"| {mu} | simulated skier{'' if mu == MU else ', same motion, less glide loss (estimate)'} | {show(headline(new))} |")
    return out


# ---------------------------------------------------------------- rung

def simulated(run, snow="race", core="a"):
    """Pieces of the simulated skier for one real run, from b1-skier-tracking."""
    from ...sim.fullbody import pieces
    return pieces(run, snow=snow, core=core)


HEAD = ("race", "a")  # snow and core of the headline, fixed before D and E were opened
SWEEP = (("recreational", "a"), ("race_052", "a"), ("race_twin", "a"), ("race", "own"))
WORKERS = 4
label = lambda c: f"{c[0]}, core {c[1]}" if c[1] != "own" else f"{c[0]}, simple edge law"


def _job(job):
    """One run on one snow and core. Kept on disk under the commit, so that an interrupted scoring goes on instead of starting again."""
    state = git_state()
    keep = None if state.endswith("dirty") or simulated.__module__ != __name__ else SCRATCH / "r4b.sims" / f"{state}.{'.'.join(job)}.pkl"
    try:
        if keep and keep.exists():
            return pickle.loads(keep.read_bytes())
        out = simulated(*job), ""
        if keep:
            keep.parent.mkdir(parents=True, exist_ok=True)
            tmp = keep.with_suffix(".tmp")
            tmp.write_bytes(pickle.dumps(out))
            tmp.rename(keep)
        return out
    except LockedError:
        raise
    except Exception as e:  # a crashed run has finished no turns; it must not take the other runs of the one locked scoring with it
        return [], f"{job[0]} on {label(job[1:])} crashed: {type(e).__name__}: {e}"


def simulate_all(runs, cases):
    """({(snow, core): {run: pieces}}, messages). Forked workers keep the opened lock."""
    jobs = [(r, *c) for c in cases for r in runs]
    if simulated.__module__ == __name__ and WORKERS > 1:
        with mp.get_context("fork").Pool(WORKERS, maxtasksperchild=1) as pool:
            res = pool.map(_job, jobs, chunksize=1)
    else:
        res = [_job(j) for j in jobs]
    out = {c: {} for c in cases}
    for (r, *c), (p, _) in zip(jobs, res):
        out[tuple(c)][r] = p
    return out, [m for _, m in res if m]


def _row(name, u):
    return f"| {name} | {u['turns']} | {u['total']:.3f} | {u['snow']:.3f} | " + " | ".join(f"{q:.3f}" for q in u["quarters"]) + f" | {u['peak_load']:.2f} | {u['peak_tilt']:.0f} | {u['speed']:.1f} |"


def as_published(run):
    """The run with the suit's clock and north as they are in the files."""
    return gs.build(run, lag=0.0, yaw=0.0, mount=False)


def by_snow_clock(run):
    """The run with the suit read by a clock that has no force in it, gs.snow_clock."""
    return gs.build(run, lag="snow")


def fitted_to_run(run):
    """What the loader solves from the whole track of a run before the simulated skier sees the pose. These are fitted values, on locked skiers too."""
    m = gs.load_run(run).meta
    foot = lambda k: "/".join(f"{x:.0f}" for x in m["feet"][k]["mount_yaw_pitch_roll_deg"])
    return f"{run}: suit clock {m['pose_lag_ms']:.0f} ms, suit yaw {m['suit_yaw_deg']:.1f} deg, foot yaw/pitch/roll left {foot('left')}, right {foot('right')} deg" if "feet" in m else f"{run}: not given"


def real_bands(runs):
    """How far the real numbers themselves move: over all turns, by the file's own sync, by the mass of the gear and by the drag area."""
    cases = {"as scored, all turns": lambda r: score(r)}
    cases["sync and suit yaw as in the files"] = lambda r: score(r, real=as_published(r))
    cases["gear added at the ankles"] = lambda r: score(r, real=with_gear(gs.load_run(r)))
    cases["gear added, suit clock by smooth snow"] = lambda r: score(r, real=with_gear(by_snow_clock(r)))
    cases |= {f"drag area {c}": (lambda r, c=c: score(r, cda=c)) for c in CDA_BAND if c != CDA}
    out = ["| real skier | case | turns | total | snow | Q1 | Q2 | Q3 | Q4 | first half | last quarter |", "|" + "---|" * 11]
    for k in dict.fromkeys(r[0] for r in runs):
        for name, f in cases.items():
            u = summary([x for r in runs if r[0] == k for x in f(r)["real"]])
            out.append(f"| {k} | {name} | {u['turns']} | {u['total']:.3f} | {u['snow']:.3f} | " + " | ".join(f"{q:.3f}" for q in u["quarters"]) + f" | {u['early']:.3f} | {u['late']:.3f} |")
    return out


def detail(runs, pieces, sweep, title):
    """Markdown page with everything CRITERIA.md wants beside the result. pieces: run -> list of Motion; sweep: name -> the same."""
    head = "| who | turns | total | snow | Q1 | Q2 | Q3 | Q4 | peak load, g | peak tilt, deg | m/s |\n|---|---|---|---|---|---|---|---|---|---|---|"
    S = [score(r, pieces[r]) for r in runs]
    G2 = compare([score(r, pieces[r], real=with_gear(gs.load_run(r))) for r in runs])
    out = [f"# {title}", "", "Real and simulated over the same turns. Drag area 0.31 m2, snow preset `race`, core A. No snow number is fitted. The skier is given slope, mass, start state and the suit's boot and body attitude all along; the attitude carries the timing of the turns."]
    out += ["", "Fitted to each of these runs, from its whole satellite track: " + "; ".join(fitted_to_run(r) for r in runs) + ".", "", head]
    cmp = compare(S)
    for k, c in cmp.items():
        out += [_row(f"{k} real, as in the files", c["real"]), _row(f"{k} real, gear added", G2[k]["real"]), _row(f"{k} simulated", c["sim"])] if c["sim"] else [f"| {k} simulated | 0 | no turn finished |"]
    errors = headline(cmp), headline(G2)
    out += ["", "Errors, worst skier. The mass centre in the files leaves out skis and boots, the simulated one has them; the worse of the two counts:", "", "| real mass centre | total | first half | last quarter | contrast |", "|---|---|---|---|---|"]
    out += [f"| {n} | " + " | ".join("-" if h[i] is None else f"{h[i]:.3f}" for i in IDS[:4]) + " |" for n, h in zip((*TARGETS, "worse, counts"), (*errors, worse(*errors)))]
    out += ["", "Run by run, mass centre as in the files:", "", head]
    for s in S:
        done = [(a, b) for a, b in zip(s["real"], s["sim"]) if b is not None]
        out += [_row(f"{s['run']} real, {len(done)} of {len(s['real'])}", summary([a for a, _ in done])), _row(f"{s['run']} simulated", summary([b for _, b in done]))] if done else [f"| {s['run']} | no turn finished |"]
    out += ["", "| skier | turns finished | helper work | unexplained force, g | share cut | booked cut by quarter | compaction | glide |", "|---|---|---|---|---|---|---|---|"]
    for k, c in cmp.items():
        u = c["sim"]
        if u:
            bk = u["booked"] or dict(cut=[np.nan] * 4, pack=[np.nan] * 4, glide=[np.nan] * 4)
            num = lambda x: "-" if x is None else f"{x:.3f}"
            out.append(f"| {k} | {c['completed']:.2f} | {num(u['helper'])} | {num(u['gap'])} | {num(u['cut_share'])} | " + " | ".join(" ".join(f"{q:.3f}" for q in bk[n]) for n in ("cut", "pack", "glide")) + " |")
    sat = {r: [p.meta["saturated_share"] for p in pieces[r] if "saturated_share" in p.meta] for r in runs}
    out += ["", "Largest share of steps with a joint at its limit: " + (", ".join(f"{r} {max(x):.3f}" for r, x in sat.items() if x) or "not given") + "."]
    fit = {r: [p.meta["pose_misfit_deg"] for p in pieces[r] if "pose_misfit_deg" in p.meta] for r in runs}
    names = dict(trunk_twist="trunk twist, median", trunk_twist95="trunk twist, 95 %", trunk_tilt="trunk tilt, median", heading="boot heading, RMS", edge="boot edge, RMS")
    if any(fit.values()):
        out += ["", "How far the simulated body is from the suit, degrees, mean over the pieces of a run:", "", "| run | " + " | ".join(names.values()) + " |", "|---" * (1 + len(names)) + "|"]
        out += [f"| {r} | " + " | ".join(f"{np.mean([f[k] for f in x]):.0f}" for k in names) + " |" for r, x in fit.items() if x]
    else:
        out += ["", "Body against suit: NOT GIVEN, so nobody checked that the body moves like a human."]
    out += ["", "Pieces without a fall: " + ", ".join(f"{r} {sum('fell_at' not in p.meta for p in pieces[r])} of {len(pieces[r])}" for r in runs) + "."]
    out += ["", "How far the real numbers move with what is assumed or fitted. The limits on first half and last quarter are 0.05:", ""] + real_bands(runs)
    out += ["", f"Friction. Scoring uses {MU}; measured on snow: {MU_BAND[0]} to 0.139, field mean {MU}. Errors against the files as they are:", ""] + friction_range(cmp, runs)
    out += ["", "Other snows and the simple edge law, headline numbers, and how far they move the simulated total:", "", "| snow | total | early | late | contrast | finished | largest move of the total |", "|---|---|---|---|---|---|---|"]
    moves = {}
    for name, p in {label(HEAD): pieces, **sweep}.items():
        c = compare([score(r, p[r]) for r in runs])
        h = headline(c)
        both = [k for k in c if c[k]["sim"] and cmp[k]["sim"]]
        moves[name] = max(abs(c[k]["sim"]["total"] - cmp[k]["sim"]["total"]) for k in both) if both else np.nan
        out.append(f"| {name} | " + " | ".join("-" if h[i] is None else f"{h[i]:.3f}" for i in (*IDS[:4], IDS[5])) + f" | {moves[name]:.3f} |")
    return "\n".join(out) + "\n", cmp, moves, worse(*errors)


def _two(runs, pieces):
    """Total, first-half and last-quarter error against each target."""
    return [[headline(compare([score(r, pieces[r], real=f(gs.load_run(r))) for r in runs]))[i] for i in IDS[:3]] for f in TARGETS.values()]


def seen():
    """Skiers D and E with the simulated skier as it is now. Seen data: the lock was used on 25 December 2026. Writes a detail page and no rows."""
    for r in LOCKED_RUNS:
        gs.load_run(r, seen=True)  # before the workers fork
    sims, crashes = simulate_all(LOCKED_RUNS, (HEAD, *SWEEP))
    text, *_ = detail(LOCKED_RUNS, sims[HEAD], {label(c): sims[c] for c in SWEEP}, "r4b, skiers D and E, SEEN data, not a held-out score")
    out = SCRATCH / "r4b.detail.seen.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "".join(f"\n{c}\n" for c in crashes))
    print(text)


def run(ids):
    locked = unlocked("gs")
    held = [i for i in ids if i in IDS[:6]]
    runs = LOCKED_RUNS if locked else gs.DEV
    base = baselines(runs)
    have = importlib.util.find_spec("edgehold.sim.fullbody") is not None or simulated.__module__ != __name__
    val = dict.fromkeys(IDS)
    note = "no simulated skier in this checkout yet; dumb models are scored"
    per_run = [summary(score(r)["real"]) for r in runs]
    if have:
        sims, crashes = simulate_all(runs, (HEAD, *SWEEP))
        text, cmp, moves, val = detail(runs, sims[HEAD], {label(c): sims[c] for c in SWEEP}, f"r4b, skiers {'D and E, the one locked run' if locked else 'A to C, development'}")
        for d in [SCRATCH, RECORD][:1 + locked]:
            d.mkdir(parents=True, exist_ok=True)
            (d / f"r4b.detail.{'locked' if locked else 'dev'}.md").write_text(text + "".join(f"\n{c}\n" for c in crashes))
        note = "errors are the worse of two targets, real mass centre without and with skis and boots; " + "; ".join(f"{i[4:]} {a:.3f} / {b:.3f}" for i, a, b in zip(IDS[:3], *_two(runs, sims[HEAD]))) + "; " if all(c["sim"] for c in cmp.values()) else ""
        note += "; ".join(f"{k}: " + (f"{c['sim']['turns']} turns, total real {c['real']['total']:.3f} sim {c['sim']['total']:.3f}, snow by quarter real {np.round(c['real']['quarters'], 3).tolist()} sim {np.round(c['sim']['quarters'], 3).tolist()}"
                         if c["sim"] else "no turn finished") for k, c in cmp.items())
        twin = moves[label(SWEEP[2])]
        if twin < 0.01:
            note = f"the direction of the snow force is supported at most, its strength is untested (4 x H, 2 x S0 moves the total by {twin:.3f}); " + note
        gaps = [c["sim"]["gap"] for c in cmp.values() if c["sim"] and c["sim"]["gap"] is not None]
        if not gaps or max(gaps) > FORCE_GAP:
            val["r4b.helper_work"] = None
            note = (f"undeclared outside force of {max(gaps):.2f} g; " if gaps else "no snow force given, helper work cannot be checked; ") + note
        if crashes:
            note = "; ".join(crashes) + "; " + note
        if locked:
            note = "D has one usable run (n = 1); " + note
    ends = lambda k: f"{min(u[k] for u in per_run):.3f} to {max(u[k] for u in per_run):.3f}"
    spread_text = f"real runs, all turns: total {ends('total')}, early {ends('early')}, late {ends('late')}, contrast {ends('contrast')}"
    return [Result(i, val[i], data=", ".join(f"derived/gs {r}" for r in runs), split=("locked" if locked else "dev") if i in held else "none",
                   fitted=[f"friction of the point-mass baseline {tuned_friction():.4f}, on skiers A to C", *(fitted_to_run(r) + ", on its whole track" for r in runs)], baselines={k: b[i] for k, b in base.items() if b[i] is not None},
                   core="a" if have else "", spread=spread_text, blind_to="H and S0 (snow strength); beginners, soft snow, cross-slope tilt", note=note) for i in ids]


# ---------------------------------------------------------------- targets and picture

def spread(rows, n=1000, seed=0):
    """Bootstrap over turns: standard error of each number."""
    rng = np.random.default_rng(seed)
    s = [summary([rows[i] for i in rng.integers(0, len(rows), len(rows))]) for _ in range(n)]
    return {k: np.std([x[k] for x in s], axis=0) for k in ("total", "snow", "early", "late", "contrast", "quarters")}


def targets(runs=gs.DEV):
    """Printed table of the real numbers: per run, per skier with standard error, and for the drag-area band."""
    S = {r: score(r)["real"] for r in runs}
    line = lambda name, u: f"{name:12s} {u['turns']:3d} turns  total {u['total']:.3f}  snow {u['snow']:.3f}  quarters " + " ".join(f"{q:.3f}" for q in u["quarters"]) + \
        f"  early {u['early']:.3f}  late {u['late']:.3f}  contrast {u['contrast']:.3f}  load {u['peak_load']:.2f} g  tilt {u['peak_tilt']:.0f} deg  {u['seconds']:.2f} s  {u['speed']:.1f} m/s"
    for r in runs:
        print(line(r, summary(S[r])))
    for k in dict.fromkeys(r[0] for r in runs):
        rows = [x for r in runs if r[0] == k for x in S[r]]
        e = spread(rows)
        print(line("skier " + k, summary(rows)), "\n             standard error over turns: " + "  ".join(f"{n} {e[n]:.3f}" for n in ("total", "snow", "early", "late", "contrast")))
        for c in CDA_BAND:
            u = summary([x for r in runs if r[0] == k for x in score(r, cda=c)["real"]])
            print(f"             drag area {c:.2f}: snow {u['snow']:.3f}  early {u['early']:.3f}  late {u['late']:.3f}")
    print(f"friction of the tuned point mass {tuned_friction():.4f}")
    for n, h in baselines(runs).items():
        print(f"{n:28s} " + "  ".join(f"{i[4:]} {'-' if v is None else format(v, '.3f')}" for i, v in h.items()))


def plot(path=None, runs=gs.DEV, pieces=None):
    """Real skiers over all turns; the simulated skier over the turns it finished. pieces: run -> list of Motion, else simulated here."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ink, grey, grid = "#191919", "#666666", "#e7e7e7"
    lines = {"point mass, tuned friction": ("#eb6834", "s", dumb(runs, tuned_friction())), "glide friction only": ("#1baf7a", "^", dumb(runs, MU))}
    if pieces is None and importlib.util.find_spec("edgehold.sim.fullbody"):
        pieces = simulate_all(runs, (HEAD,))[0][HEAD]
    if pieces:
        lines = {"simulated skier, turns it finished": ("#257de0", "D", [score(r, pieces[r]) for r in runs])} | lines
    real = {r: score(r)["real"] for r in runs}
    who = list(dict.fromkeys(r[0] for r in runs))
    fig, ax = plt.subplots(1, len(who), figsize=(3.6 * len(who) + 0.6, 4.4), sharey=True, layout="constrained")
    x = np.arange(4)
    for a, k in zip(np.atleast_1d(ax), who):
        rows = [t for r in runs if r[0] == k for t in real[r]]
        q = summary(rows)["quarters"]
        a.errorbar(x, q, 1.96 * spread(rows)["quarters"], color=ink, lw=2.2, marker="o", ms=8, capsize=4, label="real skier, 95 % interval over turns", zorder=5)
        for i, y in enumerate(q):
            a.annotate(f"{y:.2f}", (i, y), (9, 7), textcoords="offset points", color=ink, fontsize=9)
        for name, (c, mk, sc) in lines.items():
            u = compare(sc)[k]
            if u["sim"]:
                a.plot(x, u["sim"]["quarters"], color=c, lw=2, marker=mk, ms=7, mec="white", label=name, zorder=4)
        a.set_title(f"Skier {k}, {len(rows)} turns", loc="left", color=ink, fontsize=11)
        a.set_xticks(x, ["1st\n(start)", "2nd", "3rd", "4th\n(end)"], color=grey)
        a.tick_params(length=0, labelcolor=grey)
        a.grid(axis="y", color=grid, lw=0.8)
        a.set_axisbelow(True)
        a.set_xlim(-0.3, 3.5)
        [s.set_visible(False) for s in a.spines.values()]
    first = np.atleast_1d(ax)[0]
    first.set_ylim(0, None)
    first.set_ylabel("snow loss coefficient", color=grey)
    fig.supxlabel("quarter of the turn", color=grey, fontsize=10)
    h, l = first.get_legend_handles_labels()
    order = sorted(range(len(l)), key=lambda i: not l[i].startswith("real"))
    fig.legend([h[i] for i in order], [l[i] for i in order], loc="outside upper left", ncols=4, frameon=False, labelcolor=grey, fontsize=9)
    path = path or ROOT / "validation/results/r4b.loss_by_quarter.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, facecolor="white")
    print(path)


if __name__ == "__main__":
    {"targets": targets, "plot": plot, "seen": seen}[sys.argv[1] if len(sys.argv) > 1 else "targets"]()
