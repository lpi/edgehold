"""Tail wash-out, shared by the drawn and the edited source. See cases.WASHOUT for what is assumed."""
import numpy as np

from .cases import WASH_PIVOT, WASHOUT
from .jets import Jet, VJet, bump

D = np.pi / 180


class Wash:
    """phase: Jet, turn i runs from i pi to (i + 1) pi. sides: +1 for a right turn. size: peak swing, rad."""

    def __init__(self, case, phase, sides, size, rng, env, turn_time):
        self.cause, k = WASHOUT[case], size / (20 * D)
        n = len(sides)
        zero = Jet(np.zeros(len(phase.x)))
        self.active = np.ones(n, bool)
        x0, L = dict(edge=(.42, .55), early=(.50, .48), late=(.60, .40), load=(.42, .55), ice=(None, min(.6, max(.20, .4 / turn_time))))[self.cause]  # an icy patch: a fifth of a turn, at least 0.4 s
        start = rng.uniform(.30, .95 - L, n)
        if self.cause == "ice":
            self.active = rng.random(n) < .4
            self.active[rng.integers(n)] = True
        self.swing, let_go = zero, zero
        for i, s in enumerate(sides):
            if self.active[i]:
                self.swing = self.swing + bump(phase, (i + (start[i] if x0 is None else x0)) * np.pi, L * np.pi) * (s * size)
                let_go = let_go + bump(phase, (i + .40) * np.pi, .75 * np.pi)
        self.edge = env * 0.0 + 1.0  # factor on the edge of both skis
        self.hold = 0.0  # both edges late by this many seconds
        if self.cause == "edge":
            self.edge = 1.0 - env * (.35 * k)
        elif self.cause == "early":
            self.edge = 1.0 - let_go * (.55 * k)
        elif self.cause == "late":
            self.hold = .12 * k * turn_time

    def yaw(self, boot):
        """Extra heading of one ski. A right turn swings the tip further right, so the heading falls."""
        if self.cause != "load":
            return -self.swing
        out = (self.swing * (1 / (2 * D))).tanh() * (.5 if boot == 0 else -.5) + .5  # the left ski is outside in a right turn
        return -(self.swing * (out * .75 + .25))

    @staticmethod
    def shift(turn):
        """How far the boot moves, in the axes of the ski before the swing, because the ski turns about a point ahead of it."""
        return VJet.of(1.0 * WASH_PIVOT - turn.cos() * WASH_PIVOT, turn.sin() * -WASH_PIVOT, 0.0)

    def mark(self, turns, every):
        """Turns that have no wash-out carry no fault; the others say what caused it. Edges changed late means that the switches of all turns are late."""
        for i, x in enumerate(every):
            x["t1"] += self.hold
            x["t0"] += self.hold if i else 0.0
        for x, on in zip(turns, self.active):
            x["cause" if on else "clean"] = self.cause if on else True
