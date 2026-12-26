"""Put every sensor on the host clock (the phone's).

A message can arrive late but never early. So the true line of host time against device time runs along the LOWER edge of the arrivals, and moments with a
Bluetooth backlog drop out by themselves. Each restart of a sensor (epoch) gets its own line. A device that silently loses samples, or whose clock is stepped,
shows a lasting jump of that lower edge; then the epoch is split and gets one line per piece (`t_from`, `t_to` in device seconds).

What this cannot see: the shortest delay itself. A message that takes 5 ms at best makes everything 5 ms late. Two boots of the same kind share that delay, so it
mostly cancels between them.
"""
from dataclasses import dataclass, replace

import numpy as np

from ..recording import Recording
from .types import ClockFit

PLACES = ("cuff", "shell", "leg", "ski", "body")  # where to look first when a side has several sensors
FLOOR = 0.008  # s: shortest one-way delay is unknown by about this much, and more cannot be promised from arrivals alone
WINDOW = 2.0, 30.0  # s: one best arrival is taken from every window, which holds about 6 arrivals within these limits
STEP = 0.015  # s: smaller lasting jumps are not split off but widen err_s
SURE_CUT = 12.0  # log likelihood ratio asked of a cut
SURE_STEP = 3.0  # the same for a step that the stamps show, so that its place and size are known
MIN_PIECE = 5  # windows
UNPLACED = 0.1  # s: a piece with a larger error is taken for a backlog if it can be, see _backlogs
HIDDEN = 0.05  # s: a clock step of this size could hide behind a backlog
MAX_RATE = 0.08  # a "device clock" further off than this is not a clock


class ClockError(ValueError):
    pass


def boots(recording):
    """The streams analysis uses: one per side, the cuff if there is one. A sensor worn once (side 'none') only if there is no left or right."""
    out = {}
    for s in recording.streams:
        if len(s.t) and s.head["place"] in PLACES:
            key = (PLACES.index(s.head["place"]), abs(s.head.get("x_m", 0.0)))
            if s.side not in out or key < out[s.side][0]:
                out[s.side] = (key, s)
    sides = [k for k in ("left", "right") if k in out] or [k for k in ("none",) if k in out]
    return [out[k][1] for k in sides]


def _slope(parts, span):
    """One clock rate for several pieces of one sensor's arrivals: the slope whose lines under the points lie closest to them on average (convex, so bisection works)."""
    parts = [(x - x.mean(), y) for x, y in parts if len(x) > 1]
    if not parts:
        return 0.0

    def cost(k):
        return sum((r - r.min()).sum() for r in (y - k * x for x, y in parts))
    k0 = float(np.median(np.concatenate([np.diff(y) / np.diff(x) for x, y in parts])))
    w = 0.5 / max(span, 1.0)
    lo, hi, g = k0 - 4 * w, k0 + 4 * w, (5 ** 0.5 - 1) / 2
    for _ in range(45):
        a, b = hi - g * (hi - lo), lo + g * (hi - lo)
        if cost(a) < cost(b):
            hi = b
        else:
            lo = a
    return (lo + hi) / 2


def _best(x, y):
    """Index of the least delayed arrival in every window, after removing a rough slope."""
    k = np.polyfit(x - x[0], y, 1)[0] if np.ptp(x) > 0 else 0.0
    size = min(np.clip(6 * np.ptp(x) / max(len(x) - 1, 1), *WINDOW), max(np.ptp(x) / 12, 1e-3))
    r, w = y - k * (x - x[0]), np.floor((x - x[0]) / size).astype(int)
    o = np.lexsort((r, w))
    return o[np.r_[True, np.diff(w[o]) != 0]]


def _excess(parts, span):
    """(sum of delays above the best lines, slope) for pieces that share one slope."""
    k = _slope(parts, span)
    return sum(float((y - k * x - (y - k * x).min()).sum()) for x, y in parts), k


def _split(x, y):
    """Cut positions (indices into the windows) where the lower edge jumps for good.

    One line or two? Delays are taken as exponential, so splitting n windows is worth n log(S1 / S2), S being the summed delay above one or two lines with the same
    slope. A cut needs more than SURE_CUT and a jump of at least STEP. A short stretch of LATE arrivals at an end is a backlog; a short stretch of early ones cannot be
    a backlog, so that is a step."""
    cuts = []

    def try_cut(a, b, c, s1, span):
        s2, k = _excess([(x[a:c], y[a:c]), (x[c:b], y[c:b])], span)
        r = y - k * (x - x[a])
        jump = float(r[c:b].min() - r[a:c].min())
        if abs(jump) < STEP or (c - a < MIN_PIECE and jump < 0) or (b - c < MIN_PIECE and jump > 0):
            return 0.0
        return (b - a) * np.log(s1 / max(s2, 1e-9 + 1e-3 * s1))

    def go(a, b):
        if b - a < MIN_PIECE + 2:
            return
        span = float(x[b - 1] - x[a])
        s1 = _excess([(x[a:b], y[a:b])], span)[0]
        stride = max(1, (b - a) // 40)
        tried = {c: try_cut(a, b, c, s1, span) for c in range(a + 2, b - 1, stride)}
        c = max(tried, key=tried.get)
        if stride > 1:
            tried |= {q: try_cut(a, b, q, s1, span) for q in range(max(a + 2, c - stride), min(b - 1, c + stride + 1))}
            c = max(tried, key=tried.get)
        if tried[c] > SURE_CUT:
            cuts.append(c)
            go(a, c), go(c, b)
    n, w = len(x), 2 * MIN_PIECE
    full = np.arange(n)
    if n >= MIN_PIECE + 2:  # leave out backlogs: windows that lie well above their neighbours on BOTH sides. After a step only one side is lower
        r = y - np.median(np.diff(y) / np.diff(x)) * (x - x[0])
        up = np.array([r[i] - max(r[max(0, i - w):i + 1].min(), r[i:i + w + 1].min()) for i in range(n)])
        full = np.flatnonzero(up <= 4 * np.median(up) + 0.02)
        x, y = x[full], y[full]
    go(0, len(x))
    cuts.sort()
    e = [0, *cuts, len(x)]
    return [int(full[c]) for c in cuts], _slope([(x[a:b], y[a:b]) for a, b in zip(e[:-1], e[1:])], float(np.ptp(x)))


def _fit(x, y, k, usual=0.0):
    """Offset and error bound of one piece without a jump, slope given. x device s, y host minus device s, usual: usual delay in the longest piece."""
    r = y - k * x
    c = float(r.min())
    spread = float(np.quantile(np.sort(r[_best(x, y)] - c), 0.75))  # how far a typical window's best arrival lies above the line
    few = max(0.5 * float(np.median(r - c)), usual) * min(1.0, 4 / len(x))
    return c, FLOOR + spread + few


def _put_back(fits, steps):
    """Fits in device time without its steps -> fits in the sensor's own stamps, one per stretch between two steps."""
    if not steps:
        return fits
    at = np.r_[-np.inf, [q[0] for q in steps], np.inf]
    moved = np.r_[0.0, np.cumsum([q[1] for q in steps])]
    out = []
    for f in fits:
        for a, b, d in zip(at[:-1], at[1:], moved):
            lo, hi = max(a, f.t_from + d), min(b, f.t_to + d)
            if lo < hi:
                out.append(ClockFit(f.side, f.epoch, f.offset - f.rate * d, f.rate, f.err_s, lo, hi))
    return out


def _backlogs(fits, p):
    """A piece whose own arrivals scatter so much that they cannot place it is a backlog, not a new clock: the messages waited, and the device clock ran on. If none of them is early by the
    line of a well placed neighbour, that line goes on through it. p: (device s, host s) of all arrivals of this restart. Changes fits."""
    for i, f in enumerate(fits):
        if not f.err_s > UNPLACED:
            continue
        q = p[(p[:, 0] >= f.t_from) & (p[:, 0] < f.t_to)]
        for g in sorted((fits[j] for j in (i - 1, i + 1) if 0 <= j < len(fits) and fits[j].err_s <= UNPLACED), key=lambda g: g.err_s):
            if len(q) and (q[:, 1] - g.offset - g.rate * q[:, 0]).min() > -g.err_s:
                f.offset, f.rate, f.err_s = g.offset, g.rate, g.err_s + HIDDEN
                break


def _stamp_steps(s, ep, p):
    """Clock steps that the stamps themselves show: device time runs on by more or less than the sample counter says, from one sample to the next. [(device s, step s)]. The same picture comes
    from a sensor that skipped samples without counting them; then the clock is right. The arrivals decide between the two, which they can do well once place and size are known."""
    if getattr(s, "index", None) is None:
        return []
    m = np.flatnonzero(s.epoch == ep)
    t, i = s.t[m], s.index[m]
    k = np.flatnonzero(np.diff(s.segment[m]))
    if not len(k) or len(p) < 8:
        return []
    d = np.diff(t) - np.median(np.diff(t) / np.maximum(np.diff(i), 1)) * np.diff(i)
    out = []
    for j in k:
        at = (t[j] + t[j + 1]) / 2
        near = p[np.abs(p[:, 0] - at) < 60]
        a, b = near[near[:, 0] < at], near[near[:, 0] >= at]
        if abs(d[j]) < STEP or min(len(a), len(b)) < 4:
            continue
        x, y = near[:, 0] - at, near[:, 1] - near[:, 0]
        w = _best(x, y)
        span = float(np.ptp(x))
        with_step = np.where(near[:, 0] < at, 0.0, d[j])
        one, two = (_excess([((x - q)[w], (y + q)[w])], span)[0] for q in (0.0, with_step))
        if len(w) * np.log(max(one, 1e-9) / max(two, 1e-9)) > SURE_STEP:
            out.append((float(at), float(d[j])))
    return out


def align(recording):
    """-> list of ClockFit, for every boot and restart. A clock that cannot be tied has err_s = inf and offset NaN; nothing is guessed."""
    out = []
    for s in boots(recording):
        per_epoch, steps = [], {}
        for ep in dict.fromkeys(s.epoch.tolist()):
            p = s.host_pairs[s.host_pairs[:, 0] == ep, 1:]
            p = p[np.isfinite(p).all(1)]
            if len(p):
                p = p[np.argsort(p[:, 0], kind="stable")]
            steps[ep] = _stamp_steps(s, ep, p)
            for at, d in steps[ep][::-1]:  # from here on in device time without its steps; put back at the end
                p[p[:, 0] >= at, 0] -= d
            per_epoch.append((ep, p))
        rate = None
        for ep, p in sorted(per_epoch, key=lambda q: -np.ptp(q[1][:, 0]) if len(q[1]) else 0):  # longest first: it teaches the short ones the clock rate
            fits = [ClockFit(s.side, int(ep), np.nan, 1.0, np.inf)]
            if len(p) >= 4:
                x0 = p[0, 0]
                x, y = p[:, 0] - x0, p[:, 1] - p[:, 0]
                b = np.sort(_best(x, y))
                cuts, k = _split(x[b], y[b])
                r = y - k * x
                edge = []
                for c, before, after in zip(cuts, [0, *cuts[:-1]], [*cuts[1:], len(b)]):
                    old, new = np.median(r[b][max(0, c - MIN_PIECE):c]), np.median(r[b][c:c + MIN_PIECE])
                    q = np.arange(b[before], b[after - 1] + 1)
                    low = q[r[q] < (old + new) / 2]  # these can only come from the side with the lower edge
                    if len(low) == 0:
                        i = b[c]
                    elif new > old:
                        i = low[-1] + 1
                    else:
                        i = low[0]
                    i = int(np.clip(i, 1, len(x) - 1))
                    edge.append((x[i - 1] + x[i]) / 2)
                edge = sorted(set(edge))
                lim = np.r_[-np.inf, edge, np.inf]
                parts = [(a, z, (x >= a) & (x < z)) for a, z in zip(lim[:-1], lim[1:])]
                parts = [q for q in parts if q[2].any()]
                fits = []
                if rate is None or np.ptp(x) > 60 and len(b) >= 8:
                    k = _slope([(x[b][m[b]], y[b][m[b]]) for _, _, m in parts], np.ptp(x))
                    rate = k if rate is None else rate
                else:
                    k = rate
                longest = max((m for _, _, m in parts), key=np.sum)
                usual = float(np.median(y[longest] - k * x[longest]) - (y[longest] - k * x[longest]).min())
                for a, z, m in parts:
                    c, err = _fit(x[m], y[m], k, usual)
                    err = err if abs(k) < MAX_RATE else np.inf
                    fits.append(ClockFit(s.side, int(ep), float(c - k * x0), float(1 + k), float(err), float(a + x0), float(z + x0)))
                _backlogs(fits, p)
            out += _put_back(fits, steps[ep])
    order = {s.side: i for i, s in enumerate(boots(recording))}
    return sorted(out, key=lambda c: (order[c.side], c.epoch, c.t_from))


def to_host(clocks, stream):
    """Host time and its 95 % bound for every sample of a stream. NaN and inf where the clock could not be tied. Samples on both sides of a clock step belong to
    different fits: see `pieces` before you filter or integrate."""
    t, err = np.full(len(stream.t), np.nan), np.full(len(stream.t), np.inf)
    for c in clocks:
        if c.side == stream.side and np.isfinite(c.err_s):
            m = (stream.epoch == c.epoch) & (stream.t >= c.t_from) & (stream.t < c.t_to)
            t[m], err[m] = c.offset + c.rate * stream.t[m], c.err_s
    return t, err


def pieces(clocks, stream):
    """Slices of a stream without a gap, a restart, a clock step or an untied clock: the only stretches that may be filtered or integrated."""
    t, _ = to_host(clocks, stream)
    n = len(t)
    if n == 0:
        return []
    cut = np.diff(stream.segment) != 0
    for c in clocks:
        if c.side == stream.side:
            inside = (stream.epoch == c.epoch) & (stream.t >= c.t_from) & (stream.t < c.t_to)
            cut |= np.diff(inside.astype(int)) != 0
    e = np.r_[0, np.flatnonzero(cut) + 1, n]
    return [slice(int(a), int(b)) for a, b in zip(e[:-1], e[1:]) if np.isfinite(t[a])]


CARRY = 0.32  # s: longest hole the estimators carry: one lost radio block. The recording keeps its hole
CARRY_FIT = 0.3  # s of signal on either side of a hole that the curve across it is fitted to
CARRY_DEG = 22.0, 0.3  # deg per second of hole, deg: rotation lost in a hole, rms about one axis. Holes cut into real recordings (leg, boots, skis, giant slalom): 2 at 0.1 s, 4 to 5 at 0.2, 5 to 7 at 0.3


def carry_error_deg(h):
    """What a carried hole of h seconds does to the orientation after it, rms deg about one axis. Measured by cutting holes into real recordings."""
    return CARRY_DEG[0] * np.asarray(h, float) + CARRY_DEG[1]


def holes(stream, longest=None):
    """Where samples are missing for at most `longest` s (CARRY) inside one unbroken run of the sensor's index: indices of the last sample before each hole."""
    longest = CARRY if longest is None else longest
    step, dt = np.diff(stream.index), np.diff(stream.t)
    return np.flatnonzero((np.diff(stream.segment) != 0) & (np.diff(stream.epoch) == 0) & (step > 1) & (dt > 0) & (dt <= longest))


def carry(recording, longest=None):
    """A copy for the ESTIMATORS in which holes of up to `longest` s (CARRY) are carried by a smooth curve (a cubic through the samples around them). The recording itself, the coverage and the
    gaps in the report stay as they are. Every carried hole costs carry_error_deg of orientation; whoever uses the copy must allow for that."""
    out = []
    for s in recording.streams:
        k = holes(s, longest) if len(s.t) > 8 else ()
        if not len(k):
            out.append(s)
            continue
        n = np.zeros(len(s.t) - 1, int)
        n[k] = np.diff(s.index)[k] - 1
        at = np.r_[0, np.cumsum(1 + n)]  # new place of every old sample
        u = np.arange(at[-1] + 1)
        old = np.searchsorted(at, u, "right") - 1
        t = np.interp(u, at, s.t)
        x = np.hstack([s.acc] + ([] if s.gyro is None else [s.gyro]))
        y = x[old]
        for i in k:
            new = np.arange(at[i] + 1, at[i + 1])
            mid, a, b = (s.t[i] + s.t[i + 1]) / 2, *np.searchsorted(s.t, (s.t[i] - CARRY_FIT, s.t[i + 1] + CARRY_FIT))
            tt, seg = s.t[a:b] - mid, s.segment[a:b]
            near = (seg == s.segment[i]) | (seg == s.segment[i + 1])
            left, right = (near & (tt < 0)).sum(), (near & (tt > 0)).sum()
            if min(left, right) >= 4:
                c = np.polynomial.polynomial.polyfit(tt[near] / CARRY_FIT, x[a:b][near], 3)
                y[new] = np.polynomial.polynomial.polyval((t[new] - mid) / CARRY_FIT, c).T
            else:
                y[new] = x[i] + ((t[new] - s.t[i]) / (s.t[i + 1] - s.t[i]))[:, None] * (x[i + 1] - x[i])
        cut = np.diff(s.segment) != 0
        cut[k] = False
        out.append(replace(s, t=t, t_raw=np.interp(u, at, s.t_raw), acc=y[:, :3], gyro=None if s.gyro is None else y[:, 3:], index=s.index[old] + u - at[old], epoch=s.epoch[old],
                           segment=np.r_[0, np.cumsum(cut)][old], clipped=s.clipped[old], temp_c=s.temp_c[old]))
    return Recording(recording.head, out, recording.gnss, recording.baro, recording.events, recording.bad_bytes)


def require(clocks, max_err_s=0.05):
    """Raise ClockError unless every sensor is tied to the host clock within max_err_s. Use it before comparing the two boots."""
    if not clocks:
        raise ClockError("no sensor data")
    bad = [f"{c.side} (restart {c.epoch}): {'cannot be tied' if not np.isfinite(c.err_s) else f'+-{c.err_s * 1000:.0f} ms'}" for c in clocks if not c.err_s <= max_err_s]
    if bad:
        raise ClockError("clocks are not good enough: " + "; ".join(bad))
    return clocks
