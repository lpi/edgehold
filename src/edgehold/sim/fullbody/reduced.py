"""track(run, core, params) -> (Motion, report): a reduced body that tries to follow a real skier's pose on our snow.

Known to it: slope, mass, height, start position and velocity, suit pose. Everything else comes out: path, speed, load, slip, energy.
All control is internal. The controller compares its own body with the suit pose and moves its joints; nothing holds it from outside, so helper work is zero
by construction, and it is still measured from the momentum books (report["helper"])."""
from dataclasses import dataclass, field, replace

import numpy as np
from numba import njit

from ...frames import G, X, Y, Z, qmatrix, qmul, qnormalise, qrot
from ...motion import HINGE_IN_SKI, Motion
from ..api import SNOWS, SNOWS_SWEEP, Ski, Terrain, make_core
from . import edgelaw, plan
from .body import ANKLE, P as IX, Fall, Stepper, clip, cross, qmul_, rotmat
from .inputs import FOOT, targets

TILT_X, TILT_Y = np.radians([0.0, 15, 45, 63, 90]), np.radians([3.0, 9, 6, 3, 3])  # what the controller expects of the snow; its feel, not the law
SNOW = {**SNOWS, **SNOWS_SWEEP}


@dataclass(frozen=True)
class Params:
    dt: float = 1 / 416
    nodes: int = 41
    snow: str = "race"
    CdA: float = 0.31  # m2, fixed by the criteria
    rho_air: float = 1.13
    # body (assumed unless noted)
    boot_mass: float = 2.0  # boot and binding, kg; the foot comes on top, the ski belongs to the core
    trunk_inertia: tuple = (0.10, 0.10, 0.036)  # radius of gyration squared, m2, about forward, left, up: medians of the suit's segments, skiers A to C
    # limits, N m per kg body mass (SPEC 4.7): hip 4.0, knee 3.5, ankle 2.5
    hip: float = 4.0
    knee: float = 3.5
    ankle: float = 2.5
    # gains, tuned on skiers A to C only
    share: float = 0.67  # load on the outside ski in mid-turn
    inside_max: float = 0.6  # most the inside leg carries when the body leans well into the turn; more of it stops a fall to the inside
    k_share: float = 1.3  # share per metre of sideways error
    d_share: float = 0.35
    k_y: float = 5.0  # 1/s, sideways error -> wanted foot speed
    k_edge: float = 0.12  # rad per m/s
    i_edge: float = 0.5  # rad per m
    late_edge: float = 0.0  # rad of edge beyond what just carries the leg, growing evenly from the change of edges to 1.8 s later. Real instructors reach about 0.14 (SPEC 4.7); 0 = none
    tau_edge: float = 0.02  # s, delay with which the legs carry out a change of edge; 0 = at once (as in round 1)
    edge_max: float = 0.30
    steer_max: float = 0.35
    lean_from_edge: float = 0.0  # see inputs.targets
    lean_tilt: float = 1.0  # share of the cutting tilt added to the edge
    lean_gain: float = 1.0
    edge_gain: float = 1.0
    tau: float = 0.017  # s, reaction and muscle delay of share and steering
    tilt0: float = -0.1  # rad, leg tilt into the turn at which a ski may start to slide outward
    tilt1: float = 0.05  # rad, further tilt until the suit's heading is followed fully
    k_clock: float = 1.15  # 1/m: the pose is played slower while the body is late in crossing over its feet, faster when it is early
    follow: float = 1.0  # 1: suit angle between boot and leg is the target, 0: suit angle between boot and snow
    k_fore: float = 1.4  # 1/s, moves the body fore or aft until the ankles carry no steady torque
    attack_max: float = 0.45  # rad, largest angle between ski and travel the skier allows (the suit has short glitches beyond it)
    k_push: float = 3.2  # 1/m: legs push harder when the body lies too far inside the turn, softer when it is too upright
    d_push: float = 0.4  # s/m
    plan: bool = True  # body offset, share and course from plan.py instead of the suit's lean
    replan: float = 0.2  # s between renewals of the plan from the present speed and direction; 0 = plan once
    k_path: float = 0.35  # 1/s, rate at which the path is turned back to the planned direction
    k_turn: float = 0.0  # rad of lean per rad by which the skis had to be steered away from the suit's heading
    push: float = 300.0  # N/m, sideways push of the hips on both feet together (twists the trunk the other way)
    cop: float = 0.31  # m, how far fore or aft of the ankle the skier will put the pressure
    kf: float = 4200.0  # N/m, foot fore-aft against the body
    ky: float = 600.0  # N m/rad, boot heading
    kr: float = 11000.0  # N m/rad, boot edge
    kt: float = 40.0  # 1/s2, trunk attitude
    steer_torque: float = 0.64  # N m/kg, most a leg twists its ski to follow the suit's heading
    free_fore: float = 10.0  # N, how freely each may leave what steering and foot placement ask, to hold the trunk
    free_side: float = 100.0  # N
    free_ankle: float = 100.0  # N m
    free_twist: float = 4.0  # N m
    free_twist_grip: float = 0.0  # N m more for a loaded ski that holds: the snow then takes the twist and the ski hardly turns
    slack: float = 10.0  # N m the trunk may miss
    slack_twist: float = 12.0  # N m the trunk may miss about the leg line, so that the skis can be turned against it
    kh: float = 4000.0  # N/m, body height
    held_ease: float = 0.9  # share of the steering torque the skier leaves out on a ski that is edged and does not slide: the groove would only turn the trunk instead
    lag0: float = 0.05  # rad a ski may point less into the turn than the suit before it is flattened
    lag1: float = 0.6  # rad more until it is quite flat; 0 = never flattened for that (as in round 1)
    held_speed: float = 3.0  # m/s across the ski, below which it counts as not sliding
    slack_boot: float = 4.0  # N m the turning of a boot may miss; above 0 the leg twists against what the ankle does to a flat ski, solved together with holding the trunk; 0 = not (as in round 1)
    free_boot: float = 30.0  # N m, how freely it may
    yaw_torque: float = 1.2  # N m/kg, most a leg twists for steering and for that together
    # upper body: chest, head and arms turn against the hips about the trunk's long axis. Inertia from the suit's segments of A to C (median 0.012 to 0.018)
    upper: float = 0.016  # radius of gyration squared, m2, taken out of trunk_inertia[2]; 0 = one rigid trunk (as in round 1)
    spine: float = 1.0  # N m/kg, most the trunk muscles twist (assumed)
    upper_range: float = 0.8  # rad, spine and shoulders together (assumed)
    free_spine: float = 25.0  # N m, how freely the spine may take over from the legs
    k_upper: float = 6.0  # 1/s2, brings the upper body back to the front
    side_cap: float = 0.2  # largest sideways push of one leg for the sake of the trunk, as a share of that leg's load; 9 = no limit (as in round 1)
    hip_range: float = 0.7  # rad between trunk and boot about the leg line before the hip's ligaments resist; 0 = no limit (as in round 1)
    hip_stop: float = 500.0  # N m/rad beyond it (assumed: half the hip limit at 15 degrees over)
    edge_for_side: float = 0.3  # 1: a sliding ski is edged for leg push AND the hip's sideways push, so that the snow can carry both; 0: for the leg push only (as in round 1)
    snow_change: dict = field(default_factory=dict)  # studies: fields of Snow to replace
    target: dict = field(default_factory=dict)  # error studies, passed to inputs.targets


# the gains of round 1, for comparison: a rigid trunk that nothing keeps from spinning
ROUND1 = dict(ky=3500.0, slack_twist=24.0, tilt0=0.08, tilt1=0.2, held_ease=0.0, side_cap=9.0, push=770.0, kt=26.0, upper=0.0, hip_range=0.0, held_speed=0.5, inside_max=0.55, k_share=1.3, lag1=0.0, replan=0.1, slack=5.0, slack_boot=0.0, free_boot=20.0, edge_for_side=0.0, tau_edge=0.0, kh=24000.0, lag0=0.03, k_upper=12.0, free_spine=40.0)


@njit(cache=True)
def _control(st, tg, d1, x, v, Rs, S, g, press, course, share_plan, sidepush, twisted):
    """One controller update. st: state [share, steer L, steer R, edge int L, edge int R]. tg/d1 rows per boot: heading, edge, dx, dy, dz (plane frame).
    Returns cmd rows for body.legs and diagnostics."""
    share0, ks, ds, ky, ke, ki, emax, smax, lean, tau, dt, tilt0, tilt1, kclock, follow, kfore, amax, kpush, dpush, kturn, kpath, vheld, inmax, lag0, lag1, tedge, late = g
    cmd = np.zeros((3, 14))
    n = S[2]
    psi, a, va = np.zeros(2), np.zeros((2, 3)), np.zeros((2, 3))
    for i in range(2):
        o = 6 + 6 * i
        Rk = Rs[1 + i]
        psi[i] = np.arctan2(Rk[:, 0].copy() @ S[1], Rk[:, 0].copy() @ S[0])
        arm = ANKLE * Rk[:, 2]
        a[i] = x[o:o + 3] + arm
        va[i] = v[o:o + 3] + cross(v[o + 3:o + 6], arm)
    turn = (st[1] + st[2]) / 2  # the body turns with the feet's own correction
    c, s = np.cos(turn), np.sin(turn)
    st[5] = clip(st[5] - kfore * press * dt, 0.25)  # press: centre of pressure in front of the ankle's line, m
    ey, dey, lat = np.zeros(2), np.zeros(2), 0.0
    w = np.array([st[0], 1 - st[0]])
    hm = w[0] * psi[0] + w[1] * psi[1]
    ym = -np.sin(hm) * S[0] + np.cos(hm) * S[1]
    hs = w[0] * tg[0, 0] + w[1] * tg[1, 0]
    # off the planned direction of travel: lean a little more or less, as much as turns the path back at rate kpath
    speed = np.sqrt((v[:3] @ S[0]) ** 2 + (v[:3] @ S[1]) ** 2)
    off_course = np.arctan2(v[:3] @ S[1], v[:3] @ S[0]) - course if course > -9 else 0.0
    shift = -clip(kpath * speed * off_course / 9.4, 0.2)
    for i in range(2):
        D, dD = tg[i, 2:5].copy(), d1[i, 2:5].copy()
        yl = np.array([-np.sin(hs), np.cos(hs), 0.0])
        D += (lean - 1) * (D @ yl) * yl + st[5] * np.array([np.cos(hs), np.sin(hs), 0.0])
        dD += (lean - 1) * (dD @ yl) * yl
        D += (shift - kturn * turn) * D[2] * yl  # path turned further than the suit's skis: stand up a little; not far enough: lean in more
        lat += 0.5 * (D @ yl)
        Dw = (c * D[0] - s * D[1]) * S[0] + (s * D[0] + c * D[1]) * S[1] + D[2] * n
        dDw = (c * dD[0] - s * dD[1]) * S[0] + (s * dD[0] + c * dD[1]) * S[1] + dD[2] * n
        cmd[i, 3:6], cmd[i, 6:9] = Dw, dDw
        cmd[i, 1] = np.sqrt(D @ D)
        cmd[i, 2] = (D @ dD) / cmd[i, 1]
        ey[i] = (x[:3] - a[i] - Dw) @ ym
        dey[i] = (v[:3] - va[i] - dDw) @ ym
    em, dem = w @ ey, w @ dey
    want = (share_plan if share_plan > 0 else 0.5 - (share0 - 0.5) * np.tanh(lat / 0.15)) + ks * em + ds * dem
    inner = inmax + (0.95 - inmax) * (1 - min(1.0, abs(lat) / 0.3))  # leaning well in, the inside leg carries no more than inside_max
    want = min(inner, max(0.05, want)) if lat > 0 else min(0.95, max(1 - inner, want))
    st[0] += dt / tau * (want - st[0])
    out = np.zeros((2, 3))
    for i in range(2):
        y = -np.sin(psi[i]) * S[0] + np.cos(psi[i]) * S[1]
        f = np.cos(psi[i]) * S[0] + np.sin(psi[i]) * S[1]
        vs = max(3.0, va[i] @ f)
        left = (v[:3] - cmd[i, 6:9]) @ y + ky * ey[i]  # sideways speed the foot should have to stay under the body
        have = va[i] @ y
        lg = x[:3] - a[i]
        lean_now = np.arctan2(-(lg @ y), lg @ n)  # signed like the edge: positive when the leg leans to the right
        yt = np.array([-np.sin(tg[i, 0]), np.cos(tg[i, 0]), 0.0])
        lean_suit = np.arctan2(-(tg[i, 2] * yt[0] + tg[i, 3] * yt[1]), tg[i, 4])
        e0 = tg[i, 1] + follow * (lean_now - lean_suit)  # follow = 1: the suit gives the angle between boot and leg; 0: the angle between boot and snow
        sg = np.tanh(e0 / 0.1)
        o_want, o_have = left * np.sign(sg), have * np.sign(sg)
        # A ski may slide outward only when the leg already leans into the turn; before that it must point where the foot has to go.
        tilt = lean_now * (1.0 if sg > 0 else -1.0)
        held = min(1.0, max(0.0, (tilt - tilt0) / tilt1)) if o_want > 0 else 0.0
        off = clip(psi[i] - tg[i, 0], smax)
        aim = clip((off + left / vs) * (1 - held), smax)
        st[1 + i] += dt / tau * (aim - st[1 + i])
        # Sliding: the edge is held where the snow just carries the leg's line (lean minus the force tilt of cutting) and trimmed by the slip error.
        # Gripping: the suit's angle between boot and leg.
        err = o_have - o_want
        slide = min(1.0, max(0.0, o_want / 0.3)) * held
        st[3 + i] = clip(st[3 + i] * (1 - dt / 1.0) + ki * err * dt * slide, emax)
        if i == 0:
            side_ = tg[0, 1] + tg[1, 1]
            st[8] = st[8] + dt if side_ * st[9] > 0 else 0.0
            st[9] = side_
        base = max(0.0, (lean_now - sidepush[i]) * (1.0 if sg > 0 else -1.0)) if sidepush[i] != 0.0 else abs(lean_now)
        tl = np.interp(base, TILT_X, TILT_Y)
        e_slide = max(0.0, base - tl + clip(ke * err, emax) + st[3 + i] + late * min(1.0, st[8] / 1.8))
        e_grip = abs(e0)
        e_cmd = slide * e_slide + (1 - slide) * e_grip
        # A ski that still points less into the turn than the skier wants would catch if it were edged now: it stays flat until it has swung round
        lag = (1.0 if sg > 0 else -1.0) * ((psi[i] - tg[i, 0] + np.pi) % (2 * np.pi) - np.pi)
        free = min(1.0, max(0.0, lag - lag0) / lag1) if lag1 > 0 else 0.0
        e_cmd *= 1 - free
        de = e_cmd - abs(tg[i, 1])
        fast = min(1.0, np.sqrt((va[i] @ S[0]) ** 2 + (va[i] @ S[1]) ** 2) / 3)
        way = np.arctan2(va[i] @ S[1], va[i] @ S[0]) if fast == 1 else tg[i, 0]
        st[1 + i] *= fast  # standing: nothing to steer by
        cmd[i, 9] = way + clip(tg[i, 0] + st[1 + i] - way, amax)  # no ski is turned more than amax from where it is going
        cmd[i, 10] = sg * e_cmd
        if tedge > 0:
            st[6 + i] += dt / tedge * (cmd[i, 10] - st[6 + i])
            cmd[i, 10] = st[6 + i]
        cmd[i, 11], cmd[i, 12] = d1[i, 0], d1[i, 1]
        cmd[i, 13] = twisted[i]
        cmd[i, 2] = (1 - min(1.0, abs(have) / vheld)) * abs(sg) * (1 - free)  # 1: this ski holds, 0: it slides or is flat
        out[i] = np.array([de, st[1 + i], ey[i]])
    cmd[0, 0], cmd[1, 0] = st[0], 1 - st[0]
    rate = 0.5 * (cmd[0, 6:9] + cmd[1, 6:9]) @ ym
    clock = min(1.4, max(0.6, 1 + kclock * em * rate / (abs(rate) + 0.3)))
    inside = np.tanh(lat / 0.2)
    cmd[2, 9] = min(1.6, max(0.6, 1 + (kpush * em + dpush * dem) * inside))
    return cmd, out, clock


@njit(cache=True)
def _turns_ski(x, Rb, n, tilt):
    """Per leg: how much of the ankle's fore-aft torque turns the ski on the snow. Nothing if the snow pushes along the leg, for then pressure ahead of the ankle
    turns it back as much; the sine of the leg's lean if the ski is flat. tilt: tangent of the snow force's lean to the skier's left."""
    out = np.zeros(2)
    for i in range(2):
        u = x[:3] - x[6 + 6 * i:9 + 6 * i]
        u /= np.sqrt(u @ u)
        yf = cross(u, Rb[i][:, 0].copy())
        out[i] = (yf @ n) + tilt[i] * (u @ n)
    return out


def _core(name, ski, snow, terrain, nodes):
    if name == "own":
        return edgelaw.make(ski, snow, terrain)
    return make_core(name, ski, snow, terrain, nodes)


def simulate(T, core="own", params=Params(), ski=Ski(), skier=None):
    """Follow one Targets piece. Returns dict of arrays per step and a report. Stops at a fall."""
    p = params
    m, H = T.mass, T.height
    foot = p.boot_mass + FOOT * m
    mT = m - 2 * (foot + ski.mass)  # everything together weighs the listed mass
    ter = T.terrain
    S = np.stack([qrot(ter.q_ws, e) for e in (X, Y, Z)])
    n = S[2]
    snow = replace(SNOW[p.snow], **p.snow_change)
    cores = [_core(core, ski, snow, ter, p.nodes) for _ in range(2)]
    Lfull = 1.02 * np.percentile(np.linalg.norm(T.d, axis=2), 99.5)
    w0 = np.sqrt(p.kh / m)
    par = np.zeros(len(IX))
    vals = dict(mT=mT, IT1=mT * p.trunk_inertia[0], IT2=mT * p.trunk_inertia[1], IT3=mT * p.trunk_inertia[2], mb=foot, Ib1=0.004 * foot, Ib2=0.008 * foot, Ib3=0.008 * foot,
                K=p.kh, C=1.4 * m * w0, Fmax_knee=p.knee * m, thigh=0.245 * H, Lfull=Lfull, Kf=p.kf, Cf=2.0 * np.sqrt(p.kf * 5.0), Ks=4000.0, Cs=300.0, Fhip=p.hip * m,
                Kr=p.kr, Cr=60.0 * np.sqrt(p.kr / 6000), Ky=p.ky, Cy=100.0 * np.sqrt(p.ky / 6000), Tankle=p.ankle * m, Thip=p.hip * m, kT=p.kt, cT=1.55 * np.sqrt(p.kt), push=p.push, cop=p.cop, Tsteer=p.steer_torque * m, sx=p.free_fore, sy=p.free_side, sp=p.free_ankle, st=p.free_twist, sg=p.free_twist_grip, stop=p.hip_range, kstop=p.hip_stop * (p.hip_range > 0), cap=p.side_cap, Iup=mT * p.upper, Tspine=p.spine * m, sspine=p.free_spine, kup=p.k_upper, cup=1.4 * np.sqrt(p.k_upper), rup=p.upper_range, sboot=p.slack_boot, Tyaw=p.yaw_torque * m, sboot_free=p.free_boot, held=p.held_ease, lam=p.slack ** 2, lamt=p.slack_twist ** 2, drag=0.5 * p.rho_air * p.CdA)
    for k, val in vals.items():
        par[IX[k]] = val
    step = Stepper(cores, S, par)
    q_ws = np.ascontiguousarray(ter.q_ws)
    dt = p.dt
    N = int(T.t[-1] / dt) - 1

    def at(t):
        i = min(int(t * 240), len(T.t) - 2)
        f = t * 240 - i
        l = lambda z: z[i] * (1 - f) + z[i + 1] * f
        tg = np.concatenate([l(T.heading)[:, None], l(T.edge)[:, None], l(T.d)], 1)
        dg = np.concatenate([l(T.d1["heading"])[:, None], l(T.d1["edge"])[:, None], l(T.d1["d"])], 1)
        u = l(T.q_trunk)
        return tg, dg, qmul_(q_ws, u / np.sqrt(u @ u)), S.T @ l(T.d1["w"])

    tg, dg, qT, wT = at(0.0)
    x, v, a, q = np.zeros(18), np.zeros(18), np.zeros(18), np.zeros((3, 4))
    from ...frames import qaxis
    mid = T.p0 - T.origin
    mid = mid - n * (mid @ n)
    D = (S.T @ tg[:, 2:5].T).T
    vel = T.v0 - n * (T.v0 @ n)
    hw = ski.half_width(0.0)
    along = np.linspace(ski.tail, ski.tip, 41)
    for i in range(2):
        q[1 + i] = qmul(q_ws, qmul(qaxis(Z, tg[i, 0]), qaxis(X, tg[i, 1])))
    arm = np.stack([ANKLE * qrot(q[1 + i], Z) for i in range(2)])
    c = mid + (D[0] + D[1]) / 2 + n * 0.1
    for i in range(2):
        o = 6 + 6 * i
        s = c - D[i] - arm[i]
        e = tg[i, 1]
        need = hw * abs(np.sin(e)) - 0.002 if core == "own" else 0.001 + np.max(ski.half_width(along) * abs(np.sin(e)) - ski.rest_height(along) * np.cos(e))
        s += n * (need - s @ n)  # the unloaded ski just touches the snow
        x[o:o + 3] = s
        dD = S.T @ dg[i, 2:5]
        vf = vel - dD
        v[o:o + 3] = vf - n * (vf @ n)
    c = np.mean([x[6 + 6 * i:9 + 6 * i] + arm[i] + D[i] for i in range(2)], 0)
    x[:3], v[:3], v[3:6], q[0] = c, vel, wT, qT
    step.up[1] = wT @ qrot(qT, Z)  # starts at rest against the hips
    st = np.array([0.5 - (p.share - 0.5) * np.tanh(float(np.mean(D @ S[1])) / 0.15), 0, 0, 0, 0, 0, tg[0, 1], tg[1, 1], 0.0, tg[0, 1] + tg[1, 1]])
    gains = np.array([p.share, p.k_share, p.d_share, p.k_y, p.k_edge, p.i_edge, p.edge_max, p.steer_max, p.lean_gain, p.tau, dt, p.tilt0, p.tilt1, p.k_clock, p.follow, p.k_fore, p.attack_max, p.k_push, p.d_push, p.k_turn, p.k_path, p.held_speed, p.inside_max, p.lag0, p.lag1, p.tau_edge, p.late_edge])
    rec, why = {k: [] for k in "x v a q snow sole mom cut pack glide depth attack slip margin joint ctl share fore tau upper".split()}, ""
    t = tau = 0.0
    rough = []
    conj = np.array([1.0, -1, -1, -1])
    clock, press, load, sidepush, tilt, twisted = 1.0, 0.0, 700.0, np.zeros(2), np.zeros(2), np.zeros(2)
    for j in range(int(1.5 * N)):
        if tau > T.t[-1] - 2 * dt:
            break
        if skier is not None:
            skier.renew(min(int(tau * 240), len(T.t) - 1), v[:3])
        tg, dg, qT, wT = at(tau + dt / 2)
        k240 = min(int(tau * 240), len(T.t) - 1)
        tg[:, 1] *= p.edge_gain
        dg[:, 1] *= p.edge_gain
        Rs = np.stack([rotmat(q[k]) for k in range(3)])
        cmd, ctl, clock = _control(st, tg, dg, x, v, Rs, S, gains, press, -10.0 if T.course is None else T.course[k240], -1.0 if T.share is None else T.share[k240], sidepush, twisted)
        cmd[2, 0] = mT * max(0.0, G * n[2] + clock * clock * T.lift[k240])
        cmd[2, 7:9] = T.lever[k240]
        dq = qmul_(qT, q[0] * conj)
        cmd[2, 1:4] = 2 * np.sign(dq[0]) * dq[1:]
        cmd[2, 4:7] = wT
        spin = step.up[1]  # what this step's equations use for the upper body's turning rate
        try:
            x, v, a, q, loads, dia = step.step(x, v, a, q, cmd, dt, first=j == 0)
        except (Fall, np.linalg.LinAlgError) as e:
            why = f"solver: {e}"
            break
        load = dia[:, 2].sum()
        press = dia[:, 6].sum() / max(300.0, load)
        if p.slack_boot > 0:
            Rb = np.stack([rotmat(q[1]), rotmat(q[2])])
            for i in range(2):
                f = loads[1][i].snow_force
                left = np.cross(n, Rb[i][:, 0])
                tilt[i] += dt / 0.03 * (np.clip((f @ left) / max(50.0, f @ n), -2, 2) - tilt[i])
            twisted = _turns_ski(x, Rb, n, tilt)
        if p.edge_for_side != 0:
            sidepush += dt / 0.03 * (np.clip(p.edge_for_side * dia[:, 8] / np.maximum(150.0, dia[:, 2]), -0.35, 0.35) - sidepush)
        t += dt
        tau += clock * dt
        both = lambda f: [f(loads[0][i]) + f(loads[1][i]) for i in range(2)]
        end = loads[1]
        rec["x"].append(x.copy()), rec["v"].append(v.copy()), rec["a"].append(a.copy()), rec["q"].append(q.copy())
        rec["snow"].append([s.snow_force for s in end]), rec["sole"].append([s.force for s in end]), rec["mom"].append([s.moment for s in end])
        for key in ("cut", "pack", "glide"):
            rec[key].append([z / dt for z in both(lambda s: s.info[key + "_J"])])
        for key, name in (("depth", "depth"), ("attack", "attack"), ("slip", "slip"), ("margin", "grip_margin")):
            rec[key].append([s.info[name] for s in end])
        rec["joint"].append(dia.copy()), rec["ctl"].append(ctl.copy()), rec["share"].append(st[0]), rec["fore"].append(st[5]), rec["tau"].append(tau), rec["upper"].append(np.r_[step.up, spin])
        up = (x[:3] - (x[6:9] + x[12:15]) / 2) @ n
        rough.append(step.rough)
        if len(rough) > 104 and rough[-1] - rough[-105] > 52:  # half the stages of the last quarter second had no solution at full length: the body tumbles, and going on takes hours
            why = f"fell at {t:.2f} s (no solution for the motion in normal steps, body {up:.2f} m above the snow)"
            break
        if up < 0.3 or up > 1.6 or abs(v[:3] @ n) > 4:
            why = f"fell at {t:.2f} s (body {up:.2f} m above the snow)"
            break
    R = {k: np.array(z) for k, z in rec.items()}
    R["t"] = np.arange(1, len(R["x"]) + 1) * dt
    ms = np.array([mT, foot + ski.mass, foot + ski.mass])
    R["com"] = (mT * R["x"][:, :3] + (foot + ski.mass) * (R["x"][:, 6:9] + R["x"][:, 12:15])) / ms.sum() + (foot * 0.10 / m) * (qrot(R["q"][:, 1], np.broadcast_to(Z, (len(R["t"]), 3))) + qrot(R["q"][:, 2], np.broadcast_to(Z, (len(R["t"]), 3))))
    return R, dict(finished=bool(not why and tau > T.t[-1] - 3 * dt), why=why, seconds=float(R["t"][-1]), wanted=N * dt, rough_steps=step.rough, iterations=step.iters / max(1, len(R["t"])) / 2, masses=dict(trunk=mT, foot=foot, ski=ski.mass), S=S, par=vals, mass=m, dt=dt)


def limits(R, rep):
    """Share of steps with each kind of joint at its limit, and peak torques per kg body mass."""
    p, J = rep["par"], R["joint"]
    m = rep["mass"]
    lim = dict(ankle_side=(J[:, :, 0], p["Tankle"]), hip_twist=(J[:, :, 1], p["Thip"]), knee=(J[:, :, 5], p["Fmax_knee"]), ankle_pitch=(J[:, :, 6], p["Tankle"]))
    at = {k: (np.abs(x) > 0.999 * y).any(1) for k, (x, y) in lim.items()}
    return dict(share={k: float(x.mean()) for k, x in at.items()}, any=float(np.any(list(at.values()), 0).mean()),
                peak={k: round(float(np.percentile(np.abs(x), 99) / m), 2) for k, (x, _) in lim.items()})


def misfit(R, rep, T):
    """How far the simulated boots and body are from the suit at the same pose time: load-weighted RMS, degrees, and the mean of the edge difference."""
    from ...frames import edge_angle
    n = rep["S"][2]
    q = R["q"][:, 1:]
    xk = qrot(q, np.broadcast_to(X, q.shape[:2] + (3,))) @ rep["S"].T
    h = np.arctan2(xk[..., 1], xk[..., 0])
    e = edge_angle(q, n)
    k = np.minimum((R["tau"] * 240).astype(int), len(T.t) - 1)
    N = np.maximum(R["snow"] @ n, 0)
    w = N / max(N.sum(), 1)
    rms = lambda d: float(np.degrees(np.sqrt((w * d ** 2).sum())))
    de = (np.abs(e) - np.abs(T.edge[k])) * (np.abs(T.edge[k]) > 0.3)
    k2 = np.minimum((R["tau"] * 240).astype(int), len(T.t) - 1)
    want = qmul(np.broadcast_to(T.terrain.q_ws, (len(k2), 4)), qnormalise(T.q_trunk[k2]))
    axis = lambda q, e: qrot(q, np.broadcast_to(e, (len(k2), 3)))
    tilt = np.degrees(np.arccos(np.clip((axis(R["q"][:, 0], Z) * axis(want, Z)).sum(1), -1, 1)))
    f, g, up = axis(R["q"][:, 0], X), axis(want, X), axis(want, Z)
    twist = np.degrees(np.abs(np.arctan2((np.cross(g, f) * up).sum(1), (g * f).sum(1))))
    return dict(trunk_tilt=float(np.median(tilt)), trunk_tilt95=float(np.percentile(tilt, 95)), trunk_twist=float(np.median(twist)), trunk_twist95=float(np.percentile(twist, 95)), heading=rms((h - T.heading[k] + np.pi) % (2 * np.pi) - np.pi), edge=rms(e - T.edge[k]), edge_mean=float(np.degrees((w * de).sum() / max(1e-9, (w * (np.abs(T.edge[k]) > 0.3)).sum()))))


def helper_power(R, rep, params):
    """Power of whatever force or torque on the whole skier is not gravity, air or snow, from the momentum books, W per step. Zero up to rounding if nothing cheats."""
    ms, x, v, a = rep["masses"], R["x"], R["v"], R["a"]
    up = np.array([0, 0, G])
    n3 = lambda z: np.broadcast_to(z, (len(x), 3))
    r, vr = x[:, :3], v[:, :3]
    air = -0.5 * params.rho_air * params.CdA * np.linalg.norm(vr, axis=1)[:, None] * vr
    P, L = ms["trunk"] * (a[:, :3] + up) - air, 0
    com = R["com"]
    J = np.array([rep["par"][k] for k in ("IT1", "IT2", "IT3")])
    def spin(q, J, w, dw):
        M = qmatrix(q)
        I = np.einsum("tij,j,tkj->tik", M, J, M)
        return np.einsum("tij,tj->ti", I, dw) + np.cross(w, np.einsum("tij,tj->ti", I, w))
    Iup, z = rep["par"]["Iup"], qrot(R["q"][:, 0], n3(Z))
    J[2] -= Iup
    L = spin(R["q"][:, 0], J, v[:, 3:6], a[:, 3:6]) + R["upper"][:, 2:3] * z + Iup * R["upper"][:, 3:4] * np.cross(v[:, 3:6], z) + np.cross(r - com, ms["trunk"] * (a[:, :3] + up) - air)
    Jb = np.array([rep["par"][k] for k in ("Ib1", "Ib2", "Ib3")])
    for i in range(2):
        o = 6 + 6 * i
        c = 0.10 * qrot(R["q"][:, 1 + i], n3(Z))
        w, dw = v[:, o + 3:o + 6], a[:, o + 3:o + 6]
        f = ms["foot"] * (a[:, o:o + 3] + np.cross(dw, c) + np.cross(w, np.cross(w, c)) + up) - R["sole"][:, i]
        P = P + f
        L = L + spin(R["q"][:, 1 + i], Jb, w, dw) + np.cross(x[:, o:o + 3] + c - com, f + R["sole"][:, i]) - np.cross(x[:, o:o + 3] - com, R["sole"][:, i]) - R["mom"][:, i]
    return np.abs((P * vr).sum(1)) + np.abs((L * v[:, 3:6]).sum(1))


def to_motion(R, rep, T, params, core, extra=None):
    """Motion in the world of edgehold.data.gs."""
    from ...motion import HINGE_IN_SKI
    N = len(R["t"])
    st = lambda f: np.stack([f(0), f(1)], 1)
    q = R["q"][:, 1:]
    arm = qrot(q, np.broadcast_to(HINGE_IN_SKI, (N, 2, 3)))
    x, v, a = (R[k][:, 6:].reshape(N, 2, 6) for k in "xva")
    w, dw = v[..., 3:], a[..., 3:]
    lim = limits(R, rep)
    helper = helper_power(R, rep, params)
    meta = dict(kind="simulated", source="edgehold.sim.fullbody.reduced", source_run=T.run, core=core, snow=params.snow, mass_kg=T.mass, t_real0=float(T.meta["t0"] + rep["dt"]), helper_W=helper.tolist(),
                saturated_share=lim["any"], limits=lim, finished=rep["finished"], why=rep["why"], iterations=rep["iterations"], pose_clock_end=float(R["tau"][-1]), **(extra or {}))
    if not rep["finished"]:
        meta["fell_at"] = float(max(0.0, R["t"][-1] - 0.3))
    n = np.broadcast_to(rep["S"][2], (N, 2, 3)).copy()
    return Motion(R["t"] - R["t"][0], x[..., :3] + arm + T.origin, q, v[..., :3] + np.cross(w, arm), w, a[..., :3] + np.cross(dw, arm) + np.cross(w, np.cross(w, arm)), dw, n,
                  snow_force=R["snow"], ski_attack=R["attack"], slip=R["slip"], grip_margin=R["margin"], depth=R["depth"], com=R["com"] + T.origin,
                  boot_moment=R["mom"] - np.cross(arm, R["sole"]), cut_W=R["cut"], pack_W=R["pack"], glide_W=R["glide"], meta=meta)


def cut(run, turns=4, lead=1.0, tail=0.6):
    """Pieces of a real run: [(t0, t1)] on its clock. Each starts one turn before its first counted turn, so that the start does not count, 0.3 s more so that filtering has no edge there, and runs on a little."""
    from ...data import gs
    m = gs.load_run(run) if run not in _runs else _runs[run]
    _runs[run] = m
    z = [(t["t0"], t["t1"]) for t in m.turns if 1.2 < t["t1"] - t["t0"] < 2.8]
    a, b = m.meta["skiing"]
    groups, now = [], [z[0]]
    for w in z[1:]:
        if len(now) < turns and w[0] - now[-1][1] < 0.05:
            now.append(w)
        else:
            groups.append(now)
            now = [w]
    groups.append(now)
    for i in range(1, len(groups)):  # a short last piece borrows turns from the piece before it; those count only once, from the earlier piece
        g, before = groups[i], groups[i - 1]
        while len(g) < turns and before and g[0][0] - before[-1][1] < 0.05:
            g.insert(0, before[-1])
            before = before[:-1]
    return [(max(a, g[0][0] - lead * (g[0][1] - g[0][0]) - 0.3), min(b, g[-1][1] + tail)) for g in groups]


_runs = {}


def track(run, core="own", params=Params(), window=None, turns=4):
    """One piece (window = (t0, t1)) or the first piece of a run. Returns (Motion, report)."""
    t0, t1 = window or cut(run, turns)[0]
    T = targets(run, t0, t1, **{"lean_from_edge": params.lean_from_edge, "share": params.share, "tilt": params.lean_tilt, **params.target})
    skier = plan.Skier(T, params) if params.plan else None
    R, rep = simulate(T, core, params, skier=skier)
    fit = misfit(R, rep, T)
    m = to_motion(R, rep, T, params, core, dict(pose_misfit_deg=fit))
    rep |= dict(limits=m.meta["limits"], misfit=fit)
    return m, rep


def pieces(run, snow="race", core="own", params=Params(), turns=4):
    """All pieces of one run, for edgehold.validate.rungs.r4b_skiing."""
    return [track(run, core, replace(params, snow=snow), w)[0] for w in cut(run, turns)]
