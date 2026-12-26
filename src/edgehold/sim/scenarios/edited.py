"""Source 2, edited real motion. Giant slalom of instructors A, B and C (edgehold.data.gs), taken apart into smooth signals, with exactly one thing changed, and put
together again. Splines give the signals, jets give exact velocities and accelerations of the result.

A run is described by: path of the middle between the boots, each boot's offset from it, heading, pitch and roll of each ski against the snow, cuff flex, centre of mass.

What a seed does. seed % 3 picks the instructor, (seed // 3) % 2 the mirror image, seed // 6 the variant; run picks one of that instructor's real runs.
Variant 0 is the measured run itself. Other variants are the same run made slower or smaller: length times m, time times s. Turning force then changes by m / s^2, and the roll of
both skis follows it (tan(roll) times m / s^2), as balance demands. In "gentle" conditions the finished motion is also turned to a slope of 6 to 11 deg (hill="race" keeps the real 17 deg): a wedge on a race hill is
no case for coaching. Segments called "unlabelled" (start and stop) hold real turns nobody has marked: do not score there. Three people and six runs stay three people and six runs, however many files are made.

people="DE" takes skiers D and E instead, seed % 2 and (seed // 2) % 2: the fresh source of faults (CRITERIA.md section 8). It opens only while the set `faults` is unlocked.
D2 and D3 have no usable right leg; ask for them with one_leg=True and use only the boot named in meta["usable_boots"]."""
from __future__ import annotations

import functools

import numpy as np
from scipy.interpolate import make_interp_spline
from scipy.signal import butter, sosfiltfilt

from ...frames import X, Y, Z, qaxis, qconj, qmul, qrot
from ...motion import HINGE_IN_SKI, Motion
from .cases import CASES, PUSH_EDGE, WASHOUT, amount, is_fault, push_out, strength_of
from .draw_cases import rng_for, same_person, steeper
from .drawn import D, Bad, Phase, add_load
from .jets import Jet, RJet, VJet, step
from .truth import label
from .wash import Wash

SOURCE = "edited"
RUNS = dict(A=("A1", "A2", "A3"), B=("B1", "B2"), C=("C1",), D=("D1",), E=("E1", "E2", "E3"))
ONE_LEG = dict(D=("D2", "D3"))
PADS = 4


def lowpass(x, fc, fs):
    return sosfiltfilt(butter(2, fc, fs=fs, output="sos"), x, axis=0, padlen=min(len(x) - 1, int(3 * fs)))


class Signal:
    """Quintic spline through samples; called with a Jet of time it returns a Jet. Constant velocity-free ends: time is held inside the record."""

    def __init__(self, t, x):
        s = make_interp_spline(t, x, k=5)
        self.s = [s, s.derivative(1), s.derivative(2), s.derivative(3)]
        self.lo, self.hi = t[0], t[-1]

    def __call__(self, tau, order=0):
        return tau.f(*(lambda x, k=k: self.s[order + k](np.clip(x, self.lo, self.hi)) for k in range(3)))


def parts(name, mirror):
    """Check scope on every request, including cache hits after a seen-data replay."""
    from ...data import gs
    if name in gs.LOCKED:
        from ...validate.api import require_unlocked
        require_unlocked("faults")
    return _parts(name, mirror)


@functools.lru_cache(maxsize=8)
def _parts(name, mirror):
    """Signals of one measured run. The mirror image swaps the boots and left with right."""
    from ...data import gs
    m = gs.load_run(name, seen=name in gs.LOCKED)
    usable = [("left", "right").index(b) for b in m.meta.get("usable_boots", ("left", "right"))]
    t, fs = m.t, 1 / (m.t[1] - m.t[0])
    sg = -1.0 if mirror else 1.0
    n = lowpass(m.n[:, 0], 0.5, fs)  # it is a 4 s average already; this only rounds its two corners
    slope, cross = np.arctan2(n[:, 0], n[:, 2]), -np.arcsin(n[:, 1] / np.linalg.norm(n, axis=1))
    hill = RJet.about(Y, Jet(slope)) * RJet.about(X, Jet(cross))
    out = dict(name=name, slope=Signal(t, slope), cross=Signal(t, sg * cross), t1=t[-1], skiing=m.meta["skiing"], mass=m.meta["mass_kg"], skier=m.meta["skier"], boots=[None, None])
    foot, ang = [], []
    for b in (0, 1):
        q = qmul(qconj(hill.q), m.q[:, b])
        x, y, z = (qrot(q, np.broadcast_to(e, (len(t), 3))) for e in (X, Y, Z))
        ang.append((np.unwrap(np.arctan2(x[:, 1], x[:, 0])), -np.arcsin(np.clip(x[:, 2], -1, 1)), np.arctan2(y[:, 2], z[:, 2])))
        foot.append(m.p[:, b] - qrot(m.q[:, b], np.broadcast_to(HINGE_IN_SKI, (len(t), 3))))
    if len(usable) == 1:  # the other foot of the suit is nonsense: give it the angles of this one. Its boot is taken out of the recording later
        ang = [ang[usable[0]]] * 2
    c = (foot[0] + foot[1]) / 2
    flip = np.array([1, sg, 1])
    out["path"] = [Signal(t, c[:, i] * flip[i]) for i in range(3)]
    for b in (0, 1):
        k = 1 - b if mirror else b
        psi, pit, rol = ang[b]
        out["boots"][k] = dict(off=[Signal(t, (foot[b] - c)[:, i] * flip[i]) for i in range(3)], yaw=Signal(t, sg * psi), pitch=Signal(t, pit), roll=Signal(t, sg * rol),
                               phi=Signal(t, m.phi[:, b]), lam=Signal(t, sg * m.lam[:, b]))
    lean = np.mean([ang[b][2] for b in usable], 0) * sg
    out["usable"] = [("left", "right")[1 - b if mirror else b] for b in usable]
    out["lean"] = Signal(t, lean)
    out["body"] = [Signal(t, (m.com - c)[:, i] * flip[i]) for i in range(3)]
    tr = m.turns
    out["switch"] = run_out(np.array([x["t0"] for x in tr] + [tr[-1]["t1"]]))
    out["first"] = (1 if tr[0]["dir"] == "right" else -1) * int(sg)
    i = (t > out["switch"][0]) & (t < out["switch"][-1])
    out["speed"] = float(np.linalg.norm(m.v[i].mean(1), axis=1).mean())
    out["peak"] = float(np.percentile(np.abs(lean[i]), 90))
    return out


def run_out(switch):
    """A flick of the skis shorter than half a turn among the last three belongs to the stop, and so does what follows. The last turn, in which nothing is edited, then ends with
    the run. Happens in E2 only (0.55 s after turns of 2 s)."""
    T = np.diff(switch)
    short = [i for i in range(max(1, len(T) - 3), len(T) - 1) if T[i] < .5 * np.median(T)]
    return np.r_[switch[:short[0]], switch[-1]] if short else switch


def variant(seed, conditions, base):
    """Length and time scale of a skier, and how much speed falls during the run."""
    r = rng_for(11, seed, same_person(conditions))
    T = float(np.median(np.diff(base["switch"])))
    if conditions in ("normal", "steep"):
        if seed < 6:
            return 1.0, 1.0, 0.0
        s = r.uniform(1.0, 1.9)
        return float(r.uniform(.45, 1.0) * s), float(s), 0.0  # speed 45 to 100 % of the instructor's
    V, T1 = (r.uniform(3, 6), r.uniform(2.6, 4.5)) if conditions == "gentle" else (r.uniform(6, 9), r.uniform(2.4, 3.6))
    s = T1 / T
    return float(V / base["speed"] * s), float(s), float(r.uniform(.3, .5)) if conditions == "steep_slowing" else 0.0


def make(case, strength=0.5, seed=0, run=0, rate=104.0, conditions=None, people="ABC", one_leg=False, hill=None):
    """One edited run. The same seed, run and conditions with case 'healthy' is its partner."""
    if case not in CASES:
        raise ValueError(f"{case!r} cannot be made from giant slalom motion; use the drawn source")
    x, race_hill = strength_of(strength), hill == "race"
    conditions = conditions or CASES[case][5]
    k = len(people)
    skier, mirror = people[seed % k], bool(seed // k % 2)
    names = (ONE_LEG if one_leg else RUNS)[skier]
    P = parts(names[run % len(names)], mirror)
    m_, s_, slowing = variant(seed, conditions, P)
    r = rng_for(12, seed, run, same_person(conditions))
    named, val = CASES[case][0], amount(case, x)
    z, draw = r.standard_normal(2).clip(-1.8, 1.8), rng_for(14, seed, run, same_person(conditions))
    we, up = r.uniform(.28, .42), r.random() < .5
    if run >= len(names) or seed >= 6:  # the same recording again: vary it a little, as a skier would
        m_, s_ = m_ * (1 + .03 * z[0]), s_ * (1 + .02 * z[1])

    # time: output time t -> time tau in the recording
    T0 = np.diff(P["switch"]) * s_
    n, exit_time = len(T0), T0[-1]
    T0[-1] = np.median(T0)  # the last turn runs into the stop (up to 5 s): for the phase it counts as an ordinary one, and nothing is edited in it
    pad = np.full(PADS, float(np.median(T0)))
    start = (P["switch"][0] - 0.0) * s_
    old = Phase(start - pad.sum(), np.r_[pad, T0, pad], .15)
    T1 = T0.copy()
    k = slice(0, n - 1)  # the last turn runs into the stop and keeps its length
    if case == "uneven_rhythm":
        for _ in range(500):
            q = draw.standard_normal(n - 1).clip(-1.8, 1.8)
            y = (q - q.mean()) / q.std(ddof=1)
            T1[k] = T0[k].mean() * (1 + val * y)
            try:
                new = Phase(start - pad.sum(), np.r_[pad, T1, pad], .3)
                if np.max(T0 / T1) < 1.6 and np.max(new.when(old(Jet(np.linspace(start, start + T0.sum(), 2000), 1.0))).d) < 2.2 and np.min(
                        new.when(old(Jet(np.linspace(start, start + T0.sum(), 2000), 1.0))).d) > .55:
                    break  # no part of a turn is hurried by more than 1.8 or drawn out by more than 2.2
            except Bad:
                continue
        else:
            raise RuntimeError("no plausible rhythm")
    else:
        new = old
    # first and last moment of the recording on the new clock; time starts at 0 there
    lo, hi = (float(new.when(old(Jet(np.array([x]), 1.0))).x[0]) for x in (0.0, P["t1"] * s_))
    t = lo + 1e-9 + np.arange(int((hi - lo) * rate)) / rate
    phi = new(t)
    i0 = PADS - 1  # phase of the first real switch, in units of pi
    f = phi - i0 * np.pi
    if i0 % 2:
        side = -P["first"]
    else:
        side = P["first"]
    turnwise = phi.sin() * side  # +1 at the middle of a right turn
    clock = (lambda j: old.when(new(j)) / s_) if new is not old else (lambda j: j / s_)
    tau = clock(Jet(t, 1.0))
    sw = [new.switch(i0 + i) for i in range(n)]
    sw.append(sw[-1] + exit_time)
    t_on, t_off = sw[0], sw[-2]
    env = step(t, t_on - .6 * T1[0], .8 * T1[0]) * (1 - step(t, t_off, .8 * T0[-1]))

    assert tau.x[-1] <= P["t1"] + 1e-9 and tau.x[0] >= -1e-9, "outside the recording"

    # speed factor (path keeps its headings) and the lean that goes with it
    kap = Jet(np.ones(len(t)))
    if slowing:
        kap = kap * (1 - step(t, t_on, t_off - t_on) * slowing)
    factor = 1.0
    if case == "speed_only":
        factor = val if up and np.tan(P["peak"]) * m_ / s_**2 * val < np.tan(50 * D) else 1 / val
        kap = kap * factor
    lean = kap * (m_ / s_**2)

    vel = [p(tau, 1) * kap * (m_ / s_) for p in P["path"]]
    pos = [v.integral(1 / rate, m_ * float(p.s[0](max(tau.x[0], 0)))) for v, p in zip(vel, P["path"])]
    path = VJet(np.stack([q.x for q in pos], -1), np.stack([q.d for q in pos], -1), np.stack([q.dd for q in pos], -1))
    hill = RJet.about(Y, P["slope"](tau)) * RJet.about(X, P["cross"](tau))
    toe = env * (val if named == "toe" else 0.0)
    out = {q: [] for q in ("p", "q", "v", "w", "a", "dw")}
    flex = [], []
    lag = val if named == "lag" else 0.0
    stem_side = int(rng_for(13, seed).integers(2))
    wash = Wash(case, f, [P["first"] * (-1) ** i for i in range(n - 1)], val, rng_for(6, seed, run), env, float(np.median(T0))) if case in WASHOUT else None
    leaned = lambda a: (a.tan() * lean).atan()
    for b, inside in ((0, -1), (1, 1)):  # the left leg is inside in a left turn
        g = P["boots"][b]
        tb = tau
        if lag and (case == "stem" or b == stem_side):  # late only when this leg becomes the inside leg
            tb = clock(Jet(t, 1.0) - (1 + phi.cos() * inside * side) * (lag / 2) * env)
        if wash and wash.hold:
            tb = clock(Jet(t, 1.0) - env * wash.hold)
        roll = leaned(g["roll"](tb))
        if wash:
            roll = roll * wash.edge
        if named == "inside":
            q = (roll / max(4 * D, .25 * np.arctan(np.tan(P["peak"]) * m_ / s_**2))).tanh()
            roll = roll * (1 - env * (1 - val) * (.5 * (1 + q * inside)))
        if named == "asym":
            roll = roll + turnwise ** 2 * env * (val / 2)
        sg = 1 if b == 0 else -1
        roll = roll + toe * (we * sg)
        yaw = g["yaw"](tau) - toe * (sg / 2)
        if named == "push":
            open_ = push_out(f, [P["first"] * (-1) ** i for i in range(n - 1)], b, val, env) * sg
            roll, yaw = roll + open_ * PUSH_EDGE, yaw - open_
        if named == "pivot":
            on = (f.x / np.pi) % 1 < 1 / 3
            yaw = yaw - (f * 3).sin() ** 4 * env * np.where(on, np.sign(turnwise.x), 0) * val
        if named == "attack":
            yaw = yaw - turnwise * env * (val - 8 * D)  # the instructors already skid by about 8 to 12 deg
        head = hill * RJet.about(Z, yaw)
        R = (head * RJet.about(Z, wash.yaw(b)) if wash else head) * RJet.about(Y, g["pitch"](tau)) * RJet.about(X, roll)
        off = VJet.of(*(o(tau) for o in g["off"]))
        if named == "toe":  # room between the boots, or the tips would cross
            wide = max(0.0, .16 + 1.6 * np.sin(val / 2) - .25)
            off = off + hill.rotate((RJet.about(Z, P["boots"][0]["yaw"](tau))).rotate(VJet.of(0.0, env * (sg * wide / 2), 0.0)))
        if wash:
            off = off + head.rotate(Wash.shift(wash.yaw(b)))
        h = path + off + R.rotate(VJet(*(np.broadcast_to(q, (len(t), 3)) for q in (HINGE_IN_SKI, 0 * X, 0 * X))))
        for q, y in zip(out, (h.x, R.q, h.d, R.w, h.dd, R.dw)):
            out[q].append(y)
        flex[0].append(g["phi"](tau).x), flex[1].append(g["lam"](tb).x)
    # body: its offset from the skis is tipped with the skis
    mid = P["lean"](tau)
    late_lean = leaned(P["lean"](clock(Jet(t - val, 1.0)))) if case == "late_load" else None
    heading = RJet.about(Z, P["boots"][0]["yaw"](tau))
    axis = (hill * heading)
    com = VJet.of(*(o(tau) for o in P["body"]))
    if not (m_ == s_ == 1.0 and conditions in ("normal", "steep") and factor == 1.0):
        back = RJet(qconj(axis.q), -qrot(qconj(axis.q), axis.w), -qrot(qconj(axis.q), axis.dw))  # inverse rotation
        com = axis.rotate(RJet.about(X, leaned(mid) - mid).rotate(back.rotate(com)))
    com = path + com
    nrm = qrot(hill.q, np.broadcast_to(Z, (len(t), 3)))
    tip = steeper(seed) if conditions == "steep" else 0.0
    if conditions == "gentle" and not race_hill:
        on_hill = (t >= t_on) & (t <= t_off)
        tip = float(rng_for(15, seed).uniform(6, 11)) * D - float(np.median(np.arccos(nrm[on_hill, 2])))
    if tip:  # the same motion on a steeper or an easier hill: everything turned about the horizontal across the slope, gravity left where it is
        turn = lambda x: qrot(np.broadcast_to(qaxis(Y, tip), x.shape[:-1] + (4,)), x)
        out = {q: [qmul(np.broadcast_to(qaxis(Y, tip), x.shape), x) if q == "q" else turn(x) for x in y] for q, y in out.items()}
        com, nrm = VJet(turn(com.x), turn(com.d), turn(com.dd)), turn(nrm)
    sw = [x - t[0] for x in sw]
    t = np.arange(len(t)) / rate
    turns = [dict(t0=float(a), t1=float(c), dir="right" if (P["first"] if i % 2 == 0 else -P["first"]) > 0 else "left", style="mixed", fault=None, entry=False, exit=i == n - 1)
             for i, (a, c) in enumerate(zip(sw[:-1], sw[1:]))]
    if wash:
        wash.mark(turns, turns)
    meta = dict(kind="measured", source=SOURCE, base=P["name"] + (" mirrored" if mirror else ""), skier=skier, mass_kg=P["mass"], case=case, is_fault=is_fault(case), strength=x, seed=seed, run=run, named=named,
                amount=(factor if named == "speed_factor" else val) if named else None, conditions=conditions, flat_reference=False, attempt=0, sidecut_m=None, usable_boots=P["usable"],
                params=dict(length_scale=m_, time_scale=s_, steeper=tip, slowing=slowing, wedge_edge=we * val if named == "toe" else 0.0),
                segments=[dict(kind="unlabelled", t0=0.0, t1=float(sw[0])), dict(kind="turns", t0=float(sw[0]), t1=float(sw[-1])), dict(kind="unlabelled", t0=float(sw[-1]), t1=float(t[-1]))],
                not_truth=["absolute edge, attack, wedge and left/right difference of the BASE run: edgehold.data.gs sets them by symmetry", "snow force and moment: shared by a stated rule",
                           "carve labels: sidecut of the skis is not known"])
    m = Motion(t, **{q: np.stack(y, 1) for q, y in out.items()}, n=np.stack([nrm, nrm], 1), phi=np.stack(flex[0], 1), lam=np.stack(flex[1], 1), com=com.x, turns=turns, meta=meta)
    late = late_lean if case == "late_load" else leaned(mid)
    add_load(m, com.dd, late.x)
    sp = np.linalg.norm(m.v, axis=-1)
    m.slip = -sp * np.sin(m.attack) * np.tanh(m.edge / (2 * D))
    m.meta["truth"] = label(m, None, case, is_fault(case))
    return m
