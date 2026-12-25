"""The ski as a beam: Hermite bending (height and slope at every node) plus linear twist, 3 unknowns a node in the order w, slope, twist.
Band matrices are stored as A[i, j - i + BW]."""
from typing import NamedTuple

import numpy as np
from ._jit import jit

BW = 5


class Beam(NamedTuple):
    N: int
    h: float
    K: np.ndarray  # stiffness, bending and twist
    M: np.ndarray  # mass for w and slope
    J: np.ndarray  # rolling inertia for twist
    I0: np.ndarray  # integral of rho N
    I1: np.ndarray  # integral of rho x N
    Ih: np.ndarray  # integral of rho rest_height N
    It: np.ndarray  # integral of rolling inertia, twist unknowns
    C: np.ndarray  # (3, n) constraints: mean height and pitch over the sole, twist under the boot
    m: np.ndarray  # integrals of rho, rho x, rho x^2, rho h0, rho x h0, rho h0^2, rolling inertia
    beta: float  # damping = beta * K
    geo: np.ndarray  # waist, 1 / sidecut, camber / l^2, front, shovel rise / shovel^2, tail, tip, sidewall


def shapes(z, h):
    """Hermite functions of (w0, slope0, w1, slope1) at z in 0..1: value, first and second derivative with x."""
    return (np.array([1 - 3 * z**2 + 2 * z**3, h * (z - 2 * z**2 + z**3), 3 * z**2 - 2 * z**3, h * (z**3 - z**2)]),
            np.array([(6 * z**2 - 6 * z) / h, 1 - 4 * z + 3 * z**2, (6 * z - 6 * z**2) / h, 3 * z**2 - 2 * z]),
            np.array([(12 * z - 6) / h**2, (6 * z - 4) / h, (6 - 12 * z) / h**2, (6 * z - 2) / h]))


def geometry(ski):
    front = ski.tip - ski.shovel
    g = np.array([ski.waist, 1 / ski.sidecut, ski.camber / min(-ski.tail, front) ** 2, front, ski.shovel_rise / ski.shovel**2, ski.tail, ski.tip, ski.sidewall])
    x = np.linspace(ski.tail, ski.tip, 50)
    if not (np.allclose(ski.half_width(x), g[0] / 2 + x**2 * g[1] / 2) and np.allclose(ski.rest_height(x), -g[2] * x**2 + g[4] * np.maximum(0, x - front) ** 2)):
        raise ValueError("core A has the shapes of sim.api.Ski compiled in; this ski has other ones")
    return g


def make_beam(ski, nodes):
    N, n = nodes, 3 * nodes
    x = np.linspace(ski.tail, ski.tip, N)
    h = x[1] - x[0]
    K, M, J = (np.zeros((n, 2 * BW + 1)) for _ in range(3))
    I0, I1, Ih, It = (np.zeros(n) for _ in range(4))
    m, C = np.zeros(7), np.zeros((3, n))
    gz, gw = np.polynomial.legendre.leggauss(6)
    gz, gw = (gz + 1) / 2, gw / 2

    def put(A, dofs, k):
        for a, p in enumerate(dofs):
            for b, q in enumerate(dofs):
                A[p, q - p + BW] += k[a, b]

    for i in range(N - 1):
        wd, td = [3 * i, 3 * i + 1, 3 * i + 3, 3 * i + 4], [3 * i + 2, 3 * i + 5]
        xg = x[i] + gz * h
        EI, r0, tin = ski.EI(xg), ski.rest_height(xg), ski.twist_inertia(xg)
        for k in range(len(gz)):
            f, _, dd = shapes(gz[k], h)
            t, dt, g = np.array([1 - gz[k], gz[k]]), np.array([-1, 1]) / h, gw[k] * h
            put(K, wd, g * EI[k] * np.outer(dd, dd))
            put(K, td, g * ski.GJ_over_EI * EI[k] * np.outer(dt, dt))
            put(M, wd, g * ski.rho * np.outer(f, f))
            put(J, td, g * tin[k] * np.outer(t, t))
            I0[wd] += g * ski.rho * f
            I1[wd] += g * ski.rho * xg[k] * f
            Ih[wd] += g * ski.rho * r0[k] * f
            It[td] += g * tin[k] * t
            m += g * np.array([ski.rho, ski.rho * xg[k], ski.rho * xg[k] ** 2, ski.rho * r0[k], ski.rho * xg[k] * r0[k], ski.rho * r0[k] ** 2, tin[k]])
        a, b = max(x[i], -ski.sole / 2), min(x[i + 1], ski.sole / 2)
        if b > a:
            for k in range(len(gz)):
                y = a + (b - a) * gz[k]
                f = shapes((y - x[i]) / h, h)[0] * gw[k] * (b - a) / ski.sole
                C[0, wd] += f
                C[1, wd] += f * y / ski.sole
        if x[i] <= 0 < x[i + 1]:
            C[2, td] = [1 + x[i] / h, -x[i] / h]
    beam = Beam(N, h, K, M, J, I0, I1, Ih, It, C, m, 0.0, geometry(ski))
    return beam._replace(beta=2 * ski.damping / free_frequencies(beam)[0])


def dense(A):
    n = len(A)
    D = np.zeros((n, n))
    for i in range(n):
        for j in range(max(0, i - BW), min(n, i + BW + 1)):
            D[i, j] = A[i, j - i + BW]
    return D


def free_frequencies(beam):
    """Free-free bending frequencies, rad/s, without the two rigid motions."""
    from scipy.linalg import eigh

    k = np.arange(3 * beam.N) % 3 != 2
    w2 = eigh(dense(beam.K)[np.ix_(k, k)], dense(beam.M)[np.ix_(k, k)], eigvals_only=True, subset_by_index=[2, 5])
    return np.sqrt(w2)


@jit
def factor(A):
    n = A.shape[0]
    for i in range(n):
        d = 1 / A[i, BW]
        for k in range(i + 1, min(n, i + BW + 1)):
            f = A[k, i - k + BW] * d
            if f != 0:
                A[k, i - k + BW] = f
                for j in range(1, min(n - i, BW + 1)):
                    A[k, i - k + BW + j] -= f * A[i, BW + j]


@jit
def solve_many(A, B):
    """Solve for every column of B at once, in place."""
    n, m = B.shape
    for i in range(n):
        for j in range(max(0, i - BW), i):
            f = A[i, j - i + BW]
            if f != 0:
                for k in range(m):
                    B[i, k] -= f * B[j, k]
    for i in range(n - 1, -1, -1):
        for j in range(i + 1, min(n, i + BW + 1)):
            f = A[i, j - i + BW]
            for k in range(m):
                B[i, k] -= f * B[j, k]
        f = 1 / A[i, BW]
        for k in range(m):
            B[i, k] *= f


@jit
def mul(A, x, y, f):
    """y += f A x"""
    n = A.shape[0]
    for i in range(n):
        s = 0.0
        for j in range(max(0, i - BW), min(n, i + BW + 1)):
            s += A[i, j - i + BW] * x[j]
        y[i] += f * s


@jit
def solve3(S, b):
    """3 x 3 system by Cramer's rule."""
    a = S
    c0, c1, c2 = a[1, 1] * a[2, 2] - a[1, 2] * a[2, 1], a[1, 2] * a[2, 0] - a[1, 0] * a[2, 2], a[1, 0] * a[2, 1] - a[1, 1] * a[2, 0]
    d = a[0, 0] * c0 + a[0, 1] * c1 + a[0, 2] * c2
    x = (b[0] * c0 + b[1] * (a[0, 2] * a[2, 1] - a[0, 1] * a[2, 2]) + b[2] * (a[0, 1] * a[1, 2] - a[0, 2] * a[1, 1])) / d
    y = (b[0] * c1 + b[1] * (a[0, 0] * a[2, 2] - a[0, 2] * a[2, 0]) + b[2] * (a[0, 2] * a[1, 0] - a[0, 0] * a[1, 2])) / d
    z = (b[0] * c2 + b[1] * (a[0, 1] * a[2, 0] - a[0, 0] * a[2, 1]) + b[2] * (a[0, 0] * a[1, 1] - a[0, 1] * a[1, 0])) / d
    return x, y, z
