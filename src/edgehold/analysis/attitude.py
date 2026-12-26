"""Boot tilt through a turn from a strapped-on sensor (SPEC.md sections 3 and 8). numpy only.

How it works, one boot at a time:
1. Gyro bias over time, from moments when the boot is truly still and from the run itself: the force on the boot, turned into a fixed frame and
   summed up, must equal gravity plus a velocity that points roughly where the ski points.
2. The gyro is integrated inside each unbroken segment. Nothing crosses a gap.
3. Only skiing teaches the mounting: stretches where the boot tips to the side slowly and in step with its turning rate, and where the phone, if it knows, says "faster than 3 m/s and not
   climbing". Walking, lifts and queues in the same file are left out. That step also shows which side is left, and so which end is the toe.
   The ski's long axis is the direction, fixed in the sensor, that stays in the snow surface while the ski turns. It is fitted together with a forward bend of the cuff that
   grows with the tilt. With small tilts the two look alike, so the fit also knows that a ski points downhill by about the slope. Pooled over the day through `mount`.
4. The snow plane at each moment is the plane that the long axis sweeps in the seconds around it. No sweep, no plane, no tilt.
5. tilt = asin(n . y), y being the ski's left. Which way "left" points (a roll about the long axis) cannot be found from turns.

What it cannot know, whatever the filter: a constant roll of the strap, cuff bend in step with heading, sideways cuff bend, the plane while going
straight. reference "boot" puts zero at the middle of the range. That REMOVES a steady wedge and a true left/right difference. They are listed in
quality["withheld"]; they are not zero. reference "flat" needs stops at opposite headings that hang together in one stretch of signal.
If the sensor turns on the boot during a recording, the part before and the part after disagree, and the boots with each other: then nothing is given.
"""
from __future__ import annotations

import numpy as np

from ..frames import G
from .filters import find_peaks, lowpass
from .types import Attitude

D = np.pi / 180
PRIOR = 0.06  # weight of the phone's slope beside the plane fit, see _slope_prior
WIN = 4.0  # s, length of the windows in which the long axis must stay in one plane
SPAN = 6.0  # s, full width of the bell in which the snow plane is fitted around each moment
SKIRT = (2.5, 0.3)  # a bell this many times wider is mixed in, up to this weight, only where the narrow one sees too little change of heading
UNCLEAR, UNCLEAR_ALL = 15 * D, 30 * D  # a long axis less sure than this (95 %) gives no angles: in pitch, which spoils edge travel, and in any direction. Tilt does not mind a twist
MIN_SWEEP = 0.03  # smaller in-plane eigenvalue: +-14 deg of sine-shaped heading change
WORK_HZ = 25.0  # attitude is thinned to this rate for the fits; integration always uses every sample
CHUNK = 30.0  # s, longest stretch over which one bias is assumed inside the velocity fit
DRIFT = 0.02 * D  # rad/s per sqrt(s), how fast a gyro bias may wander: 0.3 deg/s in 4 minutes
STILL_S = 2.0
WANDER = 0.4 * D  # rad, how far a "still" boot may still creep during a stop
TRUST = 0.02  # the run-only bias was 4 to 8 times further from the resting bias than its formal error on 18 real ski-runs (docs/streams/b1-attitude.md)
GAIN = 0.05  # how wrong the gyro scale may be. A 10 % gain error looks like 2.5 deg/s of bias about the ski's sideways axis, so the run alone must not claim to tell them apart
SLIP = 2.5  # m/s, how far the boot's velocity may be from pointing along the ski
# Which part of a recording is skiing. In a ski turn the boot tips to the side IN STEP with its turning rate, both slowly. Walking rocks it forwards and back, fast.
SKI_WIN, SKI_WIN_SLOW, SKI_HOP = 8.0, 24.0, 2.0  # s
SLOW_HZ = 0.8  # ski turns are slower than this, steps in ski boots mostly faster
SKI = dict(step=0.35, share=0.7, tip=3 * D, yaw=4 * D)  # correlation of tilt and turning rate, share of the tilt that is slow, rms tilt, rms turning rate (rad/s)
FAST, FIXES = 3.0, 11.0  # m/s, s: the phone's median speed over this long; single fixes are off by metres per second
CLIMB = 0.7  # m/s upwards over 30 s: a lift
SAME_LEFT = 35 * D  # windows whose "left" is further than this from the common one do not vote
# The long axis: what is known besides "it stays in the snow"
PLANE_SD, LOOKS = 1.5 * D, 4.0  # how far the axis really leaves the plane, and the most independent looks we claim: a bending cuff does not average out
SLOPE, SLOPE_SD, SLOPE_SD_GNSS = 11 * D, 6 * D, 3.5 * D  # the ski points downhill by about the slope: assumed, and with the phone's height
WINDING = 0.88  # the ski winds more than the track, so on average it points down a little less steeply than the track falls
BEND, BEND_SD = 3 * D, 6 * D  # forward bend of the cuff at a usual peak tilt. Real shins against boot soles (suit, giant slalom): -5 to +18 deg
STEP_SD = 1.5 * D  # forward bend in step with edge (not with its size): looks exactly like a twisted sensor, by this over the sine of the peak tilt
LEFT_SD = 12 * D
PULL = -0.1 * G  # below zero by more than tilt and offset errors explain. One real ski unit reached -0.15 to -0.3 g; every other real file stays above +0.1
# Has the sensor moved? Smaller changes are what healthy real recordings show
MOVED = np.array([11.5, 12.5, 12.5]) * D  # pitch, twist, roll, one boot against the other. How often they cry wolf: docs/streams/b2-attitude.md
MOVED_ALONE = np.array([18.0, 15.0, 15.0]) * D  # the same with a single boot
MOVED_AXIS = 12 * D  # the long axis against a carried mounting
STAYED = 8 * D  # a sensor that turned by 20 deg does not look this much the same at rest
DAY_ZERO = 3 * D  # how far the middle of the range may wander from run to run on a sensor that stays put
TRAVEL_ERR = 4.0  # deg: edge travel less sure than this is not shown
ROUND = 120 * D  # two stops at headings this far apart make a side slope cancel
ONE_STOP = 30 * D  # the skier shuffles on the spot by less than this
HOLE, HOLE_RATE, HOLE_ERR = 1.5, 10 * D, 25 * D  # s, rad/s, rad: a heading is carried over holes this short, at this error per second, up to this much
WITHHELD = ("wedge_deg", "lr_edge_diff_deg", "peak_edge_deg")  # names of report.METRICS
ALL_ANGLES = ["edge_travel_deg", "boot_lag_s", "inside_ski_slope", *WITHHELD]


# ---------------------------------------------------------------- rotations
def _qmul(a, b):
    aw, ax, ay, az = np.moveaxis(a, -1, 0)
    bw, bx, by, bz = np.moveaxis(b, -1, 0)
    return np.stack([aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw], -1)


def _matrix(q):
    w, x, y, z = np.moveaxis(q, -1, 0)
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y),
                     2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                     2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1).reshape(q.shape[:-1] + (3, 3))


def rotation_steps(t, w):
    """Rotation vector of each step from sampled body rates: cubic through four samples, plus the coning term. At 25 Hz this matters."""
    h = np.diff(t)[:, None]
    s = (w[1:] + w[:-1]) / 2
    if len(w) > 3:
        s[1:-1] = (13 * (w[1:-2] + w[2:-1]) - w[:-3] - w[3:]) / 24
    return h * s + h * h / 12 * np.cross(w[:-1], w[1:])


def integrate(t, w):
    """Rotation matrices sensor -> frame of the first sample. Cumulative product done in blocks, so it is quick without compiled code."""
    n = len(t)
    if n < 2:
        return np.broadcast_to(np.eye(3), (n, 3, 3)).copy()
    r = rotation_steps(t, w)
    a = np.linalg.norm(r, axis=1, keepdims=True)
    d = np.concatenate([np.cos(a / 2), 0.5 * np.sinc(a / (2 * np.pi)) * r], 1)
    m = int(np.ceil(np.sqrt(n)))
    one = np.array([1.0, 0, 0, 0])
    b = np.vstack([one, d, np.broadcast_to(one, (m * m - n, 4))]).reshape(m, m, 4)
    for j in range(1, m):
        b[:, j] = _qmul(b[:, j - 1], b[:, j])
    start = b[:, -1].copy()
    for i in range(1, m):
        start[i] = _qmul(start[i - 1], start[i])
    b[1:] = _qmul(start[:-1, None], b[1:])
    q = b.reshape(-1, 4)[:n]
    return _matrix(q / np.linalg.norm(q, axis=1, keepdims=True))


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _skew(v):
    o = np.zeros(v.shape[:-1])
    x, y, z = np.moveaxis(v, -1, 0)
    return np.stack([o, -z, y, z, o, -x, -y, x, o], -1).reshape(v.shape[:-1] + (3, 3))


# ---------------------------------------------------------------- stillness and bias
def still_moments(t, acc, gyro, segments):
    """Stretches where the boot does not move: list of (t0, t1, mean gyro, its error, up in sensor axes).
    Judged on quarter-second means, so sensor noise does not hide stillness; a slow turn shows as gravity moving in the sensor."""
    out = []
    for g in segments:
        tt = t[g]
        if len(tt) < 8 or tt[-1] - tt[0] < STILL_S:
            continue
        k = ((tt - tt[0]) / 0.25).astype(int)
        cnt = np.bincount(k)
        mean = lambda x: np.stack([np.bincount(k, c) for c in x.T], 1) / np.maximum(cnt, 1)[:, None]
        w, f = mean(gyro[g]), mean(acc[g])
        nb = round(STILL_S / 0.25)
        if len(w) < nb:
            continue
        roll = lambda x: np.lib.stride_tricks.sliding_window_view(x, nb, 0)
        ws, fs = roll(w), roll(f)
        fm = fs.mean(-1)
        shift = np.linalg.norm(fs[..., nb // 2:].mean(-1) - fs[..., :nb // 2].mean(-1), axis=1)
        ok = (ws.std(-1).max(1) < 0.4 * D) & (fs.std(-1).max(1) < 0.15) & (shift < 0.1) & (abs(np.linalg.norm(fm, axis=1) - G) < 0.7)
        q = np.zeros(len(w), bool)
        for i in np.flatnonzero(ok):
            q[i:i + nb] = True
        e = np.flatnonzero(np.diff(np.r_[False, q, False].astype(int)))
        for a, b in zip(e[::2], e[1::2]):
            for c in range(a, b, 80):  # a long stop is cut into 20 s pieces so that drift is followed
                d = b if b - c < 120 else c + 80
                T = (d - c) * 0.25
                mw, mf = w[c:d].mean(0), f[c:d].mean(0)
                err = np.hypot(WANDER / T, w[c:d].std(0).max() / np.sqrt(max(T, 1)))
                out.append((tt[0] + c * 0.25, tt[0] + d * 0.25, mw, float(err), mf / np.linalg.norm(mf)))
                if d == b:
                    break
    return out


class _Bias:
    """Slowly wandering gyro bias, straight lines between knots."""

    def __init__(self, t=None, b=None):
        self.t, self.b = (np.zeros(1), np.zeros((1, 3))) if t is None or not len(t) else (np.asarray(t), np.asarray(b))

    def __call__(self, t):
        return np.stack([np.interp(t, self.t, c) for c in self.b.T], 1)


def _smooth_bias(obs, prior=3.0 * D):
    """obs: (time, bias, 3x3 information). A wandering bias (DRIFT) seen through all of them."""
    if not obs:
        return _Bias()
    obs = sorted(obs, key=lambda o: o[0])
    n, t = len(obs), np.array([o[0] for o in obs])
    A, y = np.zeros((3 * n, 3 * n)), np.zeros(3 * n)
    for i, (_, b, info) in enumerate(obs):
        s = slice(3 * i, 3 * i + 3)
        A[s, s] += info + np.eye(3) / prior**2 / n
        y[s] += info @ b
        if i:
            k = np.eye(3) / (DRIFT**2 * max(t[i] - t[i - 1], 0.5))
            p = slice(3 * i - 3, 3 * i)
            A[s, s] += k
            A[p, p] += k
            A[s, p] -= k
            A[p, s] -= k
    return _Bias(t, np.linalg.solve(A, y).reshape(n, 3))


def velocity_fit(t, R, F, x, speed=None, still=None, extra=None, sd=0.1):
    """What gravity and the ski's direction say about a stretch that was integrated with a slightly wrong bias.

    F is the force R f in the frame of the stretch. Its integral is g u t + v(t) - v(0), and v points along the ski apart from SLIP. A bias error db turns R by -P db,
    P = integral of R. That is linear in (db, extra, u, v0, speed curve). speed: known speed (m/s) or NaN; still: mask of samples at rest.
    extra: (T,3,k) further error rates in sensor axes, such as the rate itself for a gain error, each of size sd. Returns (params, information, residual m/s)."""
    dt = np.diff(t, prepend=t[0])
    J = R if extra is None else np.concatenate([R, R @ extra], 2)
    P = np.cumsum(J * dt[:, None, None], 0)
    V = np.cumsum(F * dt[:, None], 0)
    B = np.cumsum(_skew(F) @ P * dt[:, None, None], 0)
    k = slice(len(t) // 400, None, max(1, len(t) // 200))
    tk, ax = t[k] - t[0], (R @ x)[k]
    # Unknown speed: a smooth curve (constant plus cosines down to 6 s), added to the measured or guessed one, plus 1.5 m/s of scatter
    s0, wide = np.full(len(tk), 8.0), 8.0
    if speed is not None:
        ok = np.isfinite(speed[k])
        if ok.mean() > 0.5:
            s0, wide = np.interp(tk, tk[ok], speed[k][ok]), 1.5
    nb = 1 + int(min(10, tk[-1] / 3))
    C = np.cos(np.pi * tk[:, None] / max(tk[-1], 1) * np.arange(nb))
    go = np.ones(len(tk))
    sl, ss = np.full(len(tk), SLIP), np.full(len(tk), 1.5)
    if still is not None:
        go = np.where(still[k], 0.0, 1.0)
        sl, ss = np.where(still[k], 0.1, sl), np.where(still[k], 0.1, ss)
    one = np.broadcast_to(np.eye(3), (len(tk), 3, 3))
    H = np.concatenate([B[k], -G * tk[:, None, None] * np.eye(3), one, -ax[:, :, None] * (C * go[:, None])[:, None]], 2)
    W = (np.eye(3) - ax[:, :, None] * ax[:, None]) / sl[:, None, None]**2 + ax[:, :, None] * ax[:, None] / ss[:, None, None]**2
    y = (s0 * go)[:, None] * ax - V[k]
    look = min(1.0, max(float(np.median(np.diff(tk))), 1e-3))
    W = W * look  # neighbouring knots share their slip error: count one independent look per second
    m = B.shape[2]
    n = H.shape[2]
    r = np.ones(len(tk))
    N0 = np.zeros(n)
    N0[:3] = 1e-2 / (3 * D)**2
    N0[3:m] = 1 / sd**2
    N0[m + 6:] = 1 / (wide / np.maximum(1, np.arange(nb)))**2
    N0 = np.diag(N0)
    for _ in range(6):
        HW = np.einsum("nki,nkl,n->nil", H, W, r)
        N = np.einsum("nil,nlj->ij", HW, H) + N0
        p = np.linalg.solve(N + 1e-9 * np.eye(n), np.einsum("nil,nl->i", HW, y))
        e = np.einsum("nij,j->ni", H, p) - y
        c = np.sqrt(np.einsum("ni,nij,nj->n", e, W, e))
        r = 1 / np.maximum(1, c / (2 * np.sqrt(look)))
    return p, N, float(np.sqrt(np.average((e**2).sum(1), weights=r)))


# ---------------------------------------------------------------- the ski's long axis
def _tensors(R, t, bend):
    """Mean of C_ij C_kl over each window of WIN seconds, hop WIN / 2, with C = [R, bend R] (3 x 6), the middle sample of each window, and its length. Even spacing assumed."""
    n = int(round(WIN * (len(t) - 1) / (t[-1] - t[0])))
    if n < 8 or len(t) < n:
        return np.zeros((0, 3, 6, 3, 6)), np.zeros(0, int), 0
    a = np.arange(0, len(t) - n + 1, max(1, n // 2))
    C = np.concatenate([R, bend[:, None, None] * R], 2).reshape(-1, 18)[a[:, None] + np.arange(n)]
    return (C.transpose(0, 2, 1) @ C / n).reshape(-1, 3, 6, 3, 6), a + n // 2, n


def _low_eigenvalues(S):
    """Smallest and middle eigenvalue of symmetric 3x3 matrices, closed form: far quicker than a library call for thousands of them."""
    a, b, c, d, e, f = S[..., 0, 0], S[..., 1, 1], S[..., 2, 2], S[..., 0, 1], S[..., 0, 2], S[..., 1, 2]
    q = (a + b + c) / 3
    a, b, c = a - q, b - q, c - q
    p = np.sqrt(np.maximum((a * a + b * b + c * c + 2 * (d * d + e * e + f * f)) / 6, 1e-30))
    det = a * (b * c - f * f) - d * (d * c - f * e) + e * (d * f - b * e)
    ph = np.arccos(np.clip(det / (2 * p**3), -1, 1)) / 3
    lo = q + 2 * p * np.cos(ph + 2 * np.pi / 3)
    return lo, 3 * q - lo - (q + 2 * p * np.cos(ph))


def _axis_cost(M, a):
    """(out-of-plane, in-plane) eigenvalues for every window (rows) and candidate (columns). a: (c, 6), the axis and the bend times the way it bends."""
    aa = (a[:, :, None] * a[:, None]).reshape(len(a), -1)
    M4 = M.transpose(0, 1, 3, 2, 4).reshape(len(M), 9, -1)  # w, ik, jl
    return _low_eigenvalues((M4 @ aa.T).transpose(0, 2, 1).reshape(len(M), len(a), 3, 3))


def fit_axis(M, dips, start, up, dip_sd, left=None, bend=(BEND, BEND_SD), looks=LOOKS):
    """The ski's long axis in the sensor and the forward bend of the cuff, together.

    The axis stays in one plane per window. With small tilts that alone cannot tell a cuff that bends with every turn from an axis that points up or down by a lot
    (5 deg of bend at 20 deg of tilt look like 40 deg), so what else is known goes in: dips, one row per window as from _Boot.windows: a ski points
    downhill by about the slope, on average, give or take dip_sd. left: the sensor's left as the turns show it. bend: expected size at a usual peak tilt and its sd.
    Returns dict(axis, bend, cov 2x2 along (pitch, twist), residual, windows) or None."""
    if len(M) < 2:
        return None
    M, a, K = np.asarray(M), _unit(np.asarray(start, float)), bend[0]
    dips = np.mean(dips, 0)
    U, Us, dip = dips[:3], dips[3:6], dips[6]
    soft = np.sin(4 * D)**2

    def frame(a):
        z = _unit(up - (up @ a) * a)
        return z, np.cross(z, a)

    def vectors(p):  # p: (c, 3) steps along pitch, twist and bend
        z, y = frame(a)
        x = _unit(a + p[:, :1] * z + p[:, 1:2] * y)
        zz = _unit(up - (x @ up)[:, None] * x)
        return x, np.hstack([x, (K + p[:, 2:]) * zz])

    def rest(p):
        x, v = vectors(p)
        c = ((v[:, :3] @ U + v[:, 3:] @ Us + dip) / dip_sd)**2 + ((K + p[:, 2] - bend[0]) / bend[1])**2
        return c if left is None else c + (x @ left / LEFT_SD)**2

    h = 0.02
    S = np.array([(0, 0, 0), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1), (1, 1, 0), (-1, -1, 0), (1, 0, 1), (-1, 0, -1), (0, 1, 1), (0, -1, -1)], float) * h
    last = np.inf
    for _ in range(20):  # Newton from a stencil
        lo, mid = _axis_cost(M, vectors(S)[1])
        use = mid[:, 0] >= MIN_SWEEP
        w = np.where(use, 1 / (1 + np.maximum(lo[:, 0], 0) / soft)**2, 0)
        if use.sum() < 2:
            return None
        n = min(w.sum() / 2, looks)
        J = n * (w @ lo) / w.sum() / PLANE_SD**2 + rest(S)
        g = (J[1:7:2] - J[2:7:2]) / (2 * h)
        H = np.diag((J[1:7:2] + J[2:7:2] - 2 * J[0]) / h**2)
        for (i, j), k in zip(((0, 1), (0, 2), (1, 2)), (7, 9, 11)):
            e = lambda q: J[1 + 2 * q] + J[2 + 2 * q]
            H[i, j] = H[j, i] = (J[k] + J[k + 1] - e(i) - e(j) + 2 * J[0]) / (2 * h * h)
        lam, V = np.linalg.eigh(H)
        lam = np.maximum(abs(lam), 1.0)
        step = -V @ ((V.T @ g) / lam)
        size = np.linalg.norm(step)
        step *= min(1, 0.15 / max(size, 1e-12))
        a, K = vectors(step[None])[0][0], K + step[2]
        if size < 1e-4 or size > 0.9 * last and size < 2e-3:
            break
        last = size
    cov = 2 * (V / lam) @ V.T
    return dict(axis=a, bend=float(K), cov=cov[:2, :2], residual=float(np.arcsin(np.sqrt(np.median(np.maximum(lo[use, 0], 0))))), windows=int(use.sum()))


# ---------------------------------------------------------------- the snow plane
def _bell(x, k):
    """Weighted running sums of the columns of x."""
    pad = len(k) // 2
    y = np.vstack([np.zeros((pad, x.shape[1])), x, np.zeros((pad, x.shape[1]))])
    return np.stack([np.convolve(c, k, "valid") for c in y.T], 1)


def snow_plane(X, up, fs, span=None, prior=None):
    """Normal of the plane swept by the long axis around each moment. X: (T,3) long axis in the segment frame at fs Hz, up: (T,3) or (3,), only for the sign.
    Returns (normal, spread) with spread the in-plane eigenvalue that MIN_SWEEP is about. prior: (T,3,3) extra information, optional."""
    iu = np.triu_indices(3)
    P = np.hstack([X[:, iu[0]] * X[:, iu[1]], np.ones((len(X), 1))])

    def moments(width):
        h = max(1, int(round(width * fs / 2)))
        k = 0.5 + 0.5 * np.cos(np.pi * np.arange(-h, h + 1) / (h + 1))
        s = _bell(P, k)
        A = np.empty((len(X), 3, 3))
        A[:, iu[0], iu[1]] = A[:, iu[1], iu[0]] = s[:, :6] / s[:, 6:]
        return A, s[:, 6] / k.sum()

    span = span or SPAN
    A, full = moments(span)
    W, _ = moments(span * SKIRT[0])
    near = _low_eigenvalues(A)[1]
    spread = np.maximum(near, _low_eigenvalues(W)[1])
    A = A + (SKIRT[1] * np.clip(1 - near / (2 * MIN_SWEEP), 0, 1))[:, None, None] * W
    if prior is not None:
        A = A + prior
    n = np.linalg.eigh(A)[1][..., 0]
    n *= np.where((n * up).sum(-1) < 0, -1.0, 1.0)[:, None]
    return n, np.where(full >= 0.45, spread, 0.0)


# ---------------------------------------------------------------- one boot
class _Boot:
    """A stream with its segments integrated. Everything later works on the thinned copy."""

    def __init__(self, stream, clocks, periods, speed=None, gate=None, slope=None):
        self.s, self.side = stream, stream.side
        self.t, self.known, self.segment = _host_time(stream, clocks)
        c = np.flatnonzero(np.diff(self.segment)) + 1
        self.segs = [slice(a, b) for a, b in zip(np.r_[0, c], np.r_[c, len(self.t)])]
        self.speed, self.gate, self.slope = speed, gate, slope
        self.still = still_moments(self.t, stream.acc, stream.gyro, self.segs)
        self.bias = _smooth_bias([(0.5 * (a + b), w, np.eye(3) / e**2) for a, b, w, e, _ in self.still])
        self.periods = periods  # times of mount_changed. The phone repeats old ones in every file, so the mounting a file starts with need not be number 0
        self.first = int(self.period(self.t[0]))
        self.pulled = False  # True: this accelerometer cannot be trusted while skiing
        self.integrate()

    def integrate(self):
        s = self.s
        self.R = np.empty((len(self.t), 3, 3))
        w = s.gyro - self.bias(self.t)
        for g in self.segs:
            self.R[g] = integrate(self.t[g], w[g])
        self.thin = []
        for g in self.segs:
            T = self.t[g.stop - 1] - self.t[g.start]
            if T >= 2.0:
                m = max(1, int(round((g.stop - g.start) / T / WORK_HZ)))
                self.thin.append(np.arange(g.start, g.stop, m))
        self.bend = np.zeros(len(self.t))  # shape of the cuff's forward bend: (tilt / usual peak)^2, once a tilt is known
        self.find_skiing()

    def period(self, t):
        return np.searchsorted(self.periods, t, side="right")

    def find_skiing(self):
        """Mark the samples where the boot turns on skis, and note which way "left" is there. Turns of 6 s and more need longer windows: with half a turn in it a window
        points anywhere. They are tried when the usual ones do not agree."""
        self.skiing, self.rows = self._skiing(SKI_WIN)
        share = _common_left(self.rows)[1]
        if share < 0.75 and self.rows:
            mask, rows = self._skiing(SKI_WIN_SLOW)
            if _common_left(rows)[1] > share + 0.1:
                self.skiing, self.rows = mask, rows

    def _skiing(self, width):
        """Needs no mounting: gravity seen by the sensor is the tilt, and in a ski turn it swings slowly and in step with the turning rate.
        Returns the mask and rows (time, left (3), weight), one per window that looks like skiing."""
        skiing, rows = np.zeros(len(self.t), bool), []
        for i in self.thin:
            T = self.t[i[-1]] - self.t[i[0]]
            if T < width / 2:
                continue
            fs = (len(i) - 1) / T
            F = np.einsum("nij,nj->ni", self.R[i], self.s.acc[i])
            h = int(width / 2 * fs)
            up = np.einsum("nji,nj->ni", self.R[i], _unit(_bell(F, 0.5 + 0.5 * np.cos(np.pi * np.arange(-h, h + 1) / (h + 1)))))
            yaw = ((self.s.gyro[i] - self.bias(self.t[i])) * up).sum(1)
            slow, turn = lowpass(up, fs, SLOW_HZ), lowpass(yaw, fs, SLOW_HZ)
            n = min(len(i), int(width * fs))
            starts = list(range(0, len(i) - n + 1, max(1, int(SKI_HOP * fs))))
            if starts[-1] < len(i) - n:
                starts.append(len(i) - n)
            for a in starts:
                k = slice(a, a + n)
                u, w = slow[k] - slow[k].mean(0), turn[k] - turn[k].mean()
                c = -(u.T @ w)
                left = c / max(np.linalg.norm(c), 1e-12)  # tipped right (left side up) turns right (rate below 0)
                tip, rate = u @ left, np.sqrt((w @ w) / n)
                step = -(tip @ w) / max(np.sqrt((tip @ tip) * (w @ w)), 1e-12)
                size = np.sqrt((tip @ tip) / n)
                share = (u**2).sum() / max(((up[k] - up[k].mean(0))**2).sum(), 1e-12)
                tm = self.t[i[a + n // 2]]
                if step < SKI["step"] or share < SKI["share"] or size < SKI["tip"] or rate < SKI["yaw"] or self.gate is not None and not self.gate(tm):
                    continue
                rows.append((tm, left, step * size))
                q = max(1, int(SKI_HOP * fs))  # the middle of the window, or up to the end of the stretch
                skiing[i[0 if a == 0 else a + n // 2 - q]:i[len(i) - 1 if a + n >= len(i) else a + n // 2 + q] + 1] = True
        return skiing, rows

    def windows(self, p):
        """(tensors, times, dips) of all windows of skiing in mounting period p. Dips are what says how far the axis points below the horizon: mean direction of the force, mean bend x
        force (both in the sensor), sine of the slope. Over a few turns the force averages to straight up; on drawn turns and real shins that was good to 2 deg, twice as
        good as the up that fit_velocity finds, and it does not lean on the gyro staying true across a slip."""
        M, tm, U = [], [], []
        for i in self.thin:
            i = i[self.period(self.t[i]) == p]
            for a, b in _spans(self.skiing[i]):
                j = i[a:b]
                if len(j) > 2 and self.t[j[-1]] - self.t[j[0]] >= WIN * 0.95:
                    m, k, n = _tensors(self.R[j], self.t[j], self.bend[j])
                    if not n:
                        continue
                    M += list(m)
                    tm += list(self.t[j[k]])
                    u = np.einsum("nji,nj->ni", self.R[j], self.force[j])
                    d = WINDING * np.sin(np.full(len(j), np.nan) if self.slope is None else self.slope(self.t[j]))
                    c = np.vstack([np.zeros(7), np.cumsum(np.hstack([u, self.bend[j, None] * u, np.where(np.isfinite(d), d, np.sin(SLOPE))[:, None]]), 0)])
                    U += list((c[k - n // 2 + n] - c[k - n // 2]) / n)
        return M, tm, U

    def shape_bend(self, axes):
        """After a first axis: how the tilt runs, hence how a cuff that gives way under load would bend. Clipped at twice the usual peak."""
        push = []
        for p, ax in enumerate(axes):
            if ax is None:
                continue
            y, z = _sides(ax["axis"], ax["up"])
            for i, n, spread, fs, _ in _planes(self, p, ax):
                h = max(1, int(0.25 * fs))
                f = np.einsum("nij,nj->n", n[:, :, None] * self.R[i], self.s.acc[i])
                push.append((np.convolve(f, np.ones(2 * h + 1) / (2 * h + 1), "same"))[(spread >= MIN_SWEEP) & self.skiing[i]])
            parts = [(i, _roll(self.R[i], n, y, z)[0], (spread >= MIN_SWEEP) & self.skiing[i]) for i, n, spread, _, _ in _planes(self, p, ax)]
            r = np.concatenate([r[ok] for _, r, ok in parts]) if parts else np.zeros(0)
            if len(r) < 50:
                continue
            lo, hi = np.percentile(r, [5, 95])
            ax["tip"] = (hi - lo) / 2  # usual peak tilt
            for i, r, ok in parts:
                v = np.interp(np.arange(len(r)), np.flatnonzero(ok), r[ok]) if ok.any() else np.full(len(r), (hi + lo) / 2)
                full = np.arange(i[0], i[-1] + 1)
                self.bend[full] = np.interp(full, i, np.minimum(((v - (hi + lo) / 2) / max(ax["tip"], 5 * D))**2, 2.0))
        push = np.concatenate(push) if push else np.zeros(0)
        self.pulls = len(push) > 200 and float(np.percentile(push, 1)) < PULL  # over half a second snow only pushes. If not, this accelerometer errs when it is shaken

    def peaks(self, p, ax, y, z, parts=None):
        """Peaks of the tilt while skiing in mounting period p, one list per unbroken stretch: (time, tilt about the given left, +1 right-hand or -1 left-hand)."""
        out = []
        for i, n, spread, fs, _ in _planes(self, p, ax) if parts is None else parts:
            ok = (spread >= MIN_SWEEP) & self.skiing[i]
            r = _roll(self.R[i], n, y, z)[0]
            for a, c in _spans(ok):
                if c - a > 2 * fs:
                    v = np.unwrap(r[a:c])
                    out.append(_swings(self.t[i[a:c]], v - 2 * np.pi * np.round(np.median(v) / (2 * np.pi)), fs))  # unwrap starts at the first sample, which may be a turn off
        return out

    def mean_up(self, p):
        """Mean force direction in the sensor: roughly out of the boot, whatever the skier does."""
        m = self.period(self.t) == p
        if (m & self.skiing).any():
            m &= self.skiing
        return _unit(self.s.acc[m].mean(0)) if m.any() else np.array([0, 0, 1.0])

    def fit_velocity(self, axis_of, update=True):
        """Up direction in every stretch, and what the run itself says about the bias. update: adopt that bias and integrate again."""
        obs = [(0.5 * (a + b), w, np.eye(3) / e**2) for a, b, w, e, _ in self.still]
        rest = np.zeros(len(self.t), bool)
        for a, b, *_ in self.still:
            rest[np.searchsorted(self.t, a):np.searchsorted(self.t, b)] = True
        self.up, self.fits = np.full((len(self.t), 3), np.nan), []
        self.force = np.full((len(self.t), 3), np.nan)  # direction of the force averaged over about 4 s: rough, but always near the snow normal
        for g in self.segs:
            F = np.einsum("nij,nj->ni", self.R[g], self.s.acc[g])
            T = self.t[g.stop - 1] - self.t[g.start]
            m = max(1, int((g.stop - g.start) / max(T, 0.1) / 10))  # thinned to about 10 Hz
            c = np.add.reduceat(F, np.arange(0, len(F), m), 0)
            k = np.hanning(min(2 * len(c) + 1, 85))[1:-1]
            j = np.minimum(np.arange(len(F)) / m, len(c) - 1)
            self.force[g] = self.up[g] = _unit(np.stack([np.interp(j, np.arange(len(c)), y) for y in _bell(c, k).T], 1))
            T = self.t[g.stop - 1] - self.t[g.start]
            if T < 8:
                continue
            edges = np.linspace(g.start, g.stop, int(np.ceil(T / CHUNK)) + 1).astype(int)
            for a, b in zip(edges[:-1], edges[1:]):
                tm = 0.5 * (self.t[a] + self.t[b - 1])
                x = axis_of(tm)
                if x is None:
                    continue
                m = max(1, int((b - a) / (self.t[b - 1] - self.t[a]) / 90))
                i = a + np.arange((b - a) // m) * m
                R0 = self.R[a]
                F = np.einsum("nij,nj->ni", self.R[a:a + len(i) * m], self.s.acc[a:a + len(i) * m]).reshape(-1, m, 3).mean(1) @ R0
                sp = None if self.speed is None else self.speed(self.t[i])
                w = self.s.gyro[i] - self.bias(self.t[i])
                p, N, res = velocity_fit(self.t[i], R0.T @ self.R[i], F, x, sp, rest[i], w[:, :, None], GAIN)
                S = N[:3, :3] - N[:3, 3:] @ np.linalg.solve(N[3:, 3:], N[3:, :3])
                obs.append((tm, self.bias(np.array([tm]))[0] + p[:3], TRUST * S))
                u = R0 @ p[4:7]
                if abs(np.linalg.norm(u) - 1) < 0.07 and np.median(self.force[a:b] @ _unit(u)) > np.cos(20 * D):
                    self.up[a:b] = _unit(u)  # a wrong gain or bias shows as gravity of the wrong size; then the mean force is the safer answer
                self.fits.append((tm, p[:4], res, float(np.linalg.norm(p[4:7]))))
        if update:
            self.bias = _smooth_bias(obs)
            self.integrate()

    def solve(self, mount):
        """Axis per mounting period, bias and up, going round until they agree."""
        n = len(self.periods) + 1
        self.axes = [None] * n
        self.fit_velocity(lambda t: None, update=False)  # only the direction of the mean force
        for k in range(3):
            self.axes = [_axis_for(self, p, mount) for p in range(n)]
            of = lambda t: (self.axes[self.period(t)] or {}).get("axis")
            self.fit_velocity(of, update=k < 2)
            self.shape_bend(self.axes)
        self.pulled = self.pulls  # judged once, on an axis that is already good; on a poor one any force seems to pull
        for _ in range(3):  # tilt, bend and axis go on settling after bias and up have
            self.axes = [_axis_for(self, p, mount) for p in range(n)]
            self.shape_bend(self.axes)
        for ax in self.axes:
            if ax is not None and "tip" not in ax:  # no skiing in this file itself
                tips = [o.axes[o.first]["tip"] for o in self.pool if o.axes[o.first] and "tip" in o.axes[o.first]]
                ax.update(dict(tip=float(np.median(tips))) if tips else {})
            if ax is not None and not ax["given"]:
                ax["err"] = _axis_error(ax)
        return self


def _host_time(stream, clocks):
    """(time, known, segment). Time is the host clock where align() could tie it. A restart it refused keeps running on its own time so that the maths
    works, but known is False there and nothing is reported. Where the fit changes inside a segment the device lost samples in silence: a gap."""
    t, known, piece = stream.t.copy(), np.ones(len(stream.t), bool), np.zeros(len(stream.t), int)
    fits = [c for c in clocks or () if c.side == stream.side]
    k, end = 0, None
    for ep in dict.fromkeys(stream.epoch.tolist()):
        m = np.flatnonzero(stream.epoch == ep)
        td, done = stream.t[m], np.zeros(len(m), bool)
        for c in (c for c in fits if c.epoch == ep):
            q = (td >= getattr(c, "t_from", -np.inf)) & (td < getattr(c, "t_to", np.inf)) & ~done
            if np.isfinite(c.err_s) and np.isfinite(c.offset):
                t[m[q]] = c.offset + c.rate * td[q]
                k += 1
                piece[m[q]], done = k, done | q
        if clocks is None:
            p = stream.host_pairs[stream.host_pairs[:, 0] == ep]
            t[m] += np.percentile(p[:, 2] - p[:, 1], 5) if len(p) else 0.0
            done[:] = True
        if not done.all():
            k += 1
            piece[m[~done]] = k
            t[m[~done]] = td[~done] - td[~done][0] + (0.0 if end is None else end + 60.0)
        known[m] = done
        end = t[m].max()
    return t, known, np.r_[0, np.cumsum((np.diff(stream.segment) != 0) | (np.diff(piece) != 0))] if len(t) else piece


def _speed(rec):
    g = rec.gnss
    ok = np.isfinite(g[:, 4]) if len(g) else np.zeros(0, bool)
    if ok.sum() < 5:
        return None
    t, v = g[ok, 0], g[ok, 4]
    return lambda x: np.where(np.min(np.abs(x[:, None] - t[np.clip(np.searchsorted(t, x)[:, None] + np.array([-1, 0]), 0, len(t) - 1)]), 1) < 3,
                              np.interp(x, t, v), np.nan)


def _gate(rec):
    """time -> may this be skiing, as far as the phone knows? The median speed over FIXES seconds must pass FAST and the height must not climb. True where it knows nothing."""
    g = rec.gnss
    g = g[np.isfinite(g[:, 4])] if len(g) else g
    if len(g) < 5:
        return None

    def f(x):
        k = abs(g[:, 0] - x) <= FIXES / 2
        if k.sum() < 4:
            return True
        c = g[(abs(g[:, 0] - x) <= 15) & np.isfinite(g[:, 3])]
        up = np.polyfit(c[:, 0] - x, c[:, 3], 1)[0] if len(c) > 10 and np.ptp(c[:, 0]) > 15 else 0.0
        return bool(np.median(g[k, 4]) > FAST and up < CLIMB)
    return f


def _sides(x, up):
    """Left and base vectors for a long axis, taking `up` as roughly out of the boot. The roll about x is arbitrary."""
    y = _unit(np.cross(up, x))
    return y, np.cross(x, y)


def _roll(R, n, y, z):
    ns = np.einsum("nji,nj->ni", R, n)  # snow normal in sensor axes
    return np.arctan2(ns @ y, ns @ z), ns


def _swings(t, roll, fs, least=12 * D):
    """Peaks to either side of a tilt trace, in time order: (time, height, +1 right-hand or -1 left-hand)."""
    x = lowpass(roll, fs, min(2.0, 0.4 * fs))
    d = max(1, int(0.5 * fs))
    return sorted((float(t[i]), float(x[i]), k) for k in (1, -1) for i in find_peaks(k * x, d, least))


def _middle(right, left):
    """Middle of the range from the peaks on both sides, and its standard error."""
    if not len(right) or not len(left):
        return np.nan, np.nan
    if min(len(right), len(left)) < 2:
        return 0.5 * (np.median(right) + np.median(left)), 4 * D  # one peak on a side: enough to go on, too little to judge the spread
    se = lambda v: 1.25 * 1.48 * np.median(abs(v - np.median(v))) / np.sqrt(len(v))
    return 0.5 * (np.median(right) + np.median(left)), 0.5 * float(np.hypot(se(right), se(left)))


def attitude(recording, clocks=None, mount=None, history=(), gnss=False):
    """Attitude of each boot in the recording: dict side -> Attitude, one value per sample of that boot's stream, times on the host clock.

    clocks: list of ClockFit from analysis.align; None uses the earliest host arrivals (tests only). mount: what learn_mount returned, to keep one
    mounting over the day. history: earlier (recording, clocks) pairs to pool the long axis and the zero with, when no mount is given.
    gnss: use the phone's descent as a weak prior on the snow plane.

    quality, all errors 95 %:
      trust           "ok"; "unsure": a carried mounting does not fit, only travel may be shown; "no": reference is "none" and nothing may be shown
      withheld        names of report.METRICS that nobody may compute from this
      reasons         short sentences for the skier, the most important first
      axis_err_deg    long axis in any direction. Large with small tilts. pitch_err_deg is the part that matters for tilt
      travel_err_deg  what that does to edge travel. A sideways bend of the cuff, about +1 deg in our sensor model, comes on top and cannot be seen
      zero_err_deg    for reference "boot" it only says how well the middle of the range repeats
      slip_t, slip_deg    host time at which the sensor turned on the boot, good to 5 to 10 s, and by how much; None if nothing was seen. slip_checked: False if there was too
                      little skiing to notice 20 deg
      with mount=:    axis_shift_deg, zero_shift_deg against the carried mounting, each with its _err_deg. moved: the axis no longer fits. The zero is for the caller to
                      judge over both boots, because a steady wedge moves it too
      accelerometer_ok    False if it says that the snow pulled on the ski, which snow cannot do
      skiing_s        seconds taken for skiing; bend_deg: fitted forward bend at a usual peak tilt; mount: what learn_mount returns, None if trust is "no"."""
    out, mids = list(_each(recording, clocks, mount, history)), {}
    for s, b in out:
        if not isinstance(b, str):
            mids[s.side] = np.vstack([np.zeros((0, 2)), *(_mids(b.peaks(p, ax, *_sides(ax["axis"], ax["up"]))) for p, ax in enumerate(b.axes) if ax)])
    slips, told = _slips({s.side: b for s, b in out if s.side in mids}, mids)
    return {s.side: _empty(s, b) if isinstance(b, str) else _attitude(b, recording if gnss else None, slips.get(s.side), told) for s, b in out}


def _phone(rec):
    return _speed(rec), _gate(rec), _descent(rec)


def _each(recording, clocks, mount, history):
    seen = set()
    for s in sorted(recording.streams, key=lambda s: s.head["place"] != "cuff"):
        if s.side not in ("left", "right") or s.side in seen:
            continue
        seen.add(s.side)
        if s.gyro is None:
            yield s, "No gyro: tilt cannot be followed through a turn"
        elif len(s.t) < 16:
            yield s, "Too few samples"
        else:
            ev = sorted(e["t_host_ns"] * 1e-9 for e in recording.events if e.get("type") == "mount_changed")
            b = _Boot(s, clocks, np.array(ev), *_phone(recording))
            b.pool = [_Boot(h, c, np.zeros(0), *_phone(r)) for r, c in history for h in r.streams
                      if h.side == s.side and h.head["place"] == s.head["place"] and h.gyro is not None and len(h.t) >= 16]
            for o in b.pool:
                o.pool = []
                o.solve(None)
            yield s, b.solve(mount)


def solved(recording, clocks=None, mount=None):
    """The inner state per boot (bias, attitude, up), for baselines and diagnostics."""
    return {s.side: b for s, b in _each(recording, clocks, mount, ()) if not isinstance(b, str)}


def learn_mount(recordings, clocks=None):
    """Pool one mounting over several recordings of the same day: dict side -> plain dict that JSON can hold. Pass it back as mount=."""
    pairs = list(zip(recordings, clocks or [None] * len(recordings)))
    a = attitude(*pairs[-1], history=pairs[:-1])
    return {side: x.quality["mount"] for side, x in a.items() if x.quality.get("mount")}


def _empty(s, why):
    nan = np.full(len(s.t), np.nan)
    return Attitude(s.side, s.t.copy(), nan, nan.copy(), s.segment, np.full(3, np.nan), "none", np.full(3, np.nan),
                    dict(valid=0.0, reasons=[why], withheld=ALL_ANGLES, mount=None, trust="no", axis_err_deg=np.nan, travel_err_deg=np.nan, slip_t=None, slip_deg=0.0, slip_checked=False, accelerometer_ok=True, moved=False, skiing_s=0.0))


def _common_left(rows):
    """The "left" that most windows of skiing (rows of find_skiing) agree on, and their share by weight."""
    if not rows:
        return None, 0.0
    L, w = np.array([r[1] for r in rows]), np.array([r[2] for r in rows])
    near = L @ L.T > np.cos(SAME_LEFT)
    k = near[np.argmax(near @ w)]
    return _unit((L[k] * w[k, None]).sum(0)), float(w[k].sum() / w.sum())


def _axis_for(b, p, mount):
    """Long axis for mounting period p from its skiing, pooled with the day's earlier recordings (or taken from `mount`) in the period the file starts with. None: no skiing found."""
    given = (mount or {}).get(b.side) if p == b.first else None
    M, tm, U = b.windows(p)
    rows = [r for r in b.rows if b.period(r[0]) == p]
    up = b.mean_up(p)
    for o in b.pool if p == b.first and not given else ():
        m, t, u = o.windows(o.first)
        M, tm, U = m + M, [-np.inf] * len(t) + tm, u + U
        if not rows and o.rows:  # the boot did not ski in this file: take "up" from one in which it did
            up = o.mean_up(o.first)
        rows = [r for r in o.rows if o.period(r[0]) == o.first] + rows
    left, agree = _common_left(rows)
    own = None
    if left is not None:
        dip_sd = SLOPE_SD if b.slope is None else SLOPE_SD_GNSS
        stiff = b.s.head["place"] == "ski"  # no cuff, no bend: then every window counts
        kw = dict(up=up, dip_sd=dip_sd, left=left, **(dict(bend=(0.0, 0.2 * D), looks=np.inf) if stiff else {}))
        if stiff:
            kw["dip_sd"] = 10 * D  # a ski is itself bent where the sensor sits, and the plane alone does better there
        if b.pulled:
            kw["dip_sd"] = 30 * D  # as good as unknown. On a cuff the axis then stays unsure, and that is right
        own = fit_axis(M, U, np.cross(left, up), **kw)
        if own is not None:
            own.update(up=up, agree=agree, given=None, kw=kw, M=M, dips=U, tm=tm)
    if given:
        x = np.array(given["axis"], float)
        return dict(axis=x, bend=given.get("bend_deg", 0.0) * D, cov=np.diag([given.get("pitch_err_deg", given["axis_err_deg"]) * D / 1.5, 0.0])**2, err=given["axis_err_deg"] * D, up=up, given=given, own=own,
                    residual=own["residual"] if own else np.nan, windows=own["windows"] if own else 0)
    if own is not None:
        own["err"] = np.nan
    return own


def _pitch_error(ax):
    """95 % error of the axis upwards or downwards, rad. The fit is more careful than it needs to be: against the truth the 95 % point lies at 1.4 of its sigmas (203 boots, drawn and
    giant slalom motion, with and without Red)."""
    return 1.5 * float(np.sqrt(ax["cov"][0, 0]))


def _axis_error(ax):
    """95 % error of the long axis. A bend in step with the edge looks like a twisted sensor, the more so the less the boot tips."""
    twist = STEP_SD / np.sin(np.clip(ax.get("tip", 10 * D), 5 * D, 60 * D))
    return 2 * float(np.sqrt(np.linalg.eigvalsh(ax["cov"] + np.diag([STEP_SD**2, twist**2]))[-1]))


def _descent(rec):
    """Slope angle along the track from the phone, as a function of host time: height lost over ground covered in the 12 s around. None without fixes."""
    g = rec.gnss
    g = g[np.isfinite(g[:, [0, 3, 4]]).all(1)] if len(g) else g
    if len(g) < 12:
        return None
    t, h = g[:, 0], g[:, 3]
    run = np.r_[0, np.cumsum(np.diff(t) * (g[1:, 4] + g[:-1, 4]) / 2)]

    def f(x):
        a, b = np.clip(x - 6, t[0], t[-1]), np.clip(x + 6, t[0], t[-1])
        d = np.interp(b, t, run) - np.interp(a, t, run)
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.where((d > 25) & (b - a > 8), np.arctan2(np.interp(a, t, h) - np.interp(b, t, h), d), np.nan)
    return f


def _slope_prior(X, up, slope, fs):
    """Weak extra information for snow_plane: the snow drops by `slope` along the mean direction of the ski and is level across it.
    Its worth: about 6 deg against 2.5 deg per second of plane fit. Whether snow is level across the track is an assumption, not a measurement."""
    h = int(round(4 * fs))
    H = _bell(X, 0.5 + 0.5 * np.cos(np.pi * np.arange(-h, h + 1) / (h + 1)))
    H = _unit(H - up * (H * up).sum(1, keepdims=True))
    s = np.nan_to_num(slope)[:, None]
    n = up * np.cos(s) + H * np.sin(s)
    return PRIOR * np.isfinite(slope)[:, None, None] * (np.eye(3) - n[:, :, None] * n[:, None])


def _planes(b, p, ax, rec=None):
    """Snow plane along every thinned segment part of mounting period p: (sample indices, normal, spread). rec: use the phone's slope as well."""
    slope = None if rec is None else _descent(rec)
    for i in b.thin:
        i = i[b.period(b.t[i]) == p]
        if len(i) < 8:
            continue
        fs = (len(i) - 1) / (b.t[i[-1]] - b.t[i[0]])
        x = ax["axis"]
        X = _unit(b.R[i] @ x + (ax["bend"] * b.bend[i])[:, None] * (b.R[i] @ _sides(x, ax["up"])[1]))
        prior = None if slope is None else _slope_prior(X, b.up[i], slope(b.t[i]), fs)
        n, spread = snow_plane(X, b.force[i], fs, prior=prior)
        yield i, n, spread, fs, X


def _attitude(b, rec, slip=None, told=False):
    """slip, told: what _slips says about this boot."""
    s, T = b.s, len(b.t)
    tilt, heading = np.full(T, np.nan), np.full(T, np.nan)
    reasons, info, plane_up = [], [], []
    for p, ax in enumerate(b.axes):
        if ax is None:
            info.append(None)
            continue
        x, given = ax["axis"], ax["given"]
        parts = list(_planes(b, p, ax, rec))
        y, z = _sides(x, ax["up"])
        if given:
            y, z = np.array(given["left"], float), np.cross(x, given["left"])
        # Peaks of the tilt while skiing, and two signs that the toe points the right way: people lean into their turns while moving forwards, and mostly travel downhill
        lean = down = norm = weight = 0.0
        own_peaks = b.peaks(p, ax, y, z, parts)
        peaks = [v for o in [b, *(b.pool if p == b.first else ())] for q in (own_peaks if o is b else o.peaks(o.first, ax, y, z)) for v in q]
        for own in [b, *(b.pool if p == b.first else ())]:
            for i, n, spread, fs, X in parts if own is b else _planes(own, own.first, ax):
                ok = (spread >= MIN_SWEEP) & own.skiing[i]
                if ok.sum() < 8:
                    continue
                r, _ = _roll(own.R[i], n, y, z)
                q = lowpass(np.where(ok, r, np.median(r[ok])), fs, min(2, 0.4 * fs)) - np.median(r[ok])
                w = np.einsum("nij,nj->ni", own.R[i], own.s.gyro[i] - own.bias(own.t[i]))
                w = lowpass((w * n).sum(1), fs, min(2, 0.4 * fs))
                lean -= (q * w)[ok].sum()
                norm += np.sqrt((q**2)[ok].sum() * (w**2)[ok].sum())
                down -= (X * own.up[i]).sum(1)[ok].sum()
                weight += ok.sum()
        if not weight:
            info.append(None)
            continue
        lean, down = lean / max(norm, 1e-9), down / weight
        zero, zerr = _middle(np.array([v for _, v, k in peaks if k > 0]), np.array([v for _, v, k in peaks if k < 0]))
        ref, middle, flat = "boot", 0.0, _flat(b, p, x, y, z)
        shift = dict(zero_shift_deg=0.0, zero_shift_err_deg=np.nan, axis_shift_deg=0.0, axis_shift_err_deg=np.nan)
        if given:
            now, now_err = zero, zerr
            zero, ref, zerr, middle = 0.0, given["reference"], given["zero_err_deg"] * D / 2, given.get("middle_deg", 0.0) * D
            o = ax["own"]
            shift.update(zero_shift_deg=(now - middle) / D, zero_shift_err_deg=2 * float(np.hypot(now_err, DAY_ZERO)) / D)
            if o is not None:
                shift.update(axis_shift_deg=float(np.arccos(np.clip(o["axis"] @ x, -1, 1))) / D, axis_shift_err_deg=float(np.hypot(_axis_error(dict(o, tip=ax.get("tip", 10 * D))), ax["err"])) / D)
        elif flat["ok"]:
            middle = zero - flat["zero"]
            zero, zerr, ref = flat["zero"], flat["err"], "flat"
        elif not np.isfinite(zero):
            v = np.concatenate([_roll(b.R[i], n, y, z)[0][k >= MIN_SWEEP] for i, n, k, _, _ in parts])
            zero, zerr, ref = float(np.median(v)), np.nan, "none"
            reasons.append("Too few turns to both sides for a zero")
        changed = shift["axis_shift_deg"] > max(shift["axis_shift_err_deg"], MOVED_AXIS / D)
        if changed:
            reasons.insert(0, f"The {s.side} sensor sits differently than before: was it clipped on again?")
        trust = "ok"
        if lean < 0.3 or ax["err"] > UNCLEAR_ALL or _pitch_error(ax) > UNCLEAR or not given and ax["agree"] < 0.6:
            trust = "no"
            reasons.append("The way the sensor sits on the boot is not clear yet: more turns needed")
        elif changed:
            trust = "unsure"
        travel_err = _travel_error(b, p, ax, y, z)
        y, z = y * np.cos(zero) - z * np.sin(zero), z * np.cos(zero) + y * np.sin(zero)
        # Every sample
        good = []
        for i, n, spread, fs, X in parts:
            full = np.arange(i[0], min(i[-1] + 1, T))
            tt = b.t[full]
            nn = _unit(np.stack([np.interp(tt, b.t[i], c) for c in n.T], 1))
            ok = np.interp(tt, b.t[i], (spread >= MIN_SWEEP).astype(float)) > 0.99
            nn = np.where(ok[:, None], nn, b.up[full])
            ns = np.einsum("nji,nj->ni", b.R[full], nn)
            tilt[full] = np.where(ok, np.arcsin(np.clip(ns @ y, -1, 1)), np.nan)
            XX = b.R[full] @ x
            e1 = _unit(XX[0] - nn * (nn @ XX[0])[:, None])
            heading[full] = np.unwrap(np.arctan2((np.cross(nn, e1) * XX).sum(1), (e1 * XX).sum(1)))
            ski = (spread >= MIN_SWEEP) & b.skiing[i]
            good.append(spread[ski])
            plane_up.append(np.arccos(np.clip((n * b.up[i]).sum(1), -1, 1))[ski])
        good = np.concatenate(good) if good else np.zeros(0)
        sweep = float(np.median(good)) if len(good) else 0.0
        tip = ax.get("tip", np.nan)
        info.append(dict(axis=x, left=y, reference=ref, trust=trust, residual_deg=ax["residual"] / D, windows=ax["windows"], axis_err_deg=ax["err"] / D, pitch_err_deg=_pitch_error(ax) / D, bend_deg=ax["bend"] / D,
                         travel_err_deg=travel_err / D, tip_deg=tip / D, zero_err_deg=2 * zerr / D, lean_in=float(lean), downhill=float(down), middle_deg=middle / D,
                         swings=[sum(k > 0 for _, _, k in peaks), sum(k < 0 for _, _, k in peaks)], sweep=sweep, flat=dict(moments=flat["n"], err_deg=flat["err"] / D, why=flat["why"]), moved=bool(changed), **shift))
    live = [k for k in info if k]
    if not live:
        e = _empty(s, "No linked ski turns found that show how the sensor sits")
        e.t, e.segment, e.bias = np.where(b.known, b.t, np.nan), b.segment, b.bias(b.t).mean(0)
        return e
    main = max(live, key=lambda k: k["windows"])
    ref = min((k["reference"] for k in live), key=["none", "boot", "flat"].index)
    tilt[~b.known] = heading[~b.known] = np.nan
    if not b.known.all():
        reasons.append("Part of the recording has no usable clock")
    valid = float(np.isfinite(tilt).mean())
    if ref != "flat":
        reasons.append("Zero is the middle of this boot's range: a steady wedge and a true left/right difference are removed, not measured")
    if b.pulled:
        reasons.append(f"The accelerometer of the {s.side} sensor reads forces that snow cannot give. Tilt rests on the gyro")
    if s.clipped.mean() > 0.001:
        reasons.append("Sensor hit its limit")
    plane_up = np.concatenate(plane_up) if plane_up else np.zeros(0)
    trust = min((k["trust"] for k in live), key=["no", "unsure", "ok"].index)
    if slip:
        trust = "no"
        reasons.insert(0, "One of the two sensors seems to have moved during this recording" if slip["both"] else f"The {s.side} sensor seems to have moved during this recording")
    if trust == "no":
        ref = "none"
    withheld = {"flat": ["peak_edge_deg"], "boot": list(WITHHELD), "none": ALL_ANGLES}[ref]
    if trust == "unsure":
        withheld = [n for n in ALL_ANGLES if n != "edge_travel_deg"]
    if not main["travel_err_deg"] <= TRAVEL_ERR:
        withheld = [*withheld, *(n for n in ("edge_travel_deg",) if n not in withheld)]
    q = {k: v for k, v in main.items() if k not in ("axis", "left", "reference", "trust")}
    last = info[-1]
    q.update(valid=valid, reasons=reasons, withheld=withheld, trust=trust, slip_t=slip and slip["t"], slip_deg=slip["deg"] if slip else 0.0, slip_checked=told, accelerometer_ok=not b.pulled, skiing_s=float(sum(b.t[g[1]] - b.t[g[0]] for g in ((c.start + u, c.start + v - 1) for c in b.segs for u, v in _spans(b.skiing[c])))),
             still_moments=len(b.still), clipped=float(s.clipped.mean()), slope_deg=float(np.median(plane_up)) / D if len(plane_up) else np.nan,
             rate_hz=float(1 / np.median(np.diff(b.t))), mountings=len(b.axes),
             mount=None if last is None or ref == "none" else dict(axis=last["axis"].tolist(), left=last["left"].tolist(), reference=last["reference"], axis_err_deg=last["axis_err_deg"], pitch_err_deg=last["pitch_err_deg"],
                                                                   zero_err_deg=last["zero_err_deg"], windows=last["windows"], bend_deg=last["bend_deg"], middle_deg=last["middle_deg"]))
    return Attitude(s.side, np.where(b.known, b.t, np.nan), tilt, heading, b.segment, main["axis"], ref, b.bias(b.t).mean(0), q)


def _mids(spans):
    """(time, middle) of every pair of neighbouring opposite peaks."""
    return np.array([((a[0] + c[0]) / 2, (a[1] + c[1]) / 2) for v in spans for a, c in zip(v[:-1], v[1:]) if a[2] != c[2]]).reshape(-1, 2)


def _reach(b, p, ax, y, z):
    """Half the way from the 5 % to the 95 % point of the tilt while skiing, rad: moves like edge travel, and needs no peaks."""
    r = [_roll(b.R[i], n, y, z)[0][(spread >= MIN_SWEEP) & b.skiing[i]] for i, n, spread, _, _ in _planes(b, p, ax)]
    r = np.concatenate(r) if r else np.zeros(0)
    return float(np.diff(np.percentile(r, [5, 95]))[0]) / 2 if len(r) > 50 else np.nan


def _travel_error(b, p, ax, y, z):
    """95 % error of edge travel that comes from the long axis: the tilt is worked out again with the axis pitched up and down by its error. A twist of the axis hardly matters."""
    x, e = ax["axis"], _pitch_error(ax)
    v = [_reach(b, p, dict(ax, axis=_unit(x + k * e * _sides(x, ax["up"])[1])), y, z) for k in (-1, 0, 1)]
    return float(max(abs(v[0] - v[1]), abs(v[2] - v[1])))


def _step(mids, t):
    """How much the middle changes at time t, and its 95 % error. nan with fewer than three on a side."""
    a, b = (mids[q, 1] for q in (mids[:, 0] < t, mids[:, 0] >= t))
    if min(len(a), len(b)) < 3:
        return np.nan, np.nan
    return float(np.median(b) - np.median(a)), 2 * float(np.hypot(*[1.25 * 1.48 * np.median(abs(v - np.median(v))) / np.sqrt(len(v)) for v in (a, b)]))


def _change(ax, mids, t):
    """How the sensor sits after time t against before, rad: (pitch, its error), (twist, error), (roll, error), and the number of windows on the shorter side.
    Pitch from the plain force, which needs no gyro across the slip. Twist from the long axis. Roll from the middle between right-hand and left-hand peaks."""
    late = np.array(ax["tm"]) >= t
    n = int(min(late.sum(), (~late).sum()))
    out = np.full((3, 2), np.nan)
    if n < 4:
        return out, n
    x = ax["axis"]
    y = np.cross(_unit(ax["up"] - (ax["up"] @ x) * x), x)
    M, U = np.array(ax["M"]), np.array(ax["dips"])
    dip = [U[q, :3] @ x for q in (~late, late)]
    out[0] = float(dip[0].mean() - dip[1].mean()), 2 * float(np.sqrt(sum(d.var() / (len(d) / 2) for d in dip)))  # neighbouring windows overlap by half
    f = [fit_axis(M[q], U[q], x, **dict(ax["kw"], bend=(ax["bend"], 1 * D), left=None)) for q in (~late, late)]
    if f[0] and f[1] and n >= 5:
        out[1] = float((f[1]["axis"] - f[0]["axis"]) @ y), 2 * float(np.sqrt(f[0]["cov"][1, 1] + f[1]["cov"][1, 1]))
    if n >= 5:
        out[2] = _step(mids, t)
    return out, n


def _at_rest(b, ax, t):
    """Change of the resting boot's pitch and roll at time t, rad; nan without a stop on both sides."""
    a, c = ([q[4] for q in b.still if (q[0] >= t) == late] for late in (False, True))
    if not a or not c:
        return np.full(2, np.nan)
    d = np.median(c, 0) - np.median(a, 0)
    return np.array([-d @ ax["axis"], d @ np.cross(ax["up"], ax["axis"])])


def _slips(boots, mids):
    """Did a sensor turn on its boot during the recording? The part before is compared with the part after, at up to 16 places. What both boots share is the skier or the
    slope, so with two boots only the difference counts; with one boot more is asked. boots: side -> solved _Boot. Returns side -> dict(t, deg, both) for those that moved
    (t is good to about 5 s; both: the data do not say which of the two it was), and whether there was enough skiing to notice 20 deg in every direction."""
    out, best, told = {}, 1.0, False
    if not boots:
        return out, told
    for p in range(max(len(b.axes) for b in boots.values())):
        ax = {k: b.axes[p] for k, b in boots.items() if b.axes[p] is not None}
        ax = {k: a["own"] if a["given"] else a for k, a in ax.items()}
        ax = {k: dict(a, **{n: [v for v, t in zip(a[n], a["tm"]) if np.isfinite(t)] for n in ("M", "dips", "tm")}) for k, a in ax.items() if a is not None}
        ax = {k: a for k, a in ax.items() if len(a["tm"]) >= 8}
        if not ax:
            continue
        tm = np.sort(max((a["tm"] for a in ax.values()), key=len))
        for t in tm[4:-3:max(1, len(tm) // 16)] - WIN / 4:
            c = {k: _change(a, mids[k], t) for k, a in ax.items()}
            if min(n for _, n in c.values()) < 4:
                continue
            v = [q for q, _ in c.values()]
            d = v[0][:, 0] - (v[1][:, 0] if len(v) == 2 else 0)
            e = np.hypot(v[0][:, 1], v[1][:, 1] if len(v) == 2 else 0)
            least = np.maximum([1.3, 1.0, 1.3] * e, MOVED if len(v) == 2 else MOVED_ALONE)  # the largest of 16 places: more than 2 sigma. The error of the twist is generous as it is
            if any(b.pulled or b.s.head["place"] == "ski" for b in boots.values()):
                d[0] = 0.0  # a ski bends under load just where the sensor sits, and a bad accelerometer reads anything: then pitch says nothing about a slip
            rest = np.array([_at_rest(boots[k], a, t) for k, a in ax.items()])
            if not abs(d[1]) > STAYED:  # a twist shows in the peaks but not at rest
                d[[0, 2]] = np.where((abs(rest) < STAYED).all(0), 0.0, d[[0, 2]])  # standing, both sit as before
            told |= bool(np.isfinite(d).all() and (least < 20 * D).all())
            d = np.where(least < 25 * D, d, 0.0)  # a difference this unsure decides nothing, however large
            score = np.nan_to_num(abs(d) / least)
            k = int(np.argmax(score))
            if score[k] > best:
                best = score[k]
                own = {side: abs(q[k, 0]) for side, (q, _) in c.items()}
                far = max(own.values())
                guilty = [side for side, q in own.items() if q > 0.6 * far]
                out = {side: dict(t=float(t), deg=float(abs(d[k])) / D, both=len(guilty) == 2) for side in guilty}
    return out, told


def _spans(ok):
    e = np.flatnonzero(np.diff(np.r_[False, ok, False].astype(int)))
    return list(zip(e[::2], e[1::2]))


def _chains(b, x):
    """Heading of the ski carried from one unbroken stretch into the next across short holes. Returns (chain number, heading offset, its accumulated error) per stretch,
    and a function giving the heading of sample i within its own stretch."""
    def heading(i, u):
        e1 = _unit(np.cross(u, np.eye(3)[np.argmin(abs(u))]))
        X = b.R[i] @ x
        return np.arctan2(np.cross(u, e1) @ X, e1 @ X)
    chain, off, err = [0], [0.0], [0.0]
    base = [b.up[(g.start + g.stop) // 2] for g in b.segs]
    for k in range(1, len(b.segs)):
        a, c = b.segs[k - 1], b.segs[k]
        hole = b.t[c.start] - b.t[a.stop - 1]
        q = max(1, int(0.2 / max(np.median(np.diff(b.t[c])), 1e-3))) if c.stop - c.start > 1 else 1
        i, j = np.arange(max(a.start, a.stop - q), a.stop), np.arange(c.start, min(c.stop, c.start + q))
        rate = [float(np.mean(((b.s.gyro[m] - b.bias(b.t[m])) * (b.R[m].transpose(0, 2, 1) @ u)).sum(1))) for m, u in ((i, base[k - 1]), (j, base[k]))]
        e = err[-1] + hole * (abs(rate[1] - rate[0]) + HOLE_RATE)
        if hole > HOLE or e > HOLE_ERR or not (b.known[a.stop - 1] and b.known[c.start]):
            chain.append(chain[-1] + 1)
            off.append(0.0)
            err.append(0.0)
        else:
            chain.append(chain[-1])
            off.append(off[-1] + heading(a.stop - 1, base[k - 1]) + hole * sum(rate) / 2 - heading(c.start, base[k]))
            err.append(e)
    return chain, off, lambda i, k: heading(i, base[k])


def _flat(b, p, x, y, z):
    """Roll zero from stops at opposite headings, so that the side slope cancels. A stop counts once, however long it is and however often the radio dropped out. Two
    stops at least ROUND apart must hang together: same stretch, or holes so short that the heading survives, and no skiing in between. The skier must stand with the skis flat on the snow; nothing in
    the data proves that, so stops that disagree refuse the zero, and 1.5 deg is always added for stance."""
    no = dict(ok=False, zero=np.nan, err=np.nan, n=0, why="Needs stops at opposite headings")
    if not b.still:
        return no
    chain, off, heading = _chains(b, x)
    stops = []  # place, heading, seconds, seconds x roll
    end, place = None, (0, 0)  # a place: one chain without skiing in it. The side slope is the same only there
    for a, c, _, _, up in b.still:
        if b.period(a) != p or b.period(c) != p:
            continue
        i = min(np.searchsorted(b.t, 0.5 * (a + c)), len(b.t) - 1)
        k = int(np.searchsorted([g.start for g in b.segs], i, side="right")) - 1
        h, r, w = heading(i, k) + off[k], np.arctan2(up @ y, up @ z), c - a
        place = chain[k], place[1] + (end is not None and bool(b.skiing[end:i].any()))
        if stops and stops[-1][0] == place and abs(np.angle(np.exp(1j * (stops[-1][1] - h)))) < ONE_STOP:
            stops[-1][2] += w
            stops[-1][3] += w * r
        else:
            stops.append([place, h, w, w * r])
        end = i
    good = {c for c in {q[0] for q in stops} if max(abs(np.angle(np.exp(1j * (u[1] - v[1])))) for u in stops for v in stops if u[0] == v[0] == c) >= ROUND}
    m = [(q[0], q[1], q[3] / q[2]) for q in stops if q[0] in good]
    if len(m) < 3:
        return dict(no, n=len(m))
    seg = sorted(good)
    H = np.zeros((len(m), 1 + 2 * len(seg)))
    H[:, 0] = 1
    for k, r in enumerate(m):
        j = 1 + 2 * seg.index(r[0])
        H[k, j:j + 2] = np.cos(r[1]), np.sin(r[1])
    v = np.array([r[2] for r in m])
    P = np.diag(np.r_[0, np.full(H.shape[1] - 1, (2 * D / (8 * D))**2)])  # side slope 8 deg, scatter 2 deg
    C = np.linalg.pinv(H.T @ H + P)
    c = C @ H.T @ v
    sd = max(np.sqrt(((v - H @ c)**2).sum() / max(len(m) - 3, 1)), 2 * D if len(m) > 3 else 2.5 * D)  # three stops leave nothing over that could disagree
    err = float(np.hypot(sd * np.sqrt(C[0, 0]), 1.5 * D))
    ok = err < 2.5 * D and sd < 4 * D
    return dict(ok=ok, zero=float(c[0]), err=err, n=len(m), why="" if ok else "Stops disagree or face the same way")
