"""Rung r5a: simulated ski vibration against ten sensors on a real ski (Beuken et al. 2024). The simulation itself is slow, so its levels are frozen in
sim/roughness/prediction.json (made by edgehold.sim.roughness.predict, named with its hash in validation/locklog/beuken.md); this rung compares them with the recordings.

Runs 4 and 5 are development data (one amplitude is fitted on their underfoot sensor); runs 6 to 10 are locked. One number per row: the median over the runs of the absolute
error in dB; for r5a.along_ski over all runs and sensors that pass the clipping rule.

r5a.along_ski is also scored for three rivals that know no snow and no ski, only the levels of runs 4 and 5 (CRITERIA.md section 8): one number, a straight line, the average.
Runs 6 to 10 are the same skier on the same slope and afternoon, so these rivals say how much of the score is simply "the next run looks like the last one".

    python -m edgehold.validate.rungs.r5a_vibration      add the rivals to the recorded held-out row, whose value stays"""
import hashlib
import json

import numpy as np

from ...data import manifest
from ...sim.roughness import predict, real
from ..api import Result, unlocked

IDS = ("r5a.band_low", "r5a.band_mid", "r5a.band_high", "r5a.along_ski")
BLIND = "timing, anything above 30 Hz, the boot cuff. band_low mostly tests that these runs were skied like runs 4 and 5, whose turns lead the simulated ski"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def compare(model_norm, model_z, norm, z, limit=0.01):
    """model_*: (3, 10) dB. norm, z: dict run -> real.Levels. Returns the numbers of all four rows and the detail behind them."""
    f = real.FOOT
    N = np.array([v.level() for v in norm.values()])
    foot = model_norm[:, f] - N[:, :, f]  # (runs, bands)
    rel = lambda m: m[..., 2, :] - m[..., 2, f, None]
    use = np.array([v.clipped() <= limit for v in norm.values()])
    use[:, f] = False
    ez = rel(model_z) - rel(np.array([v.level() for v in z.values()]))
    en = rel(model_norm) - rel(N)
    return dict(zip(IDS, [*np.median(np.abs(foot), 0), np.median(np.abs(ez[use]))])), dict(foot=foot, along=ez, along_norm=en, use=use, real=N)


def rivals(dev, use_dev, z, use):
    """Median error in dB, by the rule of r5a.along_ski, of guesses fitted on the development runs. dev, z: run -> 10-30 Hz level at the ten sensors minus the one under the boot;
    use_dev, use: run -> which sensors count there."""
    far, counted = np.abs(real.X_M), np.any(list(use_dev.values()), 0)
    mean = np.mean(list(dev.values()), 0)
    guess = {"one number from runs 4-5": np.full(len(far), np.median(np.concatenate([dev[r][use_dev[r]] for r in dev]))),
             "straight line in distance, from runs 4-5": np.polyval(np.polyfit(far[counted], mean[counted], 1), far),
             "average of runs 4-5": mean}
    return {n: float(np.median(np.concatenate([np.abs(g - z[r])[use[r]] for r in z]))) for n, g in guess.items()}


def relative(levels):
    """run -> Levels to run -> 10-30 Hz level minus underfoot."""
    return {r: v.level()[2] - v.level()[2, real.FOOT] for r, v in levels.items()}


def counted(norm, limit=0.01):
    return {r: (v.clipped() <= limit) & (np.arange(len(real.X_M)) != real.FOOT) for r, v in norm.items()}


def along_rivals(norm, z):
    dev_norm, dev_z = (norm, z) if set(norm) == set(real.DEV) else (predict.real_levels(real.DEV), predict.real_levels(real.DEV, "z"))
    return rivals(relative(dev_z), counted(dev_norm), relative(z), counted(norm))


def run(ids):
    p = json.loads(predict.FILE.read_text())
    split, runs = ("locked", real.LOCKED) if unlocked("beuken") else ("dev", real.DEV)
    norm, z = predict.real_levels(runs), predict.real_levels(runs, "z")
    v, d = compare(np.array(p["norm_db"]), np.array(p["z_db"]), norm, z)
    dev = np.array([p["dev_db"][str(r)] for r in real.DEV])
    total = float(np.mean(10 * np.log10((10 ** (dev[:, :, real.FOOT] / 10)).sum(1))))  # noise gets its strength from the development runs, like the model
    dumb = compare(*predict.noise(total), norm, z)[0]
    order = np.argsort(real.X_M)
    spread = lambda b: f"real runs span {np.ptp(d['real'][:, b, real.FOOT]):.1f} dB; model seeds SD {p['seed_sd_norm_db'][b][real.FOOT]:.2f} dB (n = {len(p['seeds'])})"
    out = []
    for b, id in enumerate(IDS):
        if id not in ids:
            continue
        if b < 3:
            note = f"model minus real, runs {list(runs)}: {np.round(d['foot'][:, b], 1).tolist()} dB"
            s = spread(b)
        else:
            with np.errstate(all="ignore"):
                pos = [f"{real.X_M[k]:+.2f} m {np.mean(d['along'][:, k]):+.1f}{'' if d['use'][:, k].any() else ' (clipped, not counted)'}" for k in order if k != real.FOOT]
            use = d["use"]
            note = (f"vertical axis; mean error by sensor: {', '.join(pos)}. Worst counted {np.abs(d['along'][use]).max():.1f} dB. Same with |a|: {np.median(np.abs(d['along_norm'][use])):.1f} dB. "
                    f"Accel clipping only (all sensors): {np.median(np.abs(np.delete(d['along'], real.FOOT, 1))):.1f} dB")
            s = f"{int(use.sum())} sensor-run pairs; model seeds SD up to {np.max(p['seed_sd_z_db'][2]):.2f} dB"
        base = {"white noise, same underfoot power": float(dumb[id])} | (along_rivals(norm, z) if b == 3 else {})
        out.append(Result(id, float(v[id]), data=", ".join(f"run{r}.skr {sha(manifest.folder('beuken', r in real.LOCKED) / f'run{r}.skr')}" for r in runs) + f"; prediction.json {sha(predict.FILE)}",
                          fitted=[f"roughness amplitude {1000 * p['amplitude_m']:.2f} mm on runs 4-5, underfoot sensor"], baselines=base,
                          spread=s, blind_to=BLIND, note=note, core=p["case"]["core"], split=split))
    return out


def main():
    from .. import api
    with api.reopened("beuken"):
        got = along_rivals(predict.real_levels(real.LOCKED), predict.real_levels(real.LOCKED, "z"))
    row = api.add_rivals("r5a.along_ski.a.locked", got, "Rivals fitted on runs 4-5 added on 26 December 2026 (CRITERIA.md section 8). Same skier, slope and afternoon as runs 4-5")
    print(row["verdict"], round(row["value"], 2), {k: round(v, 2) for k, v in row["baselines"].items()})


if __name__ == "__main__":
    main()
