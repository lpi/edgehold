import numpy as np
import pytest
from scipy.signal import welch

from edgehold.sim.roughness import BAND, Roughness


def line_spectrum(r, ang, n=1 << 15, step=0.03125, lines=12):
    s = np.arange(n) * step
    c, d = np.cos(ang), np.sin(ang)
    P = [welch(r(c * s - d * o, d * s + c * o), 1 / step, nperseg=2048)[1] for o in np.linspace(0, 37, lines)]
    return np.fft.rfftfreq(2048, step), np.mean(P, 0)


@pytest.mark.parametrize("slope", [1.5, 2.0, 2.5])
@pytest.mark.parametrize("ang", [0.0, 1.1])
def test_requested_spectrum(slope, ang):
    r = Roughness(0.003, seed=4, slope=slope)
    k, P = line_spectrum(r, ang)
    for lo, hi in ((0.2, 0.5), (0.5, 1), (1, 2), (2, 5)):
        q = (k >= lo) & (k < hi)
        assert abs(10 * np.log10(P[q].sum() / r.spectrum(k[q]).sum())) < 1.0, (lo, hi)
    q = (k > 0.3) & (k < 5)
    assert abs(np.polyfit(np.log(k[q]), np.log(P[q]), 1)[0] + slope) < 0.15


def test_amplitude_is_band_rms():
    got = []
    for seed in range(4):
        k, P = line_spectrum(Roughness(0.002, seed), 0.4)
        q = (k >= BAND[0]) & (k <= BAND[1])
        got.append(np.sqrt(P[q].sum() * k[1]))
    assert np.mean(got) == pytest.approx(0.002, rel=0.08)


def test_smooth_scalar_and_repeatable():
    r = Roughness(0.002, 1)
    assert isinstance(r(1.0, 2.0), float)
    assert r(1.0, 2.0) == Roughness(0.002, 1)(1.0, 2.0) != Roughness(0.002, 2)(1.0, 2.0)
    x = np.linspace(0, 1, 20001)
    h = r(x, 0 * x)
    assert np.abs(np.diff(h, 2)).max() / 5e-5 ** 2 < 200  # curvature stays finite: no kinks between grid cells
    np.testing.assert_allclose(r.scaled(0.004)(x, x), 2 * r(x, x), rtol=1e-12)
