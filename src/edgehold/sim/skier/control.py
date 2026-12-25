"""The skier's control. It sees the skier's own state (leaning, travel, feet) and sets leg force, load split, edging, leg twist and pressure point.

How it balances, in one paragraph. The line from the pressure point under the feet to the body is the direction the snow must push. Sideways, the body falls
like an upside-down pendulum. Two things catch it: moving the pressure point between the feet (fast, 15 cm at most) and edging, which makes the feet run
under the body (slow, strong). Edge is therefore never set: it is the tilt that the load needs, plus `extra`. With extra > 0 the trench holds and the turn is
carved; with extra a few degrees below zero the ski gives way at just the needed side force, which is a skid. Leg twist holds the ski at `pivot` degrees to the
direction of travel, and the pressure point moves a few centimetres along the ski to hold it there for longer than the hips could.

GAINS is the one gain set. Styles and faults change INTENT, never GAINS."""
from dataclasses import dataclass

import numpy as np

from ...frames import G, X, Z, qrot
from .body import BODY, Cmd, cross, rot

D = np.pi / 180
HIP = BODY["k_hip"]

GAINS = dict(
    roll_p=98.0, roll_d=6.01,  # keeping the trunk from tipping sideways, 1/s^2 and 1/s
    pitch_p=76.4, pitch_d=26.8,  # and forward or back
    turn_p=26.8, turn_d=105.0, turn_max=54.4,  # and facing along the skis, the last in N m
    edge_slow=0.037,  # s, what lasts longer than this moves from the pressure point to the edges
    edge_fb=1.71, edge_max=0.592,  # strength of edging in the balance, and the most it may add to the planned load tilt (tangent)
    bend=0.90,  # radius the skier expects of a carving ski, over sidecut x cos(edge)
    hold_at=1.0,  # share of a carving ski's curvature at which the plan starts to trust the trench
    hold_fb=0.713,  # extra strength of edging while the trench holds, where edge steers less
    spare=0.0439,  # rad, minus 0.1: least edge kept beyond the tilt of the push that is felt, while the trench holds
    adapt=0.0,  # 1/s, how fast the lean follows the push that is felt
    slide_eps=0.0116,  # rad above the edge at which the ski gives way, in a skid
    feel_tau=0.0175,  # s, sense of the direction of the snow's push
    ref_w=4.5, ref_rate=1.5, ref_acc=3.5,  # how fast the wanted lean follows its goal, 1/s, rad/s and rad/s^2
    yaw_p=56.8, yaw_d=23.4,  # turning the skis with the pressure point, 1/s^2 and 1/s
    steer=0.6,  # rad per unit of missing side push
    yaw_feet=1.0,  # share of the feet in the direction of travel that the skis are held to
    yaw_m=0.438,  # kg m^2, turning inertia of one ski and boot it reckons with
    cop_yaw=0.0876,  # most the pressure point may move for that, m
    give=0.0,  # share of a missing trunk moment that the hips make up by letting the feet go
    edge_y=3.72, edge_yd=2.1,  # edging against the body's distance from its planned place, 1/s^2 and 1/s
    swing=0.601,  # 1/s, how fast the feet swing under the body when the pressure point that balance needs is out of reach
    couple=0.847,  # strength of turning the trunk with one ski pressed ahead and one behind
    catch=0.02,  # rad, most edge on the side a ski is sliding towards
    wedge_fb=0.4,  # strength of edging in the balance of a wedge, where both skis slip all the time and answer at once
    share_tau=0.0156,  # s, load moves between the legs no faster than this
    edge_tau=0.014,  # s, the same for edging
)


@dataclass(frozen=True)
class Intent:
    """What the skier wants. Angles in rad."""
    plan: str = "turns"  # "turns", "traverse" or "straight"
    pivot: float = 0.0  # ski turned in from the direction of travel
    toe: float = 0.0  # each ski turned in, for a wedge
    extra: float = 3 * D  # edge beyond load tilt that a carved turn is planned with
    radius: float = 0.0  # wanted path radius of a skidded turn, m; 0 = let the ski decide (carve)
    lean_max: float = 50 * D
    outside: float = 0.70  # share of the load on the outside ski
    stance: float = 0.30  # distance between the feet, m
    lead: float = 0.06  # inside foot ahead, m
    length: float = 0.92  # pressure point to trunk centre, m
    turn_to: float = 45 * D  # heading from the fall line at which the next turn starts
    min_turn: float = 0.9  # s
    first: int = 1  # first turn: +1 left, -1 right
    heading: float = 0.0  # traverse only
    wedge_edge: float = 0.0  # edge of each ski in a straight wedge
    upright: float = 0.5  # trunk between the body line (0) and vertical (1)
    start: float = 0.6  # s before the first turn
    # faults: exactly one of these differs from its neutral value in a faulty run
    late_edge: float = 0.0  # s, the new inside leg's edge comes late (stem)
    late_side: int = 0  # 0: in every turn, +1: only in left turns, -1: only in right turns
    inside_edge: float = 1.0  # inside edge as a share of the outside one
    late_load: float = 0.0  # s
    entry_pivot: float = 0.0  # extra pivot in the first second after the change of edges, about a third of the turn
    switch_spread: float = 0.0  # spread of the turn size, share
    load_bias: float = 0.0  # share of load moved to the LEFT ski
    edge_loss: float = 0.0  # rad less edge than the turn needs, building up after the fall line
    early_release: float = 0.0  # share of the edge given away between the fall line and the end of the turn
    press_ahead: float = 0.0  # m, pressure point ahead of its place after the fall line
    noise: float = 0.0  # ordinary turn-to-turn spread of turn size, extra edge and lean


def clip(x, lo, hi):
    return min(max(x, lo), hi)


def wrap(x):
    return (x + np.pi) % (2 * np.pi) - np.pi


class Control:
    def __init__(self, intent, terrain, ski, snow, mass, rng, gains=None):
        self.I, self.n, self.ski, self.mass, self.rng = intent, terrain.normal, ski, mass, rng
        self.g = {**GAINS, **(gains or {})}
        g = -G * Z
        self.gn = -g @ self.n
        self.gt = g + self.gn * self.n
        self.fall = qrot(terrain.q_ws, X)
        self.left = cross(self.n, self.fall)
        self.dir, self.t0 = 0, 0.0
        self.ref = np.zeros(2)  # wanted lean and its rate
        self.share, self.edge = 0.5, np.zeros(2)
        self.slow = self.racc = self.tilt_y = self.adapt = self.out = self.give = self.felt = 0.0
        self.tilt_x = -snow.mu
        self.xref = -snow.mu * intent.length
        self.radius = self.g["bend"] * ski.sidecut  # what the skier expects of the ski when flat, m
        self.tilt_a, self.tilt_d = np.radians(np.array(snow.tilt_deg, float).T)
        self.turns = []
        self.vary = np.ones(3)
        self.log = {}
        self.edge_hist = []
        self.over = None  # when the lean last passed upright into the present turn

    @staticmethod
    def _ago(hist, delay, dt):
        return hist[max(-len(hist), -1 - round(delay / dt))]

    def head(self, a):
        return np.arctan2(a @ self.left, a @ self.fall)

    def _new_turn(self, t, d):
        if self.turns:
            self.turns[-1]["t1"] = t
        self.dir, self.t0 = d, t
        k = self.rng.standard_normal(3)
        self.vary = np.array([1 + self.I.noise * k[0] + self.I.switch_spread * clip(k[1], -2, 2), 1 + self.I.noise * k[2], 1.0])
        self.turns.append(dict(t0=t, t1=None, dir="left" if d > 0 else "right"))

    def step(self, b, dt):
        """Commands for the next step from the body's present state."""
        I, k, n = self.I, self.g, self.n
        t = b.t
        R = [rot(q) for q in b.q]
        flat = lambda a: a - (a @ n) * n
        unit = lambda a: a / np.sqrt(a @ a)
        xs = [unit(flat(r[:, 0])) for r in R[1:]]
        fwd = unit(xs[0] + xs[1])
        side = cross(n, fwd)
        w = np.array([self.share, 1 - self.share])
        vf = flat(w[0] * b.v[1] + w[1] * b.v[2])
        speed = max(np.sqrt(vf @ vf), 0.5)
        chi, psi = self.head(vf), self.head(fwd)
        mid = (b.p[1] + b.p[2]) / 2
        vm = (b.v[1] + b.v[2]) / 2
        spin = (b.w[1] + b.w[2]) @ n / 2
        r, vr = b.p[0] - mid, b.v[0] - vm
        h = max(r @ n, 0.3)
        y, x = r @ side, r @ fwd
        yd, xd = vr @ side - x * spin, vr @ fwd + y * spin
        gty, gtx = self.gt @ side, self.gt @ fwd

        # ---- plan: which way, how much sideways acceleration
        d = self.dir
        if I.plan == "turns":
            if d == 0:
                if t >= I.start:
                    self._new_turn(t, I.first)
            elif t - self.t0 > I.min_turn and d * chi > I.turn_to * self.vary[0]:
                self._new_turn(t, -d)
            d = self.dir
        elif I.plan == "traverse":
            d = self.dir = 1 if I.heading > 0 else -1
        extra = I.extra * self.vary[1]
        gd = d * gty  # gravity towards the inside of the turn
        if I.plan == "turns" and d:
            if I.radius:
                acc = min(speed**2 / I.radius, self.gn * np.tan(I.lean_max) + gd)
            else:  # the lean at which a carving ski's own curve holds the body up
                beta = 0.0
                for _ in range(30):
                    th = min(beta + extra, 62 * D)
                    beta = min(np.arctan2(speed**2 / (self.radius * np.cos(th)) - gd, self.gn), I.lean_max)
                acc = self.gn * np.tan(beta) + gd
            acc *= d
        elif I.plan == "traverse":
            acc = clip(2.0 * speed * wrap(I.heading - chi), -3, 3)
        else:
            acc = clip(1.0 * speed * wrap(-chi), -1, 1) if not I.load_bias else 0.0
            if I.toe:  # the more loaded ski pushes harder, towards its own inside
                acc -= self.gn * np.tan(I.wedge_edge + 0.15) * 2 * I.load_bias
        # What the skier planned and what the snow does differ. In a holding turn the ski's own curve sets the push, so the lean must follow the push that is felt
        felt_more = self.tilt_y - (y - self.out) / h
        turning = I.plan == "turns" and d * self.ref[0] > 10 * D
        self.adapt += dt * ((k["adapt"] * felt_more if turning else 0.0) - self.adapt / (1.5 if turning else 0.2))
        self.adapt = clip(self.adapt, -0.3, 0.3)
        goal = np.arctan((acc - gty) / self.gn + self.adapt)
        # the wanted lean moves to its goal smoothly: limited tipping rate and tipping acceleration
        wr = k["ref_w"]
        vgoal = clip(wr / 2 * (goal - self.ref[0]), -k["ref_rate"], k["ref_rate"])
        self.racc += (1 - np.exp(-dt / 0.05)) * (clip(2 * wr * (vgoal - self.ref[1]), -k["ref_acc"], k["ref_acc"]) - self.racc)
        racc = self.racc
        self.ref += dt * np.array([self.ref[1] + dt * racc / 2, racc])

        # ---- where the body should be over the feet
        half = max(abs((b.p[1] - b.p[2]) @ side), 0.1) / 2
        self.felt += (self.ref[0] - self.felt) * (1 if not I.late_load else 1 - np.exp(-dt / I.late_load))  # late_load: the weight follows the lean late
        out = 2 * I.load_bias * half  # wanted pressure point, from the middle
        if not I.toe:
            out -= clip(self.felt / (10 * D), -1, 1) * (2 * I.outside - 1) * half
        self.out = out
        cr, sr = np.cos(self.ref[0]), np.sin(self.ref[0])
        Lr = I.length
        yref, ydref = out + Lr * sr, Lr * cr * self.ref[1]

        # ---- trunk: the turning moment about its own centre that keeps it upright
        rh = np.cos(self.ref[0]) * n + np.sin(self.ref[0]) * side
        up = unit((1 - I.upright) * rh + I.upright * Z)
        err = cross(R[0][:, 2], up)  # which way to tip
        face = wrap(psi - self.head(R[0][:, 0]))  # which way to turn so as to face along the skis
        rate = clip((self.gn * np.tan(self.ref[0]) + gty) / speed, -2.5, 2.5) if I.plan == "turns" else 0.0  # turning rate that goes with the wanted lean
        dw = rate * n + (1 - I.upright) * self.ref[1] * -fwd - b.w[0]
        Mr = clip(9.0 * (k["roll_p"] * (err @ fwd) + k["roll_d"] * (dw @ fwd)), -150, 150)  # about fwd: + tips the trunk to the right
        Mp = clip(9.0 * (k["pitch_p"] * (err @ side) + k["pitch_d"] * (dw @ side)), -150, 150)  # about side: + tips it forward
        # Hips only pass turning moment between trunk and skis. While the body is in balance the snow's push runs through its centre and turns nothing, so in a skid
        # nothing would ever bring the trunk round. Two skis can: one pressed ahead and edged a little more, the other pressed behind and edged less, is a couple
        stop = face - clip(face, -40 * D, 40 * D)
        yaw_m = clip(1.6 * (k["turn_p"] * face + k["turn_d"] * (dw @ n)), -k["turn_max"], k["turn_max"]) + clip(60.0 * stop, -40, 40)

        # The snow pushes along a tilted line. If that line misses the trunk's centre, the trunk tips. So: put the pressure point where the line through it gives
        # the wanted moment. What lasts goes to the edges, which tilt the line itself.
        N = self.mass * self.gn
        Fs = b.push  # what the legs pass on; the same as the snow's push but for the light boots
        if Fs @ n > 0.3 * N:
            k1 = 1 - np.exp(-dt / k["feel_tau"])
            self.tilt_y += k1 * (clip(Fs @ side / (Fs @ n), -2, 2) - self.tilt_y)
            self.tilt_x += k1 * (clip(Fs @ fwd / (Fs @ n), -1, 1) - self.tilt_x)
        ask_y = (y - out) / h + Mr / (N * h)  # the tilt that would do with the pressure point in its place
        want = y - h * self.tilt_y + Mr / N
        c = clip(want, -0.94 * half, 0.94 * half)
        # Beyond the reach of the feet the hips must not make it worse: the trunk comes first, so they give up their hold on the feet by what is missing
        spare_m = 0.0 if I.toe else N * clip(want - c, -0.3, 0.3)
        self.ref[0] += dt * k["swing"] * spare_m / N / I.length
        self.give += (1 - np.exp(-dt / 0.02)) * (k["give"] * spare_m / (h * HIP) - self.give)
        if I.toe:  # in a wedge each ski pushes inwards, so moving load across would drive the feet the wrong way: there the two edges alone keep the balance
            c = out
        yl, yr = (b.p[1] - mid) @ side, (b.p[2] - mid) @ side
        share = clip((c - yr) / max(yl - yr, 0.1), 0.03, 0.97)
        self.share += (1 - np.exp(-dt / k["share_tau"])) * (share - self.share)
        # ... and edging brings the body back over its place, by letting the feet run in or out
        ask_y += (k["edge_y"] * (y - yref) + k["edge_yd"] * (yd - ydref)) / self.gn
        dev = clip(ask_y - np.tan(self.ref[0]), -k["edge_max"], k["edge_max"])
        self.slow += (1 - np.exp(-dt / k["edge_slow"])) * (dev - self.slow)
        tilt = np.arctan(np.tan(self.ref[0]) + k["edge_fb"] * self.slow)  # load tilt asked of the edges, + = to the left
        # Planned edge. Both branches use the PLANNED tilt: deciding between sliding and holding on the fast signal makes the edge jump back and forth
        plan, sg = abs(self.ref[0]), np.sign(self.ref[0])
        th = max(plan - np.interp(plan, self.tilt_a, self.tilt_d) + k["slide_eps"], 0.0) * min(1.0, plan / (3 * D))  # gives way at just this tilt, at any speed
        hold = 0.0
        if I.plan == "turns" and not I.radius and d:
            ask = (sg * (self.gn * np.tan(self.ref[0]) + gty) + I.length * cr * max(0.0, -sg * racc)) * self.radius / speed**2  # curvature asked for / that of a flat
            # carving ski; coming out of a turn the feet must curve more tightly than the body
            hold = clip((ask - k["hold_at"]) / 0.4, 0, 1)
            hold = hold * hold * (3 - 2 * hold)
            th = (1 - hold) * th + hold * clip(np.arccos(clip(1 / max(ask, 1.0), 0.3, 1)), plan + 2 * D, plan + 15 * D)
        past = clip(d * chi / (25 * D), 0, 1) if I.plan == "turns" else 0.0  # how far past the fall line
        th = max(th - past * I.edge_loss, 0.0) * (1 - past * I.early_release)
        intent, balance = -sg * th * self.vary[1], -(tilt - self.ref[0]) * (1 + k["hold_fb"] * hold)
        th = intent + balance
        if hold and not past * (I.edge_loss + I.early_release):  # never flatten a holding ski below what holds it: the tail would go
            th = -sg * max(-sg * th, hold * (np.arctan(max(sg * self.tilt_y, 0.0)) + k["spare"] - 0.1))
        edge = np.array([th, th])
        if I.toe:
            edge = np.array([I.wedge_edge, -I.wedge_edge]) - k["wedge_fb"] * clip(tilt, -12 * D, 12 * D)
        elif d:
            inside = 0 if d > 0 else 1
            self.edge_hist.append(intent)
            late = self._ago(self.edge_hist, I.late_edge if I.late_side in (0, d) else 0.0, dt) - intent  # stem: the skier tips the inside leg over late; its balance reactions are in time
            edge[inside] = (edge[inside] + late) * I.inside_edge
        # In a skid only: in a carve the trench gives the skis something to turn the trunk against. The inside ski is always the one pressed ahead; which of the two is edged more decides which way the pair turns the body
        into = 1.0 if I.plan == "turns" else clip((t - 0.4) / 1.0, 0, 1)  # a skidding traverse starts as a glide along the skis
        self.split = 0.0 if I.toe else into * min(1.0, I.pivot / (10 * D)) * 0.12 * clip(self.ref[0] / (12 * D), -1, 1)
        most = min(0.5 * abs(th), 4 * D)  # never so much that a ski changes edge
        couple = clip(k["couple"] * yaw_m * self.split / (0.12**2 * N), -most, most)
        edge = edge + np.array([-couple, couple])
        if I.plan == "turns":  # never tip a ski onto the edge that faces its own slide, or it catches: keep it nearly flat until it has swung through
            for i in range(2):
                slide_i = wrap(self.head(xs[i]) - chi)  # > 0: the ski points left of its travel and slides to its right
                if abs(slide_i) > 3 * D and slide_i * edge[i] > 0:
                    edge[i] = np.sign(edge[i]) * min(abs(edge[i]), k["catch"])
        self.edge += (1 - np.exp(-dt / k["edge_tau"])) * (np.clip(edge, -70 * D, 70 * D) - self.edge)

        # ---- turning the skis
        piv = I.pivot * d * into if I.plan != "turns" else I.pivot * clip(self.ref[0] / (12 * D), -1, 1)
        if I.plan == "turns" and d * self.ref[0] <= 0:
            self.over = t
        if I.entry_pivot and self.over is not None and t - self.over < 1.0:  # from the change of edges on: pivoting on the old edges would only trip the skier
            piv += d * I.entry_pivot * np.sin(np.pi * (t - self.over))
        # The skis point along the way the feet should go: the body's way minus how the body is meant to move over the feet. In a change of lean this turns
        # the feet across under the body. Part of the feet's real direction is mixed in
        plan_way = self.head(flat(b.v[0]) - ydref * side)
        goal_yaw = plan_way + k["yaw_feet"] * wrap(chi - plan_way) + piv
        if not I.toe:  # snow pushes less to the side than the body leans: turn the skis further in, so that the edges meet the snow.
            # Not in a skid: there the edges meet it already and the edge angle alone sets the push
            goal_yaw += max(0.0, 1 - abs(piv) / (10 * D)) * clip(k["steer"] * (clip(ask_y, -1.5, 1.5) - self.tilt_y), -12 * D, 12 * D)
        yaw = np.array([wrap(goal_yaw - e * I.toe - psi) for e in (1, -1)])
        Fy = N * self.tilt_y
        # each ski on its own: a heavily loaded ski whose tail starts to go is caught by moving its pressure point back, sooner than the hips could
        ski_yaw = np.array([self.head(x) for x in xs])
        xyaw = np.zeros(2)
        for i in range(2):
            turnacc = k["yaw_p"] * wrap(goal_yaw - (1 - 2 * i) * I.toe - ski_yaw[i]) + k["yaw_d"] * (rate - b.w[1 + i] @ n)
            load = max(self.share if i == 0 else 1 - self.share, 0.1) * N
            Fy = load * self.tilt_y
            if I.toe:  # in a wedge each ski pushes inwards, whatever the two add up to
                Fy = load * np.tan(I.wedge_edge + 0.12) * (-1 if i == 0 else 1)
            xyaw[i] = clip(k["yaw_m"] * turnacc * Fy / (Fy**2 + 75.0**2), -k["cop_yaw"], k["cop_yaw"])
        if I.toe:  # and one pressed ahead, the other behind, turns the trunk
            self.split = clip(-yaw_m / (N * np.tan(I.wedge_edge + 0.12)), -0.1, 0.1)
        # fore and aft the same law as sideways; the body stands where the pressure stays under the boot
        xref = clip(h * self.tilt_x, -0.15, 0.15)
        self.xref += (1 - np.exp(-dt / 1.0)) * (xref - self.xref)
        cop = clip(x - h * self.tilt_x - Mp / N + past * I.press_ahead, -0.25, 0.25)

        # ---- leg force
        F = (self.mass - 9.0) * self.gn / max(np.cos(self.ref[0]), 0.45)
        # the leg-length spring runs from the pressure point; moving that point must not pump the legs
        length = I.length + np.linalg.norm(r - c * side) - np.linalg.norm(r - out * side)
        lead = -d * I.lead if I.plan == "turns" else 0.0  # left turn: the left foot is inside and ahead
        rel = (yref + clip(self.give, -0.08, 0.08)) * side + self.xref * fwd
        relv = ydref * side + rate * cross(n, rel)
        self.log = dict(chi=chi, psi=psi, y=y, yref=yref, c=c, x=x, xc=self.xref, cop=cop, tilt=tilt, th=th, speed=speed, h=h, ref=self.ref[0], goal=goal, d=d, out=out, share=self.share, hold=hold, T=self.tilt_y, Mr=Mr, Mp=Mp, F=b.push @ n, fb=dev, hip=(b.push @ side), rolld=(b.w[0] @ fwd), rollerr=err @ fwd, yawerr=face, gyaw=wrap(goal_yaw - psi), xyaw=xyaw.sum(), L=np.linalg.norm(r - c * side))
        return Cmd(n=n.copy(), fwd=fwd, F=float(F), share=float(self.share), M=Mr * fwd + Mp * side, yaw_m=float(yaw_m), length=float(length), edge=self.edge.copy(), yaw=yaw,
                   cop=np.clip(cop + xyaw + self.split * np.array([1, -1]), -0.28, 0.28), apart=float(I.stance), ahead=float(-lead), spin=float(rate), rel=rel + relv * dt, relv=relv)
