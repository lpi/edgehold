"""The real side of rung r5a: Beuken et al. 2024 (doi 10.3390/s24061805, Kaggle, Apache 2.0), ten motion sensors along a Blizzard Bonafide 180 on snow.
The same `Levels` code scores real and simulated signals: 30 Hz low pass on each axis, length of the vector, then band power in 4 s windows.

Definitions, fixed on 25 December 2026 before any simulated spectrum existed:
  signal    underfoot rows: |a| in g after the low pass, because it does not depend on how a sensor is turned; the criteria's limits were also derived from |a|.
            r5a.along_ski: the axis square to the ski (z). At the ends the ski shakes by more than 1 g, |a| then folds 15 Hz into 0 and 30 Hz, and the level says little.
            The |a| version is reported beside it
  window    4 s Hann, every 2 s; dropped if it touches a gap (a step over 3 sample periods) or if the ski is not moving (underfoot 3 to 30 Hz below 0.1 g rms)
  level     10 log10 of the mean band power over the windows, dB re 1 g^2
  position  dropped if more than 1 % of the samples in the kept windows are clipped, on ANY channel (accel 32 g, gyro 250 deg/s); `acc_only` counts accel alone"""
from __future__ import annotations

import numpy as np

from ...analysis.filters import lowpass
from ...data import beuken, manifest
from ...validate.api import require_unlocked

DEV, LOCKED = beuken.DEV, beuken.LOCKED
FS = 1 / 0.0014  # Hz; the recorder's own time stamps step by exactly 1.400 ms outside gaps
G0 = 9.80665
# metres in front of the boot centre, by file column. From rigid-body fits to the two lab recordings, checked against the photo in the paper; about 0.015 m, tip 0.03 m
X_M = np.array(beuken.X_M)
FOOT = 5  # column of the sensor under the boot
ACC_CLIP, GYRO_CLIP = 32 * G0, np.radians(250)
ACC_FLAG, GYRO_FLAG = 31.0 * G0, np.radians(248)  # recorded values that count as clipped; full scale differs a little between chips
BANDS = {"low": (0.5, 3.0), "mid": (3.0, 10.0), "high": (10.0, 30.0)}
WIN, HOP, MOVING_G = 4.0, 2.0, 0.1


def load(run):
    """(t, acc, gyro): t in s from the start; acc in g and gyro in rad/s, shape (n, 10, 3), all in the axes x forward, y left, z up of the ski (small mounting errors left in)."""
    if run not in DEV + LOCKED:
        raise ValueError(f"run {run} is not used: runs 1 to 3 have a faulty front half")
    if run in LOCKED:
        require_unlocked("beuken")
    rec = manifest.load("beuken", only=f"run{run}", locked=run in LOCKED)[0].recording
    streams = sorted(rec.streams, key=beuken.sensor_of)
    t = streams[0].t
    acc, gyro = (np.stack([getattr(s, k) @ beuken.to_ski(beuken.sensor_of(s)).T for s in streams], 1) for k in ("acc", "gyro"))
    return t - t[0], acc / G0, gyro


def segments(t):
    """Slices between gaps."""
    cut = np.flatnonzero(np.diff(t) > 3 / FS) + 1
    e = np.r_[0, cut, len(t)]
    return [slice(a, b) for a, b in zip(e[:-1], e[1:]) if b - a > WIN * FS]


def clip(acc, gyro=None):
    """What the recorder's range does to a clean signal."""
    a = np.clip(acc, -ACC_CLIP / G0, ACC_CLIP / G0)
    return a if gyro is None else (a, np.clip(gyro, -GYRO_CLIP, GYRO_CLIP))


class Levels:
    """Band powers of |a| (g^2) per window and position. Feed it whole recordings with add(); real and simulated signals take the same road."""

    def __init__(self, positions=10, foot=FOOT, signal="norm"):
        self.n, self.foot, self.signal, self.P, self.spec, self.bad_a, self.bad_g, self.when = positions, foot, signal, [], [], [], [], []

    def add(self, acc, fs, gyro=None, t0=0.0):
        """acc (n, positions, 3) in g without gaps, at any even rate of 200 Hz or more."""
        flag = lambda x, lim: (np.abs(x) >= lim).any(-1)
        ca = flag(acc, ACC_FLAG / G0)
        cg = flag(gyro, GYRO_FLAG) if gyro is not None else np.zeros(ca.shape, bool)
        low = lowpass(acc, fs, 30.0)
        s = np.linalg.norm(low, axis=2) if self.signal == "norm" else low[..., 2]
        n, hop = round(WIN * fs), round(HOP * fs)
        w = np.hanning(n + 2)[1:-1]
        self.f = np.fft.rfftfreq(n, 1 / fs)
        for i in range(0, len(s) - n + 1, hop):
            x = s[i:i + n] - s[i:i + n].mean(0)
            p = 2 * np.abs(np.fft.rfft(x * w[:, None], axis=0)) ** 2 / (n * (w @ w))  # g^2 per bin
            q = (self.f >= 3) & (self.f < 30)
            if np.sqrt(p[q, self.foot].sum()) < MOVING_G:
                continue
            self.P.append([p[(self.f >= lo - 1e-9) & (self.f < hi - 1e-9)].sum(0) for lo, hi in BANDS.values()])
            self.spec.append(p[:round(60 * WIN)] * WIN)  # g^2/Hz
            self.bad_a.append(ca[i:i + n].mean(0))
            self.bad_g.append((ca | cg)[i:i + n].mean(0))
            self.when.append(t0 + (i + n / 2) / fs)
        return self

    def level(self, pick=None):
        """dB re 1 g^2, shape (3 bands, positions)."""
        P = np.array(self.P)
        return 10 * np.log10(P[slice(None) if pick is None else pick].mean(0))

    def clipped(self, acc_only=False):
        return np.mean(self.bad_a if acc_only else self.bad_g, 0) if self.P else np.zeros(self.n)

    def spectrum(self, pick=None):
        s = np.array(self.spec)
        return np.arange(s.shape[1]) / WIN, s[slice(None) if pick is None else pick].mean(0)

    def scale_for(self, other):
        """dB to add to self so that the total 0.5 to 30 Hz underfoot power equals that of `other`."""
        tot = lambda x: 10 * np.log10(np.sum(10 ** (x.level()[:, self.foot] / 10)))
        return tot(other) - tot(self)


def measure(run, signal="norm"):
    t, acc, gyro = load(run)
    L = Levels(signal=signal)
    for s in segments(t):
        L.add(acc[s], FS, gyro[s], t[s.start])
    return L
