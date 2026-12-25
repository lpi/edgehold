"""What the analysis modules pass to each other. Times are seconds on the HOST clock unless a name says otherwise.
A turn runs from one switch to the next. The switch is the moment the boots pass through the middle between their two tilts, so a label's time and t0 mean the same."""
from dataclasses import dataclass, field

import numpy as np


@dataclass
class ClockFit:
    """host time = offset + rate * device time, per restart of the sensor. err_s is an honest 95 % bound, not the fit residual; inf if the clock could not be tied.
    A device that silently drops samples needs several fits per epoch: each holds for t_from <= device time < t_to. Convert with align.to_host, which handles this."""
    side: str
    epoch: int
    offset: float
    rate: float
    err_s: float
    t_from: float = float("-inf")  # device seconds
    t_to: float = float("inf")


@dataclass
class Attitude:
    """One boot. tilt has the sign of edge (positive = tipped right). Its zero is only as good as `reference` says."""
    side: str
    t: np.ndarray
    tilt: np.ndarray  # rad, NaN where unknown; never bridged across a gap
    heading: np.ndarray  # rad, positive anticlockwise, unknown start per segment
    segment: np.ndarray
    axis: np.ndarray  # (3,) ski long axis in sensor components
    reference: str  # "boot", "flat" or "none", as in RunReport
    bias: np.ndarray  # (3,) rad/s
    quality: dict = field(default_factory=dict)  # numbers a reviewer can check: residual, conditioning, fraction valid


@dataclass
class TurnSeg:
    t0: float  # switch into the turn
    t1: float  # switch out of it
    dir: str  # "left" or "right"
    confidence: float  # 0 to 1
    lag_s: float = float("nan")  # left boot switch minus right boot switch
    excluded: str = ""  # same words as report.Turn.excluded
    yaw0: float = float("nan")  # when the boots begin to turn into this turn. In skidded and wedge turns up to 1 s before t0; carved: within 0.2 s
