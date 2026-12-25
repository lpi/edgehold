"""What stays the same for a day: how the sensors sit, which chips they are, how the boots bend. Everything here is truth and goes to STEM.truth.json.

draw_setup() returns plain JSON-able dicts, so a day of runs with one mounting is
    r1 = render(run1, "g3", seed=1);  r2 = render(run2, "g3", seed=2, setup=r1.truth["setup"])
"""
from __future__ import annotations

import zlib
from itertools import permutations, product

import numpy as np

from ...frames import X, Y, Z, qaxis, qmul
from ...grades import BAND10, GRADES, RED, Grade
from ...motion import IMU_IN_CUFF

SIDES = ("left", "right")
GROUPS = dict(
    body=("flex", "lever", "strap", "mount"),
    chip=("bandwidth", "scale", "bias", "temperature", "noise", "clip", "round"),
    clock=("rate", "clock", "jitter"),
    radio=("loss", "outage", "restart", "arrival"),
    phone=("gnss",),
    terrain=("camber", "asymmetry"),  # change the true motion; only Red uses them
)
EFFECTS = tuple(e for g in GROUPS.values() for e in g)
RED_ITEMS = ("pitch", "side_flex", "strap_roll", "camber", "ringing", "rate", "desync", "gain", "asymmetry")

# Not in grades.py. ASSUMED unless a source is named.
FLEX = dict(k_lat_Nm_per_deg=25.0,  # SPEC 6, sweep 10 to 60
            inside_factor=1.0,  # the inside boot's sideways bend is multiplied by this
            pitch_load_deg=5.0,  # forward bend that comes with every turn: this many degrees at peak edge, 0 on a flat ski. Only if Motion.phi is empty
            pitch_mean_deg=0.0,
            pitch_deg=0.0, pitch_phase_deg=0.0,  # forward bend once per left-right cycle: 0 = in step with edge, 90 = in step with heading
            cutoff_hz=10.0,  # leg and cuff do not follow bending faster than this
            limit_deg=20.0)
CHIP = dict(acc_bw=0.5, gyro_bw=0.32,  # -3 dB point as a share of the sample rate, second order. Gyro: LSM6DS3TR-C, 33 / 67 / 137 Hz at 104 / 208 / 416 Hz
            gyro_delay=0.35,  # extra pure delay in sample periods, so that the lag at 20 Hz comes near the data sheet's 75 / 40 / 23 deg
            native_hz=None,  # rate at which the chip itself runs, if the stream is every n-th of its samples. The low pass and its delay belong to THIS rate
            gyro_g_dps_per_g=0.0,  # gyro reading per g, no figure found
            gyro_skiing_dps=0.0,  # size of a gyro offset that is 0 at rest and full at 10 m/s, fixed direction per boot. One real ski unit had 3.3 (b1-attitude, #415)
            acc_scale_err=0.01, acc_drift_mg_per_C=0.5, gyro_drift_dps_per_C=0.05)  # the two drifts: LSM6DS3TR-C, typical


def gen(seed, name, boot=0):
    """Own random stream per effect and boot: switching one effect off never changes the draws of another."""
    return np.random.default_rng([seed, zlib.crc32(name.encode()), boot])


def grade_of(g):
    return g if isinstance(g, Grade) else {**GRADES, **BAND10}[g]


def effects(off=(), only=None):
    """The set of effects that are on. Names from EFFECTS or GROUPS."""
    def flat(names):
        names = (names,) if isinstance(names, str) else names
        if bad := set(names) - set(EFFECTS) - set(GROUPS):
            raise ValueError(f"unknown effect {sorted(bad)}; choose from {EFFECTS} or groups {tuple(GROUPS)}")
        return {e for n in names for e in GROUPS.get(n, (n,))}
    return (set(EFFECTS) if only is None else flat(only)) - flat(off)


def _turns24():
    """The 24 ways to put a box down square."""
    out = []
    for p, s in product(permutations(range(3)), product((1, -1), repeat=3)):
        R = np.zeros((3, 3))
        R[range(3), p] = s
        if np.linalg.det(R) > 0:
            out.append(R)
    return out


def _quat(R):
    from scipy.spatial.transform import Rotation
    return np.roll(Rotation.from_matrix(R).as_quat(), 1)


def mount_quat(roll_deg=0.0, lean_deg=0.0, yaw_deg=0.0, axes=0):
    """q_CI: lean of the boot shaft about y, crooked strap about x, turned round the leg about z, then one of 24 square ways to hold the box (0 = straight)."""
    q = qmul(qmul(qaxis(Y, np.radians(lean_deg)), qaxis(X, np.radians(roll_deg))), qaxis(Z, np.radians(yaw_deg)))
    return qmul(q, _quat(sorted(_turns24(), key=lambda R: -np.trace(R))[axes]))


def draw_mount(seed):
    """A strap put on by hand. All spreads ASSUMED."""
    out = {}
    for b, s in enumerate(SIDES):
        g = gen(seed, "mount", b)
        out[s] = dict(roll_deg=g.normal(0, 3), lean_deg=g.normal(14, 2), yaw_deg=g.normal(0, 10), axes=int(g.integers(24)),
                      r_m=(IMU_IN_CUFF + g.normal(0, 0.01, 3)).tolist())
    return out


def _red(seed, red):
    """Pick this day's case from the frozen lists in grades.RED. Any choice can be forced by name; items= keeps only some of them."""
    if not red:
        return None
    g = gen(seed, "red")
    sign = lambda: float(g.choice((-1, 1)))
    c = dict(items=list(RED_ITEMS), boot=str(g.choice(SIDES)),  # the boot with the crooked strap and the late clock
             pitch_deg=RED["cuff_pitch_deg"], pitch_phase_deg=float(g.choice(RED["cuff_pitch_phases_deg"])), strap_roll_deg=float(g.choice(RED["strap_roll_deg"])),
             camber_deg=sign() * RED["camber_deg"], strap_hz=[float(x) for x in g.choice(RED["strap_hz"], 2)],
             strap_damping=g.uniform(*RED["strap_damping"], 2).tolist(), rate_err=[sign() * RED["rate_err"] for _ in SIDES],
             gyro_gain=[sign() * RED["gyro_gain"] for _ in SIDES], desync_s=RED["desync_s"], desync_kind="step", asymmetry_deg=sign() * RED["true_asymmetry_deg"])
    if red is not True:
        if bad := set(red) - set(c):
            raise ValueError(f"unknown Red choice {sorted(bad)}; choose from {sorted(c)}")
        c.update(red)
        if bad := set(c["items"]) - set(RED_ITEMS):
            raise ValueError(f"unknown Red item {sorted(bad)}; choose from {RED_ITEMS}")
        c["items"] = list(c["items"])
    if c["desync_kind"] not in ("step", "latency"):
        raise ValueError("desync_kind is 'step' or 'latency'")
    return c


def draw_setup(grade, seed, red=None, mount=None, flex=None, chip=None):
    """mount: None = strapped on by hand (random), "straight" = sensor axes on cuff axes, or {"left": {roll_deg, lean_deg, yaw_deg, axes, r_m}, "right": ...}."""
    G = grade_of(grade)
    ideal = G.name == "g0"
    red = _red(seed, red)
    has = lambda item: red is not None and item in red["items"]
    if mount is None:
        mount = draw_mount(seed)
    elif mount == "straight":
        mount = {}
    for name, given, known in (("flex", flex, FLEX), ("chip", chip, CHIP)):
        if bad := set(given or {}) - set(known):
            raise ValueError(f"unknown {name} setting {sorted(bad)}")
    fx = {**FLEX, **(flex or {})}
    ch = {**CHIP, **(dict(acc_bw=None, gyro_bw=None, gyro_delay=0.0, acc_scale_err=0.0, acc_drift_mg_per_C=0.0, gyro_drift_dps_per_C=0.0) if ideal else {}),
          **(chip or {})}
    if has("pitch"):
        fx.update(pitch_deg=red["pitch_deg"], pitch_phase_deg=red["pitch_phase_deg"])
    if has("side_flex"):
        fx.update(k_lat_Nm_per_deg=72.0 / RED["cuff_roll_deg_per_72Nm"], inside_factor=RED["cuff_roll_inside_factor"])
    boots = {}
    for b, s in enumerate(SIDES):
        mt = {**dict(roll_deg=0.0, lean_deg=0.0, yaw_deg=0.0, axes=0, r_m=IMU_IN_CUFF.tolist()), **mount.get(s, {})}
        if has("strap_roll") and s == red["boot"]:
            mt["roll_deg"] = red["strap_roll_deg"]
        g = gen(seed, "strap", b)
        strap = dict(hz=float(np.exp(g.uniform(np.log(60), np.log(200)))), damping=float(g.uniform(0.05, 0.2)))
        if has("ringing"):
            strap = dict(hz=red["strap_hz"][b], damping=red["strap_damping"][b])
        g = gen(seed, "unit", b)
        n = g.standard_normal((6, 3))
        gs = 1 + n[1] * G.gyro_scale_err
        rate_err, latency = float(g.uniform(-1, 1) * G.rate_err), 0.0
        if has("gain"):
            gs = np.full(3, 1 + red["gyro_gain"][b])
        if has("rate"):
            rate_err = red["rate_err"][b]
        if has("desync") and red["desync_kind"] == "latency" and s == red["boot"]:
            latency = red["desync_s"]
        way = gen(seed, "skiing offset", b).standard_normal(3)
        boots[s] = dict(
            gyro_skiing_dps=(way / np.linalg.norm(way) * ch["gyro_skiing_dps"]).tolist(),
            mount=mt, strap=strap, acc_scale=(1 + n[0] * ch["acc_scale_err"]).tolist(), gyro_scale=gs.tolist(),
            acc_bias_mg=(n[2] * G.acc_bias_mg).tolist(), gyro_bias_dps=(n[3] * G.gyro_bias_dps).tolist(),
            acc_drift_mg_per_C=(n[4] * ch["acc_drift_mg_per_C"]).tolist(), gyro_drift_dps_per_C=(n[5] * ch["gyro_drift_dps_per_C"]).tolist(),
            gyro_g_dps_per_g=float(ch["gyro_g_dps_per_g"]), rate_err=rate_err, clock_ppm=float(g.normal(0, 1) * G.clock_ppm),
            radio_floor_s=float(0.004 + g.uniform(0, 0.003)), extra_latency_s=latency,
            temp_reading_off_C=0.0 if ideal else float(g.uniform(-15, 15)))  # LSM6DS3TR-C: zero of the thermometer +-15 C
    g = gen(seed, "weather")
    amb = float(g.uniform(-15, 0))
    return dict(grade=G.name, red=red, flex=fx, chip={k: ch[k] for k in ("acc_bw", "gyro_bw", "gyro_delay", "native_hz")}, boots=boots,
                terrain=dict(camber_deg=red["camber_deg"] if has("camber") else 0.0, asymmetry_deg=red["asymmetry_deg"] if has("asymmetry") else 0.0),
                desync=dict(side=red["boot"], step_s=red["desync_s"]) if has("desync") and red["desync_kind"] == "step" else None,
                weather=dict(start_C=20.0 if ideal else amb + float(g.uniform(5, 20)), ambient_C=20.0 if ideal else amb, tau_s=600.0),
                phone=dict(azimuth_deg=float(g.uniform(0, 360)), lat0=46.0, lon0=7.0, alt0=2000.0, delay_s=0.0 if ideal else float(g.uniform(0.3, 1.0)),
                           speed_err_median=0.0 if ideal else 0.52, pos_err_m=0.0 if ideal else 3.0))
