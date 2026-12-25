"""Sensor grades and the frozen Red perturbation (SPEC.md section 6). All ranges are scenarios to test against, not device specifications."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Grade:
    name: str
    note: str
    rate_hz: float
    acc_range_g: float
    gyro_range_dps: float | None  # None = accelerometer only
    bits: int
    acc_noise_ug: float  # per sqrt(Hz)
    gyro_noise_mdps: float  # per sqrt(Hz)
    acc_bias_mg: float  # 1 sigma
    gyro_bias_dps: float  # 1 sigma
    gyro_scale_err: float  # 1 sigma, fraction
    rate_err: float  # true rate drawn uniformly within +- this fraction of the declared one
    clock_ppm: float  # 1 sigma
    jitter_ms: float  # 1 sigma error of per-sample time stamps; 0 = stamped from the sampling clock
    loss: float  # fraction of blocks lost for good
    outage_s: float  # length of one extra outage per 3 minutes


GRADES = {g.name: g for g in (
    Grade("g0", "ideal", 416, 32, 4000, 16, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    Grade("g1", "reference logger, first ski day", 416, 16, 2000, 16, 130, 5, 15, 1.0, .01, .05, 40, 0, 0, 0),
    Grade("g2", "own board over BLE", 104, 16, 2000, 16, 130, 5, 15, 1.0, .01, .05, 40, 0, .002, 0),
    Grade("g3", "good watch", 100, 8, 2000, 16, 200, 10, 30, 1.0, .02, .02, 60, 4, .01, 2),
    Grade("g4", "cheap watch, fast", 50, 8, 2000, 16, 300, 15, 50, 2.0, .03, .03, 100, 8, .03, 5),
    Grade("g5", "cheap watch, slow", 25, 4, 1000, 12, 400, 20, 60, 3.0, .05, .05, 200, 15, .05, 10),
    Grade("g6", "accelerometer only, 50 Hz", 50, 8, None, 12, 300, 0, 50, 0, 0, .03, 100, 8, .03, 5),
    Grade("g7", "accelerometer only, 25 Hz", 25, 4, None, 12, 400, 0, 60, 0, 0, .05, 200, 15, .05, 10),
)}

# Xiaomi Smart Band 10, one per boot (chosen 25 December 2026). Reported by others: 6 axes at about 100 Hz. Range, noise, true rate, clock drift and loss are
# UNKNOWN until a band arrives; they are g3's guesses. The two 50 Hz variants differ from it in one thing each, so that a comparison shows what the rate costs.
BAND10 = {g.name: g for g in (
    replace(GRADES["g3"], name="band", note="Band 10, 100 Hz"),
    replace(GRADES["g3"], name="band50", note="Band 10 at 50 Hz", rate_hz=50),
    replace(GRADES["g3"], name="band50a", note="Band 10 at 50 Hz, accelerometer only", rate_hz=50, gyro_range_dps=None),
)}
DEFAULT = BAND10["band"]

# Frozen by the plan. Applied between true motion and the sensor. An estimator that is good without it and bad with it has learned our clean world.
RED = dict(
    cuff_pitch_deg=4.6, cuff_pitch_phases_deg=(0, 30, 60, 90),  # against edge; 90 = in step with heading, the worst case for a fitted snow plane
    cuff_roll_deg_per_72Nm=3.0,  # sign as in SPEC.md 6: the cuff tips FURTHER than the ski into the turn, so the sensor reads too much edge
    cuff_roll_inside_factor=0.5,  # sideways, grows with load, smaller on the inside leg
    strap_roll_deg=(-10, -5, 5, 10, 20),  # constant mounting roll on one boot
    camber_deg=5.0,  # snow normal rolls across the slope during a turn
    strap_hz=(40, 80, 150), strap_damping=(0.05, 0.2),
    rate_err=0.05, desync_s=0.050, gyro_gain=0.10, true_asymmetry_deg=8.0,
)
