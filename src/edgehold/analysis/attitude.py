"""Boot tilt through a turn from a strapped-on sensor (SPEC.md sections 3 and 8). numpy only.

How it works, one boot at a time:
1. Gyro bias over time, from moments when the boot is truly still and from the run itself: the force on the boot, turned into a fixed frame and
   summed up, must equal gravity plus a velocity that points roughly where the ski points.
2. The gyro is integrated inside each unbroken segment. Nothing crosses a gap.
3. The ski's long axis is the one direction, fixed in the sensor, that stays in the snow surface while the ski turns. It is pooled over all data
   given, and over the day through `mount`. Its sign: people lean INTO their turns while they move forwards, and mostly travel downhill.
4. The snow plane at each moment is the plane that the long axis sweeps in the seconds around it. No sweep, no plane, no tilt.
5. tilt = asin(n . y), y being the ski's left. Which way "left" points (a roll about the long axis) cannot be found from turns.

What it cannot know, whatever the filter: a constant roll of the strap, cuff bend in step with heading, sideways cuff bend, the plane while going
straight. reference "boot" puts zero at the middle of the range. That REMOVES a steady wedge and a true left/right difference. They are listed in
quality["withheld"]; they are not zero. reference "flat" needs several still moments at opposite headings.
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
STEEP = 40 * D  # the mean force over a window stands closer than this to the snow normal; steeper planes come from a wrong axis
UNCLEAR = 10 * D  # two halves of the data that disagree by twice this about the long axis: no angles
MIN_SWEEP = 0.03  # smaller in-plane eigenvalue: +-14 deg of sine-shaped heading change
WORK_HZ = 25.0  # attitude is thinned to this rate for the fits; integration always uses every sample
CHUNK = 30.0  # s, longest stretch over which one bias is assumed inside the velocity fit
DRIFT = 0.02 * D  # rad/s per sqrt(s), how fast a gyro bias may wander: 0.3 deg/s in 4 minutes
STILL_S = 2.0
WANDER = 0.4 * D  # rad, how far a "still" boot may still creep during a stop
TRUST = 0.02  # the run-only bias was 4 to 8 times further from the resting bias than its formal error on 18 real ski-runs (docs/streams/b1-attitude.md)
GAIN = 0.05  # how wrong the gyro scale may be. A 10 % gain error looks like 2.5 deg/s of bias about the ski's sideways axis, so the run alone must not claim to tell them apart
SLIP = 2.5  # m/s, how far the boot's velocity may be from pointing along the ski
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
def _tensors(R, t, f):
    """Mean of R_ij R_kl over each window of WIN seconds, hop WIN / 2, and the direction of the mean force in the same frame. Even spacing assumed."""
    n = int(round(WIN * (len(t) - 1) / (t[-1] - t[0])))
    if n < 8 or len(t) < n:
        return np.zeros((0, 3, 3, 3, 3)), np.zeros((0, 3))
    k = np.arange(0, len(t) - n + 1, max(1, n // 2))[:, None] + np.arange(n)
    r = R.reshape(-1, 9)[k]
    F = np.einsum("nij,nj->ni", R, f)[k].mean(1)
    return (r.transpose(0, 2, 1) @ r / n).reshape(-1, 3, 3, 3, 3), _unit(F)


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
    """(out-of-plane, in-plane) eigenvalues for every window (rows) and candidate axis (columns)."""
    aa = (a[:, :, None] * a[:, None]).reshape(-1, 9)
    M4 = M.transpose(0, 1, 3, 2, 4).reshape(-1, 9, 9)  # w, ik, jl
    return _low_eigenvalues((M4 @ aa.T).transpose(0, 2, 1).reshape(len(M), len(a), 3, 3))


def fit_axis(M, up=None, start=None, force=None):
    """The unit vector a (sensor axes, sign open) whose track R a stays nearest to one plane per window. up: mean force direction in the sensor;
    the long axis is within 45 deg of square to it. force: mean force of each window, which must stand within STEEP of square to that plane.
    Returns (axis, median out-of-plane angle rad, windows used)."""
    if not len(M):
        return None, np.nan, 0
    M = np.asarray(M)
    cap, soft = np.sin(8 * D)**2, np.sin(4 * D)**2

    def cost(a, k=slice(None)):
        aa = np.einsum("wijkl,cj,cl->wcik", M[k], a, a, optimize=True)
        lam, n = np.linalg.eigh(aa)
        ok = lam[..., 1] >= MIN_SWEEP
        if force is not None:
            ok &= abs(np.einsum("wi,wci->wc", np.asarray(force)[k], n[..., 0])) > np.cos(STEEP)
        return np.where(ok, np.minimum(lam[..., 0], cap), cap).mean(0)

    if start is None:
        k = np.arange(400) + 0.5  # even spread of directions over half a sphere
        z, ph = 1 - k / 400, np.pi * (1 + 5**0.5) * k
        c = np.stack([np.sqrt(1 - z * z) * np.cos(ph), np.sqrt(1 - z * z) * np.sin(ph), z], 1)
        if up is not None:
            c = c[abs(c @ up) < np.sin(45 * D)]
        starts = c[np.argsort(cost(c, slice(None, None, max(1, len(M) // 60))))[:6]]
    else:
        starts = [np.asarray(start, float)]
    grid = np.array([(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1)], float)
    best = (np.inf, None, np.nan, 0)
    for a in starts:
        h, last = 0.02, np.inf
        for _ in range(25):  # Newton on the sphere from a seven-point stencil
            e1 = _unit(np.cross(a, np.eye(3)[np.argmin(abs(a))]))
            E = np.stack([e1, np.cross(a, e1)])
            lo, mid = _axis_cost(M, _unit(a + h * grid @ E))
            w = np.where(mid[:, :1] >= MIN_SWEEP, 1 / (1 + np.maximum(lo[:, :1], 0) / soft)**2, 0)
            if w.sum() == 0:
                break
            J = (w * lo).sum(0) / w.sum()
            g = np.array([J[1] - J[2], J[3] - J[4]]) / (2 * h)
            xx, yy = (J[1] + J[2] - 2 * J[0]) / h**2, (J[3] + J[4] - 2 * J[0]) / h**2
            xy = (J[5] + J[6] - J[1] - J[2] - J[3] - J[4] + 2 * J[0]) / (2 * h * h)
            lam, V = np.linalg.eigh(np.array([[xx, xy], [xy, yy]]))
            step = -V @ ((V.T @ g) / np.maximum(abs(lam), 1e-3))
            size = np.linalg.norm(step)
            step *= min(1, 0.2 / max(size, 1e-12))
            a = _unit(a + step @ E)
            if size < 2e-5 or size > 0.9 * last and size < 1e-3:
                break
            h, last = np.clip(size, 0.002, 0.02), size
        if up is not None and abs(a @ up) > np.sin(55 * D):
            continue
        lo, mid = _axis_cost(M, a[None])
        use = mid[:, 0] >= MIN_SWEEP
        J = cost(a[None])[0]
        if use.any() and J < best[0]:
            best = (J, a, float(np.arcsin(np.sqrt(np.median(np.maximum(lo[use, 0], 0))))), int(use.sum()))
    return best[1:]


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

    def __init__(self, stream, clocks, periods, speed=None):
        self.s, self.side = stream, stream.side
        self.t, self.known, self.segment = _host_time(stream, clocks)
        c = np.flatnonzero(np.diff(self.segment)) + 1
        self.segs = [slice(a, b) for a, b in zip(np.r_[0, c], np.r_[c, len(self.t)])]
        self.speed = speed
        self.still = still_moments(self.t, stream.acc, stream.gyro, self.segs)
        self.bias = _smooth_bias([(0.5 * (a + b), w, np.eye(3) / e**2) for a, b, w, e, _ in self.still])
        self.periods = periods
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

    def period(self, t):
        return np.searchsorted(self.periods, t, side="right")

    def windows(self, p):
        """Tensors and mean force directions of all windows in mounting period p."""
        M, force = [], []
        for i in self.thin:
            i = i[self.period(self.t[i]) == p]
            if len(i) > 2 and self.t[i[-1]] - self.t[i[0]] >= WIN * 0.95:
                a, b = _tensors(self.R[i], self.t[i], self.s.acc[i])
                M += list(a)
                force += list(b)
        return M, force

    def mean_up(self, p):
        """Mean force direction in the sensor: roughly out of the boot, whatever the skier does."""
        m = self.period(self.t) == p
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
        for k in range(3):
            self.axes = [_axis_for(self, p, mount, self.axes[p], k == 2) for p in range(n)]
            of = lambda t: (self.axes[self.period(t)] or {}).get("axis")
            self.fit_velocity(of, update=k < 2)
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


def _sides(x, up):
    """Left and base vectors for a long axis, taking `up` as roughly out of the boot. The roll about x is arbitrary."""
    y = _unit(np.cross(up, x))
    return y, np.cross(x, y)


def _roll(R, n, y, z):
    ns = np.einsum("nji,nj->ni", R, n)  # snow normal in sensor axes
    return np.arctan2(ns @ y, ns @ z), ns


def _swings(roll, fs, least=12 * D):
    """Heights of the peaks to either side of a tilt trace: (right-hand peaks, left-hand peaks)."""
    x = lowpass(roll, fs, min(2.0, 0.4 * fs))
    d = max(1, int(0.5 * fs))
    return x[find_peaks(x, d, least)], x[find_peaks(-x, d, least)]


def _middle(right, left):
    """Middle of the range from the peaks on both sides, and its standard error."""
    if len(right) < 2 or len(left) < 2:
        return np.nan, np.nan
    se = lambda v: 1.25 * 1.48 * np.median(abs(v - np.median(v))) / np.sqrt(len(v))
    return 0.5 * (np.median(right) + np.median(left)), 0.5 * float(np.hypot(se(right), se(left)))


def attitude(recording, clocks=None, mount=None, history=(), gnss=False):
    """Attitude of each boot in the recording: dict side -> Attitude, one value per sample of that boot's stream, times on the host clock.

    clocks: list of ClockFit from analysis.align; None uses the earliest host arrivals (tests only). mount: what learn_mount returned, to keep one
    mounting over the day. history: earlier (recording, clocks) pairs to pool the long axis and the zero with, when no mount is given.
    gnss: use the phone's descent as a weak prior on the snow plane.

    quality: numbers a reviewer can check (zero_err_deg is a 95 % figure, and for reference "boot" only says how well the middle repeats),
    reasons (short sentences), withheld (names nobody may compute from this), mount (what learn_mount returns)."""
    out = {}
    for s, b in _each(recording, clocks, mount, history):
        out[s.side] = _empty(s, b) if isinstance(b, str) else _attitude(b, recording if gnss else None)
    return out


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
            b = _Boot(s, clocks, np.array(ev), _speed(recording))
            b.pool = [_Boot(h, c, np.zeros(0), _speed(r)) for r, c in history for h in r.streams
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
                    dict(valid=0.0, reasons=[why], withheld=ALL_ANGLES, mount=None))


def _axis_for(b, p, mount, before=None, last=True):
    """Long axis for mounting period p, pooled with the day's earlier recordings while the mounting is still the first one."""
    up = b.mean_up(p)
    M, force = b.windows(p)
    given = (mount or {}).get(b.side) if p == 0 else None
    if given:
        a = np.array(given["axis"], float)
        lo, mid = _axis_cost(np.array(M), a[None]) if M else np.zeros((2, 0, 1))
        lo = lo[mid >= MIN_SWEEP]
        return dict(axis=a, residual=float(np.arcsin(np.sqrt(max(np.median(lo), 0)))) if len(lo) else np.nan, windows=len(lo),
                    err=given["axis_err_deg"] * D, up=up, given=given)
    for o in b.pool if p == 0 else ():
        a, f = o.windows(0)
        M, force = a + M, f + force
    a, res, n = fit_axis(M, up, None, force) if before is None or last else fit_axis(M, up, before["axis"], force)
    if a is None or n < 2:
        return None
    err = np.nan
    if last and n >= 8:  # interleaved quarters: half the difference between two halves of the data is an honest size of the error of the whole
        pick = lambda v, k: [m for i, m in enumerate(v) if i // 4 % 2 == k]
        h = [fit_axis(pick(M, k), up, None, pick(force, k))[0] for k in (0, 1)]
        if h[0] is not None and h[1] is not None:
            err = float(np.arccos(np.clip(abs(h[0] @ h[1]), 0, 1)) / 2)
        else:
            err = np.pi / 2
    return dict(axis=a, residual=res, windows=n, err=err, up=up, given=None)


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


def _planes(b, p, x, rec=None):
    """Snow plane along every thinned segment part of mounting period p: (sample indices, normal, spread). rec: use the phone's slope as well."""
    slope = None if rec is None else _descent(rec)
    for i in b.thin:
        i = i[b.period(b.t[i]) == p]
        if len(i) < 8:
            continue
        fs = (len(i) - 1) / (b.t[i[-1]] - b.t[i[0]])
        X = b.R[i] @ x
        prior = None if slope is None else _slope_prior(X, b.up[i], slope(b.t[i]), fs)
        n, spread = snow_plane(X, b.force[i], fs, prior=prior)
        yield i, n, spread, fs, X


def _attitude(b, rec):
    s, T = b.s, len(b.t)
    tilt, heading = np.full(T, np.nan), np.full(T, np.nan)
    reasons, info, plane_up = [], [], []
    for p, ax in enumerate(b.axes):
        if ax is None:
            info.append(None)
            continue
        x, given = ax["axis"], ax["given"]
        parts = list(_planes(b, p, x, rec))
        # Which end is the toe? Skiers lean into their turns while moving forwards; and the sweep points downhill.
        y, z = _sides(x, ax["up"])
        lean = down = norm = weight = 0.0
        for q, own in ((q, o) for o in [b, *(b.pool if p == 0 else ())] for q in (parts if o is b else _planes(o, 0, x))):
            i, n, spread, fs, X = q
            ok = spread >= MIN_SWEEP
            if ok.sum() < 8:
                continue
            r, _ = _roll(own.R[i], n, y, z)
            r = lowpass(np.where(ok, r, np.median(r[ok])), fs, min(2, 0.4 * fs)) - np.median(r[ok])
            w = np.einsum("nij,nj->ni", own.R[i], own.s.gyro[i] - own.bias(own.t[i]))
            w = lowpass((w * n).sum(1), fs, min(2, 0.4 * fs))
            lean -= (r * w)[ok].sum()
            norm += np.sqrt((r**2)[ok].sum() * (w**2)[ok].sum())
            down -= (X * own.up[i]).sum(1)[ok].sum()
            weight += ok.sum()
        if not weight:
            info.append(None)
            continue
        lean, down = lean / max(norm, 1e-9), down / weight
        if given is None and lean + np.clip(down / 0.2, -0.3, 0.3) < 0:
            x, lean, down = -x, -lean, -down
            y, z = _sides(x, ax["up"])
            parts = [(i, n, k, fs, -X) for i, n, k, fs, X in parts]
        if given is None and lean + np.clip(down / 0.2, -0.3, 0.3) < 0.3:  # leaning in is the strong sign, downhill the weak one
            reasons.append("Not sure which way the toe points")
        if ax["err"] > UNCLEAR:
            reasons.append("The way the sensor sits on the boot is not clear yet: more turns needed")
        # Zero
        peaks = [[], []]
        for q, own in ((q, o) for o in [b, *(b.pool if p == 0 else ())] for q in (parts if o is b else _planes(o, 0, x))):
            i, n, spread, fs, X = q
            r, _ = _roll(own.R[i], n, y, z)
            ok = spread >= MIN_SWEEP
            for a, c in _spans(ok):
                if c - a > 2 * fs:
                    for side, v in zip(peaks, _swings(np.unwrap(r[a:c]), fs)):
                        side.extend(v)
        peaks = [np.array(v) for v in peaks]
        zero, zerr = _middle(*peaks)
        ref = "boot"
        flat = _flat(b, p, x, y, z)
        if given is not None:
            y, z = np.array(given["left"], float), np.cross(x, given["left"])
            shift, zero = zero, 0.0
            r0 = _middle(*[v - np.arctan2(_sides(x, ax["up"])[0] @ z, _sides(x, ax["up"])[0] @ y) for v in peaks])[0]
            ref, zerr, shift = given["reference"], given["zero_err_deg"] * D / 2, r0
        elif flat["ok"]:
            zero, zerr, ref = flat["zero"], flat["err"], "flat"
        elif not np.isfinite(zero):
            v = np.concatenate([_roll(b.R[i], n, y, z)[0][k >= MIN_SWEEP] for i, n, k, _, _ in parts])
            zero, zerr, ref = float(np.median(v)), np.nan, "none"
            reasons.append("Too few turns to both sides for a zero")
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
            good.append(spread[spread >= MIN_SWEEP])
            plane_up.append(np.arccos(np.clip((n * b.up[i]).sum(1), -1, 1))[spread >= MIN_SWEEP])
        good = np.concatenate(good) if good else np.zeros(0)
        info.append(dict(axis=x, left=y, reference=ref, residual_deg=ax["residual"] / D, windows=ax["windows"], axis_err_deg=ax["err"] / D,
                         zero_err_deg=2 * zerr / D, lean_in=float(lean), downhill=float(down), swings=[len(v) for v in peaks],
                         sweep=float(np.median(good)) if len(good) else 0.0, flat=dict(moments=flat["n"], err_deg=flat["err"] / D, why=flat["why"]),
                         zero_shift_deg=shift / D if given is not None else 0.0))
    live = [k for k in info if k]
    if not live:
        e = _empty(s, "No turns with enough change of direction to find the ski and the snow")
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
    if s.clipped.mean() > 0.001:
        reasons.append("Sensor hit its limit")
    plane_up = np.concatenate(plane_up) if plane_up else np.zeros(0)
    if any(ax is not None and ax["err"] > UNCLEAR for ax in b.axes):
        ref = "none"
    q = {k: v for k, v in main.items() if k not in ("axis", "left", "reference")}
    last = info[-1]
    q.update(valid=valid, reasons=reasons, withheld=["peak_edge_deg"] if ref == "flat" else list(WITHHELD) if ref == "boot" else ALL_ANGLES,
             still_moments=len(b.still), clipped=float(s.clipped.mean()), slope_deg=float(np.median(plane_up)) / D if len(plane_up) else np.nan,
             rate_hz=float(1 / np.median(np.diff(b.t))), mountings=len(b.axes),
             mount=None if last is None or ref == "none" else dict(axis=last["axis"].tolist(), left=last["left"].tolist(), reference=last["reference"],
                                                  axis_err_deg=last["axis_err_deg"], zero_err_deg=last["zero_err_deg"], windows=last["windows"]))
    return Attitude(s.side, np.where(b.known, b.t, np.nan), tilt, heading, b.segment, main["axis"], ref, b.bias(b.t).mean(0), q)


def _spans(ok):
    e = np.flatnonzero(np.diff(np.r_[False, ok, False].astype(int)))
    return list(zip(e[::2], e[1::2]))


def _flat(b, p, x, y, z):
    """Roll zero from several still moments at opposite headings, so that the side slope cancels. The skier must stand with the skis flat on the snow;
    nothing in the data proves that, so moments that disagree refuse the zero, and 1.5 deg is always added for stance."""
    no = dict(ok=False, zero=np.nan, err=np.nan, n=0, why="Needs several still moments at opposite headings")
    rows = []
    for a, c, _, _, up in b.still:
        if b.period(a) != p or b.period(c) != p:
            continue
        i = np.searchsorted(b.t, 0.5 * (a + c))
        X = b.R[i] @ x
        u = b.up[i]
        g = s0 = b.segment[i]
        e = np.eye(3)[np.argmin(abs(u))]
        e1 = _unit(np.cross(u, e))
        rows.append((g, np.arctan2(np.cross(u, e1) @ X, e1 @ X), np.arctan2(up @ y, up @ z), c - a, s0))
    # pieces of one stop at one heading are one moment
    m = []
    for r in rows:
        if m and m[-1][0] == r[0] and abs(np.angle(np.exp(1j * (m[-1][1] - r[1])))) < 20 * D and abs(m[-1][2] - r[2]) < 3 * D:
            continue
        m.append(r)
    if len(m) < 4:
        return dict(no, n=len(m))
    seg = sorted({r[0] for r in m})
    H = np.zeros((len(m), 1 + 2 * len(seg)))
    H[:, 0] = 1
    for k, r in enumerate(m):
        j = 1 + 2 * seg.index(r[0])
        H[k, j:j + 2] = np.cos(r[1]), np.sin(r[1])
    v = np.array([r[2] for r in m])
    P = np.diag(np.r_[0, np.full(H.shape[1] - 1, (2 * D / (8 * D))**2)])  # side slope 8 deg, scatter 2 deg
    C = np.linalg.pinv(H.T @ H + P)
    c = C @ H.T @ v
    sd = max(np.sqrt(((v - H @ c)**2).sum() / max(len(m) - 3, 1)), 2 * D)
    err = float(np.hypot(sd * np.sqrt(C[0, 0]), 1.5 * D))
    ok = err < 2.5 * D and sd < 4 * D
    return dict(ok=ok, zero=float(c[0]), err=err, n=len(m), why="" if ok else "Still moments disagree or face the same way")
