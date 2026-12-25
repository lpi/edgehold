"""Small signal tools in numpy only, so that the phone does not have to load scipy. All are zero phase and work along axis 0. Never filter across a segment change."""
import numpy as np


def _taps(fc, fs, n):
    k = np.arange(n) - (n - 1) / 2
    h = np.sinc(2 * fc / fs * k) * np.blackman(n + 2)[1:-1]
    return h / h.sum()


def lowpass(x, fs, fc):
    """Windowed-sinc low pass, about 3.3 / fc seconds long, half amplitude at fc; gain is within 1 % of ideal only below 0.4 fc and above 1.7 fc. Ends are extended by point reflection. Shorter input is returned as its straight line fit."""
    x = np.asarray(x, float)
    if fc >= 0.5 * fs:
        return x.copy()
    n = 2 * int(np.ceil(1.65 * fs / fc)) + 1
    m = n // 2
    y = x.reshape(len(x), -1)
    if len(x) <= m:
        t = np.arange(len(x)) - (len(x) - 1) / 2
        slope = (t @ y) / max(t @ t, 1.0)
        return (y.mean(0) + t[:, None] * slope).reshape(x.shape)
    y = np.vstack([2 * y[0] - y[m:0:-1], y, 2 * y[-1] - y[-2:-m - 2:-1]])
    h = _taps(fc, fs, n)
    return np.stack([np.convolve(c, h, "valid") for c in y.T], 1).reshape(x.shape)


def bandpass(x, fs, lo, hi):
    return lowpass(x, fs, hi) - lowpass(x, fs, lo)


def find_peaks(x, distance=1, prominence=0.0):
    """Indices of local maxima, at least `distance` samples apart (higher ones win) and standing out by `prominence` from the higher of the two valleys beside them."""
    x = np.asarray(x, float)
    p = np.flatnonzero((x[1:-1] > x[:-2]) & (x[1:-1] >= x[2:])) + 1
    ok = []
    for i in p:
        higher_l, higher_r = np.flatnonzero(x[:i] > x[i]), np.flatnonzero(x[i + 1:] > x[i])
        a, b = (higher_l[-1] if len(higher_l) else 0), (i + 1 + higher_r[0] if len(higher_r) else len(x))
        if x[i] - max(x[a:i].min(), x[i + 1:b].min()) >= prominence:
            ok.append(i)
    keep = []
    for i in sorted(ok, key=lambda i: -x[i]):
        if all(abs(i - j) >= distance for j in keep):
            keep.append(i)
    return np.array(sorted(keep), int)
