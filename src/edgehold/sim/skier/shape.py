"""The shape of a turn, measured the same way on real and on simulated motion: when the edge peaks, how long it is held, how fast the skis are switched, how the
boots differ, and how much edge is to spare against the push. Reads a Motion and nothing else.

    rows = shapes(m)                 # one dict per complete turn
    python -m edgehold.sim.skier.shape                       # skiers A to C: the spread behind the limits
    python -m edgehold.sim.skier.shape RUN.motion.npz ...    # runs against the limits

A turn runs from one change of edges to the next: the zero of the mean edge of both boots (low-pass 4 Hz). That needs no path, so it is the same for a suit, a
simulation and a pair of boot sensors. Limits: docs/streams/b2-skier-sim.md. They were written before any gain was changed."""
import argparse

import numpy as np
from scipy.signal import butter, sosfiltfilt

from ...frames import G

CUT = 4.0  # Hz, for edges
CUT_FORCE = 2.04  # Hz, the filter of the satellite track; the simulated body is filtered the same way
LEAST = np.radians(12)  # a swing that never passes this edge is not a turn
# (lowest, highest) for the MEDIAN over the complete turns of a set of runs. Skiers A to C, 75 turns: 10 and 90 % points, rounded outward; see the stream page for the exceptions
LIMITS = dict(peak_at=(0.36, 0.67), held=(0.45, 0.66), switch_share=(0.15, 0.26), boot_lag_size_s=(0.02, 0.14), spare_deg=(1.1, 6.5),
              turn_s=(1.5, 3.0),  # asked for, not measured: A to C 1.57 to 2.05 s; film 0.9 to 2.0 s
              outside_share=(0.60, 0.75))  # from pressure insoles in the literature, because A to C were not measured
ONLY_CARVE = ("spare_deg",)  # a sliding ski gives way BELOW the tilt of the push, so it has nothing to spare
# conditions (slope deg, start speed m/s). Gains may be chosen on TUNE only; the result is what CHECK gives
TUNE = tuple((a, v) for a in (8.0, 12.0, 18.0) for v in (8.0, 11.0, 14.0))
CHECK = tuple((a, v) for a in (10.0, 14.0, 16.0) for v in (9.0, 10.5, 12.5))
NAMES = ("peak_at", "held", "switch_s", "switch_share", "turn_s", "peak_edge_deg", "boot_lag_s", "boot_lag_size_s", "inside_less_deg", "spare_deg", "outside_share")


def low(x, fs, fc):
    pad = min(len(x) - 1, int(fs))
    return sosfiltfilt(butter(2, fc, fs=fs, output="sos"), x, axis=0, padlen=pad)


def zeros(e, least=LEAST):
    """Samples where a signal changes sign between two swings that both pass `least`."""
    out, sign = [], 0
    for i in range(len(e)):
        s = 1 if e[i] > least else -1 if e[i] < -least else 0
        if s and s != sign:
            if sign:
                back = np.flatnonzero(np.sign(e[:i]) != s)
                out.append(int(back[-1]) + 1)
            sign = s
    return out


def lag(a, b, fs, most=0.35):
    """s by which b comes after a: the shift at which their rates of change fit best. nan if they never fit well or only at the end of the range."""
    a, b = np.gradient(a), np.gradient(b)
    n = int(most * fs)
    c = []
    for k in range(-n, n + 1):
        x, y = a[n:-n], b[n + k:len(b) - n + k]
        c.append((x * y).sum() / np.sqrt((x * x).sum() * (y * y).sum() + 1e-30))
    k = int(np.argmax(c))
    if k in (0, 2 * n) or c[k] < 0.8:
        return np.nan
    y0, y1, y2 = c[k - 1:k + 2]
    return float((k - n + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2)) / fs)


def shapes(m, span=None):
    """One dict per complete turn inside span = (t0, t1). A turn at either end is left out, because its neighbour is not known."""
    fs = 1 / (m.t[1] - m.t[0])
    if span is None and "skiing" in m.meta:
        span = m.meta["skiing"]
    a, b = np.searchsorted(m.t, span) if span is not None else (0, len(m.t))
    e = low(m.edge, fs, CUT)[a:b]  # + = right edge
    t, mean = m.t[a:b], e.mean(1)
    z = zeros(mean)
    if len(z) < 4:
        return []
    n = m.n[a:b, 0]
    f = None
    if m.com is not None:
        c = low(m.com, fs, CUT_FORCE)
        f = (np.gradient(np.gradient(c, 1 / fs, axis=0), 1 / fs, axis=0) + [0, 0, G])[a:b]
        v = np.gradient(c, 1 / fs, axis=0)[a:b]
        v = v - (v * n).sum(1, keepdims=True) * n
        side = np.cross(n, v / np.linalg.norm(v, axis=1, keepdims=True))
        tilt = np.arctan2((f * side).sum(1), (f * n).sum(1))  # + = pushed to the left
        speed = np.linalg.norm(v, axis=1)
    N = None if m.snow_force is None else np.maximum(np.einsum("tbi,tbi->tb", m.snow_force, m.n), 0)[a:b]
    rows, k = [], round(0.5 * fs)
    peaks = [np.abs(mean[i:j]).max() for i, j in zip(z[:-1], z[1:])]
    for h in range(1, len(z) - 2):
        i, j = z[h], z[h + 1]
        s = 1 if mean[i:j].mean() > 0 else -1  # +1: right edges, a right turn, outside boot = left = 0
        x, out = s * mean[i:j], 0 if s > 0 else 1
        half = 0.5 * min(peaks[h - 1], peaks[h])
        before, after = np.flatnonzero(-s * mean[:i] > half)[-1], i + np.flatnonzero(x > half)[0]
        w0, w1 = max(0, i - k), min(len(mean), i + k)
        mid = slice(i + (j - i) // 4, i + 3 * (j - i) // 4)
        r = dict(t0=float(t[i]), t1=float(t[j]), dir="right" if s > 0 else "left", turn_s=(j - i) / fs, peak_at=float(x.argmax() / (len(x) - 1)), held=float((x >= 0.8 * x.max()).mean()),
                 switch_s=(after - before) / fs, switch_share=float((after - before) / (j - i)), peak_edge_deg=float(np.degrees(x.max())),
                 boot_lag_s=lag(e[w0:w1, out], e[w0:w1, 1 - out], fs), inside_less_deg=float(np.degrees((np.abs(e[mid, out]) - np.abs(e[mid, 1 - out])).mean())))
        r["boot_lag_size_s"] = abs(r["boot_lag_s"])
        if f is not None:
            r["speed"] = float(speed[i:j].mean())
            r["spare_deg"] = float(np.degrees(s * (mean[mid] + tilt[mid]).mean()))  # edge beyond the tilt of the push, both towards the inside of the turn
        if N is not None:
            r["outside_share"] = float(N[mid, out].sum() / N[mid].sum())
        rows.append(r)
    return rows


def spread(rows, keys=NAMES):
    """10, 50 and 90 % points over turns, and how many turns gave a value."""
    out = {}
    for k in keys:
        x = np.array([r.get(k, np.nan) for r in rows], float)
        x = x[np.isfinite(x)]
        if len(x):
            out[k] = dict(p10=float(np.percentile(x, 10)), p50=float(np.median(x)), p90=float(np.percentile(x, 90)), n=len(x))
    return out


def verdicts(rows, style="carve"):
    """{name: (median, hit)} against LIMITS. style "skid" leaves out what does not apply to a sliding ski."""
    return {k: (v["p50"], LIMITS[k][0] <= v["p50"] <= LIMITS[k][1]) for k, v in spread(rows, LIMITS).items() if style == "carve" or k not in ONLY_CARVE}


def main():
    p = argparse.ArgumentParser(description="Turn shape of motion files against the limits, or of skiers A to C with no file")
    p.add_argument("runs", nargs="*")
    p.add_argument("--style", default="carve")
    a = p.parse_args()
    from ...data import gs
    from ...motion import Motion
    every = []
    for r in a.runs or gs.DEV:
        rows = shapes(Motion.load(r) if a.runs else gs.load_run(r))
        every += rows
        print(r, len(rows), "turns", {k: round(v["p50"], 2) for k, v in spread(rows).items()})
    ok = verdicts(every, a.style)
    for k, v in spread(every).items():
        print(f"{k:16s} {v['p10']:7.2f} {v['p50']:7.2f} {v['p90']:7.2f}  n {v['n']}", ("hit" if ok[k][1] else "MISS") + f"  limit {LIMITS[k]}" if k in ok else "")


if __name__ == "__main__":
    main()
