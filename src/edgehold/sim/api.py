"""Contract between the ski-and-snow cores and everything that uses them. Equations: SPEC.md section 4.

One core object is one ski on one piece of snow. The skier model proposes how the boot sole moves during a step; the core solves
beam, contact and trench implicitly for that motion and answers with the load on the boot AND its derivatives, so both can be solved together.

A core module offers (SPEC.md 4.5):
  make(ski, snow, terrain, nodes, **options) -> SkiCore        options must include memory=True; memory=False makes every strip meet fresh snow
  strip(edge, load_per_m, v_cross, width, snow) -> (depth, side_per_m)
  strip_path(edge, depth, y, width, snow) -> (base force, wall force, base moment about the edge), arrays, per metre
  steady_carve(edge, load, speed, cop, ski, snow, nodes) -> dict(radius, depth, twist_tip, twist_tail)
  steady_skid(edge, attack, load, speed, ski, snow, nodes) -> dict(side, brake, yaw_moment, depth)
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Callable, Protocol

import numpy as np

from ..frames import Z, qrot, slope_quat


@dataclass(frozen=True)
class Snow:
    """SI units. Defaults: recreational piste. Where each number comes from: SPEC.md table 4."""
    H: float = 0.16e9  # compaction hardness, Pa/m (1 N/mm^3 = 1e9 Pa/m)
    S0: float = 0.086e6  # strength at rest, Pa
    S90: float = 45e3  # cutting strength at 90 deg edge and 1 m/s, Pa
    rate_exp: float = 0.47
    Ku: float = 15e9  # unloading stiffness, Pa per m of retreat; the law uses max(Ku, 10 H)
    mu: float = 0.054  # glide friction along the ski
    tilt_deg: tuple = ((0, 3), (15, 9), (45, 6), (63, 0), (90, 0))  # (edge, force tilt beyond the base normal) while cutting; never below atan(mu)
    join: str = "max"  # how rest strength S0 meets cutting strength R: "max", "sum" (S0 + R) or "scale" (max(S0, R S0 / 86 kPa)). All three are guesses


SNOWS = {"recreational": Snow(), "race": Snow(H=0.21e9, S0=0.40e6), "spring": Snow(H=0.022e9, S0=0.094e6)}
# Sweep cases, never the headline: race strength as converted from Federolf (above anything measured directly), no pressure plateau, and saboteur S1.
SNOWS_SWEEP = {"race_052": Snow(H=0.21e9, S0=0.52e6), "no_plateau": Snow(S0=1e12), "race_twin": Snow(H=0.84e9, S0=0.80e6),
               # Fitted by b2-val-snow to Federolf 2005, fig 68: plates pressed into one racing piste at 20 to 60 deg (seen data, force error 24 %), and the same x 0.28 for his
               # typical average piste (20 %). They do not carry over between snows: his other pistes need x 0.18 to 0.28, his ski hall x 0.07.
               "race_plate": Snow(H=1.12e9, S0=1.31e6), "average_plate": Snow(H=0.31e9, S0=0.37e6)}


@dataclass(frozen=True)
class Ski:
    """x runs from tail to tip with 0 under the boot centre. Stiffness: 820 N m^2 in the middle, 60 at the ends (a poor fit to one ski)."""
    tail: float = -0.75
    tip: float = 0.80
    waist: float = 0.068
    sidecut: float = 15.0  # radius, m
    EI_mid: float = 820.0
    EI_end: float = 60.0
    EI_flat: float = 0.10  # half length of the stiff middle, m
    EI_power: float = 3.0
    GJ_over_EI: float = 0.36
    camber: float = 0.006
    shovel: float = 0.08  # length of the turned-up tip, m
    shovel_rise: float = 0.04  # its height, m. The tail is not turned up
    sidewall: float = 0.012  # height of the side of the ski that can touch the inside wall, m
    mass: float = 1.6  # spread evenly along x
    sole: float = 0.30  # length over which the boot loads the ski, m
    damping: float = 0.01  # of critical in the ski's own first free-free bending mode; proportional to stiffness, same factor for twist

    def EI(self, x):
        x = np.asarray(x, float)
        r = np.clip(np.where(x > 0, (x - self.EI_flat) / (self.tip - self.EI_flat), (-x - self.EI_flat) / (-self.tail - self.EI_flat)), 0, 1)
        return self.EI_end + (self.EI_mid - self.EI_end) * (1 - r) ** self.EI_power

    def half_width(self, x):
        return self.waist / 2 + np.asarray(x, float) ** 2 / (2 * self.sidecut)

    def rest_height(self, x):
        """Height of the unloaded running surface along z_K, zero under the boot: camber puts both ends BELOW the boot, then the shovel turns up."""
        x = np.asarray(x, float)
        front = self.tip - self.shovel
        return -self.camber * (x / min(-self.tail, front)) ** 2 + self.shovel_rise * (np.maximum(0, x - front) / self.shovel) ** 2

    @property
    def rho(self):
        """Mass per metre."""
        return self.mass / (self.tip - self.tail)

    def twist_inertia(self, x):
        """Rolling inertia per metre, kg m."""
        return self.rho * (2 * self.half_width(x)) ** 2 / 12


@dataclass(frozen=True)
class Terrain:
    """Snow surface as a tilted plane plus an optional small height field along the plane normal."""
    slope: float = 0.0  # rad, falls along world x
    cross_fall: float = 0.0  # rad, positive lifts the left side
    bump: Callable | None = None  # (x_s, y_s) -> height m, in snow-frame coordinates

    @property
    def q_ws(self):
        return slope_quat(self.slope, self.cross_fall)

    @property
    def normal(self):
        return qrot(self.q_ws, Z)


@dataclass
class SoleReaction:
    """Load of the ski on the boot sole at the sole origin (centre of the running surface under the boot), world components, AT THE END of the step:
    snow force + ski weight - ski mass x acceleration. A skier model must not add the ski's weight or inertia again."""
    force: np.ndarray  # (3,) N
    moment: np.ndarray  # (3,) N m
    J_pose: np.ndarray  # (6,6) d(force, moment) / d(shift of p, small world rotation applied on the left of q)
    J_vel: np.ndarray  # (6,6) d(force, moment) / d(v, w)
    J_acc: np.ndarray  # (6,6) d(force, moment) / d(a, dw)
    snow_force: np.ndarray  # (3,) snow on ski
    info: dict = field(default_factory=dict)  # INFO_KEYS below


# depth: m, loaded edge under the boot. attack: rad, under the boot, against the ski axis. slip: m/s, load-weighted outward speed of the tail third across its
# own edge tangent. grip_margin: rad, |edge| minus load tilt, load tilt = angle of the snow force from n, positive towards the inside of the turn; above 0 the
# trench holds, below minus the cutting tilt the ski runs away. cut_J: energy lost by strips with cutting speed > 0, friction along the ski excluded.
# pack_J: compaction while not cutting. glide_J: friction along the ski. All three are losses during this step. stored_J: elastic plus kinetic energy after it.
INFO_KEYS = ("depth", "attack", "slip", "grip_margin", "cut_J", "pack_J", "glide_J", "stored_J")


class SkiCore(Protocol):
    def trial(self, p, q, v, w, a, dw, dt) -> SoleReaction:
        """Sole pose (world position, q_WK), velocity and acceleration at the END of a step of length dt from the last commit. v, w, a, dw are in WORLD
        components. Between the two ends the sole moves along the cubic given by both positions and velocities. Changes nothing."""

    def commit(self) -> None:
        """Accept the last trial as the new state, trench included. The caller may commit every stage of a multi-stage step."""


CORES = {"a": "edgehold.sim.core_a", "b": "edgehold.sim.core_b", "stub": "edgehold.sim.stub_core"}


def make_core(name, ski=Ski(), snow=Snow(), terrain=Terrain(), nodes=41, **options) -> SkiCore:
    """Every core module offers make(ski, snow, terrain, nodes, **options)."""
    return importlib.import_module(CORES[name]).make(ski, snow, terrain, nodes, **options)
