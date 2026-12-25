"""Real recordings without skid labels. A ski cannot be turned OUT of its turn for a whole turn, so slip below zero can only be error: the share of negative
turns and the agreement between the two boots measure the noise of the method on real skiing.   uv run python tests/skid/real.py"""
import json
import sys

import numpy as np

from edgehold.analysis.attitude import attitude
from edgehold.analysis.filters import lowpass
from edgehold.analysis.skid import skid
from edgehold.analysis.types import ClockFit, TurnSeg
from edgehold.data import DATA as FOLDER
from edgehold.recording import ImuStream, Recording, read_skr, stream_head

DATA = f"{FOLDER}/"


def hrasko():
    """Development session only (BEZ IZOLACIE): a sensor on each ski, 9 runs. No licence: local use. Yields (run, Recording) with the ski streams called cuff."""
    D = DATA + "hrasko/prep/"
    runs = np.loadtxt(D + "run_intervals.csv", delimiter=",", skiprows=1)
    gps = np.genfromtxt(D + "gps.csv", delimiter=",", skip_header=1)
    raw = {}
    for s in ("JOR", "YQR"):
        A = np.loadtxt(f"{D}{s}-Acc.csv", delimiter=";", skiprows=1)
        W = np.loadtxt(f"{D}{s}-Gyro.csv", delimiter=";", skiprows=1)
        n = min(len(A) // 2, len(W))
        raw[s] = (W[:n, 0], (A[:2 * n:2, 1:] + A[1:2 * n:2, 1:]) / 2 / 2048 * 9.80665, W[:n, 1:] * np.radians(1000 / 32767))
    for r in runs:
        st = []
        for i, (side, s) in enumerate((("left", "JOR"), ("right", "YQR"))):
            t, a, w = raw[s]
            k = (t > r[3] - 25) & (t < r[4] + 3)
            m = k.sum()
            st.append(ImuStream(stream_head(i, side, 100.0), t[k], t[k], a[k], w[k], np.arange(m), np.ones(m, int), np.zeros(m, int), np.zeros(m, bool), np.full(m, np.nan), np.empty((0, 3))))
        k = np.flatnonzero((gps[:, 0] > r[3]) & (gps[:, 0] < r[4]))[::200]
        g = np.full((len(k), 9), np.nan)
        g[:, 0], g[:, 4] = gps[k, 0], gps[k, 6]
        yield f"hrasko{int(r[0])}", Recording(dict(streams=[x.head for x in st]), st, g, np.empty((0, 3))), (r[3], r[4])


def leg():
    r = read_skr(DATA + "derived/leg/run1.skr")
    for s in r.streams:
        s.head["place"] = "cuff"
    lab = json.load(open(DATA + "derived/leg/run1.labels.json"))["turns"]
    return "leg1", r, lab


def simple_clocks(rec):
    out = []
    for s in rec.streams:
        for e in np.unique(s.epoch):
            p = s.host_pairs[s.host_pairs[:, 0] == e] if len(s.host_pairs) else np.empty((0, 3))
            out.append(ClockFit(s.side, int(e), float(np.min(p[:, 2] - p[:, 1])) if len(p) else 0.0, 1.0, 0.05))
    return out


def tilt_turns(att, lo=-1e9, hi=1e9):
    """Turns from the zero crossings of the mean tilt of both boots."""
    a, b = att["left"], att["right"]
    t = np.arange(max(a.t[0], b.t[0], lo), min(a.t[-1], b.t[-1], hi), 0.02)
    x = np.nanmean([np.interp(t, q.t, q.tilt) for q in (a, b)], 0)
    ok = np.isfinite(x)
    x = lowpass(np.where(ok, x, 0), 50, 1.5)
    z = np.flatnonzero(np.sign(x[1:]) != np.sign(x[:-1]))
    out = []
    for i, j in zip(z[:-1], z[1:]):
        pk = x[i + 1:j + 1][np.abs(x[i + 1:j + 1]).argmax()]
        if 0.6 < t[j] - t[i] < 6 and abs(pk) > np.radians(12) and ok[i:j].all():
            out.append(TurnSeg(t[i], t[j], "right" if pk > 0 else "left", 1.0))
    return out


def show(name, res):
    g = [r.signals for r in res if np.isfinite(r.signals.get("slip_outside_deg", np.nan)) and np.isfinite(r.signals.get("slip_inside_deg", np.nan))]
    if not g:
        return print(name, "nothing", [r.reason for r in res][:3])
    v = {k: np.array([x.get(k, np.nan) for x in g]) for k in ("slip_deg", "slip_sd_deg", "slip_outside_deg", "slip_inside_deg", "toe_in_deg", "toe_in_sd_deg", "misfit_outside", "speed_mps", "heading_change_deg")}
    d = v["slip_outside_deg"] - v["slip_inside_deg"]
    q = lambda x: "/".join(f"{y:.1f}" for y in np.nanpercentile(x, [10, 50, 90]))
    print(f"{name:9s} n {len(g):3d} slip {q(v['slip_deg'])} below 0: {np.mean(v['slip_deg'] < 0):.0%}, below -3: {np.mean(v['slip_deg'] < -3):.0%} claimed sd {np.median(v['slip_sd_deg']):.1f}"
          f" | outside-inside {np.median(d):+.1f} sd {d.std():.1f} r {np.corrcoef(v['slip_outside_deg'], v['slip_inside_deg'])[0, 1]:.2f} | toe {q(v['toe_in_deg'])} sd {np.nanmedian(v['toe_in_sd_deg']):.1f}"
          f" | misfit {np.median(v['misfit_outside']):.2f} V {np.median(v['speed_mps']):.1f} dpsi {np.median(v['heading_change_deg']):.0f}", {c: sum(r.cls == c for r in res) for c in ("carved", "mixed", "skidded", "wedge", "unknown")}, flush=True)


def main():
    allr = []
    for name, rec, (lo, hi) in hrasko():
        c = simple_clocks(rec)
        a = attitude(rec, c)
        T = tilt_turns(a, lo, hi)
        r = skid(rec, c, a, T)
        show(name, r)
        allr += r
    show("hrasko all", allr)
    name, rec, lab = leg()
    c = simple_clocks(rec)
    a = attitude(rec, c)
    T = [TurnSeg(x["t"], y["t"], x["dir"], 1.0) for x, y in zip(lab[:-1], lab[1:]) if y["t"] - x["t"] < 6 and x["dir"] != y["dir"]]
    show(name + " labels", skid(rec, c, a, T))
    show(name + " tilt", skid(rec, c, a, tilt_turns(a)))


if __name__ == "__main__":
    sys.exit(main())
