"""Known motion in, truth out. A "day" is one skier doing the same thing up to three times with one mounting.

Sources: gs = real giant slalom of instructors A to C; edited = the same with one thing changed (b1-scenarios); sim = b1-skier-sim's skier on snow, core A;
drawn = smooth curves. Only gs and edited come from people. Truth is what the sensor model was given, so it is exact whatever the source."""
import copy
import os
import pathlib

import numpy as np

from ...analysis import metrics as M
from ...analysis.types import TurnSeg
from ...data import DATA
from ...frames import X, qrot
from ...motion import Motion

DATA = DATA / "derived"
GS = pathlib.Path(os.environ.get("GS_DIR", "out/gs" if pathlib.Path("out/gs").exists() else DATA / "gs"))
SIM = pathlib.Path(os.environ.get("SIM_DIR", "out/sim"))
CASES = ("healthy", "brake_on_purpose", "wedge", "stem", "flat_inside", "uneven_rhythm", "asymmetry")
SCORED = ("turn_duration_s", "rhythm_cv", "edge_travel_deg", "speed_mps", "boot_lag_s", "inside_ski_slope", "wedge_deg", "lr_edge_diff_deg", "edge_build_frac")
NOT_IN_WEDGE = ("boot_lag_s", "inside_ski_slope", "edge_travel_deg")  # the pipeline withholds these in wedge turns on purpose
NEEDS_FLAT = ("wedge_deg", "lr_edge_diff_deg")


def days(drawn=4, edited=6, gs=4, sim=2, cases=CASES):
    """(source, case, skier) list. healthy gets twice as many skiers, because the null test lives on it."""
    out = [("gs", s, k) for k in range(gs) for s in "ABC"]
    out += [("sim", c, s) for s in range(sim) for c in ("carve", "skid", "brake")]
    for src, n in (("edited", edited), ("drawn", drawn)):
        out += [(src, c, s) for c in cases for s in range(n * (2 if c == "healthy" else 1))]
    return out


def motions(day):
    src, case, skier = day
    if src == "gs":
        return [Motion.load(GS / f"{n}.motion.npz") for n in {"A": ("A1", "A2", "A3"), "B": ("B1", "B2"), "C": ("C1",)}[case]]
    if src == "sim":
        files = [SIM / f"{case}-{skier}-{r}.motion.npz" for r in range(3)]
        return [Motion.load(f) for f in files if f.exists()]
    from ...data import gs
    from ...sim import scenarios
    gs.OUT = GS
    return [scenarios.make(src, case, (0.5, 1.0)[skier % 2], seed=skier, run=r) for r in range(3)]


def _on(m, x):
    grid = np.arange(m.t[0], m.t[-1], M.DT)
    return grid, {s: M.on_grid(m.t, x[:, i], np.zeros(len(m.t), int), grid) for i, s in enumerate(("left", "right"))}


def inner(m):
    """Whole turns between other turns: the first and last are left out, because run-in and stop have no agreed start and end."""
    return [t for t in m.turns[1:-1] if not (t.get("entry") or t.get("exit"))]


def _middle(t, y, a, b):
    """When y passes the middle between its two extremes in a..b."""
    i = np.flatnonzero((t >= a) & (t <= b))
    p, q = sorted((i[np.argmax(y[i])], i[np.argmin(y[i])]))
    if q - p < 3:
        return np.nan
    x = (y[p:q + 1] - (y[p] + y[q]) / 2) * np.sign(y[q] - y[p])
    k = int(np.argmax(x >= 0))
    return t[p + k - 1] - x[k - 1] / (x[k] - x[k - 1]) * (t[1] - t[0]) if k else np.nan


def retimed(m):
    """The same motion with its turns cut where SPEC.md says a switch is: the middle between the two tilts of each boot, mean of both boots, from the TRUE edge.
    The labels of the sources mean slightly different moments (edge change, turn of the path), and Red's true asymmetry moves the middle without moving any label."""
    if len(m.turns) < 2:
        return m
    grid, tilt = _on(m, np.degrees(m.edge))
    cut = [m.turns[0]["t0"]]
    for a, b in zip(m.turns[:-1], m.turns[1:]):
        x = np.mean([_middle(grid, y, a["t0"], b["t1"]) for y in tilt.values()]) if abs(b["t0"] - a["t1"]) < 1e-6 else np.nan
        cut.append(float(x) if np.isfinite(x) and cut[-1] + 0.3 < x < b["t1"] - 0.1 else b["t0"])
    out = copy.copy(m)
    out.turns = [dict(t, t0=c, t1=cut[k + 1] if k + 1 < len(cut) and abs(m.turns[k + 1]["t0"] - t["t1"]) < 1e-6 else t["t1"]) for k, (t, c) in enumerate(zip(m.turns, cut))]
    return out


def truth(m):
    """(turns, run values) by the pipeline's own definitions, but from the true edge, heading and speed. Call it with a retimed() motion."""
    grid, tilt = _on(m, np.degrees(m.edge))
    ax = qrot(m.q, np.broadcast_to(X, m.p.shape))
    head = _on(m, np.unwrap(np.arctan2(ax[..., 1], ax[..., 0]), axis=0))[1]
    keep = {id(t) for t in inner(m)}
    segs = [TurnSeg(t["t0"], t["t1"], t["dir"], 1.0, excluded="" if id(t) in keep else "entry") for t in m.turns]
    g = np.full((int(m.t[-1] - m.t[0]) + 1, 9), np.nan)
    g[:, 0] = m.t[0] + np.arange(len(g))
    g[:, 4] = np.interp(g[:, 0], m.t, np.linalg.norm(m.v.mean(1), axis=-1))
    turns = M.turn_metrics(segs, tilt, head, grid, M.Track(g, np.empty((0, 3)), m.t[0], m.t[-1]))
    run = M.run_metrics(turns)
    if not m.meta.get("flat_reference"):  # nobody could know these without one, so no turn is eligible
        for q in (run, *(t.metrics for t in turns)):
            for n in NEEDS_FLAT:
                q[n] = M.no(M.NO_FLAT)
    return turns, run


def style(m):
    """What most turns of the run were, as measured on the motion. carve, mixed, skid or wedge."""
    s = [t["style"] for t in inner(m) or m.turns]
    return max(sorted(set(s)), key=s.count) if s else "none"


def judged_span(m):
    """Where a turn that is not in the list may be called false. Measured runs hold real turns at start and stop that nobody marked."""
    if m.meta.get("source") == "drawn":
        return -np.inf, np.inf
    return m.turns[0]["t0"], m.turns[-1]["t1"]
