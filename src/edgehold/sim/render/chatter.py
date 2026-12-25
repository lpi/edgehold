"""Vibration that drawn and motion-capture runs lack (both are smooth above about 10 Hz), as noise with the measured level and colour.

Table: underfoot sensor of Beuken et al. runs 4 and 5 (Apache 2.0, development runs), 52 windows of 4 s while moving; made by fit_chatter.py. It was measured ON THE SKI.
How much of it reaches a boot cuff is unknown: gain=1 means all of it, so use a range such as 0.25, 0.5 and 1. Left and right are independent. Not for motion from a
simulator that already vibrates, and never evidence about skidding: this noise knows nothing of what the ski does."""
import numpy as np

EDGES = np.array([8, 16, 31.5, 63, 125, 250, 340.0])  # Hz
BANDS = np.array([  # rms per band. Columns: acceleration x y z in g, rotation x y z in deg/s, ski axes
    [0.2104, 0.1825, 0.4023, 15.2481, 9.6085, 2.4678],
    [0.2465, 0.2485, 0.3567, 11.7990, 9.8173, 3.1974],
    [0.2299, 0.2297, 0.4192, 9.6769, 6.0507, 4.2461],
    [0.1294, 0.3189, 0.4471, 9.0891, 3.3114, 5.7456],
    [0.0970, 0.3211, 0.5586, 7.3758, 3.5565, 10.5659],
    [0.0643, 0.1902, 0.3927, 3.0484, 2.3860, 7.1116]])
SLOW, FAST = 0.6, 0.6  # SD of the log level: over seconds (measured), and in bursts (set so that the 99.9th percentile is about 5.5 x rms, as measured)
V0 = 10.0  # m/s. Level grows with speed / V0. ASSUMED: the public set has no speed


def _wander(n, fs, hz, g):
    """Unit normal, smooth, changing about hz times per second."""
    k = max(4, int(np.ceil(n / fs * hz * 2)) + 4)
    x = np.interp(np.arange(n) * hz * 2 / fs, np.arange(k), g.standard_normal(k))
    return x / np.sqrt(2 / 3)  # straight lines between knots lose a third of the variance


def shake(n, fs, speed, gain, g):
    """(acceleration m/s^2, rotation rad/s), each (n,3), in boot axes. speed: (n,) m/s."""
    f = np.fft.rfftfreq(n, 1 / fs)
    w = np.fft.rfft(g.standard_normal((n, 6)), axis=0)
    dens = np.zeros((len(f), 6))
    for lo, hi, rms in zip(EDGES[:-1], EDGES[1:], BANDS):
        dens[(f >= lo) & (f < hi)] = rms / np.sqrt((hi - lo) / (fs / 2))
    x = np.fft.irfft(w * dens, n, axis=0)
    level = np.exp(SLOW * _wander(n, fs, 0.25, g) - SLOW ** 2 + FAST * _wander(n, fs, 6.0, g) - FAST ** 2)  # mean square 1
    x *= (gain * level * speed / V0)[:, None]
    return x[:, :3] * 9.80665, np.radians(x[:, 3:])
