"""What is being graded. An estimator is a function (recording, earlier) -> Answer; `earlier` is the list of its own earlier answers that day."""
from dataclasses import dataclass, field, replace

import numpy as np

from ...analysis import pipeline
from ...analysis.filters import find_peaks, lowpass
from ...recording import Recording


@dataclass
class Found:
    t0: float  # host seconds, as Motion.t
    t1: float
    dir: str  # "" if the estimator cannot know
    clean: bool = True  # used for run values
    metrics: dict = field(default_factory=dict)  # name -> number, only where the estimator gives one


@dataclass
class Answer:
    turns: list = field(default_factory=list)
    run: dict = field(default_factory=dict)  # name -> number, only where given
    changes: dict = field(default_factory=dict)  # name -> "up", "down" or "same" against the earlier answers
    levels: dict = field(default_factory=dict)  # name -> "present" or "absent"
    reports: list = field(default_factory=list)
    crash: str = ""


def reports_of(recording, hist=()):
    """The pipeline's reports and the host second at which each starts. A report itself states its start only to the second."""
    starts, one = [], pipeline._one

    def spy(rec, boots, host, clocks, err, att, segs, t0, t1, number):
        starts.append(t0)
        return one(rec, boots, host, clocks, err, att, segs, t0, t1, number)
    pipeline._one = spy
    try:
        return pipeline.analyse(recording, hist), starts
    finally:
        pipeline._one = one


def real(recording, earlier=()):
    """The pipeline that runs on the phone."""
    try:
        reports, starts = reports_of(recording, [r for a in earlier for r in a.reports])
    except Exception as e:  # on the phone this is one sentence and no numbers, so here it is an empty answer, and it is counted
        return Answer(crash=f"{type(e).__name__}: {e}")
    out = Answer(reports=reports)
    val = lambda d: {n: float(q.value) for n, q in d.items() if q.valid and isinstance(q.value, (int, float))}
    for r, s in zip(reports, starts):
        out.turns += [Found(t.t0 + s, t.t1 + s, t.dir if r.gyro else "", not t.excluded, val(t.metrics)) for t in r.turns if t.excluded != "low_confidence"]
    if reports:
        r = max(reports, key=lambda r: len(r.turns))
        out.run = val(r.metrics)
        out.changes = {n: c.state for n, c in r.changes.items() if c.state != "unknown"}
        out.levels = {n: c.state for n, c in r.levels.items() if c.state != "unknown"}
    return out


def bridge(recording, longest_s=0.3):
    """An EXPERIMENT, not what the phone does: SPEC.md section 5 forbids filling holes. Straight lines through holes up to longest_s, to see how much of the cost of lost
    samples is the sensor's and how much is ours."""
    out = []
    for s in recording.streams:
        if len(s.t) < 2:
            out.append(s)
            continue
        step, dt = np.diff(s.index), np.diff(s.t)
        fill = (np.diff(s.segment) != 0) & (np.diff(s.epoch) == 0) & (step > 1) & (dt > 0) & (dt <= longest_s)
        n = np.where(fill, step - 1, 0)
        at = np.r_[0, np.cumsum(1 + n)]  # new place of every old sample
        u = np.arange(at[-1] + 1)
        line = lambda x: np.stack([np.interp(u, at, c) for c in x.T], 1) if x.ndim == 2 else np.interp(u, at, x)
        old = np.searchsorted(at, u, "right") - 1
        seg = np.r_[0, np.cumsum((np.diff(s.segment) != 0) & ~fill)]
        out.append(replace(s, t=line(s.t), t_raw=line(s.t_raw), acc=line(s.acc), gyro=None if s.gyro is None else line(s.gyro), index=np.rint(line(s.index - s.index[0])).astype(int) + s.index[0],
                           epoch=s.epoch[old], segment=seg[old], clipped=s.clipped[old], temp_c=line(s.temp_c)))
    return Recording(recording.head, out, recording.gnss, recording.baro, recording.events)


def _host(s):
    p = s.host_pairs
    return s.t + (np.min(p[:, 2] - p[:, 1]) if len(p) else 0.0)


def plain(recording, earlier=()):
    """The baseline: per boot the one sensor axis that swings most, smoothed at 1.5 Hz, summed up as if nothing were missing, slow drift taken off.
    A turn lies between two crossings of the middle. No mounting, no snow plane, no bias, no gaps, no clock rate."""
    sides = {}
    for s in recording.streams:
        if len(s.t) < 100:
            continue
        x, dt = (s.acc if s.gyro is None else s.gyro), float(np.median(np.diff(s.t)))
        x = lowpass(x - x.mean(0), 1 / dt, 1.5)
        x = x[:, np.argmax(x.var(0))]
        tilt = x if s.gyro is None else np.degrees(np.cumsum(x) * dt)
        w = max(3, int(10 / dt))
        tilt = tilt - np.convolve(np.pad(tilt, (w // 2, w - 1 - w // 2), mode="edge"), np.ones(w) / w, "valid")
        big = np.percentile(np.abs(tilt), 90)
        up, down = (find_peaks(q, int(0.4 / dt), 0.6 * big) for q in (tilt, -tilt))
        ext = sorted([(i, 1) for i in up] + [(i, -1) for i in down])
        ext = [e for k, e in enumerate(ext) if k == 0 or e[1] != ext[k - 1][1]]
        sides[s.side] = (_host(s), tilt, ext, s.gyro is not None)
    if not sides:
        return Answer()
    t, tilt, ext, gyro = max(sides.values(), key=lambda q: len(q[2]))
    sw = []
    for (a, _), (b, _) in zip(ext[:-1], ext[1:]):
        mid = (tilt[a] + tilt[b]) / 2
        k = a + int(np.argmax((tilt[a:b + 1] - mid) * np.sign(tilt[b] - tilt[a]) >= 0))
        sw.append(t[k])
    out = Answer()
    v = recording.gnss[:, 4] if len(recording.gnss) else np.empty(0)
    for k in range(len(sw) - 1):
        a, b, c = (tilt[ext[j][0]] for j in (k, k + 1, k + 2))
        m = dict(turn_duration_s=float(sw[k + 1] - sw[k]))
        if gyro:
            m["edge_travel_deg"] = float((abs(b - a) + abs(b - c)) / 4)
        if len(v):
            m["speed_mps"] = float(np.interp((sw[k] + sw[k + 1]) / 2, recording.gnss[:, 0], v))
        out.turns.append(Found(float(sw[k]), float(sw[k + 1]), "", True, m))
    use = out.turns[1:-1]
    if len(use) >= 4:
        out.run = {n: float(np.mean([q.metrics[n] for q in use])) for n in use[0].metrics}
        d = np.array([q.metrics["turn_duration_s"] for q in use])
        out.run["rhythm_cv"] = float(d.std(ddof=1) / d.mean())
    return out


def broken(recording, earlier=()):
    """Deliberately wrong, to show that the scorer notices: the real answer half a turn late, tilt a third too large, everything else mirrored or doubled."""
    a = real(recording, earlier)
    for t in a.turns:
        d = (t.t1 - t.t0) / 2
        t.t0, t.t1 = t.t0 + d, t.t1 + d
    a.run = {n: v * 1.33 if n == "edge_travel_deg" else 2 * v + 0.1 for n, v in a.run.items()}
    return a


ESTIMATORS = dict(real=real, plain=plain)
