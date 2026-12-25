"""Clocks, blocks, loss and arrival. Host time is true time (Motion.t). Radio delays: docs/background.md; all of them are ASSUMED."""
from __future__ import annotations

import numpy as np

INTERVAL = 0.030  # s, Bluetooth connection interval
PER_S = 180.0  # outages and radio gaps come about once per this many seconds


class Clock:
    """One boot's own clock: unknown start, constant error, slower in the cold like a watch crystal, maybe a step or a restart."""

    def __init__(self, t0, t1, temp, ppm, g, on, step=None, restarts=(), off_s=3.0):
        self.grid = np.arange(t0 - 2.0, t1 + 3.0, 0.5)
        err = (ppm - 0.034 * ((temp(self.grid) - 25) ** 2 - (temp(self.grid[:1]) - 25) ** 2)) * 1e-6 if on else np.zeros(len(self.grid))
        self.gain = 1 + err
        self.dev = np.r_[0.0, np.cumsum((self.gain[1:] + self.gain[:-1]) / 2 * np.diff(self.grid))]
        self.step = step  # (time, seconds) or None
        self.parts = []  # start, end, epoch, offset
        a = t0
        for r in [*sorted(restarts), None]:
            self.parts.append((a, t1 if r is None else r, int(g.integers(1, 2 ** 32)), float(g.uniform(1, 5000))))
            a = None if r is None else r + off_s

    def read(self, t, part):
        """Device time in seconds at true time t, during one part (between restarts)."""
        t = np.asarray(t, float)
        d = np.interp(t, self.grid, self.dev) - np.interp(part[0], self.grid, self.dev) + part[3]
        return d if self.step is None else d + self.step[1] * (t >= self.step[0])

    def truth(self):
        out = []
        for p in self.parts:
            t = np.unique(np.r_[p[0], np.arange(p[0], p[1], 10.0), p[1]])
            out.append(dict(epoch=p[2], t_host=t.tolist(), t_device=self.read(t, p).tolist()))
        return dict(parts=out, step=None if self.step is None else dict(t=self.step[0], s=self.step[1]))


def spells(t0, t1, length, g):
    """Stretches of a given length, one per PER_S on average, at random times: a short run usually has none."""
    if length <= 0:
        return []
    s = t0 + PER_S * (np.arange(np.ceil((t1 - t0) / PER_S)) + g.random(int(np.ceil((t1 - t0) / PER_S))))
    return [(float(a), float(min(a + length, t1))) for a in s if a < t1]


def lose(n, frac, burst, g):
    """Which of n blocks never arrive: a share `frac` on average, in runs of `burst` blocks on average."""
    if frac <= 0:
        return np.zeros(n, bool)
    start = frac / (burst * (1 - frac))
    u, out, bad = g.random(n), np.zeros(n, bool), g.random() < frac
    for i in range(n):
        bad = u[i] < (1 - 1 / burst if bad else start)
        out[i] = bad
    return out


def delay(n, floor, g):
    """Seconds from sending to arrival: wait for the next radio slot, repeats, phone software, now and then a stall."""
    return (floor + g.uniform(0, INTERVAL, n) + INTERVAL * (g.geometric(0.8, n) - 1) + g.exponential(0.006, n)
            + (g.random(n) < 0.03) * g.uniform(0.05, 0.5, n))


def arrivals(sent, floor, gaps, g):
    """Arrival times in order of sending. While the radio is away (gaps), blocks wait in the sensor and then come quickly one after another."""
    t = sent + delay(len(sent), floor, g)
    for a, b in gaps:
        w = (t >= a) & (t < b)
        t[w] = b + floor + INTERVAL / 4 * np.arange(1, w.sum() + 1)
    return np.maximum.accumulate(t)
