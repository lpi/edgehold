"""Real recordings made worse on purpose, against their own full-rate answer and, for the leg sensors, against turns timed on video.

    python -m edgehold.validate.grades.real [OUT.json]        about 10 minutes; needs the open data

leg     Zenodo 22068548 (CC BY 4.0), sensors above both ankles, about 99 Hz, 462 video-timed turns, gyro in run 1 only. Seen data.
hrasko  one sensor on each SKI, 100 Hz, development session, nine runs, one skier. No licence: only our own scores leave this machine. No labels.
boots   one sensor on each boot CUFF, 24.8 Hz, two runs, one skier. No licence, no labels. Already as slow as grade g5."""
import json
import pathlib
import sys
from dataclasses import replace

import numpy as np

from ...analysis.filters import lowpass
from ...data.manifest import load
from ...recording import Recording
from ..rungs.r5b_turns import f1
from .estimators import bridge, real, reports_of

G0 = 9.80665
WANT = ("turn_duration_s", "rhythm_cv", "edge_travel_deg", "boot_lag_s", "inside_ski_slope")
VARIANTS = {  # name: thinning factor, filtered first, then what else is taken away
    "as recorded": (1, False, {}), "1/2, filtered": (2, True, {}), "1/2, raw": (2, False, {}), "1/4, filtered": (4, True, {}), "1/4, raw": (4, False, {}),
    "1/8, filtered": (8, True, {}), "1/8, raw": (8, False, {}), "8 g": (1, False, dict(acc_g=8)), "4 g": (1, False, dict(acc_g=4)), "2 g": (1, False, dict(acc_g=2)),
    "500 deg/s": (1, False, dict(dps=500)), "250 deg/s": (1, False, dict(dps=250)), "125 deg/s": (1, False, dict(dps=125)),
    "3 % lost": (1, False, dict(loss=.03)), "10 % lost": (1, False, dict(loss=.10)), "20 % lost": (1, False, dict(loss=.20)),
    "1/2 raw, 8 g, 3 % lost": (2, False, dict(acc_g=8, loss=.03)), "1/4 raw, 4 g, 5 % lost": (4, False, dict(acc_g=4, dps=1000, loss=.05)),
    "3 % lost, holes to 0.3 s filled": (1, False, dict(loss=.03, fill=True)), "10 % lost, holes to 0.3 s filled": (1, False, dict(loss=.10, fill=True)),
    "no gyro": (1, False, dict(gyro=False)), "no gyro, 1/2 raw": (2, False, dict(gyro=False)), "no gyro, 1/4 raw": (4, False, dict(gyro=False)),
}


def worse(s, k=1, filtered=False, acc_g=None, dps=None, loss=0.0, gyro=True, seed=0, block_s=0.25):
    """The same stream as a poorer sensor would have sent it. Range is cut after sampling, so a saturating element is not reproduced (the sensor model does that)."""
    acc, gy, fs = s.acc.copy(), None if s.gyro is None or not gyro else s.gyro.copy(), 1 / float(np.median(np.diff(s.t)))
    if acc_g:
        acc = np.clip(acc, -acc_g * G0, acc_g * G0)
    if dps and gy is not None:
        gy = np.clip(gy, -np.radians(dps), np.radians(dps))
    keep = np.zeros(len(s.t), bool)
    for q in s.segments():
        if filtered and k > 1:
            acc[q] = lowpass(acc[q], fs, 0.4 * fs / k)
            if gy is not None:
                gy[q] = lowpass(gy[q], fs, 0.4 * fs / k)
        keep[q] = np.arange(q.stop - q.start) % k == 0
    block = ((s.t - s.t[0]) / block_s).astype(int)
    if loss:
        from ...sim.render.radio import lose
        dead = lose(block[-1] + 1, loss, 2.0, np.random.default_rng([seed, len(s.t)]))
        keep &= ~dead[block]
    i = np.flatnonzero(keep)
    seg = np.r_[0, np.cumsum((np.diff(s.segment[i]) != 0) | (np.diff(i) != k))]
    head = dict(s.head, rate_hz=s.head["rate_hz"] / k, gyro=s.head["gyro"] if gy is not None else None)
    return replace(s, head=head, t=s.t[i], t_raw=s.t_raw[i], acc=acc[i], gyro=None if gy is None else gy[i], index=s.index[i] // k, epoch=s.epoch[i], segment=seg,
                   clipped=s.clipped[i], temp_c=s.temp_c[i])


def degrade(rec, k=1, filtered=False, fill=False, **kw):
    out = Recording(rec.head, [worse(s, k, filtered, seed=n, **kw) for n, s in enumerate(rec.streams)], rec.gnss, rec.baro, rec.events)
    return bridge(out) if fill else out


def _spans(rec):
    """[(start, end, values, clean turn count)] of every run found."""
    r, t = reports_of(rec)
    return [(a, a + q.duration_s, {n: q.metrics[n].value for n in WANT if q.metrics[n].valid}, sum(not x.excluded for x in q.turns)) for q, a in zip(r, t)]


def against_full(rec, variants):
    out, full = {}, None
    for name in variants:
        k, filt, kw = VARIANTS[name]
        now = _spans(degrade(rec, k, filt, **kw))
        full = now if full is None else full
        d = {n: [] for n in WANT}
        n_full, turns = dict.fromkeys(WANT, 0), []
        for a, b, v, c in full:
            mate = max(now, key=lambda q: min(b, q[1]) - max(a, q[0]), default=None)
            mate = mate if mate and min(b, mate[1]) - max(a, mate[0]) > 0.5 * (b - a) else None
            turns.append((mate[3] if mate else 0) / c)
            for n in v:
                n_full[n] += 1
                if mate and n in mate[2]:
                    d[n].append(round(float(mate[2][n] - v[n]), 4))
        out[name] = dict(runs=len(full), found=len(now), clean_turns=round(float(np.mean(turns)), 3), diff=d, full=n_full)
        print(name, {n: f"{np.percentile(np.abs(x), 90):.3g} ({len(x)}/{n_full[n]})" if x else f"none (0/{n_full[n]})" for n, x in d.items()}, out[name]["clean_turns"], flush=True)
    return out


def against_video(run, variants):
    """F1 at 250 and 500 ms. The camera's offset is fitted once, on the recording as it is, so that a thinned one cannot win by a new offset. Direction counts only with a gyro."""
    lab = run.labels["turns"]
    t, left = np.array([x["t"] for x in lab]), np.array([x["dir"] == "left" for x in lab])
    d_true = np.diff(t)
    ok = d_true < 2.5 * np.median(d_true)
    out, off = {}, None
    for name in variants:
        k, filt, kw = VARIANTS[name]
        rec = degrade(run.recording, k, filt, **kw)
        a = real(rec)
        e, side = np.array([q.t0 for q in a.turns]), np.array([q.dir == "left" for q in a.turns])
        gyro = rec.streams[0].gyro is not None
        L, S = (left, side) if gyro else (np.zeros(len(t), bool), np.zeros(len(e), bool))

        def rate(o, tol):
            m = (e - o > t[0] - 1) & (e - o < t[-1] + 1)
            return f1([(t, L, e[m] - o, S[m])], tol)
        if off is None:
            tries = np.arange(-1, 1.001, 0.02)
            sc = [rate(o, 0.25)[0] for o in tries]
            best = tries[np.isclose(sc, max(sc))]
            off = float(best[len(best) // 2])
        f, p, r = rate(off, 0.25)
        out[name] = dict(f1=f, precision=p, recall=r, f1_500=rate(off, 0.5)[0], turn_duration_s=a.run.get("turn_duration_s"), rhythm_cv=a.run.get("rhythm_cv"),
                         true_duration=float(d_true[ok].mean()), true_rhythm=float(d_true[ok].std(ddof=1) / d_true[ok].mean()), labels=len(t), gyro=gyro)
        print(name, {k: round(v, 3) for k, v in out[name].items() if isinstance(v, float)}, flush=True)
    return out


def main(argv=None):
    path = pathlib.Path((argv or sys.argv[1:] or ["out/real.json"])[0])
    out = json.loads(path.read_text()) if path.exists() else {}
    for run in load("leg"):
        key = f"leg {run.name}"
        if key not in out:
            print(key, flush=True)
            has = run.recording.streams[0].gyro is not None
            out[key] = against_video(run, [v for v in VARIANTS if has or not ("gyro" in v or "deg/s" in v)])
            path.write_text(json.dumps(out, indent=1))
    for name in ("hrasko", "boots"):
        for run in load(name):
            key = f"{name} {run.name}"
            if key not in out:
                print(key, flush=True)
                out[key] = against_full(run.recording, VARIANTS if name == "hrasko" else [v for v in VARIANTS if "1/8" not in v])
                path.write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
