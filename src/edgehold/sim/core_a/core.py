"""Core A as an object: trial() and commit() of sim/api.py around the compiled step."""
import math

import numpy as np

from ...frames import G, qmatrix
from ..api import SoleReaction
from . import kernel as k
from .beam import make_beam, shapes
from .contact import MV, NO, TRIM, snow_params

GRAVITY = np.array([0.0, 0.0, -G])
ZERO = np.zeros(3)


class CoreA:
    """One flexible ski on one piece of snow. spacing: largest distance between snow stations, m; a beam element is divided evenly. Default 13.5 mm, or less on very hard snow, where
    a ski presses only at the ends of its contact, over a length of about (EI / (H width))^(1/4): 19 mm at 90 N/mm3.
    After commit(): d, dd, d2 hold the beam unknowns (height w, slope, twist at each node, relative to the sole, without rest_height) and their two rates."""

    watch = None  # called with the core just before every accepted step, for the validation rungs

    def __init__(self, ski, snow, terrain, nodes=41, memory=True, spacing=None, gravity=True):
        self.ski, self.snow, self.terrain, self.memory = ski, snow, terrain, memory
        self.beam, self.sn = make_beam(ski, nodes), snow_params(snow)
        spacing = spacing or min(0.0135, 0.35 * (ski.EI_mid / (snow.H * ski.waist)) ** 0.25)
        self.ds = self.beam.h / math.ceil(self.beam.h / spacing - 1e-6)
        self.S = np.ascontiguousarray(qmatrix(terrain.q_ws).T)  # world to snow axes
        self.grav = self.S @ GRAVITY if gravity else ZERO
        n, live = 3 * nodes, int((ski.tip - ski.tail + 1.0) / self.ds) + 8
        self.sp = k.snowpack(2 * live)
        self.lo = self.hi = 0
        self.tol = 1e-11 / (self.sn[4] * ski.waist * (ski.tip - ski.tail))
        self.trim = TRIM * snow.S0 / self.sn[4] if snow.S0 < 1e9 else 1e-9
        self.d, self.dd, self.d2 = np.zeros(n), np.zeros(n), np.zeros(n)
        self.under = np.zeros(n)  # height of the centre line under the boot from the beam unknowns
        i = int(-ski.tail / self.beam.h)
        self.under[[3 * i, 3 * i + 1, 3 * i + 3, 3 * i + 4]] = shapes(-ski.tail / self.beam.h - i, self.beam.h)[0]
        self.old = None  # (d, dd) one commit earlier
        self.dt_old = 0.0
        self.pose = self.where = None  # committed p and axis, p, attitude and velocity, in snow axes
        self.guess = np.zeros(n)
        self.power = np.zeros(3)
        self.left = np.zeros(4)  # work left in the snow behind the ski: base, wall, friction across (J), length of track (m)
        self.book = np.zeros(3)  # J lost so far: cut, pack, glide
        f = np.zeros
        self.wk = (f(16 * k.NSEED), f(k.NOUT), f(16 * k.NOUT), f(NO), f(NO), f(NO), f(12), f(6), f(2 * live), f((2 * live, 6)))
        self.big = (f((n, 11)), f(n), f(n), f((n, 4)), f(n), f((6, n)), f((n, 12)), f((n, 21)), f((2, n)), f(n), f(n))
        self.diag, self.FX, self.res = f((2 * live, k.NDIAG)), f((6, 18)), f(15)
        self.ty, self.tz = f(4 * MV), f(4 * MV)
        self.last = None
        self.rounds = self.shown = 0

    def _hang(self, R, a, dw):
        """Shape of the ski held still in the air."""
        d = np.zeros_like(self.d)
        for _ in range(4):
            k.step(self.beam, self.sn, self.sp, 0, 0, self.ds, False, ZERO, R, ZERO, ZERO, a, dw, self.grav, 10.0, 0.0, 10.0 * d, 0 * d, d, np.zeros_like(d), np.zeros_like(d),
                   self.tol, self.res, self.FX, self.diag, self.wk, self.big, False)
        return d

    def _bumps(self, lo, hi):
        sp, t = self.sp, k.DB * (np.arange(k.NB) - (k.NB - 1) / 2)
        j = np.arange(lo, hi) % len(sp.n)
        y = sp.mid[j][:, None] + t
        X, Y = sp.O[j, 0][:, None] - sp.T[j, 1][:, None] * y, sp.O[j, 1][:, None] + sp.T[j, 0][:, None] * y
        try:
            sp.bump[j] = self.terrain.bump(X, Y)
        except (TypeError, ValueError):
            sp.bump[j] = np.vectorize(self.terrain.bump, otypes=[float])(X, Y)

    def trial(self, p, q, v, w, a, dw, dt):
        S = self.S
        p, R, X = S @ p, np.empty((3, 3)), np.empty(3)
        k.attitude(np.asarray(q, float), S, R, X)
        first = self.pose is None
        pc, Xc = (p, X) if first else self.pose
        lo, hi, new = k.lay(self.sp, self.lo, self.hi, first, p, X, pc, Xc, self.ski.tail, self.ski.tip, self.ds)
        if self.terrain.bump is not None:
            if new:
                self._bumps(lo, hi)
            else:
                if lo < self.lo:
                    self._bumps(lo, self.lo)
                if hi > self.hi:
                    self._bumps(self.hi, hi)
        if first:
            self.d = self._hang(R, S @ a, S @ dw)
            self.guess = self.d
        r = dt / self.dt_old if self.old is not None and dt <= 2.3 * self.dt_old else 0.0
        dm, ddm = self.old or (self.d, self.dd)
        move = np.array([v, w, a, dw], float)
        d, dd, d2, J, out, power = self.guess.copy(), np.empty_like(self.d), np.empty_like(self.d), np.empty((6, 18)), np.empty(16), np.empty(3)
        hot = self.last is not None and self.last[7] == dt
        if hot:
            k.predict(d, self.big[7], p, R, move, *self.moved, S)
        self.rounds = k.finish(self.beam, self.sn, self.sp, lo, hi, self.ds, self.memory, S, p, R, *move, self.grav, dt, r,
                               self.d, self.dd, dm, ddm, d, dd, d2, self.tol, self.res, self.FX, self.diag, self.wk, self.big, J, out, power, hot)
        self.guess, self.moved = d, (p, R, move)
        info = self._info(p, R, out, power, d, dt)
        self.shown = hi - lo
        self.last = (lo, hi, d, dd, d2, p, X, dt, power, info)
        return SoleReaction(out[:3], out[3:6], J[:, :6], J[:, 6:12], J[:, 12:], out[6:9], info)

    def _info(self, p, R, out, power, d, dt):
        ski, res = self.ski, self.res
        loss = [dt * (float(power[i]) + float(self.power[i])) / 2 for i in range(3)]
        n_y, half = float(R[2, 1]), ski.waist / 2
        s = 1.0 if n_y >= 0 else -1.0
        up = float(self.under @ d)
        r = [float(p[i] - R[i, 1] * s * half + R[i, 2] * up) for i in range(3)]
        depth = (float(self.terrain.bump(r[0], r[1])) if self.terrain.bump is not None else 0.0) - r[2]
        X0, X1, v0, v1, f0, f1, f2, edge = float(R[0, 0]), float(R[1, 0]), out[12], out[13], out[9], out[10], out[11], math.asin(min(1.0, abs(n_y)))
        inward = s * (f0 * X1 - f1 * X0) / math.hypot(X0, X1)  # towards the inside of the turn: to the right on the right edge
        return dict(depth=depth, attack=math.atan2(v0 * X1 - v1 * X0, v0 * X0 + v1 * X1), slip=float(out[15]), grip_margin=edge - math.atan2(inward, f2) if f2 > 0 else edge,
                    cut_J=loss[0], pack_J=loss[1], glide_J=loss[2], stored_J=float(res[12] + res[13]), rounds=self.rounds, residual=float(res[14]))

    def commit(self):
        if self.last is None:
            raise RuntimeError("commit without a trial")
        if CoreA.watch is not None:
            CoreA.watch(self)
        lo, hi, d, dd, d2, p, X, dt, power, info = self.last
        R, v = self.moved[1], self.S @ self.moved[2][0]
        lo, hi = k.accept(self.beam, self.sn, self.sp, lo, hi, self.ds, dt, self.diag, p, X, 0.2, self.trim, self.ty, self.tz, self.left,
                          self.d, self.dd, *(self.where or (p, R, p)), d, dd, R, v, self.where is None)
        lo, hi, new = k.relay(self.beam, self.sn, self.sp, lo, hi, self.ds, d, p, R, self.trim, self.ty, self.tz, self.left, 0.2)
        if new and self.terrain.bump is not None:
            self._bumps(lo, hi)
        self.lo, self.hi, self.pose, self.where = lo, hi, (p, X), (p, R, v)
        self.old = (self.d, self.dd) if self.dt_old else None
        self.d, self.dd, self.d2, self.dt_old = d, dd, d2, dt
        self.power = power
        self.book += [info["cut_J"], info["pack_J"], info["glide_J"]]
        if self.terrain.bump is not None:
            self._recentre()
        self.last = None

    def _recentre(self):
        """Move the samples of the bump height along if the ski has slid far sideways over a station."""
        sp = self.sp
        for i in range(self.lo, self.hi):
            j = i % len(sp.n)
            if sp.had[j]:
                y = (sp.old[j, 0] + sp.old[j, 2]) / 2
                if abs(y - sp.mid[j]) > 0.05:
                    sp.mid[j] = y
                    self._bumps(i, i + 1)

    def strips(self):
        """Per station of the last trial: base force, wall force, friction across and along (N/m), v_out, v_sink, v_t, v_along, v_cut (m/s), depth, sideways position,
        signed edge, x, power into the snow (W/m), and the length of edge each station stands for (longer than its share of the ski axis on the shovel); all per metre of edge."""
        return self.diag[: self.shown].copy()
