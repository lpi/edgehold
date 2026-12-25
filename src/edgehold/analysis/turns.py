"""Find descents and turns.

With a gyro. Two things happen in every turn, carved, skidded or in a wedge: the boot swings round (heading) and it tips over (tilt). Neither the mounting nor the
strap has to be known: "up" is the mean direction of the accelerometer over the run, and the long axis is the horizontal direction whose rotation runs in step
with the change of the turning rate. That also gives its sign, because a boot tipped to the right turns to the right.
  1. A turn is a swing of the heading by at least SWING. Heading comes from both boots together, so one boot may drop out.
  2. The switch between two turns is where the tilt passes the middle between its two extremes (analysis/types.py), per boot, then the mean of both boots.
  3. A swing whose tilt goes the wrong way, that the two boots do not share, or that stands alone, is not a turn: it is kept with low confidence.
Nothing is filtered, integrated or concluded across a stretch where no boot was recording.

Without a gyro the accelerometer still feels the load: a turn presses the skier into the snow, and the load drops at the switch. `_load_turns` counts and times turns
by that. It needs turns with some speed (carved, or brisk skidded ones); slow skidded and wedge turns barely change the load and are missed. Left and right cannot be
told apart, so `dir` only alternates, and confidence never passes 0.7.
"""
import numpy as np

from .align import boots, pieces, to_host
from .filters import lowpass
from .types import TurnSeg

RATE = 50.0  # Hz, common grid
SMOOTH = 1.5  # Hz
SMOOTH_YAW = 0.8  # Hz, for finding the swings only
SMOOTH_LOAD = 0.9  # Hz
DIP = 0.6  # m/s^2: usual swing of the load below which there is nothing to see
SWING = np.radians(14)  # smallest change of heading that counts as a turn
SWING_TIPPED = np.radians(8)  # enough if the boot also tips by TIPPED either side: very short turns hardly change the heading
TIPPED = np.radians(15)
TIP = np.radians(2.5)  # smallest tilt either side of the middle
DRIFT_S = 30.0  # gyro bias = mean rate over this long
SHORT, LONG = 0.45, 10.0  # s
LINK = 6.0  # s: a longer pause ends a group of linked turns
SMALL = 0.6  # turns at either end of a run with less than this share of its usual tilt, or as far off its usual length, are run-in or run-out
FLEX = np.radians(2.0)  # rms by which cuff bend lifts the long axis out of the snow plane
LEAN, LEAN_SD = np.radians(-10.0), np.radians(5.0)  # long axis against the mean force: snow and air brake a skier with about 0.05 to 0.25 of the load
PAUSE = 60.0  # s: a longer pause ends a descent
LAG_CLOCK = 0.04  # s: no lag between the boots is given if their clocks together are less sure than this. The smallest change of lag that means something is 0.06 s
SURE = 0.5  # confidence below this is "low_confidence"


def _mean_near(x, half):
    """Running mean over +-half samples that ignores NaN."""
    ok = np.isfinite(x)
    c = np.r_[0.0, np.cumsum(np.where(ok, x, 0.0))]
    k = np.r_[0, np.cumsum(ok)]
    i = np.arange(len(x))
    a, b = np.maximum(0, i - half), np.minimum(len(x), i + half + 1)
    return (c[b] - c[a]) / np.maximum(k[b] - k[a], 1)


def _runs(ok):
    """Slices where ok is True without a break."""
    d = np.diff(np.r_[0, np.asarray(ok, int), 0])
    return [slice(a, b) for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1))]


def _integral(x):
    """Integral over the grid; starts again from 0 after every gap, NaN inside gaps."""
    out = np.full(len(x), np.nan)
    for r in _runs(np.isfinite(x)):
        v = x[r]
        out[r] = np.r_[0.0, np.cumsum((v[1:] + v[:-1]) / 2)] / RATE
    return out


def zigzag(x, h):
    """Alternating extremes of x that differ by at least h: list of (index, +1 top or -1 bottom). x without NaN."""
    out, hi, lo, d = [], 0, 0, 0
    for i, v in enumerate(x):
        if v > x[hi]:
            hi = i
        if v < x[lo]:
            lo = i
        if d >= 0 and v < x[hi] - h:
            out.append((hi, 1))
            d, lo = -1, i
        elif d <= 0 and v > x[lo] + h:
            out.append((lo, -1))
            d, hi = 1, i
    if out:  # the last leg, if it is long enough
        i, s = out[-1]
        j = i + int(np.argmin(x[i:]) if s > 0 else np.argmax(x[i:]))
        if abs(x[j] - x[i]) >= h:
            out.append((j, -s))
    return out


class _Boot:
    """One sensor on the common grid. Arrays are NaN where it was not recording."""

    def __init__(self, stream, clocks, t0, n):
        self.side, self.gyro = stream.side, stream.gyro is not None
        g = t0 + np.arange(n) / RATE
        k = 6 if self.gyro else 3
        x = np.full((n, k), np.nan)
        self.rough = np.full(n, np.nan)  # shaking above SMOOTH, m/s^2
        self.clipped = np.zeros(n)
        self.err = np.full(n, np.nan)
        th, err = to_host(clocks, stream)
        for s in pieces(clocks, stream):
            t = th[s]
            if len(t) < 5 or t[-1] - t[0] < 1.0:
                continue
            fs = (len(t) - 1) / (t[-1] - t[0])
            v = np.hstack([stream.acc[s]] + ([stream.gyro[s]] if self.gyro else []))
            low = lowpass(v, fs, SMOOTH)
            i = np.arange(np.searchsorted(g, t[0]), np.searchsorted(g, t[-1], "right"))
            for c in range(k):
                x[i, c] = np.interp(g[i], t, low[:, c])
            sh = np.sqrt(np.maximum(lowpass(((v[:, :3] - low[:, :3]) ** 2).sum(1), fs, 0.5), 0))
            self.rough[i] = np.interp(g[i], t, sh)
            self.err[i] = err[s][0]
            self.clipped[i] = np.interp(g[i], t, stream.clipped[s].astype(float))
        self.acc, self.w = x[:, :3], x[:, 3:] if self.gyro else None
        self.ok = np.isfinite(x[:, 0])

    def axes(self, use, axis=None):
        """Learn up and forward from the samples in `use`, then roll rate (about forward) and yaw rate (about up), bias removed."""
        use = use & self.ok
        self.good = use.sum() > 3 * RATE
        if not self.good:
            return
        up = self.acc[use].mean(0)
        self.up = up / np.linalg.norm(up)
        half = int(DRIFT_S / 2 * RATE)
        w = np.stack([c - _mean_near(np.where(use, c, np.nan), half) for c in self.w.T], 1)
        yaw = w @ self.up
        # A right turn has tilt > 0 and yaw rate < 0, both about a sine: so roll rate runs with minus the slope of the yaw rate. This gives the sign and a first guess.
        slope = np.full(len(w), np.nan)
        for r in _runs(self.ok):
            if r.stop - r.start > 2 * RATE:
                slope[r] = np.gradient(lowpass(yaw[r], RATE, 0.8)) * RATE
        m = use & np.isfinite(slope)
        c = -((w - np.outer(yaw, self.up))[m].T @ slope[m])
        guess = c / max(np.linalg.norm(c), 1e-12)
        if axis is None:
            axis = guess
            for _ in range(2):
                axis = _sweep_axis(w + self._pitch(w, axis, use, half), use, guess, self.up)
        elif axis @ guess < 0:
            axis = -axis
        self.fwd = np.asarray(axis, float)
        z = self.up - (self.up @ self.fwd) * self.fwd  # a skier at steady speed is braked, so "up" leans back by about the slope angle; the long axis is better known
        self.up = z / np.linalg.norm(z)
        self.yaw, self.roll = w @ self.up, w @ self.fwd
        self.tilt = _integral(self.roll)


    def _pitch(self, w, fwd, use, half):
        """Taking the mean off the gyro removes its bias, but also something real: a tipped boot that turns always pitches the same way, left and right turns alike
        (turning rate times sin(tilt)). This gives that part back, worked out from roll and yaw, whose own means are truly zero."""
        z = self.up - (self.up @ fwd) * fwd
        z /= np.linalg.norm(z)
        tilt = _integral(w @ fwd)
        tilt = np.clip(tilt - _mean_near(tilt, int(4 * RATE)), -1.2, 1.2)
        real = _mean_near(np.where(use, (w @ z) * np.tan(tilt), np.nan), half)
        return np.outer(real, np.cross(z, fwd))


def _sweep_axis(w, use, fwd, up, window=6.0, step=5):
    """Refine the long axis. Two things are known about it: it stays in one plane, the snow, while the boot swings (as far as the cuff does not bend), and it
    points above the plane square to the mean force by about the angle of braking. With small swings the first says little, and the second decides."""
    q = []
    dt = step / RATE
    for r in _runs(use):
        for a in range(r.start, r.stop - int(window * RATE) + 1, int(window * RATE)):
            v = w[a:a + int(window * RATE)]
            v = v[:len(v) // step * step].reshape(-1, step, 3).mean(1) * dt
            ang = np.linalg.norm(v, axis=1)
            k = v / np.maximum(ang, 1e-12)[:, None]
            K = np.zeros((len(v), 3, 3))
            K[:, 0, 1], K[:, 0, 2], K[:, 1, 2] = -k[:, 2], k[:, 1], -k[:, 0]
            K -= K.transpose(0, 2, 1)
            d = np.eye(3) + np.sin(ang)[:, None, None] * K + (1 - np.cos(ang))[:, None, None] * K @ K
            R = [np.eye(3)]
            for m in d:
                R.append(R[-1] @ m)
            q.append(np.array(R))
    if not q:
        return fwd
    R = np.array(q)  # window, time, 3, 3: sensor to the window's start frame
    M = np.einsum("wtia,wtjb->wijab", R, R) / R.shape[1]
    keep = np.ones(len(R), bool)

    def cost(u):
        u = u / np.linalg.norm(u)
        e = np.linalg.eigvalsh(np.einsum("wijab,a,b->wij", M, u, u))  # smallest: mean square distance from the best plane
        return e

    def score(p):
        x = u(p) / np.linalg.norm(u(p))
        return float(cost(x)[keep, 0].mean()) / FLEX**2 + ((np.arcsin(np.clip(x @ up, -1, 1)) - LEAN) / LEAN_SD) ** 2

    side = np.linalg.svd(fwd[None])[2][1:]
    u = lambda p: fwd + p @ side  # noqa: E731
    best = None
    for start in [np.zeros(2)] + [0.35 * np.array([np.cos(a), np.sin(a)]) for a in np.arange(4) * np.pi / 2]:
        p, h = start, 0.02
        for it in range(12):
            e = cost(u(p))
            keep = e[:, 1] > np.sin(np.radians(6)) ** 2  # without a swing there is no plane
            if not keep.any():
                break
            keep &= e[:, 0] <= 4 * np.median(e[keep, 0]) + 1e-6  # falls and lifts fit no plane
            f = score
            f0, E = f(p), np.eye(2) * h
            up_, dn = np.array([f(p + d) for d in E]), np.array([f(p - d) for d in E])
            g, H = (up_ - dn) / (2 * h), np.diag((up_ + dn - 2 * f0) / h**2)
            H[0, 1] = H[1, 0] = (f(p + E[0] + E[1]) - f(p + E[0] - E[1]) - f(p - E[0] + E[1]) + f(p - E[0] - E[1])) / (4 * h * h)
            v, V = np.linalg.eigh(H)
            d = -V @ ((V.T @ g) / np.maximum(np.abs(v), 1e-3 * np.abs(v).max() + 1e-12))
            d *= min(1.0, 0.25 / max(np.linalg.norm(d), 1e-12))
            while f(p + d) > f0 and np.linalg.norm(d) > 1e-5:
                d = d / 2
            p = p + d
            if np.linalg.norm(d) < 1e-4:
                break
        if keep.any():
            v = score(p)
            if np.linalg.norm(p) < 1.2 and (best is None or v < best[0] - 0.05):
                best = (v, u(p) / np.linalg.norm(u(p)))
    return fwd if best is None else best[1]


def _crossing(tilt, a, b, near=np.nan):
    """Time index where tilt passes the middle between its values at a and b. NaN if a gap lies between them. If it wavers there: the crossing closest to `near`, or
    else the steepest."""
    a, b = int(a), int(b)
    x = tilt[a:b + 1]
    if len(x) < 3 or not np.isfinite(x).all():
        return np.nan
    y = (x - (x[0] + x[-1]) / 2) * np.sign(x[-1] - x[0])
    q = np.flatnonzero((y[:-1] < 0) & (y[1:] >= 0))
    if len(q) == 0:
        return np.nan
    if np.isfinite(near):
        q = q[np.argmin(np.abs(a + q - near))]
    else:
        q = q[np.argmax(np.abs(y[np.minimum(q + 5, len(y) - 1)] - y[np.maximum(q - 5, 0)]))]
    return a + q + y[q] / (y[q] - y[q + 1])


def _extreme(tilt, a, b, sign, whole=False):
    """Index of the largest sign * tilt from a to b. whole: None if any of it is missing, because the true extreme may lie in the gap."""
    x = tilt[int(a):int(b) + 1] * sign
    if not np.isfinite(x).any() or (whole and not np.isfinite(x).all()):
        return None
    return int(a) + int(np.nanargmax(x))


def _mean(x):
    x = np.asarray(x, float)
    return float(np.nanmean(x)) if np.isfinite(x).any() else np.nan


def _nanmean0(x):
    ok = np.isfinite(x)
    n = ok.sum(0)
    return np.where(n > 0, np.where(ok, x, 0).sum(0) / np.maximum(n, 1), np.nan)


def _load(recording, clocks):
    ss = [s for s in boots(recording)]
    span = [th[np.isfinite(th)][[0, -1]] for s in ss for th in [to_host(clocks, s)[0]] if np.isfinite(th).any()]
    if not span:
        return [], 0.0, 0
    t0 = min(x[0] for x in span)
    n = int((max(x[1] for x in span) - t0) * RATE) + 1
    return [_Boot(s, clocks, t0, n) for s in ss], t0, n


def _agree(a, b):
    """Correlation, NaN if there is nothing to compare."""
    m = np.isfinite(a) & np.isfinite(b)
    if m.sum() < 0.4 * RATE:
        return np.nan
    a, b = a[m], b[m]
    return float(a @ b / max(np.sqrt((a @ a) * (b @ b)), 1e-12))


def _merge(z, head, tilt):
    """Drop small swings that the tilt does not confirm: they are wobbles inside a longer turn. z: extremes of the heading."""
    z = list(z)
    while len(z) > 1:
        small = []
        for i in range(len(z) - 1):
            (a, s), (b, _) = z[i], z[i + 1]
            size = abs(head[b] - head[a])
            if size < SWING:
                late = b + (b - a) // 2
                p = np.nanmax(s * tilt[a:late + 1])
                before = np.nanmin(s * tilt[z[i - 1][0] if i else max(a - (b - a), 0):a + 1])
                after = np.nanmin(s * tilt[b:(z[i + 2][0] if i + 2 < len(z) else b + (b - a)) + 1])
                if not p - max(before, after) > 2 * TIPPED:
                    small.append((size, i))
        if not small:
            break
        i = min(small)[1]
        if i == 0:
            z = z[1:]
        elif i == len(z) - 2:
            z = z[:-1]
        else:
            z = z[:i] + z[i + 2:]
    return z


def _gyro_turns(bs, n, axis):
    """All swings of the heading as dicts on the grid, unjudged."""
    active = np.zeros(n, bool)
    for b in bs:  # first pass: anything that moves
        active |= np.nan_to_num(np.linalg.norm(b.w, axis=1)) > np.radians(4)
    active = _mean_near(active.astype(float), int(2 * RATE)) > 0
    for b in bs:
        b.axes(active, axis.get(b.side))
    bs = [b for b in bs if b.good]
    if not bs:
        return []
    yaw = _nanmean0(np.stack([b.yaw for b in bs]))
    slow = np.full(n, np.nan)
    for r in _runs(np.isfinite(yaw)):
        slow[r] = lowpass(yaw[r], RATE, SMOOTH_YAW)
    head = _integral(slow)
    tilt = _integral(_nanmean0(np.stack([b.roll for b in bs])))
    out = []
    for r in _runs(np.isfinite(yaw)):
        z = _merge([(i + r.start, s) for i, s in zigzag(head[r], SWING_TIPPED)], head, tilt)
        k = len(z) - 1
        if k < 1:
            continue
        # tilt extreme of every swing. The boot often starts to swing before it tips, so look a little beyond the end of the swing.
        sw = [dict(a=z[i][0], b=z[i + 1][0], dir=-z[i][1], run=r) for i in range(k)]  # dir +1: left turn (heading grows, tilt goes negative)
        for i, q in enumerate(sw):
            late = 0.5 * min(q["b"] - q["a"], sw[i + 1]["b"] - sw[i + 1]["a"]) if i + 1 < k else 0.5 * (q["b"] - q["a"])
            q["end"] = min(r.stop - 1, q["b"] + int(late))
            q["p"] = _extreme(tilt, q["a"], q["end"], -q["dir"])
            q["ps"] = [_extreme(b.tilt, q["a"], q["end"], -q["dir"], whole=len(bs) > 1) for b in bs]
        for i, q in enumerate(sw):
            q["first"], q["last"] = i == 0, i == k - 1
            q["touch0"], q["touch1"] = q["a"] - r.start < 0.2 * RATE and q["first"], r.stop - 1 - q["b"] < RATE and q["last"]
            q["lost"] = min(q["p"] - r.start, r.stop - 1 - q["p"]) < 0.15 * RATE  # its true peak may lie in the gap, and then the switch beside it is wrong too
        # switches: before the first swing, between swings, after the last
        cut, each = [], []
        for i in range(k + 1):
            if i == 0:
                quiet, pre = max(r.start, sw[0]["a"] - int(RATE)), sw[0]
                lo, hi = _extreme(tilt, quiet, pre["a"], pre["dir"]), pre["p"]
                c = _crossing(tilt, lo, hi) if lo is not None and hi is not None else np.nan
                per = [np.nan] * len(bs)
            elif i == k:
                q = sw[-1]
                hi = _extreme(tilt, q["p"], min(r.stop - 1, q["end"] + int(RATE)), q["dir"])
                c = _crossing(tilt, q["p"], hi) if hi is not None else np.nan
                per = [np.nan] * len(bs)
            else:
                p, q = sw[i - 1], sw[i]
                all_ = _crossing(tilt, p["p"], q["p"])
                per = [_crossing(b.tilt, u, v, all_) if u is not None and v is not None and v > u else np.nan for b, u, v in zip(bs, p["ps"], q["ps"])]
                c = _mean(per) if np.isfinite(per).all() else all_
                if not np.isfinite(c):
                    c = _mean(per)
                if abs(tilt[p["p"]] - tilt[q["p"]]) < 2 * TIP:  # a gentle wedge: no tilt to speak of, so the swing itself marks the switch
                    c = np.nan
            if not np.isfinite(c):
                c = z[i][0]
            cut.append(c)
            each.append(per)
        for i in range(1, k + 1):
            cut[i] = max(cut[i], cut[i - 1] + 1)
        for i, q in enumerate(sw):
            u, v = cut[i], cut[i + 1]
            q["t0"], q["t1"], q["cuts"] = u, v, each[i]
            s = slice(int(u), int(v) + 2)
            x, h = tilt[s], head[q["a"]:q["b"] + 1]
            ends = (tilt[int(u)] + tilt[min(int(v), n - 1)]) / 2
            q["tip"] = float(-q["dir"] * (tilt[q["p"]] - ends))
            q["swing"] = float(abs(h[-1] - h[0]))
            q["agree"], q["share"] = np.nan, [float(np.isfinite(b.tilt[s]).mean()) for b in bs]
            if len(bs) == 2:
                # over one more half turn on each side, so that the swing itself is seen and not only its middle
                pad = (int(v) - int(u)) // 2
                e = slice(max(0, int(u) - pad), int(v) + pad)
                q["agree"] = min(_agree(bs[0].roll[e], bs[1].roll[e]), _agree(bs[0].yaw[e], bs[1].yaw[e]))
            q["clip"] = float(np.mean([np.nan_to_num(b.clipped[s]).mean() for b in bs]))
            q["sides"] = [b.side for b in bs]
            q["clock"] = float(np.sqrt(sum(np.nanmax(np.r_[b.err[s], 0]) ** 2 for b in bs)))
        out.append(sw)
    return out


def _ramp(x, lo, hi):
    return float(np.clip((x - lo) / (hi - lo), 0, 1))


def _judge(chain, t0):
    """Confidence, reasons and TurnSeg for the swings of one unbroken stretch."""
    out = []
    ok = []
    for q in chain:
        d = (q["t1"] - q["t0"]) / RATE
        c = max(0.25 + 0.75 * _ramp(q["swing"], SWING, 2 * SWING), _ramp(q["tip"], TIPPED / 2, 1.5 * TIPPED))
        c *= max(_ramp(q["tip"], 0, 2 * TIP), 0.7 * _ramp(q["swing"], 2 * SWING, 4 * SWING))
        if np.isfinite(q["agree"]):
            c *= _ramp(q["agree"], -0.1, 0.4)
        c *= _ramp(d, SHORT / 2, SHORT) * (1 - _ramp(d, LONG, 2.5 * LONG))
        q["conf"], q["dur"] = c, d
        ok.append(c >= SURE)
    for i, q in enumerate(chain):
        near = [j for j in (i - 1, i + 1) if 0 <= j < len(chain) and ok[j] and chain[j]["dur"] < LONG]
        if not near:
            q["conf"] *= 0.4  # a turn that stands alone is as likely a stop or a step round
    groups = []  # linked turns; a pause or a doubtful swing between them starts a new group
    for q in chain:
        if q["conf"] >= SURE:
            if groups and q["t0"] - groups[-1][-1]["t1"] < LINK * RATE:
                groups[-1].append(q)
            else:
                groups.append([q])
    for sure in groups:  # run-in and run-out: the first and last turn, and further ones as long as they are clearly smaller, longer or shorter
        size, usual = np.median([q["tip"] for q in sure]), np.median([q["dur"] for q in sure])
        for word, part in (("exit", sure[::-1]), ("entry", sure)):
            for i, q in enumerate(part):
                if i and q["tip"] >= SMALL * size and SMALL * usual <= q["dur"] <= usual / SMALL:
                    break
                q["edge"] = word
    for i, q in enumerate(chain):
        why = ""
        if q["conf"] < SURE:
            why = "low_confidence"
        elif q["touch0"] or q["touch1"] or any(p["lost"] for p in chain[max(0, i - 1):i + 2]):
            why = "gap"
        elif q.get("edge"):
            why = q["edge"]
        elif q["dur"] > LONG:
            why = "slow"
        elif q["clip"] > 0.05:
            why = "rough"
        lag = np.nan
        if q["sides"] == ["left", "right"] and np.isfinite(q["cuts"]).all():
            lag = (q["cuts"][0] - q["cuts"][1]) / RATE
            lag = lag if abs(lag) < 0.5 * q["dur"] and q["clock"] < LAG_CLOCK else np.nan
        out.append(TurnSeg(float(t0 + q["t0"] / RATE), float(t0 + q["t1"] / RATE), "left" if q["dir"] > 0 else "right", round(q["conf"], 3), float(lag), why, float(t0 + q["a"] / RATE)))
    return out


def _load_turns(bs, n, t0):
    """Turns from the load alone: from one dip of the mean force to the next."""
    mag = [np.linalg.norm(b.acc, axis=1) for b in bs]
    out = []
    for r in _runs(np.isfinite(_nanmean0(np.stack(mag)))):
        if r.stop - r.start < 4 * RATE:
            continue
        one = []  # each boot by itself: its own scale error must not make a step where the other one drops out
        for m in mag:
            x = np.full(n, np.nan)
            for q in _runs(np.isfinite(m[r])):
                q = slice(q.start + r.start, q.stop + r.start)
                x[q] = lowpass(m[q], RATE, SMOOTH_LOAD)
            one.append(x - _mean_near(x, int(3 * RATE)))
        x = _nanmean0(np.stack(one))[r]
        usual = np.sqrt(_mean_near(x**2, int(20 * RATE)))
        dips = [i for i, s in zigzag(x / np.maximum(usual, DIP), 1.0) if s < 0]
        segs, side = [], 1
        for a, b in zip(dips[:-1], dips[1:]):
            d, side = (b - a) / RATE, -side
            rise = min(x[a:b].max() - x[a], x[a:b].max() - x[b])
            c = 0.7 * _ramp(rise, 0.5 * DIP, 2.5 * DIP) ** 0.5 * _ramp(d, SHORT, 1.5 * SHORT) * (1 - _ramp(d, 0.8 * LONG, 1.4 * LONG))
            if len(bs) == 2:
                g = _agree(one[0][r][max(0, a - 25):b + 25], one[1][r][max(0, a - 25):b + 25])
                c *= _ramp(g, -0.3, 0.2) if np.isfinite(g) else 1.0  # skating and walking load the boots in turn
            segs.append(dict(t0=a + r.start, t1=b + r.start, dir=side, conf=c, dur=d))
        for i, q in enumerate(segs):  # turns come in rows of similar length; single bumps do not
            near = [p for p in segs[max(0, i - 2):i + 3] if p is not q and p["conf"] >= SURE and 0.4 < p["dur"] / q["dur"] < 2.5]
            if len(near) < 2:
                q["row"] = 0.5
        for q in segs:
            q["conf"] *= q.get("row", 1.0)
        sure = [q["conf"] >= SURE for q in segs]
        for i, q in enumerate(segs):
            why = "" if sure[i] else "low_confidence"
            if not why and (i == 0 or not sure[i - 1]):
                why = "entry"
            elif not why and (i == len(segs) - 1 or not sure[i + 1]):
                why = "exit"
            out.append(TurnSeg(float(t0 + q["t0"] / RATE), float(t0 + q["t1"] / RATE), "left" if q["dir"] > 0 else "right", round(q["conf"], 3), excluded=why))
    return out


def find_descents(recording, clocks, turns=None):
    """-> list of (t0, t1), host s: stretches of skiing. Known by their turns: at least two sure ones, pauses of up to PAUSE included. A straight run without a turn is
    not reported, and neither is a lift."""
    out = []
    for x in find_turns(recording, clocks) if turns is None else turns:
        if x.excluded == "low_confidence":
            continue
        if out and x.t0 - out[-1][1] < PAUSE:
            out[-1][1:] = [x.t1, out[-1][2] + 1]
        else:
            out.append([x.t0, x.t1, 1])
    return [(float(a), float(b)) for a, b, n in out if n >= 2]


def find_turns(recording, clocks, attitude=None):
    """-> list of TurnSeg in time order, on the host clock. Turns with a reason in `excluded` are real or possible turns that must not feed a metric."""
    bs, t0, n = _load(recording, clocks)
    if not bs:
        return []
    axis = {}
    if attitude:
        axis = {k: v.axis for k, v in attitude.items() if v is not None and np.isfinite(v.axis).all()}
    if all(b.gyro for b in bs):
        out = []
        for chain in _gyro_turns(bs, n, axis):
            out += _judge(chain, t0)
        return out
    return _load_turns(bs, n, t0)
