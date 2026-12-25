"""Snow surface roughness: a frozen random height field for Terrain.bump. SPEC.md 4.6 allows ONE fitted number, the amplitude; the slope is fixed beforehand.

    bump = Roughness(amplitude=0.002, seed=1)      # metres
    make_core("a", ski, snow, Terrain(slope=0.2, bump=bump), nodes=81)

Along any straight line the one-sided height spectrum is  G(k) = G1 k^-w  (k in cycles per metre, G in m^3), between k_lo and k_hi.
`amplitude` is the rms height carried by wavelengths from 0.3 to 3 m on such a line: what a ski at 9 m/s meets at 3 to 30 Hz.

Slope w = 2, fixed on 25 December 2026 before any comparison. Sources: groomed snow, Fassnacht et al. 2026 (doi 10.3390/glacies3010004, Fig 7): fractal dimension
1.54 along a 0.6 m roughness board (32 to 300 mm) and 2.31 on a scan (48 to 440 mm). With w = 5 - 2 D for a profile and 7 - 2 D for a surface that is 1.92 and 2.38. Between
the groomer's tracks it is 1.16 on the board. Roads (ISO 8608) use 2. Beyond 0.44 m nobody has measured a piste that we know of, so for the wavelengths that matter most here w = 2
is an extrapolation. One melting piste on one day.
The field is isotropic, Gaussian and has no groomer teeth (16 mm): shorter waves than 1/k_hi = 0.1 m are left out, because a ski strip is stiff and wide against them."""
from __future__ import annotations

import numba as nb
import numpy as np

SLOPE = 2.0
BAND = (1 / 3.0, 1 / 0.3)  # cycles per metre, the band in which `amplitude` is counted


@nb.njit(cache=True, fastmath=True)
def _cubic(z, u, v, out):
    """Periodic cubic B-spline (twice differentiable, so vertical velocity and acceleration of a gliding ski are continuous) with prefiltered coefficients z."""
    n = z.shape[0]
    for i in range(len(u)):
        fu, fv = np.floor(u[i]), np.floor(v[i])
        a, b = u[i] - fu, v[i] - fv
        ia, ib = int(fu) - 1, int(fv) - 1
        wa = ((1 - a) ** 3 / 6, (4 - 6 * a * a + 3 * a ** 3) / 6, (1 + 3 * a + 3 * a * a - 3 * a ** 3) / 6, a ** 3 / 6)
        wb = ((1 - b) ** 3 / 6, (4 - 6 * b * b + 3 * b ** 3) / 6, (1 + 3 * b + 3 * b * b - 3 * b ** 3) / 6, b ** 3 / 6)
        s = 0.0
        for p in range(4):
            row = 0.0
            for q in range(4):
                row += wb[q] * z[(ia + p) % n, (ib + q) % n]
            s += wa[p] * row
        out[i] = s


class Roughness:
    """Callable (x, y) -> height in m; x and y are snow-frame coordinates, any equal shapes. The surface is a square tile that repeats every `size` metres along axes turned
    31.7 degrees from the fall line, so that no straight track down the hill meets the same snow again."""

    def __init__(self, amplitude, seed=0, slope=SLOPE, k_lo=0.05, k_hi=10.0, size=40.96, grid=0.02):
        n = round(size / grid)
        self.amplitude, self.seed, self.slope, self.k_lo, self.k_hi, self.size, self.grid = float(amplitude), seed, slope, k_lo, k_hi, n * grid, grid
        kx, ky = np.fft.fftfreq(n, grid), np.fft.rfftfreq(n, grid)
        k = np.hypot(kx[:, None], ky[None, :])
        on = (k >= k_lo) & (k <= k_hi)
        # a surface with two-sided spectrum c k^-(w+1) has the one-sided line spectrum G1 k^-w with G1 = 2 c B, B = integral of (1 + t^2)^(-(w+1)/2) dt
        t = np.tan((np.arange(4000) + 0.5) / 4000 * np.pi / 2)
        B = 2 * np.sum((1 + t * t) ** ((1 - slope) / 2)) * np.pi / 2 / 4000
        self.G1 = self.amplitude ** 2 / _power(*BAND, slope)
        S = np.zeros_like(k)
        S[on] = self.G1 / (2 * B) * k[on] ** -(slope + 1)
        noise = np.fft.rfft2(np.random.default_rng(seed).standard_normal((n, n)))  # each cell has variance n^2
        spline = lambda f: (2 + np.cos(2 * np.pi * f * grid)) / 3  # undo the smoothing of the B-spline
        self._z = np.fft.irfft2(noise * np.sqrt(S) / grid / (spline(kx)[:, None] * spline(ky)[None, :]), s=(n, n))
        self._c, self._s = np.cos(np.radians(31.7)) / grid, np.sin(np.radians(31.7)) / grid

    def __call__(self, x, y):
        x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float))
        out = np.empty(x.size)
        _cubic(self._z, (self._c * x + self._s * y).ravel(), (-self._s * x + self._c * y).ravel(), out)
        return out.reshape(x.shape) if x.ndim else float(out[0])

    def spectrum(self, k):
        """The requested one-sided line spectrum, m^3. Within a factor of 2 of either end of the band the real one is lower, because the ends are cut in both directions."""
        k = np.asarray(k, float)
        return np.where((k >= self.k_lo) & (k <= self.k_hi), self.G1 * np.maximum(k, 1e-9) ** -self.slope, 0.0)

    def scaled(self, amplitude):
        """The same bumps with another height."""
        new = object.__new__(Roughness)
        new.__dict__.update(self.__dict__)
        new._z = self._z * (amplitude / self.amplitude)
        new.amplitude, new.G1 = float(amplitude), self.G1 * (amplitude / self.amplitude) ** 2
        return new


def _power(a, b, w):
    """Integral of k^-w from a to b."""
    return np.log(b / a) if abs(w - 1) < 1e-9 else (b ** (1 - w) - a ** (1 - w)) / (1 - w)
