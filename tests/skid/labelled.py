"""Real turns with an instructor's style label: the open half of the phone set (calf, 10 Hz, one leg). The recording is the unit.   uv run python tests/skid/labelled.py"""
import json
import pathlib
import sys
import warnings

import numpy as np

from edgehold.analysis.attitude import attitude
from edgehold.analysis.skid import CLASSES, run_level, skid
from edgehold.analysis.types import ClockFit, TurnSeg
from edgehold.data.manifest import load

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))
KIND = dict(carving="carve", skidded="skid", snowplow="wedge", quick="quick")


def recordings(sets=None):
    """(name, group, meta, recording, clocks, attitude, labelled turns). The calf stream is called the right cuff, so that the analysis takes it. That side is a guess."""
    for r in sets if sets is not None else load("phone"):
        s = r.recording.streams[0]
        s.head["side"], s.head["place"] = "right", "cuff"
        c = [ClockFit("right", int(e), 0.0, 1.0, 0.05) for e in np.unique(s.epoch)]
        L = r.labels["turns"]
        T = [TurnSeg(x["t"], x.get("t_end") or y["t"], x["dir"], 1.0) for x, y in zip(L, L[1:] + [dict(t=np.nan)])]
        T = [x for x in T if 0.4 < x.t1 - x.t0 < 9]
        yield r.name, KIND[r.meta["style"].split("_")[0]], r.meta, r.recording, c, attitude(r.recording, c), T


def slip_by_recording(sets=None, out=print):
    """The frozen score. Turns come from the boot tilt, not from the labels; only the style label is used, for scoring. Returns rows and a summary dict."""
    from real import tilt_turns
    rows = []
    for name, kind, meta, rec, c, a, _ in recordings(sets):
        A = a["right"]
        T = tilt_turns(dict(left=A, right=A)) if np.isfinite(A.tilt).any() else []
        q = run_level(skid(rec, c, a, T))
        rows.append(dict(name=name, kind=kind, skier=meta["skier"], cls=q.cls, confidence=q.confidence, slip=q.signals.get("slip_deg", np.nan), sd=q.signals.get("slip_sd_deg", np.nan), turns=len(T)))
        out(json.dumps(rows[-1]))
    f = lambda k: [x["slip"] for x in rows if x["kind"] == k]
    n = lambda k, c: sum(x["kind"] == k and x["cls"] == c for x in rows)
    s = dict(auc=auc(f("carve"), f("skid")), carve_median=float(np.nanmedian(f("carve") or [np.nan])), skid_median=float(np.nanmedian(f("skid") or [np.nan])),
             carve=dict(n=len(f("carve")), **{c: n("carve", c) for c in CLASSES}), skid=dict(n=len(f("skid")), **{c: n("skid", c) for c in CLASSES}),
             wedge=dict(n=len(f("wedge")), **{c: n("wedge", c) for c in CLASSES}), swapped=n("carve", "skidded") + n("skid", "carved"))
    out(json.dumps(s))
    return rows, s


def auc(a, b):
    a, b = np.asarray(a)[np.isfinite(a)], np.asarray(b)[np.isfinite(b)]
    return float(np.mean(a[:, None] < b) + 0.5 * np.mean(a[:, None] == b)) if len(a) and len(b) else np.nan


def main():
    rows = []
    for name, kind, meta, rec, c, a, T in recordings():
        R = skid(rec, c, a, T)
        g = lambda k: np.array([r.signals.get(k, np.nan) for r in R], float)
        s = g("slip_deg")
        rows.append(dict(name=name, kind=kind, style=meta["style"], skier=meta["skier"], n=int(np.isfinite(s).sum()), slip=float(np.nanmedian(s)), spread=float(np.nanstd(s)),
                         sd=float(np.nanmedian(g("slip_sd_deg"))), v=float(np.nanmedian(g("speed_mps"))), dpsi=float(np.nanmedian(g("heading_change_deg"))),
                         chi=float(np.nanmedian(g("misfit_outside"))), left=float(np.nanmedian(s[[t.dir == "left" for t in T]])), right=float(np.nanmedian(s[[t.dir == "right" for t in T]])),
                         cls=[r.cls for r in R]))
        x = rows[-1]
        print(f"{x['kind']:6s} {x['style']:14s} skier {x['skier']:>2} n{x['n']:3d} slip {x['slip']:6.1f} (L {x['left']:6.1f} R {x['right']:6.1f}) turn sd {x['spread']:5.1f} claimed {x['sd']:4.1f}"
              f" V {x['v']:5.1f} dpsi {x['dpsi']:4.0f} chi {x['chi']:.2f}  {name}", flush=True)
    pathlib.Path("out/skid").mkdir(parents=True, exist_ok=True)
    json.dump(rows, open("out/skid/labelled.json", "w"))
    f = lambda k, q="slip": [x[q] for x in rows if x["kind"] == k]
    for k in ("carve", "quick", "skid", "wedge"):
        print(f"{k:6s} {len(f(k)):2d} recordings, slip median {np.nanmedian(f(k)):.1f}, middle half {np.nanpercentile(f(k), 25):.1f} to {np.nanpercentile(f(k), 75):.1f}, speed {np.nanmedian(f(k, 'v')):.1f}")
    print(f"AUC per recording, carve against skid: slip {auc(f('carve'), f('skid')):.2f}; speed alone {auc(f('skid', 'v'), f('carve', 'v')):.2f}")
    for k in sorted({x["skier"] for x in rows}, key=str):
        a, b = ([x["slip"] for x in rows if x["skier"] == k and x["kind"] == q] for q in ("carve", "skid"))
        if a and b:
            print(f"skier {k}: carving {np.round(a, 1)}, skidded {np.round(b, 1)}")


if __name__ == "__main__":
    slip_by_recording() if "--frozen" in sys.argv else main()
