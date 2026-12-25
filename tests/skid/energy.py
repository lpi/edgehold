"""Does the slip angle follow the energy a real skier loses? Giant slalom A to C through the sensor model, no labels.   uv run python tests/skid/energy.py
Loss: drop of kinetic plus potential energy of the centre of mass over a turn, less air drag, over the integral of load x distance."""
import sys

import numpy as np

from edgehold.analysis.attitude import attitude
from edgehold.analysis.skid import run_level, skid
from edgehold.analysis.types import TurnSeg
from edgehold.data import DATA
from edgehold.motion import Motion
from edgehold.sim.render import render

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from signals import clocks  # noqa: E402

GS = f"{DATA}/derived/gs/"


def loss(m, a, b):
    fs = 1 / (m.t[1] - m.t[0])
    v = np.gradient(m.com, 1 / fs, axis=0)
    acc = np.gradient(v, 1 / fs, axis=0) + [0, 0, 9.81]
    s = np.linalg.norm(v, axis=1)
    i, j = np.searchsorted(m.t, [a, b])
    E = lambda k: s[k]**2 / 2 + 9.81 * m.com[k, 2]
    k = slice(i, j)
    drag = 0.5 * 1.13 * 0.31 / m.meta["mass_kg"] * (s[k]**3).sum() / fs
    return (E(i) - E(j) - drag) / ((np.linalg.norm(acc[k], axis=1) * s[k]).sum() / fs)


def main():
    rng = np.random.default_rng(0)
    out = []
    for name in ("A1", "A2", "A3", "B1", "B2", "C1"):
        m = Motion.load(GS + name + ".motion.npz")
        for seed in range(3):
            r = render(m, "band", seed=seed, chatter=0.0 if seed == 0 else 0.5, lowpass=False)
            c = clocks(r.recording)
            T = [TurnSeg(x["t0"], x["t1"], x["dir"], 1.0) for x in m.turns][1:-1]
            S = skid(r.recording, c, attitude(r.recording, c), T)
            for x, q in zip(T, S):
                k = (m.t > x.t0 + (x.t1 - x.t0) / 4) & (m.t < x.t1 - (x.t1 - x.t0) / 4)
                s = 1 if x.dir == "left" else -1
                at = np.degrees(s * m.attack[k].mean())
                pk = np.degrees(np.abs(m.edge[(m.t > x.t0) & (m.t < x.t1)]).max())
                out.append((name, seed, loss(m, x.t0, x.t1), q.signals.get("slip_deg", np.nan), at, q.signals.get("speed_mps", np.nan), pk, x.t1 - x.t0))
            L = run_level(S)
            print(name, seed, f"run slip {L.signals.get('slip_deg', np.nan):.1f} +- {L.signals.get('slip_sd_deg', np.nan):.1f} {L.cls}; suit attack {np.mean([o[4] for o in out if o[:2] == (name, seed)]):.1f}; loss {np.mean([o[2] for o in out if o[:2] == (name, seed)]):.3f}", flush=True)
    a = np.array([o[2:] for o in out], float)
    n = np.array([o[0] for o in out])
    sd = np.array([o[1] for o in out])
    names = ("slip", "suit attack", "speed", "peak edge", "turn time")
    dm = lambda x, k: np.concatenate([x[k & (n == q)] - np.nanmean(x[k & (n == q)]) for q in np.unique(n)])
    for seed in range(3):
        k = sd == seed
        r = []
        for j in range(1, 6):
            x, y = dm(a[:, j], k), dm(a[:, 0], k)
            g = np.isfinite(x + y)
            r.append(np.corrcoef(x[g], y[g])[0, 1])
        x, y = dm(a[:, 1], k), dm(a[:, 0], k)
        g = np.isfinite(x + y)
        Z = np.stack([dm(a[:, j], k)[g] for j in (3, 4, 5)], 1)  # speed, peak edge, turn time taken out
        Z = np.nan_to_num(Z)
        res = lambda q: q - Z @ np.linalg.lstsq(Z, q, rcond=None)[0]
        b = np.polyfit(a[k][g][:, 1] * 0 + x[g], y[g], 1)[0]
        each = [round(float(np.corrcoef(dm(a[:, 1], k)[g][n[k][g] == q], dm(a[:, 0], k)[g][n[k][g] == q])[0, 1]), 2) for q in np.unique(n)] if len(y) == k.sum() else []
        print(f"   with speed, edge and turn time taken out {np.corrcoef(res(x[g]), res(y[g]))[0, 1]:+.2f}; loss per degree of slip {b:.4f} (sin(edge) x sin(slip) expects about 0.014); run by run {each};"
              f" slip needed for a loss of {np.nanmean(a[k, 0]):.3f} above glide friction 0.054 at 50 deg of edge: {np.degrees(np.arcsin((np.nanmean(a[k, 0]) - 0.054) / np.sin(np.radians(55)))):.1f} deg, read {np.nanmean(a[k, 1]):.1f}")
        perm = [np.corrcoef(rng.permutation(x[g]), y[g])[0, 1] for _ in range(2000)]
        print(f"seed {seed}: correlation with loss inside runs, {g.sum()} turns: " + ", ".join(f"{q} {v:+.2f}" for q, v in zip(names, r)) + f"; slip, chance of this or more {np.mean(np.array(perm) >= r[0]):.3f}")


if __name__ == "__main__":
    main()
