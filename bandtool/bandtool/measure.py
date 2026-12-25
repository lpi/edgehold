"""What the recorded samples say about the sensor. Every function takes numbers and returns numbers with a plain verdict, including "cannot tell"."""
from __future__ import annotations

import numpy as np

from .decode import G, Take, Times, quantum, times

RANGES_G, RANGES_DPS = (2, 4, 8, 16, 32), (250, 500, 1000, 2000, 4000)


def _r(x, n=3):
    return None if x is None or not np.isfinite(x) else float(f"{x:.{n}g}")


def line_of_fastest(dev, host, window=5.0):
    """Arrivals are late by a changing amount, never early. So take the fastest arrival of each window and fit a line through those.
    Returns (drift ppm: + means the band's clock runs fast, one standard error, delay spread s, offset function host = f(dev))."""
    y = host - dev
    y0 = float(np.median(y))
    y = y - y0
    w = max(window, (dev[-1] - dev[0]) / 60)
    k = ((dev - dev[0]) / w).astype(int)
    pick = np.array([np.flatnonzero(k == i)[np.argmin(y[k == i])] for i in np.unique(k)])
    x = dev[pick]
    if len(pick) < 4:
        return None, None, float(np.median(y - y.min())), lambda d: d + y0 + y.min()
    xm = x.mean()
    A = np.c_[np.ones(len(x)), x - xm]
    c = np.linalg.lstsq(A, y[pick], rcond=None)[0]
    r = y[pick] - A @ c
    se = float(np.sqrt((r @ r) / (len(x) - 2) / ((x - xm) ** 2).sum()))
    late = y - (c[0] + c[1] * (dev - xm))
    return float(-c[1] * 1e6), se * 1e6, float(np.median(late - late.min())), lambda d: d + y0 + c[0] + c[1] * (np.asarray(d) - xm)


def clock(take: Take, tm: Times):
    """Per connection the longest piece: true rate and drift against this computer's clock."""
    last = np.r_[np.flatnonzero(np.diff(take.acc_batch)), len(take.acc_batch) - 1]
    p = tm.piece[last]
    big = np.bincount(p).argmax()
    s = last[p == big]
    dev, host = tm.t[s], take.host[take.acc_batch[s]]
    ppm, se, spread, to_host = line_of_fastest(dev, host)
    n = tm.index[s[-1]] - tm.index[s[0]]
    own = n / (dev[-1] - dev[0])
    rate = own * (1 + (ppm or 0) * 1e-6)
    return dict(rate_band_clock=_r(own, 6), rate_true=_r(rate, 6), drift_ppm=_r(ppm), drift_error_ppm=_r(se, 2), drift_ms_per_hour=_r(None if ppm is None else ppm * 3.6),
                delay_spread_ms=_r(spread * 1e3), seconds=_r(dev[-1] - dev[0], 4), longest_wait_ms=_r(np.diff(host).max() * 1e3) if len(host) > 1 else None), to_host, big


def losses(take: Take, tm: Times):
    d = np.diff(take.acc, axis=0)
    same = (d == 0).all(1) & (np.diff(take.gyr, axis=0) == 0).all(1) if len(take.acc) == len(take.gyr) else (d == 0).all(1)
    jitter = tm.steps[np.abs(tm.steps - 1) < 0.5]
    return dict(samples=len(take.acc), lost_samples=tm.lost, lost_percent=_r(100 * tm.lost / (len(take.acc) + tm.lost)), gaps=int((np.diff(tm.index) > 1).sum()),
                longest_gap_s=_r((np.diff(tm.index)[np.diff(tm.piece) == 0].max(initial=1) - 1) * tm.period), repeated_samples_percent=_r(100 * same.mean()),
                frames_sent_twice=take.count["frames_twice"], frames_missing=take.count["frames_missing"], damaged_frames=take.count["bad_crc"],
                disconnects=max(0, take.count["disconnects"] - 1), step_jitter_percent=_r(100 * jitter.std()),
                stamps="one per batch" if tm.per_batch else "one per sample", stamp_unit=tm.unit)


def gyro_offset(take: Take, tm: Times):
    """How much later the gyro's stamps are than the accelerometer's, ms."""
    from .decode import UNITS
    n = min(len(take.acc_stamp), len(take.gyr_stamp))
    return _r(float(np.median(take.gyr_stamp[:n].astype(np.int64) - take.acc_stamp[:n].astype(np.int64))) * UNITS[tm.unit] * 1e-6)


def resolution(x, unit, ranges):
    """Step between values, and the full range that this step suggests for a 16-bit sensor."""
    q = quantum(np.concatenate([x[:, i] for i in range(3)]))
    if not q:
        return dict(step=None, suggests=None, note="no regular step found: the values were probably processed after the sensor")
    full = q * 32768 / unit
    near = min(ranges, key=lambda r: abs(np.log(full / r)))
    return dict(step=_r(q, 5), full_range_if_16_bit=_r(full, 4), suggests=near if abs(full / near - 1) < 0.05 else None, note="a guess until a knock confirms it")


def spectrum(x, fs, n=128):
    """Power density, averaged over half-overlapping windows. x: samples x axes."""
    n = min(n, len(x) // 2 * 2)
    h = np.hanning(n)
    cuts = range(0, len(x) - n + 1, n // 2)
    p = np.mean([np.abs(np.fft.rfft((x[i:i + n] - x[i:i + n].mean(0)) * h[:, None], axis=0)) ** 2 for i in cuts], axis=0)
    return np.fft.rfftfreq(n, 1 / fs), p * 2 / (fs * (h ** 2).sum()), len(cuts)


def noise(acc, gyr, fs):
    out = {}
    for name, x, q in (("acc", acc, quantum(acc.ravel())), ("gyro", gyr, quantum(gyr.ravel()))):
        f, p, k = spectrum(x, fs)
        band = lambda a, b: p[(f >= a * fs) & (f < b * fs)].mean(0)
        sd = np.std(np.diff(x, axis=0), axis=0) / np.sqrt(2)
        drop = 10 * np.log10(band(0.42, 0.49) / band(0.08, 0.2))
        out[name] = dict(sd=[_r(s) for s in x.std(0)], high_end_db=_r(drop.mean()), steps_per_sd=_r((x.std(0) / q).min()) if q else None, windows=k)
        out[name]["usable"] = bool(q is None or (x.std(0) / q).min() > 0.6) and k >= 10
        out[name]["fast_part_sd"] = [_r(s) for s in sd]
    out["acc_length"] = _r(np.linalg.norm(acc.mean(0)), 5)
    out["gyro_offset_rad_s"] = [_r(v) for v in gyr.mean(0)]
    return out


def knocks(acc, fs):
    """Peaks, flat tops, and how sharp a knock looks: a knock lasts a few thousandths of a second, much less than one sample."""
    a = acc - np.median(acc, axis=0)
    size = np.linalg.norm(a, axis=1)
    hits = []
    for i in np.argsort(-size):
        if size[i] < max(3 * G * 0.3, 10 * np.median(size)) or len(hits) == 20:
            break
        if 6 <= i < len(size) - 6 and all(abs(i - j) > 0.4 * fs for j in hits):
            hits.append(int(i))
    peak = np.abs(acc).max(0)
    flat = [int((np.abs(np.abs(acc[:, k]) - peak[k]) <= 1e-4 * peak[k]).sum()) for k in range(3)]
    out = dict(knocks=len(hits), peak_g=[_r(p / G) for p in peak], samples_at_peak=flat)
    top, k = peak.max(), int(peak.argmax())
    stuck = flat[k] >= 3 and top > 1.5 * G
    near = min(RANGES_G, key=lambda r: abs(np.log(top / G / r)))
    out["clips_at_g"] = _r(top / G) if stuck else None
    out["range_g"] = near if stuck and abs(top / G / near - 1) < 0.03 else None
    out["range_verdict"] = (f"flattens at {top / G:.1f} g: that is the range" if stuck else
                            f"no flattening up to {top / G:.1f} g, so the range is at least that. Knock harder to find the end")
    if hits:
        # share of the energy above 0.3 of the sampling rate; a true spike spreads evenly (0.4), a filtered one has almost nothing there
        share = []
        for i in hits:
            s = a[i - 5:i + 7] * np.hanning(14)[1:-1, None]
            e = (np.abs(np.fft.rfft(s, 32, axis=0)) ** 2).sum(1)
            share.append(e[10:].sum() / e.sum())
        out["sharpness"] = _r(np.median(share))
    return out


def filter_verdict(noise_result, knock_result):
    """Were the data smoothed before the band thinned them out to the sending rate? Matters because vibration above half the rate otherwise folds into the signal."""
    say, votes = [], []
    n = noise_result["acc"] if noise_result else None
    if n and n["usable"]:
        d = n["high_end_db"]
        votes.append(1 if d < -6 else -1 if d > -2 else 0)
        say.append(f"noise at rest is {abs(d):.1f} dB {'weaker' if d < 0 else 'stronger'} near half the rate than lower down")
    s = knock_result.get("sharpness") if knock_result and knock_result["knocks"] >= 3 else None
    if s is not None:
        votes.append(1 if s < 0.06 else -1 if s > 0.2 else 0)
        say.append(f"{100 * s:.0f} % of a knock's energy lies in the top 40 % of the frequencies (an unsmoothed spike has about 40 %)")
    if not votes or sum(votes) == 0:
        v = "cannot tell"
    else:
        v = "low-passed before sending" if sum(votes) > 0 else "NOT low-passed: vibration can fold into the signal"
        if len(votes) == 2 and abs(sum(votes)) == 1:
            v = "probably " + v
    return dict(verdict=v, because="; ".join(say) or "no usable noise or knocks")


def buzz(acc, still, fs):
    """Lines that appear only while the band lies on something vibrating faster than half the rate. A line then can only have got there by folding."""
    f, p, _ = spectrum(acc, fs)
    _, q, _ = spectrum(still, fs)
    p, q = p.sum(1), q.sum(1)
    m = f > 5
    i = int(np.argmax(np.where(m, p / (q + np.median(q[m])), 0)))
    df = f[1]
    amp = float(np.sqrt(2 * p[max(0, i - 2):i + 3].sum() * df))
    ratio = float(p[i] / np.median(p[m]))
    return dict(line_hz=_r(f[i]), line_m_s2=_r(amp), stands_out=_r(ratio), faint=bool(ratio > 30 and amp <= 0.2), seen=bool(ratio > 30 and p[i] > 20 * q[i] and amp > 0.2))


def turns(gyr, t, still_mean=None, n_turns=5):
    """Angle summed over a phase with n full turns about one axis. t: s, true time."""
    edge = max(10, int(0.1 * len(gyr)))
    bias = still_mean if still_mean is not None else gyr[:edge].mean(0)
    w = gyr - bias
    dt = np.gradient(t)
    axis = np.linalg.svd(w - 0, full_matrices=False)[2][0]
    along = w @ axis
    total = float((along * dt).sum())
    moving = np.abs(along) > 0.05 * np.abs(along).max()
    both = min((along[along > 0] * dt[along > 0]).sum(), -(along[along < 0] * dt[along < 0]).sum())
    want_rad, want_deg = 2 * np.pi * n_turns, 360 * n_turns
    unit = "rad/s" if abs(np.log(abs(total) / want_rad)) < abs(np.log(abs(total) / want_deg)) else "deg/s"
    want = want_rad if unit == "rad/s" else want_deg
    scale = abs(total) / want
    ok = 0.8 < scale < 1.25 and both < 0.05 * abs(total)
    return dict(unit=unit, scale=_r(scale, 5) if ok else None, error_percent=_r(100 * (scale - 1)) if ok else None, axis=[_r(a) for a in axis], seconds=_r(dt[moving].sum()),
                top_deg_s=_r(np.abs(along).max() * (180 / np.pi if unit == "rad/s" else 1)), hand_error_percent=_r(100 * 5 / want_deg, 2),
                note="" if ok else f"the angle adds up to {scale:.2f} times {n_turns} turns: wrong number of turns, turned back, or data missing. Do it again")


def battery(levels):
    """levels: (host s, %)."""
    if len(levels) < 2 or levels[-1][0] - levels[0][0] < 600:
        return dict(percent_per_hour=None, note="needs at least 10 minutes and one step; an hour is better", levels=[v for _, v in levels])
    h = (levels[-1][0] - levels[0][0]) / 3600
    return dict(percent_per_hour=_r((levels[0][1] - levels[-1][1]) / h, 2), error=_r(1 / h, 2), hours=_r(h), levels=[levels[0][1], levels[-1][1]])


def two_bands(a: Take, b: Take):
    """Both at once: do they hold their rate, and how do their clocks move against each other? Knocks shared by both give a check that does not use arrival times."""
    ta, tb = times(a), times(b)
    ca, fa, pa = clock(a, ta)
    cb, fb, pb = clock(b, tb)
    out = dict(rates=[ca["rate_true"], cb["rate_true"]], lost_percent=[losses(a, ta)["lost_percent"], losses(b, tb)["lost_percent"]])
    if ca["drift_ppm"] is not None and cb["drift_ppm"] is not None:
        out["relative_drift_ppm"] = _r(cb["drift_ppm"] - ca["drift_ppm"])
        out["drift_apart_ms_per_hour"] = _r((cb["drift_ppm"] - ca["drift_ppm"]) * 3.6)
    ga, gb = ta.piece == pa, tb.piece == pb
    ha, hb = fa(ta.t[ga]), fb(tb.t[gb])
    lo, hi = max(ha[0], hb[0]), min(ha[-1], hb[-1])
    if hi - lo > 5:
        grid = np.arange(lo, hi, 0.002)
        soft = np.hanning(17) / np.hanning(17).sum()  # a knock is shorter than a sample, so each band catches another part of it: compare 30 ms smears
        hp = lambda h, x: np.convolve(np.interp(grid, h, np.sqrt(np.abs(np.linalg.norm(x, axis=1) - G))), soft, "same")
        u, v = hp(ha, a.acc[ga]), hp(hb, b.acc[gb])
        lags = []
        for i in range(0, len(grid) - 2500, 2500):
            p, q = u[i:i + 2500], v[i:i + 2500]
            if min(p.max(), q.max()) > 1:
                n = 200
                c = [np.corrcoef(p[n:-n], q[n + k:len(q) - n + k])[0, 1] for k in range(-n, n + 1)]
                if max(c) > 0.6:
                    lags.append((np.argmax(c) - n) * 2.0)
        if lags:
            out["shared_knock_offset_ms"] = _r(float(np.median(lags)))
            out["shared_knock_windows"] = len(lags)
    return out
