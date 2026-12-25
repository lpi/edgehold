"""Does a skidding ski shake more, 8.5 to 35 Hz underfoot? The same regression on real and simulated runs, 0.6 s windows:  level (dB) = c + a |attack| / 10 deg + b |edge| / 10 deg.
Attack and edge are those of script.py in both cases (estimated from the real slow motion; not measured directly).

  python -m edgehold.sim.roughness.skid SWEEP.npz"""
import json
import sys

import numpy as np

from ...analysis.filters import bandpass
from . import real
from .predict import SHORT
from .script import FILE, RATE

START = {4: 39.0, 5: 22.0}  # s, where each script begins in its recording (printed by script.py)


def slow(run, t):
    """Mean |attack| and |edge| in degrees in windows centred on script times t."""
    f = np.load(FILE)
    at, ed = (np.degrees(np.abs(x)) for x in (f[f"heading{run}"] - f[f"path{run}"], f[f"edge{run}"]))
    k = np.arange(len(at)) / RATE
    w = [np.abs(k - x) <= SHORT / 2 for x in t]
    return np.array([[at[q].mean(), ed[q].mean()] for q in w])


def real_windows(run):
    t, acc, _ = real.load(run)
    out_t, out = [], []
    n = round(SHORT * real.FS)
    end = START[run] + (len(np.load(FILE)[f"edge{run}"]) - 1) / RATE
    for s in real.segments(t):
        b = bandpass(acc[s][:, real.FOOT, 2], real.FS, 8.5, 35.0)
        for i in range(0, len(b) - n, n):
            m = t[s][i + n // 2]
            if START[run] + 1 < m < end - 1:
                out_t.append(m - START[run])
                out.append((b[i:i + n] ** 2).mean())
    return np.array(out_t), np.array(out)


def regress(run, t, power, rng=np.random.default_rng(0)):
    X = np.column_stack([np.ones(len(t)), slow(run, t) / 10])
    y = 10 * np.log10(power)
    solve = lambda i: np.linalg.lstsq(X[i], y[i], rcond=None)[0][1:]
    n, blk = len(t), 8  # blocks of about 5 s, because neighbours are alike
    boot = [solve((rng.integers(0, n - blk, n // blk)[:, None] + np.arange(blk)).ravel()) for _ in range(500)]
    return solve(np.arange(n)), np.percentile(boot, [2.5, 97.5], axis=0), n


if __name__ == "__main__":
    z = np.load(sys.argv[1], allow_pickle=True)
    cases = json.loads(str(z["cases"]))
    for run in real.DEV:
        for name, (t, p) in {"real": real_windows(run), "simulated": [np.concatenate([r[k] for r, c in zip(z["res"], cases) if c["run"] == run]) for k in ("short_t", "short")]}.items():
            b, ci, n = regress(run, t, p)
            print(f"run {run} {name:9s} n={n:4d}: {b[0]:+.1f} dB per 10 deg attack (95 % {ci[0, 0]:+.1f} to {ci[1, 0]:+.1f}), {b[1]:+.1f} per 10 deg edge ({ci[0, 1]:+.1f} to {ci[1, 1]:+.1f})")
