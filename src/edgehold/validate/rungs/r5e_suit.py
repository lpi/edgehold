"""r5e.suit_travel: real giant slalom shins (skiers A to C, suit) through the sensor model, then our estimator, against the edge of the boot sole.
Tier M: the motion is real, the sensor is modelled, and the reference is a suit whose zeros were set by symmetry. So this is about travel, not absolute edge."""
from __future__ import annotations

import pathlib

import numpy as np

from ...analysis.attitude import MIN_SWEEP, attitude, snow_plane, solved
from ...data import DATA
from ...motion import Motion
from ..api import Result
from .r5c_axis import complementary, slope_tilt

IDS = ["r5e.suit_travel"]
GS = DATA / "derived/gs"
RUNS = ("A1", "A2", "A3", "B1", "B2", "C1")
GRADE, SEEDS = "band", 5  # Smart Band 10, 6 axes at 100 Hz
HARSH = dict(chatter=0.5, lowpass=False)  # ski vibration at the level of the real boot recordings, and no low pass in the chip (b1-sensor-model v2)
D = np.pi / 180


def turn_peaks(t, tilt, truth, turns, window=(-np.inf, np.inf)):
    """Peak of each turn, estimated and true, rad: rows (estimate, truth, +1 right / -1 left). None where a tenth of the turn has no tilt."""
    out = []
    for k in turns:
        if k["t0"] < window[0] or k["t1"] > window[1]:
            continue
        m = (t >= k["t0"]) & (t <= k["t1"])
        ok = m & np.isfinite(tilt)
        s = 1 if k["dir"] == "right" else -1
        out.append((s * (s * tilt[ok]).max(), s * (s * truth[ok]).max(), s) if ok.sum() > max(4, 0.9 * m.sum()) else None)
    return out


def travel_errors(peaks):
    """Estimated minus true travel (half the way from one peak to the opposite one), deg, one per pair of neighbouring turns."""
    return np.array([(abs(p[0] - q[0]) - abs(p[1] - q[1])) / 2 / D for p, q in zip(peaks[:-1], peaks[1:]) if p and q and p[2] != q[2]])


def peak_errors(peaks):
    return np.array([(abs(p[0]) - abs(p[1])) / D for p in peaks if p])


def assumed_mount(b):
    """Our estimator told that the sensor sits perfectly: x forward, z up."""
    tilt = np.full(len(b.t), np.nan)
    for i in b.thin:
        fs = (len(i) - 1) / (b.t[i[-1]] - b.t[i[0]])
        n, spread = snow_plane(b.R[i][:, :, 0], b.up[i], fs)
        y = np.einsum("ni,ni->n", b.R[i][:, :, 1], n)
        tilt[i] = np.where(spread >= MIN_SWEEP, np.arcsin(np.clip(y, -1, 1)), np.nan)
    ok = np.isfinite(tilt)
    return np.interp(b.t, b.t[ok], tilt[ok]) if ok.any() else tilt


def run(ids):
    from ...analysis.align import align
    from ...sim.render import render
    if not GS.exists():
        return [Result(IDS[0], None, note="giant slalom motion is not on this machine: python -m edgehold.data.gs")]
    err = {k: [] for k in ("ours", "red", "sensor assumed perfectly mounted", "1 s complementary filter", "slope")}
    skier, peak = {}, {"ours": [], "red": []}
    for name in RUNS:
        m = Motion.load(GS / f"{name}.motion.npz")
        for seed in range(SEEDS):
            for case in ("ours", "red"):
                r = render(m, GRADE, seed, red=case == "red" or None, **HARSH)
                rec, M = r.recording, r.motion
                clocks = align(rec)
                att = attitude(rec, clocks)
                boots = solved(rec, clocks) if case == "ours" else {}
                for i, side in enumerate(("left", "right")):
                    a, truth = att[side], np.interp(att[side].t, M.t, M.edge[:, i])
                    score = lambda tilt: turn_peaks(a.t, tilt, truth, M.turns, m.meta["skiing"])
                    p = score(a.tilt)
                    e = travel_errors(p)
                    err[case].extend(e)
                    peak[case].extend(peak_errors(p))
                    if case == "ours":
                        skier.setdefault(name[0], []).extend(e)
                        b = boots[side]
                        err["1 s complementary filter"].extend(travel_errors(score(complementary(b, np.array(a.quality["mount"]["left"])))))
                        z = slope_tilt(b.s, b.t, rec.gnss)
                        err["slope"].extend(travel_errors(score(z[0])) if z else [])
                        err["sensor assumed perfectly mounted"].extend(travel_errors(score(assumed_mount(b))))
    med = lambda x: float(np.median(np.abs(x)))
    p90 = lambda x: float(np.percentile(np.abs(x), 90))
    by = ", ".join(f"{k} {med(v):.1f}" for k, v in skier.items())
    return [Result(IDS[0], med(err["ours"]), data="derived/gs " + " ".join(RUNS), baselines={k: med(v) for k, v in err.items() if k not in ("ours", "red") and len(v)},
                   spread=f"{len(err['ours'])} turn pairs, 6 runs, {SEEDS} seeds; by skier {by}",
                   blind_to="sideways cuff bend beyond the suit's own shin against foot; absolute edge",
                   note=f"{GRADE}, ski chatter on, no low pass. 90 % below {p90(err['ours']):.1f}, bias {np.mean(err['ours']):+.1f}; peak {med(peak['ours']):.1f} (90 % {p90(peak['ours']):.1f}). "
                        f"With Red: travel {med(err['red']):.1f} (90 % {p90(err['red']):.1f}, bias {np.mean(err['red']):+.1f}), peak {med(peak['red']):.1f} (90 % {p90(peak['red']):.1f})")]
