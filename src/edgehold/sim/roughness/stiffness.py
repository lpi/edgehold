"""Bending stiffness of the ski of Beuken et al. 2024, from their own ring-down test (paper, Fig 7): the front half hangs over a table edge, the tip is pulled 8 cm and let go.

  python -m edgehold.sim.roughness.stiffness

Read off the figure by colour: half peak-to-peak of the vertical acceleration near t = 18.86 s at the five front sensors; 11.05 Hz there (11.25 Hz late in the test).
Reading error about 1.5 m/s^2 and 0.05 Hz. Unknown: where the table edge was, so it is fitted too. EI scales with the assumed mass of the ski."""
import numpy as np
from scipy.linalg import eigh
from scipy.optimize import least_squares

from .real import X_M

AMP = np.array([9.7, 23.45, 43.2, 70.3, 108.2])  # m/s^2, sensors from binding to tip
F0 = 11.05
TIP, FLAT, POWER = 1.017, 0.10, 3.0
RHO = 2.13 / 1.80  # kg/m, bare ski (2124 and 2137 g on blisterreview.com's scale, quoted by a search engine; the page itself refused to open)
HUB, X_HUB, SENSOR = 0.25, 0.315, 0.012  # kg, m, kg: share of the 0.41 kg of electronics in the box and per sensor, guesses


def ei(mid, end, x):
    return end + (mid - end) * (1 - np.clip((x - FLAT) / (TIP - FLAT), 0, 1)) ** POWER


def first_mode(mid, end, edge, hub=HUB, rho=RHO, n=36):
    """(frequency, shape at the five sensors relative to the tip-most) of the overhanging part, clamped at x = edge."""
    x = np.linspace(edge, TIP, n + 1)
    L = x[1] - x[0]
    K, M = np.zeros((2 * n + 2,) * 2), np.zeros((2 * n + 2,) * 2)
    k = np.array([[12, 6 * L, -12, 6 * L], [6 * L, 4 * L * L, -6 * L, 2 * L * L], [-12, -6 * L, 12, -6 * L], [6 * L, 2 * L * L, -6 * L, 4 * L * L]]) / L ** 3
    m = rho * L / 420 * np.array([[156, 22 * L, 54, -13 * L], [22 * L, 4 * L * L, 13 * L, -3 * L * L], [54, 13 * L, 156, -22 * L], [-13 * L, -3 * L * L, -22 * L, 4 * L * L]])
    for i in range(n):
        s = slice(2 * i, 2 * i + 4)
        K[s, s] += ei(mid, end, (x[i] + x[i + 1]) / 2) * k
        M[s, s] += m
    for at, kg in [(X_HUB, hub)] + [(q, SENSOR) for q in X_M[:5]]:
        j = round((at - edge) / L)
        M[2 * j, 2 * j] += kg
    w, V = eigh(K[2:, 2:], M[2:, 2:], subset_by_index=[0, 0])
    v = np.interp(X_M[:5], x[1:], V[0::2, 0])
    return float(np.sqrt(w[0]) / 2 / np.pi), v / v[-1]


def fit(hub=HUB, rho=RHO):
    def miss(q):
        f, v = first_mode(np.exp(q[0]), np.exp(q[1]), q[2], hub, rho)
        return np.r_[20 * (f - F0) / F0, 8 * np.log(np.abs(v) / (AMP / AMP[-1]))]
    r = least_squares(miss, [np.log(600), np.log(60), 0.12], x_scale=[0.3, 0.3, 0.05], bounds=([4, 1, 0], [8, 6, 0.3]))
    return np.exp(r.x[0]), np.exp(r.x[1]), r.x[2]


if __name__ == "__main__":
    for hub, rho in ((HUB, RHO), (0.15, RHO), (0.35, RHO), (HUB, 0.9 * RHO), (HUB, 1.1 * RHO)):
        mid, end, edge = fit(hub, rho)
        f, v = first_mode(mid, end, edge, hub, rho)
        print(f"box {hub} kg, ski {rho * 1.8:.2f} kg: EI_mid {mid:.0f}, EI_end {end:.0f} N m^2, table edge at {edge:.3f} m; {f:.2f} Hz, shape {np.round(v, 3)} against {np.round(AMP / AMP[-1], 3)}")
