"""Source 1, drawn runs (tier 0). Edges, headings, speed and stance are smooth functions of time; nothing is dynamic and nothing is claimed about skiing.

What is respected: path radius follows sidecut and edge in a carve; lean balances speed and radius in the middle of a turn; the skis sit on a hill whose slope changes
smoothly. What is not: snow, falls as physics, vibration, the 3 cm by which a ski's centre rises on its edge."""
from __future__ import annotations

import numpy as np
from scipy.interpolate import BSpline
from scipy.optimize import lsq_linear

from ...frames import G, X, Y, Z, qrot
from ...motion import HINGE_IN_SKI, Motion
from .cases import PUSH_EDGE, WASHOUT, push_out
from .jets import Jet, RJet, VJet, bump, ripple, step
from .wash import Wash

D = np.pi / 180
WAIST_HALF = 0.034


class Bad(Exception):
    """This random draw gives an implausible run; draw again."""


class Phase:
    """phi(t) of a block of turns: phi = i pi at the start of turn i. Turn -1 is the entry and turn N the exit. dt/dphi is a positive quadratic spline."""

    def __init__(self, t0, T, least=0.35):
        self.t0, self.T, n = t0, np.asarray(T, float), len(T)
        A = np.diag(np.full(n, 2 / 3)) + np.diag(np.full(n - 1, 1 / 6), 1) + np.diag(np.full(n - 1, 1 / 6), -1)
        A[0, 0] = A[-1, -1] = 5 / 6
        c = np.linalg.solve(A, self.T)
        if c.min() < least * self.T.mean():
            raise Bad("turn times too uneven to join smoothly")
        self.c = self._pad(c)
        self.rate = BSpline(np.arange(-4.0, n + 5), self.c, 2)
        self.time = self.rate.antiderivative()
        self.base = self.time(0.0)

    @staticmethod
    def _pad(c):
        return np.r_[[c[0]] * 3, c, [c[-1]] * 3]

    def switch(self, i):
        return self.t0 + float(self.time(i + 1.0) - self.base)

    def spline(self, values):
        """Smooth positive function of phi through roughly the given value in each turn."""
        s = BSpline(np.arange(-4.0, len(values) + 5), self._pad(np.asarray(values, float)), 2)
        n = len(values)
        return lambda phi: (phi / np.pi + 1).f(*(lambda u, d=d: d(np.clip(u, -1, n + 1)) for d in (s, s.derivative(), s.derivative(2))))  # constant beyond the ends

    def when(self, phi):
        """Jet of the time at which the phase is phi (a Jet)."""
        n = len(self.T)
        u = phi / np.pi + 1
        r0, rn, end = self.rate(0.0), self.rate(float(n)), self.time(n) - self.base
        d1 = self.rate.derivative()
        mid = lambda a, lo, hi: np.where(u.x < 0, lo, np.where(u.x > n, hi, a))
        c = np.clip(u.x, 0, n)
        return u.f(lambda x: self.t0 + mid(self.time(c) - self.base, x * r0, end + (x - n) * rn), lambda x: mid(self.rate(c), r0, rn), lambda x: mid(d1(c), 0, 0))

    def __call__(self, t):
        """phi at times t (array or Jet). Outside the block it runs on at a constant rate."""
        tj = t if isinstance(t, Jet) else Jet(t, 1.0)
        n = len(self.T)
        x = tj.x - self.t0
        end = float(self.time(n) - self.base)
        u = np.interp(x, self.time(np.linspace(0, n, 40 * n + 1)) - self.base, np.linspace(0, n, 40 * n + 1))
        for _ in range(6):
            u = np.clip(u - (self.time(u) - self.base - x) / self.rate(u), 0, n)
        r, r1 = self.rate(u), self.rate.derivative()(u)
        r0, rn = self.rate(0.0), self.rate(float(n))
        lo, hi = x < 0, x > end
        u = np.where(lo, x / r0, np.where(hi, n + (x - end) / rn, u))
        r = np.where(lo, r0, np.where(hi, rn, r))
        r1 = np.where(lo | hi, 0, r1)
        return Jet((u - 1) * np.pi, np.pi / r * tj.d, np.pi * (-r1 / r**3 * tj.d**2 + tj.dd / r))


def add_load(m, acc, lean):
    """Snow force and boot moment: DRAWN, not simulated. Weight and inertia of the skier (acc: acceleration that the body needs, lean: signed edge that decides
    which ski is outside) are shared between the skis, 80 % outside at full lean, each part along the ski's own base normal, acting at its loaded edge."""
    load = m.meta["mass_kg"] * np.maximum(0, ((acc + G * Z) * m.n[:, 0]).sum(-1))
    out = .30 * np.tanh(lean / (8 * D))
    zk = qrot(m.q, np.broadcast_to(Z, m.p.shape))
    w = np.stack([.5 + out, .5 - out], 1)[..., None]
    m.snow_force = load[:, None, None] * w * zk / np.maximum(.3, (zk * m.n).sum(-1, keepdims=True))
    arm = np.stack([0 * m.edge, -WAIST_HALF * np.tanh(m.edge / (2 * D)), 0 * m.edge - HINGE_IN_SKI[2]], -1)
    m.boot_moment = np.cross(qrot(m.q, arm), m.snow_force)


class Track:
    """Collects what the two skis do, phase by phase, and turns it into a Motion. Every quantity is a sum of smooth pieces."""

    def __init__(self, duration, rate, rng, slope=12 * D, slope_top=1 * D, flat=6.0, stance=0.32, sidecut=15.0, mass=75.0, wobble=1.0 * D):
        self.t = np.arange(round(duration * rate)) / rate
        self.dt, self.rng = 1 / rate, rng
        zero = Jet(np.zeros(len(self.t)))
        self.V, self.chi, self.up = zero, zero, zero  # speed over the snow, heading asked for, speed of a chairlift
        self.yaw, self.edge, self.pitch, self.ahead, self.lift = ([zero, zero] for _ in range(5))
        self.side = [zero + stance / 2, zero - stance / 2]
        self.swing = [None, None]  # extra heading of a ski whose tail washes out
        self.spin = [[], []]  # tumbling rotations
        self.moving = zero
        self.late = 0.0
        self.th = zero
        self.share_th = zero
        self.k = None  # path curvature of the turns, times speed
        self.sidecut, self.mass = sidecut, mass
        self.slope, self.slope_top, self.flat = slope, slope_top, flat
        self.waves = [(rng.uniform(.2, .9) * D, rng.uniform(35, 120), rng.uniform(0, 2 * np.pi)) for _ in range(3)]
        common = ripple(self.t, rng, 0.8 * wobble, .15, 1.2)
        self.wob = [common + ripple(self.t, rng, 0.6 * wobble, .3, 3.0) for _ in (0, 1)]
        self.wob_yaw = [ripple(self.t, rng, 0.5 * wobble, .2, 2.0) for _ in (0, 1)]
        self.turns, self.segments = [], []

    def seg(self, kind, t0, t1):
        self.segments.append(dict(kind=kind, t0=round(float(t0), 4), t1=round(float(t1), 4)))

    def both(self, name, jet, right=None):
        a = getattr(self, name)
        a[0], a[1] = a[0] + jet, a[1] + (jet if right is None else right)

    def speed(self, t0, length, change):
        self.V = self.V + step(self.t, t0, length) * change

    def turn_block(self, t0, p):
        """Linked turns. p holds the numbers of one run; see scenario tables in cases.py. Returns the end time."""
        N, n = p["n"], p["n"] + 2
        z = np.r_[0, p["zT"][:N], 0]
        T = p["T"] * (1 + p["cvT"] * z)
        ph = Phase(t0, T)
        t, phi = self.t, ph(self.t)
        side = np.where(np.arange(-1, N + 1) % 2 == 0, 1.0, -1.0) * p["first"]  # +1 = right turn
        E = p["E"] * (1 + p["cvE"] * p["zE"][:n]) 
        A = p["attack"] * (1 + p["cvA"] * p["zA"][:n])
        E, A = ph.spline(np.clip(E, 2 * D, 72 * D)), ph.spline(np.clip(A, 0, 60 * D))
        end = ph.switch(N + 1)
        env = lambda s: step(s, t0, .8 * T[0]) * (1 - step(s, end - .8 * T[-1], .8 * T[-1]))

        def shape(f):
            return (f + f.sin() ** 2 * p["build"]).sin() * p["first"]

        def edge(s):
            """Edge of the outside ski, seen with the time shift in s."""
            f = ph(s)
            y = shape(f)
            return (y * E(f) + y ** 2 * (p["asym"] / 2)) * env(s)  # a true left/right difference: right turns tipped more than left ones

        th = edge(t)
        ripple_v = Jet(np.ones(len(t))) - (phi * 2).cos() * env(t) * p["ripple"]
        self.V = self.V * ripple_v
        if p["slowing"]:
            self.V = self.V * (1 - step(t, t0 + T[0], end - t0 - T[0]) * p["slowing"])
        # path: heading must swing between about +-H; the gain of each turn is found by iteration
        g = np.ones(n)
        H = np.maximum(p["H"] * (1 + .10 * p["zH"][:n + 1]), 4 * D)
        H[0] = H[-1] = 0
        lo, hi = p["gain"]
        idx = [np.searchsorted(t, ph.switch(i)) for i in range(-1, N + 2)]
        base = (th / (10 * D)).tanh() / (th.cos() * p["radius"]) if p["path"] == "sidecut" else shape(phi) * env(t) / p["radius"]
        for _ in range(14):
            k = self.V * base * ph.spline(g)(phi)
            ch = k.integral(self.dt).x
            got = np.abs(np.diff(ch[np.minimum(idx, len(t) - 1)]))
            a = got / g
            M = np.zeros((n + n + 1 + n, 2 * n + 1))
            r = np.zeros(len(M))
            for i in range(n):
                M[i, [i, n + i, n + i + 1]] = 50 * a[i], -50, -50
            M[n:2 * n + 1, n:] = np.eye(n + 1) / (.12 * p["H"])
            r[n:2 * n + 1] = H / (.12 * p["H"])
            M[2 * n + 1:, :n] = np.eye(n) / .15
            r[2 * n + 1:] = 1 / .15
            lb, ub = np.r_[np.full(n, lo), np.zeros(n + 1)], np.r_[np.full(n, hi), np.full(n + 1, 78 * D)]
            lb[0], lb[n - 1], ub[0], ub[n - 1] = .1, .1, 3, 3
            ub[[n, 2 * n]] = 1e-3
            new = lsq_linear(M, r, (lb, ub)).x[:n]
            if np.abs(new - g).max() < 2e-4:
                g = new
                break
            g = new
        k = self.V * base * ph.spline(g)(phi)
        ch = -k.integral(self.dt).x
        if np.abs(ch).max() > 85 * D or abs(ch[-1]) > 12 * D:
            raise Bad("the path wanders off the fall line")
        self.k = k if self.k is None else self.k + k
        # skis
        r_in, lag = p["inside"], p["lag"]
        wash = Wash(p["case"], phi, side[1:-1], p["wash"], p["wash_rng"], env(t), p["T"]) if p["case"] in WASHOUT else None
        for b, inside_sign in ((0, -1), (1, 1)):  # the left leg is inside in a left turn (edge < 0)
            s = Jet(t, 1.0)
            if lag and b in p["late_legs"]:  # late only when this leg becomes the inside leg
                s = s - (1 + phi.cos() * inside_sign * p["first"]) * (lag / 2)
            if wash:
                s = s - wash.hold * env(t)
                self.swing[b] = wash.yaw(b)
            e = edge(s) * (wash.edge if wash else 1.0)
            m = e * (.5 * (1 + r_in) - (e / max(5 * D, .25 * p["E"])).tanh() * (.5 * (1 - r_in) * inside_sign))
            toe = env(t) * (p["toe"] / 2) * (1 if b == 0 else -1)
            self.edge[b] = self.edge[b] + m + toe * (p["wedge_edge"] * 2 / p["toe"] if p["toe"] else 0)
            if p["push"]:
                open_ = push_out(phi, side[1:-1], b, p["push"], env(t)) * (1 if b == 0 else -1)
                self.edge[b] = self.edge[b] + open_ * PUSH_EDGE
                self.yaw[b] = self.yaw[b] - open_
            f = phi
            pivot = Jet(np.zeros(len(t)))
            if p["pivot"]:
                psi = phi.x / np.pi % 1
                on = psi < 1 / 3
                q = (phi * 3).sin()
                pivot = q ** 4 * p["pivot"] * np.where(on, side[np.clip(np.floor(phi.x / np.pi).astype(int) + 1, 0, n - 1)], 0) * env(t)
            skid = shape(f + f.sin() ** 2 * .25) * A(phi) * env(t)
            self.yaw[b] = self.yaw[b] - skid - pivot - toe - env(t) * (p["diverge"] / 2) * (1 if b == 0 else -1)
        self.th = self.th + th
        self.share_th = self.share_th + (edge(Jet(t - p["late_load"], 1.0)) if p["late_load"] else th)
        if p["toe"]:  # a wedge needs room between the boots, or the tips would cross
            wide = env(t) * max(0, .16 + 1.6 * np.sin(p["toe"] / 2) - (self.side[0].x[0] - self.side[1].x[0])) / 2
            self.both("side", wide, -wide)
        for i in range(-1, N + 1):
            self.turns.append(dict(t0=ph.switch(i), t1=ph.switch(i + 1), dir="right" if side[i + 1] > 0 else "left", style="mixed", fault=None,
                                   entry=i == -1, exit=i == N))
        if wash:
            wash.mark(self.turns[-N - 1:-1], self.turns[-N - 2:])
        self.seg("turns", ph.switch(0), ph.switch(N))
        return end

    def head(self, t0, length, change, lean=0.0):
        """A change of travel direction by `change` (left positive), leaning with it."""
        self.chi = self.chi + step(self.t, t0, length) * change
        if lean:
            b = bump(self.t, t0, length) * (-np.sign(change) * lean)
            self.both("edge", b)
            self.th = self.th + b
            self.share_th = self.share_th + b
            self.turns.append(dict(t0=float(t0), t1=float(t0 + length), dir="left" if change > 0 else "right", style="mixed", fault=None, entry=True, exit=True))

    def stop(self, t0, V, side, wedge=False):
        """Brake to a stand: across the hill, or straight in a wedge. Returns the end time."""
        L = max(1.6, V / 3.5)
        self.V = self.V * (1 - step(self.t, t0 + .3, L))
        t1 = t0 + .3 + L
        if wedge:
            up, dn = step(self.t, t0, 1.0), step(self.t, t1 + .5, 1.0)
            w = up - dn
            self.both("yaw", w * (-20 * D), w * (20 * D))
            self.both("edge", w * (16 * D), w * (-16 * D))
        else:
            self.chi = self.chi + step(self.t, t0, L) * (side * 35 * D)
            self.both("yaw", step(self.t, t0, .7 * L) * (side * 50 * D))
            self.both("edge", step(self.t, t0, .8 * L) * (-side * 24 * D) + step(self.t, t1, .8) * (side * 14 * D))
        self.seg("braking", t0, t1)
        return t1 + (1.5 if wedge else .8)

    def turn_on_spot(self, t0, length, change):
        """Standing: step the skis round."""
        self.chi = self.chi + step(self.t, t0, length) * change
        n = max(2, round(length))
        for i in range(2 * n):
            self.lift[i % 2] = self.lift[i % 2] + bump(self.t, t0 + i * length / 2 / n, length / 2 / n) * .06
        self.seg("stepping", t0, t0 + length)
        return t0 + length

    def flat_reference(self, t0, hold=4.0):
        """Still, skis flat on nearly level snow, at two opposite headings."""
        t = self.turn_on_spot(t0, 3.0, np.pi / 2)
        self.seg("flat_reference", t + .3, t + hold - .3)
        t = self.turn_on_spot(t + hold, 6.0, -np.pi)
        self.seg("flat_reference", t + .3, t + hold - .3)
        return self.turn_on_spot(t + hold, 3.0, np.pi / 2)

    def motion(self, meta):
        t = self.t
        chi = self.chi - (self.k.integral(self.dt) if self.k is not None else 0.0)
        c, s = chi.cos(), chi.sin()
        down = (self.V * c).integral(self.dt)
        sig = step(down, self.flat, 15.0) * (self.slope - self.slope_top) + self.slope_top
        for a, L, f in self.waves:
            sig = sig + step(down, self.flat, 15.0) * (down * (2 * np.pi / L) + f).sin() * a
        hill = RJet.about(Y, sig)
        rail = self.up  # chairlift: straight line, 17 degrees up, back over the hill
        v = hill.rotate(VJet.of(self.V * c, self.V * s, 0.0))
        v = v + VJet.of(rail * -np.cos(17 * D), rail * 0, rail * np.sin(17 * D))
        pos = [Jet(v.x[:, i], v.d[:, i], v.dd[:, i]).integral(self.dt) for i in range(3)]
        centre = VJet(np.stack([k.x for k in pos], -1), v.x, v.d)
        go = (self.V * .5).tanh()  # nothing wobbles while standing
        body = hill * RJet.about(Z, chi)
        out = {k: [] for k in ("p", "q", "v", "w", "a", "dw")}
        for b in (0, 1):
            head = body * RJet.about(Z, self.yaw[b] + self.wob_yaw[b] * go)
            swing = self.swing[b]
            R = (head * RJet.about(Z, swing) if swing is not None else head) * RJet.about(Y, self.pitch[b]) * RJet.about(X, self.edge[b] + self.wob[b] * go)
            for axis, ang in self.spin[b]:
                R = R * RJet.about(axis, ang)
            h = centre + body.rotate(VJet.of(self.ahead[b], self.side[b], self.lift[b]))
            if swing is not None:
                h = h + head.rotate(Wash.shift(swing))
            h = h + R.rotate(VJet(*(np.broadcast_to(x, (len(t), 3)) for x in (HINGE_IN_SKI, 0 * X, 0 * X))))
            for k, x in zip(out, (h.x, R.q, h.d, R.w, h.dd, R.dw)):
                out[k].append(x)
        n = qrot(hill.q, np.broadcast_to(Z, (len(t), 3)))
        out = {k: np.stack(x, 1) for k, x in out.items()}
        m = Motion(t, **out, n=np.stack([n, n], 1), turns=sorted(self.turns, key=lambda x: x["t0"]), meta=dict(kind="analytic", mass_kg=self.mass, segments=self.segments, **meta))
        add_load(m, v.d, self.share_th.x)
        att = m.attack
        sp = np.linalg.norm(m.v, axis=-1)
        m.slip = -sp * np.sin(att) * np.tanh(m.edge / (2 * D))
        return m
