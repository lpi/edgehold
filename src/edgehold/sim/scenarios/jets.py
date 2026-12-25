"""Values that carry their first and second time derivative, so that everything built from them has exact velocities and accelerations.

Jet: a scalar function of time.  VJet: a vector.  RJet: a rotation with angular velocity and acceleration in the components of its outer frame."""
from __future__ import annotations

import numpy as np

from ...frames import qaxis, qmul, qrot


class Jet:
    __slots__ = ("x", "d", "dd")
    __array_priority__ = 100

    def __init__(self, x, d=0.0, dd=0.0):
        self.x = np.asarray(x, float)
        self.d, self.dd = (np.broadcast_to(np.asarray(k, float), self.x.shape) for k in (d, dd))

    def __add__(self, o):
        return Jet(self.x + o.x, self.d + o.d, self.dd + o.dd) if isinstance(o, Jet) else Jet(self.x + o, self.d, self.dd)

    __radd__ = __add__

    def __neg__(self):
        return Jet(-self.x, -self.d, -self.dd)

    def __sub__(self, o):
        return self + (-o)

    def __rsub__(self, o):
        return (-self) + o

    def __mul__(self, o):
        if isinstance(o, Jet):
            return Jet(self.x * o.x, self.d * o.x + self.x * o.d, self.dd * o.x + 2 * self.d * o.d + self.x * o.dd)
        return Jet(self.x * o, self.d * o, self.dd * o)

    __rmul__ = __mul__

    def __truediv__(self, o):
        return self * o.f(lambda x: 1 / x, lambda x: -1 / x**2, lambda x: 2 / x**3) if isinstance(o, Jet) else self * (1.0 / o)

    def f(self, f, f1, f2):
        """f(self), given f and its first two derivatives."""
        a, b = f1(self.x), f2(self.x)
        return Jet(f(self.x), a * self.d, b * self.d**2 + a * self.dd)

    def __pow__(self, n):
        return self.f(lambda x: x**n, lambda x: n * x ** (n - 1), lambda x: n * (n - 1) * x ** (n - 2))

    def sin(self):
        return self.f(np.sin, np.cos, lambda x: -np.sin(x))

    def cos(self):
        return self.f(np.cos, lambda x: -np.sin(x), lambda x: -np.cos(x))

    def tan(self):
        return self.f(np.tan, lambda x: 1 + np.tan(x) ** 2, lambda x: 2 * np.tan(x) * (1 + np.tan(x) ** 2))

    def atan(self):
        return self.f(np.arctan, lambda x: 1 / (1 + x * x), lambda x: -2 * x / (1 + x * x) ** 2)

    def tanh(self):
        return self.f(np.tanh, lambda x: 1 - np.tanh(x) ** 2, lambda x: -2 * np.tanh(x) * (1 - np.tanh(x) ** 2))

    def integral(self, dt, start=0.0):
        """Jet of the time integral. Sixth order: it uses value and both derivatives at the two ends of every step."""
        x, d, dd = self.x, self.d, self.dd
        s = dt / 2 * (x[1:] + x[:-1]) + dt**2 / 10 * (d[:-1] - d[1:]) + dt**3 / 120 * (dd[1:] + dd[:-1])
        return Jet(start + np.concatenate([[0.0], np.cumsum(s)]), x, d)


def step(t, t0, length):
    """0 before t0, 1 after t0 + length, with three continuous derivatives. t may be an array or a Jet."""
    if isinstance(t, Jet):
        return t.f(*(lambda x, k=k: _s7((x - t0) / length)[k] / length**k for k in range(3)))
    s = _s7((np.asarray(t, float) - t0) / length)
    return Jet(s[0], s[1] / length, s[2] / length**2)


def bump(t, t0, length):
    """Rises from 0 to 1 and back to 0 within length; it has the shape of the derivative of step(). t may be an array or a Jet."""
    if isinstance(t, Jet):
        return t.f(*(lambda x, k=k: _s7((x - t0) / length)[k + 1] / length**k / 2.1875 for k in range(3)))
    s = _s7((np.asarray(t, float) - t0) / length)
    return Jet(s[1], s[2] / length, s[3] / length**2) * (1 / 2.1875)


def _s7(x):
    x = np.clip(x, 0, 1)
    y = x * (1 - x)
    return (x**4 * (35 - 84 * x + 70 * x**2 - 20 * x**3), 140 * y**3, 420 * y**2 * (1 - 2 * x), 840 * y * (1 - 2 * x) ** 2 - 840 * y**2)


def ripple(t, rng, rms, lo, hi, n=24):
    """Smooth random wobble with the given RMS and frequencies between lo and hi Hz."""
    f = np.exp(rng.uniform(np.log(lo), np.log(hi), n))
    a = rng.uniform(0, 2 * np.pi, n)
    w = 2 * np.pi * f
    k = rms * np.sqrt(2 / n)
    p = np.outer(t, w) + a
    s, c = np.sin(p), np.cos(p)
    return Jet(k * s.sum(1), k * (c @ w), -k * (s @ w**2))


class VJet:
    """Vector with first and second derivative, arrays (T, 3)."""
    __slots__ = ("x", "d", "dd")

    def __init__(self, x, d, dd):
        self.x, self.d, self.dd = x, d, dd

    @classmethod
    def of(cls, *c):
        """From three components, each a Jet or a number."""
        n = next(len(k.x) for k in c if isinstance(k, Jet))
        c = [k if isinstance(k, Jet) else Jet(np.full(n, float(k))) for k in c]
        return cls(*(np.stack([getattr(k, a) for k in c], -1) for a in ("x", "d", "dd")))

    def __add__(self, o):
        return VJet(self.x + o.x, self.d + o.d, self.dd + o.dd)


class RJet:
    """Rotation q_AB with angular velocity w and acceleration dw, both in components of A."""
    __slots__ = ("q", "w", "dw")

    def __init__(self, q, w, dw):
        self.q, self.w, self.dw = q, w, dw

    @classmethod
    def about(cls, axis, angle: Jet):
        a = np.asarray(axis, float)
        return cls(qaxis(a, angle.x), angle.d[:, None] * a, angle.dd[:, None] * a)

    def __mul__(self, o):
        rw = qrot(self.q, o.w)
        return RJet(qmul(self.q, o.q), self.w + rw, self.dw + qrot(self.q, o.dw) + np.cross(self.w, rw))

    def rotate(self, v: VJet) -> VJet:
        r, rd = qrot(self.q, v.x), qrot(self.q, v.d)
        wr = np.cross(self.w, r)
        return VJet(r, wr + rd, np.cross(self.dw, r) + np.cross(self.w, wr) + 2 * np.cross(self.w, rd) + qrot(self.q, v.dd))
