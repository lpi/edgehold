"""The sensor chip: ringing strap in front of it, bandwidth, delay, scale, bias, drift, noise, clipping, rounding. SPEC.md section 6."""
from __future__ import annotations

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.signal import bilinear, butter, lfilter, lfilter_zi

G0 = 9.80665  # what a data sheet calls 1 g


def ring(x, fs, hz, damping):
    """Sensor on a springy strap, shaken at its base: gain 1 at rest, up to about 1/(2 damping) at the resonance. The frequency is kept exact in discrete time."""
    w = 2 * fs * np.tan(np.pi * hz / fs)
    return _run(*bilinear([2 * damping * w, w * w], [1, 2 * damping * w, w * w], fs), x)


def _run(b, a, x):
    y, _ = lfilter(b, a, x, axis=0, zi=lfilter_zi(b, a)[:, None] * x[:1])
    return y


def sample(t_grid, acc, gyro, t, strap=None, acc_bw=None, gyro_bw=None, gyro_delay=0.0, shake=None, limits=None):
    """Values at the sampling instants t. acc and gyro are smooth curves on t_grid. Bandwidths in Hz or None, strap = {hz, damping} or None.
    shake(times, rate) -> extra (acc, gyro) in sensor axes, felt before the strap, or None.
    limits = (m/s^2, rad/s): the sensing element saturates BEFORE the low pass, so a short knock spoils the slow signal without any sample reaching full scale.
    Returns acc, gyro and the seconds spent in saturation. With nothing to filter this only reads the curve, and exactly so where t falls on the grid."""
    dt = t_grid[1] - t_grid[0]
    hold = lambda u: np.clip(u, t_grid[0], t_grid[-1])
    if strap is None and acc_bw is None and gyro_bw is None and shake is None:
        return CubicSpline(t_grid, acc)(hold(t)), CubicSpline(t_grid, gyro)(hold(t - gyro_delay)), 0.0
    need = max([3000.0 if shake else 1600.0] + [8 * f for f in (strap and strap["hz"], acc_bw, gyro_bw) if f])
    k = int(np.ceil(need * dt - 1e-9))
    fs = k / dt
    fine = t_grid[0] + np.arange((len(t_grid) - 1) * k + 1) / fs
    up = lambda x: _refine(t_grid, x, k)
    full = 0.0
    ea, eg = shake(fine, fs) if shake else (0.0, 0.0)
    if strap or acc_bw or shake:
        acc = up(acc) + ea
        if strap:
            acc = ring(acc, fs, **strap)
        if limits:
            full += (np.abs(acc) > limits[0]).any(1).sum() / fs
            acc = np.clip(acc, -limits[0], limits[0])
        if acc_bw:
            acc = _run(*butter(2, acc_bw, fs=fs), acc)
        acc = _read(acc, fs, hold(t) - fine[0])
    else:
        acc = CubicSpline(t_grid, acc)(hold(t))
    if gyro_bw or shake:
        gyro = up(gyro) + eg
        if limits and limits[1]:
            full += (np.abs(gyro) > limits[1]).any(1).sum() / fs
            gyro = np.clip(gyro, -limits[1], limits[1])
        if gyro_bw:
            gyro = _run(*butter(2, gyro_bw, fs=fs), gyro)
        gyro = _read(gyro, fs, hold(t - gyro_delay) - fine[0])
    else:
        gyro = CubicSpline(t_grid, gyro)(hold(t - gyro_delay))
    return acc, gyro, float(full)


def _refine(t, x, k):
    """The cubic spline through x on a grid k times finer. Same numbers as CubicSpline(t, x)(fine), several times faster."""
    if k == 1:
        return x
    c = CubicSpline(t, x).c[:, :, None]  # power, interval, 1, axis
    u = (np.arange(k) * (t[1] - t[0]) / k)[:, None]
    return np.vstack([(((c[0] * u + c[1]) * u + c[2]) * u + c[3]).reshape(-1, x.shape[1]), x[-1:]])


def _read(x, fs, u):
    """Third-order interpolation on an even grid that starts at 0."""
    s = u * fs
    i = np.clip(np.floor(s).astype(int), 1, len(x) - 3)
    f = (s - i)[:, None]
    a, b, c, d = x[i - 1], x[i], x[i + 1], x[i + 2]
    return -f * (f - 1) * (f - 2) / 6 * a + (f + 1) * (f - 1) * (f - 2) / 2 * b - (f + 1) * f * (f - 2) / 2 * c + (f + 1) * f * (f - 1) / 6 * d


def errors(acc, gyro, unit, temp_C, start_C, rate, grade, on, g, pace=0.0):
    """Scale, bias, temperature drift and white noise, in SI units. Bias is the offset at the start of the recording; drift comes on top of it.
    rate: of the chip, which sets the noise. pace: 0 at rest, 1 from 10 m/s on, for the offset that only shows while skiing."""
    dT = (temp_C - start_C)[:, None]
    f_g = acc / G0
    if "scale" in on:
        acc, gyro = acc * unit["acc_scale"], gyro * unit["gyro_scale"]
    if "bias" in on:
        acc = acc + np.array(unit["acc_bias_mg"]) * 1e-3 * G0
        gyro = gyro + np.radians(unit["gyro_bias_dps"]) + np.radians(unit["gyro_g_dps_per_g"]) * f_g
        gyro = gyro + np.reshape(pace, (-1, 1)) * np.radians(unit["gyro_skiing_dps"])
    if "temperature" in on:
        acc = acc + dT * np.array(unit["acc_drift_mg_per_C"]) * 1e-3 * G0
        gyro = gyro + dT * np.radians(unit["gyro_drift_dps_per_C"])
    if "noise" in on:  # white: density x sqrt(half the sample rate)
        acc = acc + g.standard_normal(acc.shape) * grade.acc_noise_ug * 1e-6 * G0 * np.sqrt(rate / 2)
        gyro = gyro + g.standard_normal(gyro.shape) * np.radians(grade.gyro_noise_mdps * 1e-3) * np.sqrt(rate / 2)
    return acc, gyro


def counts(x, scale, bits):
    n = 2 ** (bits - 1)
    return np.clip(np.rint(x / scale), -n, n - 1).astype(np.int32)
