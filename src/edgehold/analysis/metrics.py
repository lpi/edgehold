"""From boot tilt and turns to the few numbers of SPEC.md section 8, and an honest comparison between runs.

Everything here works on a common 50 Hz host-time grid. Withheld values are Metric(None, False, reason): the reason is written for a skier.
"""
from __future__ import annotations

import math

import numpy as np

from ..report import METRICS, Change, Check, Level, Metric, Turn, number_turns
from .filters import lowpass

DT = 0.02  # s, grid step
SMOOTH_HZ = 3.0  # turns live below 1.5 Hz; chatter must not raise the peaks
FULL = 0.9  # share of a turn that must have data
HALF = 0.45  # the same where one side of the turn is enough: from its middle to a switch
CLOCK_S = 0.15  # the two boots may be this far apart in time; a constant error below it drops out of boot lag and inside-ski slope
SWITCH = 0.6  # a late boot shows within this share of a turn on either side of the switch, fading as cos^2 (chosen on drawn stems, docs/streams/b1-metrics.md)
BUMP = -0.05  # ... around this point, in shares of a turn after both boots together pass the middle: a late boot moves that moment back
NEAR_END = 3  # turns
LINK_S = 0.3  # two turns are linked if the switch out of one is the switch into the next, within this

# Fewest clean turns behind a run value. Below this it is withheld.
MIN_TURNS = dict(turn_duration_s=3, edge_travel_deg=4, speed_mps=3, turn_radius_m=4, rhythm_cv=8, boot_lag_s=6, inside_ski_slope=5, wedge_deg=5, lr_edge_diff_deg=8,
                 edge_build_frac=4, edge_rate_dps=4, skid_class=4, skid_index=4, slip_growth_deg=6, extra_turning_deg=6, vibration_ratio=4, peak_edge_deg=4)
MIN_PER_DIRECTION = 2  # for values that average left and right turns

NO_GYRO = "This sensor has no gyro, so it cannot measure how far your skis tip"
NO_FLAT = "Needs a flat reference today"
ONE_BOOT = "Needs a sensor on both boots"
NO_SPEED = "No speed from the phone for this run"
NO_TILT = "How far your skis tip could not be worked out for this run"
GAP = "Part of the signal is missing here"
NOT_LINKED = "Needs two linked turns in a row"
NO_CLOCK = "The two sensors' clocks could not be matched well enough"
SLIPPED = "A sensor seems to have moved during this run"
SKIDDED = "Not measured well when the skis skid"
OTHER_TURNS = "Not measured well in this kind of turn"
NOT_BUILT = "Not worked out in this version"


WANDER_V, WANDER_S = 1.1, 5.0  # m/s, s: error of a phone's speed and how long it lasts (PMC12349078: median 0.52, quartiles 0.78 apart)
SAG = 8.0  # error of the bend of a track over a run, in units of the stated accuracy of a fix


def no(reason, n=0):
    return Metric(None, False, reason, n)


# ---------------------------------------------------------------- signals on one grid

def on_grid(t, x, segment, grid):
    """Smooth x inside each unbroken stretch and read it on the grid. NaN outside: nothing is bridged."""
    out = np.full(len(grid), np.nan)
    ok = np.isfinite(x) & np.isfinite(t)  # no time where a clock could not be tied
    if ok.sum() < 5:
        return out
    part = np.cumsum(np.r_[0, (np.diff(segment) != 0) | (ok[1:] != ok[:-1])])[ok]
    x, t = x[ok], t[ok]
    dt = np.median(np.diff(t))
    cut = np.flatnonzero((np.diff(part) != 0) | (np.diff(t) > 3 * dt)) + 1
    for a, b in zip(np.r_[0, cut], np.r_[cut, len(t)]):
        if b - a >= 5:
            i, j = np.searchsorted(grid, (t[a] - 1e-9, t[b - 1] + 1e-9))
            out[i:j] = np.interp(grid[i:j], t[a:b], lowpass(x[a:b], 1 / dt, SMOOTH_HZ))
    return out


class Track:
    """Speed and slope from the phone. Bad fixes are dropped, holes over 3 s stay holes."""

    def __init__(self, gnss, baro, t0, t1):
        g = np.asarray(gnss, float).reshape(-1, 9)
        g = g[(g[:, 0] >= t0 - 2) & (g[:, 0] <= t1 + 2)]
        self.g = g = g[np.argsort(g[:, 0], kind="stable")]
        ok = np.isfinite(g[:, 4]) & (g[:, 4] >= 0) & ~(g[:, 8] > 2.0) & ~(g[:, 6] > 25.0)
        self.t, self.v = g[ok, 0], g[ok, 4]
        b = np.asarray(baro, float).reshape(-1, 3)
        self.b = b[(b[:, 0] >= t0 - 2) & (b[:, 0] <= t1 + 2)]
        self.steep = self.slope_deg()
        self.along = 1 / math.cos(math.radians(self.steep or 0.0))  # a phone gives speed over the map; the skis run down the slope

    def speed(self, a, b):
        """Mean speed along the snow over a..b, or None."""
        if len(self.t) < 2:
            return None
        x = np.linspace(a, b, 9)
        i = np.clip(np.searchsorted(self.t, x), 1, len(self.t) - 1)
        if (self.t[i] - self.t[i - 1]).max() > 3.0 or a < self.t[0] - 1 or b > self.t[-1] + 1:
            return None
        return float(np.interp(x, self.t, self.v).mean()) * self.along

    def change(self, a, b):
        """(m/s gained from a to b, its error (1 sigma)) or None. A phone's speed wanders by about 1 m/s within seconds, so over a run of 20 s its trend is worth little: four of nine drawn
        runs at constant speed looked as if the skier braked. Its position wanders by metres within half a minute, and how the ground covered bends over the run says it three times better."""
        v0 = self.speed(a, b)
        if v0 is None or b - a < 8:
            return None
        est, T = [], b - a
        k = (self.t >= a) & (self.t <= b)
        if k.sum() >= 5:
            u = (self.t[k] - a) / T - 0.5
            est.append((float((u @ self.v[k]) / (u @ u)) * self.along, WANDER_V * math.sqrt(12 * max(2 * WANDER_S, 1.0) / T)))
        g = self.g[(self.g[:, 0] >= a) & (self.g[:, 0] <= b) & np.isfinite(self.g[:, 1:3]).all(1) & ~(self.g[:, 6] > 25.0)]
        if len(g) >= 8 and g[-1, 0] - g[0, 0] > 0.8 * T:
            r = 6.371e6 * np.radians(1)
            xy = np.stack([(g[:, 2] - g[0, 2]) * r * math.cos(math.radians(g[0, 1])), (g[:, 1] - g[0, 1]) * r], 1)
            u = (g[:, 0] - a) / T - 0.5
            c = np.linalg.lstsq(np.stack([np.ones(len(u)), u, u * u / 2], 1), xy, rcond=None)[0]
            far = float(np.hypot(*c[1]))  # m covered down the hill, and how much more in the second half
            if far > 30:
                acc = float(np.nanmedian(g[:, 6])) if np.isfinite(g[:, 6]).any() else 5.0
                est.append((float(c[2] @ c[1]) / far**2 * v0, SAG * max(acc, 1.0) / far * v0))
        if not est:
            return None
        w = np.array([1 / e**2 for _, e in est])
        return float(w @ [x for x, _ in est] / w.sum()), float(1 / math.sqrt(w.sum()))

    def slope_deg(self):
        """Mean steepness along the line of descent: drop over distance, after smoothing the turns away (10 s). Slightly under the true fall line on a traverse."""
        g = self.g[np.isfinite(self.g[:, 1:3]).all(1) & ~(self.g[:, 6] > 25.0)]
        if len(g) < 8 or g[-1, 0] - g[0, 0] < 20:
            return None
        t = np.arange(g[0, 0], g[-1, 0], 0.5)
        r = 6.371e6 * np.radians(1)
        xy = np.stack([np.interp(t, g[:, 0], (g[:, 2] - g[0, 2]) * r * math.cos(math.radians(g[0, 1]))), np.interp(t, g[:, 0], (g[:, 1] - g[0, 1]) * r)], 1)
        ok = np.isfinite(g[:, 3])
        if len(self.b) >= 8 and self.b[-1, 0] - self.b[0, 0] > 0.8 * (g[-1, 0] - g[0, 0]):
            z = np.interp(t, self.b[:, 0], -29.27 * 268.0 * np.log(self.b[:, 1] / self.b[0, 1]))  # dry air at -5 C; 10 C of error is 4 % of the slope
        elif ok.sum() >= 8:
            z = np.interp(t, g[ok, 0], g[ok, 3])
        else:
            return None
        k = np.ones(21) / 21  # 10.5 s
        if len(t) < 35:
            return None
        s = np.stack([np.convolve(c, k, "valid") for c in (*xy.T, z)], 1)
        d = np.hypot(*np.diff(s[:, :2], axis=0).T).sum()
        return float(np.degrees(np.arctan2(s[0, 2] - s[-1, 2], d))) if d > 30 else None


# ---------------------------------------------------------------- one turn

def turn_metrics(segs, tilt, heading, grid, track, clock_err_s=0.0, skid=None, no_tilt=NO_GYRO):
    """segs: TurnSeg list of one descent, in order. tilt: {side: deg on the grid}, heading: {side: rad on the grid}, empty without a gyro (no_tilt says why).
    Returns a list of report.Turn with absolute times. A turn that is excluded still shows its own values; run values leave it out."""
    sides = [s for s in ("left", "right") if s in tilt]
    out = []
    for k, s in enumerate(segs):
        sg = 1.0 if s.dir == "right" else -1.0
        i, j = np.searchsorted(grid, (s.t0, s.t1))
        full = {b: j - i >= 5 and np.isfinite(tilt[b][i:j]).mean() >= FULL for b in sides}
        m = dict(turn_duration_s=Metric(float(s.t1 - s.t0)))
        v = track.speed(s.t0, s.t1) if track else None
        m["speed_mps"] = no(NO_SPEED) if v is None else Metric(v)
        why = no_tilt if not sides else None if any(full.values()) else GAP
        if why:
            m.update({n: no(why) for n in TILT | {"turn_radius_m"}})
        else:
            use = [b for b in sides if full[b]]
            turnings = []
            for b in use:
                h = heading[b][i:j]
                h = h[np.isfinite(h)]
                turnings.append(abs(h[-1] - h[0]) if len(h) else 0.0)
            dpsi = float(np.mean(turnings))
            m["turn_radius_m"] = no(NO_SPEED) if v is None else no("This turn is too straight for a radius") if dpsi < 0.25 else Metric(v * (s.t1 - s.t0) / dpsi)
            x = np.mean([tilt[b][i:j] for b in use], 0) * sg
            pk = np.nanmax(x)
            half = np.flatnonzero(x >= pk / 2)
            m["edge_build_frac"] = Metric(float(half[0] / (j - i))) if pk > 5 else no("This turn is too flat")
            m["edge_rate_dps"] = Metric(float(np.nanmax(np.abs(np.gradient(x, DT)))))
            outer = "left" if s.dir == "right" else "right"  # the outside boot
            m["extra_turning_deg"] = extra_turning(tilt[outer], heading[outer], i, j, sg) if full.get(outer) else no(GAP if len(sides) > 1 else ONE_BOOT)
            m["peak_edge_deg"] = Metric(float(np.nanmax(tilt[outer][i:j] * sg))) if full.get(outer) else no(GAP if len(sides) > 1 else ONE_BOOT)
        q = skid[k] if skid is not None else None
        for n, val in (("skid_class", q and q.cls), ("skid_index", q and q.index)):
            m[n] = no(NOT_BUILT if sides else no_tilt) if q is None else no("Not enough evidence to tell") if q.cls == "unknown" else Metric(val)
        g = q.signals.get("slip_growth_outside_deg", np.nan) if q else np.nan
        m["slip_growth_deg"] = Metric(float(g)) if np.isfinite(g) else no("Not enough evidence to tell" if q else NOT_BUILT if sides else no_tilt)
        out.append(Turn(k, float(s.t0), float(s.t1), s.dir, m, s.excluded))
    if sides:
        _travel(out, tilt, grid)
        _pair(out, tilt, grid, clock_err_s)
    return out


def extra_turning(tilt, heading, i, j, sg):
    """In a carve the turn rate is speed / (sidecut cos(edge)), so rate * cos(edge) stays level through a turn, whatever the slope. This is the turning beyond that in the second
    half, in deg, with the level taken from the second quarter of the same turn: mean over the second half of what has added up. A washed tail raises it (b1-skid's definition, #504)."""
    th, u = np.radians(tilt[i:j]), np.arange(j - i) / (j - i)
    w = np.gradient(heading[i:j], DT) * -sg  # a right turn turns clockwise
    early, late = (u > 0.25) & (u < 0.5), u > 0.5
    more = np.cumsum((w - np.nanmedian((w * np.cos(th))[early]) / np.cos(th))[late]) * DT
    v = float(np.degrees(np.mean(more[u[late] < 0.9])))
    return Metric(v) if np.isfinite(v) else no(GAP)


def mark_ends(segs, tilt, grid):
    """The first and last turns of a run, and those beside a hole, are often a run-in or a stop. One of the NEAR_END turns there that tips less than 60 % of the usual, or lasts far longer or
    shorter, is left out as 'entry' or 'exit' together with what lies beyond it. Turns in the middle are never judged by their size. Changes segs."""
    def size(s):
        i, j = np.searchsorted(grid, (s.t0, s.t1))
        v = [np.nanmax(x[i:j]) if s.dir == "right" else -np.nanmin(x[i:j]) for x in tilt.values() if np.isfinite(x[i:j]).any()]
        return float(np.mean(v)) if v else np.nan
    good = [s for s in segs if not s.excluded]
    if len(good) < 6:
        return
    usual = {d: np.median([size(s) for s in good if s.dir == d] or [np.nan]) for d in ("left", "right")}
    time = np.median([s.t1 - s.t0 for s in good])
    odd = {id(s): size(s) < 0.6 * usual[s.dir] or not 0.5 < (s.t1 - s.t0) / time < 1.5 for s in good}
    for order, word in ((segs, "entry"), (segs[::-1], "exit")):
        part = []  # turns since the end of the run or the last hole
        for s in [*order, None]:
            if s is not None and not s.excluded:
                part.append(s)
                continue
            last = max((i for i, q in enumerate(part[:NEAR_END]) if odd[id(q)]), default=-1)
            for q in part[:last + 1]:  # what lies beyond a run-out turn belongs to the stop, however ordinary it looks
                q.excluded = word
            part = []


def linked(a, b):
    return a.dir != b.dir and abs(b.t0 - a.t1) <= LINK_S and not a.excluded and not b.excluded


def _pair(turns, tilt, grid, clock_err_s):
    """What the two boots do differently. Over the run, left minus right tilt is
        c + a |m| + g m + e m' + (lag of the new inside boot) |m'| near each switch,      m = mean of both boots, m' = its rate.
    A crooked strap and a wedge land in c, an inside ski that stays flat in a, unequal gyros in g, a clock error in e. So each can be read without the others."""
    names = ("boot_lag_s", "inside_ski_slope", "wedge_deg")
    why = ONE_BOOT if len(tilt) < 2 else NO_CLOCK if not clock_err_s <= CLOCK_S else ""
    for t in turns:
        t.metrics.update({n: no(why or GAP) for n in names})
    if why:
        return
    m, d = (tilt["left"] + tilt["right"]) / 2, tilt["left"] - tilt["right"]
    rate = np.gradient(m, DT)
    ok = np.isfinite(rate) & np.isfinite(d)
    span, use = {}, np.zeros(len(grid), bool)
    for k in range(1, len(turns)):  # the switch into turn k, from the middle of the turn before to the middle of this one
        p, t = turns[k - 1], turns[k]
        a, b = np.searchsorted(grid, ((p.t0 + p.t1) / 2, (t.t0 + t.t1) / 2))
        if linked(p, t) and b - a >= 10 and ok[a:b].mean() >= FULL:
            use[a:b] = True
            span[k] = slice(a, b)
    use &= ok
    top = {q: [np.nanmax(m[slice(*np.searchsorted(grid, (turns[k].t0, turns[k].t1)))] * (1 if q == "right" else -1)) for k in span if turns[k].dir == q] for q in ("right", "left")}
    if all(top.values()):  # |m| must fold at the middle of the range
        m = m - (np.median(top["right"]) - np.median(top["left"])) / 2
    if len(span) < 2 or np.percentile(np.abs(m[use]), 90) < 5:
        for t in turns:
            t.metrics.update({n: no(NOT_LINKED if len(span) < 2 else "These turns are too flat for this") for n in names})
        return
    A = np.stack([np.ones(len(grid)), np.abs(m), m, rate], 1)
    A[~use], d = 0.0, np.where(use, d, 0.0)
    B = np.zeros(len(grid))  # the bumps do not overlap, so each can be solved for on its own
    for k, q in span.items():
        p, t = turns[k - 1], turns[k]
        y = m[q] * (1 if t.dir == "right" else -1)
        i = np.flatnonzero((y[:-1] < 0) & (y[1:] >= 0))
        middle = grid[q][i[np.argmin(np.abs(grid[q][i] - t.t0))]] if len(i) else t.t0
        u = (grid[q] - middle) / min(p.t1 - p.t0, t.t1 - t.t0) - BUMP
        B[q] = np.where((np.abs(u) < SWITCH) & use[q], np.cos(np.pi / 2 * u / SWITCH) ** 2 * np.abs(rate[q]), 0)
    bb = np.array([B[q] @ B[q] for q in span.values()]) + 1e-9
    bA, bd = np.array([B[q] @ A[q] for q in span.values()]), np.array([B[q] @ d[q] for q in span.values()])
    f = np.linalg.lstsq(A.T @ A - (bA / bb[:, None]).T @ bA, A.T @ d - (bA / bb[:, None]).T @ bd, rcond=None)[0]
    lag = (bd - bA @ f) / bb
    r = d - A[:, 2:] @ f[2:]
    for q, x in zip(span.values(), lag):
        r[q] -= x * B[q]
    lag = dict(zip(span, lag))
    for k, t in enumerate(turns):
        i = np.arange(*np.searchsorted(grid, (t.t0, t.t1)))
        half = len(i) and use[i].mean() >= HALF
        i = i[use[i]]
        if k in span:
            t.metrics["boot_lag_s"] = Metric(float(lag[k]))
        if half:  # this turn's own departure from the run's line
            x = A[i, 1]
            a = f[1] + float((r[i] - A[i, :2] @ f[:2]) @ x / (x @ x))
            t.metrics["inside_ski_slope"] = Metric(float(np.clip((2 - a) / (2 + max(a, -1.5)), -9, 9)))
            t.metrics["wedge_deg"] = Metric(float((r[i] - f[1] * x).mean() / 2))


def _travel(turns, tilt, grid):
    """Half the change from one peak to the opposite one, per boot, averaged over both boots and over the turns before and after. No zero is needed."""
    pk = []
    for t in turns:
        i, j = np.searchsorted(grid, (t.t0, t.t1))
        sg = 1.0 if t.dir == "right" else -1.0
        pk.append({b: float(np.nanmax(x[i:j] * sg)) for b, x in tilt.items() if j - i >= 5 and np.isfinite(x[i:j]).mean() >= FULL})
    for k, t in enumerate(turns):
        if t.metrics["edge_rate_dps"].valid:  # some boot has data
            v = [np.mean([(pk[k][b] + pk[o][b]) / 2 for b in both]) for o in (k - 1, k + 1) if 0 <= o < len(turns) and linked(*sorted((t, turns[o]), key=lambda z: z.t0))
                 and (both := pk[k].keys() & pk[o].keys())]
            t.metrics["edge_travel_deg"] = Metric(float(np.mean(v))) if v else no(NOT_LINKED)
    # Outside boot, right turn minus the left turns beside it. Needs a true zero on both boots; the caller withholds it otherwise.
    for k, t in enumerate(turns):
        outer = {"right": "left", "left": "right"}
        v = [pk[k][outer[t.dir]] - pk[o][outer[turns[o].dir]] for o in (k - 1, k + 1) if 0 <= o < len(turns) and linked(*sorted((t, turns[o]), key=lambda z: z.t0))
             and outer[t.dir] in pk[k] and outer[turns[o].dir] in pk[o]]
        t.metrics["lr_edge_diff_deg"] = Metric(float(np.mean(v)) * (1 if t.dir == "right" else -1)) if v else no(NOT_LINKED if len(tilt) > 1 else ONE_BOOT)


# ---------------------------------------------------------------- one run

def _balanced(x, right):
    """Median of right turns and of left turns, averaged, so that a constant error of opposite sign in the two (clock, gyro gain) drops out. sd is within one direction."""
    r, l = x[right], x[~right]
    return (np.median(r) + np.median(l)) / 2, math.sqrt((((r - r.mean()) ** 2).sum() + ((l - l.mean()) ** 2).sum()) / (len(x) - 2))


def run_metrics(turns):
    """Run values from the turns that are not excluded. A withheld value takes the commonest reason of its turns."""
    good = [t for t in turns if not t.excluded]
    count = number_turns(turns)
    m = dict(turn_count=Metric(count, n=count))
    for name in METRICS:
        if name in ("turn_count", "rhythm_cv"):
            continue
        ms = [(t.metrics[name], t.dir == "right") for t in good if name in t.metrics]
        ok = [(q.value, r) for q, r in ms if q.valid]
        n = len(ok)
        if n < MIN_TURNS[name]:
            why = [q.reason for q, _ in ms if not q.valid]
            why = max(why, key=why.count) if 2 * len(why) > len(ms) else NOT_BUILT if good and not ms else few(n, MIN_TURNS[name])
            m[name] = no(why, n)
            continue
        if name == "skid_class":
            c = [v for v, _ in ok]
            m[name] = Metric(max(sorted(set(c)), key=c.count), n=n)
            continue
        x, right = np.array([v for v, _ in ok], float), np.array([r for _, r in ok])
        if name in ("boot_lag_s", "inside_ski_slope", "wedge_deg"):
            if min(right.sum(), (~right).sum()) < MIN_PER_DIRECTION:
                m[name] = no(f"Needs at least {MIN_PER_DIRECTION} clean turns to each side", n)
                continue
            v, sd = _balanced(x, right)
        elif name == "turn_radius_m":
            v, sd = np.median(x), x.std(ddof=1)
        else:
            v, sd = x.mean(), x.std(ddof=1)
        m[name] = Metric(float(v), n=n, sd=float(sd))
    if m["wedge_deg"].valid and m["boot_lag_s"].valid and m["boot_lag_s"].value > 0.1:
        # A late inside boot is a short wedge at every switch. Over a whole turn it reads as up to 1.5 x lag x travel / turn time (drawn tilt); a wedge that is not clearly more may be nothing else
        stem = 1.5 * m["boot_lag_s"].value * m["edge_travel_deg"].value / m["turn_duration_s"].value if m["edge_travel_deg"].valid and m["turn_duration_s"].valid else np.inf
        if m["wedge_deg"].value < stem + LEVELS["wedge_deg"][0]:
            m["wedge_deg"] = no("Your boots tip at different times, which hides this number", m["wedge_deg"].n)
    d = np.array([t.t1 - t.t0 for t in good])
    m["rhythm_cv"] = Metric(float(d.std(ddof=1) / d.mean()), n=len(d)) if len(d) >= MIN_TURNS["rhythm_cv"] else no(few(len(d), MIN_TURNS["rhythm_cv"]), len(d))
    return m


def by_kind_of_turn(m):
    """In wedge turns the two boots do not do the same thing at all, so a lag or a flat inside ski read there would be a false fault, and edge travel is 10 deg off. This only
    ever withholds: nobody is told that they skied a wedge. m: run metrics with the skid class filled in."""
    c = m.get("skid_class")
    if c is not None and c.valid and c.value == "wedge":
        for name in ("boot_lag_s", "inside_ski_slope", "edge_travel_deg"):
            if m[name].valid:
                m[name] = no(OTHER_TURNS, m[name].n)


def withhold(m, turns, names, why):
    """Take back values of a run and of its turns that turned out not to hold."""
    for q in (m, *(t.metrics for t in turns)):
        for name in names:
            if name in q and q[name].valid:
                q[name] = no(why, q[name].n)


def few(n, need):
    return f"Only {n} clean turn{'' if n == 1 else 's'} in this run; this needs {need}" if n else f"No clean turns in this run; this needs {need}"


# ---------------------------------------------------------------- runs against each other

# Runs are alike when all of these hold. Unknown on either side: that line cannot be checked and is skipped, but turn time always is.
ALIKE = dict(speed_mps=2.0, slope_deg=4.0, turn_duration_s=1.25, turn_radius_m=1.4)  # for a change: differences; the last two are ratios
ALIKE_LEVEL = dict(speed_mps=3.0, slope_deg=6.0, turn_duration_s=1.5, turn_radius_m=2.0)  # for a level: a fault that is there at different speeds is there all the more
TILT = {"edge_travel_deg", "boot_lag_s", "inside_ski_slope", "wedge_deg", "lr_edge_diff_deg", "edge_build_frac", "edge_rate_dps", "peak_edge_deg", "extra_turning_deg"}  # only with the same mounting
ZERO = {"wedge_deg", "lr_edge_diff_deg", "peak_edge_deg", "edge_build_frac", "extra_turning_deg"}  # these also depend on where zero is; the others do not
SHARED = 0.09  # variance between runs of the same skier, as a share of the variance between turns: upper end of 3 to 9 % (docs/background.md)
SHARED_BY = dict(edge_travel_deg=0.2)  # measured on the averaged peaks used here (tests/metrics/spread_real.py)
APART = 6.0  # deg, see lag_limit. With LAG_CAP it takes false stems of skiers A to C from 6 to 2 of 204 quiet days, costs none of 70 edited stems and 3 of 24 drawn ones
RUN_LOG = 0.2  # SD between ordinary runs of one skier of log(rhythm spread), beyond chance. Giant slalom skiers A to C: about 0.3, 0.2, 0.0; chosen on real video-timed leg turns so that few pairs change
RUN_ERROR = dict(boot_lag_s=0.036, inside_ski_slope=0.093)  # SD of the error a whole run shares, which its turns do not show: measured through the band model (docs/streams/b1-metrics.md)
SE = dict(edge_travel_deg=math.sqrt(2), lr_edge_diff_deg=math.sqrt(2), boot_lag_s=1.25, inside_ski_slope=1.25, wedge_deg=1.25)  # neighbours share a peak: sqrt 2. Medians: 1.25
LEVELS = dict(boot_lag_s=(0.06, 1), inside_ski_slope=(0.70, -1), wedge_deg=(5.0, 1))  # limit, side on which it counts
HEALTHY = dict(boot_lag_s=0.0, inside_ski_slope=1.0, wedge_deg=0.0)
LEVEL_RUNS, BASE_RUNS = 3, 5
LAG_SHARE = 0.06  # a boot lag must also exceed this share of the turn time: instructors read 0 to 80 ms in 1.8 s turns, and the same movement done twice as slowly reads twice that
LAG_CAP = 0.18  # s; beyond this a lag counts however slow the turns are


def _val(r, name):
    m = r.metrics.get(name)
    return m.value if m is not None and m.valid else None


def unlike(a, b, name=None, limits=ALIKE):
    """Why two runs should not be compared (list of plain phrases; empty = alike). The quantity being compared never counts against itself."""
    why = []
    if name in TILT and a.mount_id != b.mount_id:
        why.append("the sensors were clipped on again")
    if name in ZERO and a.reference != b.reference:
        why.append("the zero was set in a different way")
    if name == "edge_travel_deg" and (_val(a, "skid_class") == "skidded") != (_val(b, "skid_class") == "skidded"):
        why.append("a different kind of turn")  # travel reads about 9 deg too high in skidded turns
    for k, words in (("speed_mps", "speed"), ("slope_deg", "slope"), ("turn_duration_s", "turn time"), ("turn_radius_m", "turn size")):
        x, y = ((a.slope_deg, b.slope_deg) if k == "slope_deg" else (_val(a, k), _val(b, k)))
        if k == name or x is None or y is None:
            continue
        if (max(x, y) > limits[k] * min(x, y)) if k in ("turn_duration_s", "turn_radius_m") else abs(x - y) > limits[k]:
            why.append(f"different {words}")
    return why


def one_per_descent(now, runs, most):
    """The last reports, at most one from each descent and none from the descent of `now`: three pieces of one descent are not three runs."""
    seen, out = {now.descent} - {""}, []
    for r in reversed(runs):
        if r.descent not in seen and len(out) < most:
            out.append(r)
            seen |= {r.descent} - {""}
    return out[::-1]


def _t975(nu):
    return 1.96 + 2.5 / nu + 2.0 / nu**2  # within 6 % of Student's t from 3 degrees of freedom


def _err(name, m):
    """Variance of a run value from turn-to-turn spread alone, and the part that belongs to the run as a whole."""
    n = max(m.n, 1)  # reports saved before 25 December 2026 may hold a valid skid_index with n = 0
    sd2 = (m.sd or 0.0) ** 2
    within = SE.get(name, 1.0) ** 2 * sd2 / n
    return within, SHARED_BY.get(name, SHARED) * sd2 + RUN_ERROR.get(name, 0.0) ** 2


def _spread_ratio(m, old):
    """A spread is judged by its RATIO to the earlier ones, because its chance error grows with it: the logarithm of a spread over n turns is off by sqrt(1/2n). Judged by the difference,
    an uneven run had to beat its own large error, and half of them did not. Returns the spread that chance allows."""
    var = lambda o: (0.5 + o.value**2) / max(o.n, 1) + RUN_LOG**2
    nu = max(m.n - 1, 1) + sum(max(o.n - 1, 1) for o in old)
    base = float(np.exp(np.mean([math.log(max(o.value, 1e-3)) for o in old])))
    r = math.exp(_t975(nu) * math.sqrt(var(m) + sum(var(o) for o in old) / len(old) ** 2))
    return base * (r - 1) if m.value > base else base * (1 - 1 / r)


def _difference(name, m, old, limit):
    """This value minus the mean of the old ones, and what it must exceed: the smallest meaningful change AND what the turn-to-turn spread allows."""
    if name == "rhythm_cv":
        return m.value - float(np.mean([o.value for o in old])), max(limit, _spread_ratio(m, old))
    w0, s0 = _err(name, m)
    var = w0 + s0 + sum(sum(_err(name, o)) for o in old) / len(old) ** 2
    nu = max(m.n - 1, 1) + sum(max(o.n - 1, 1) for o in old)
    return m.value - float(np.mean([o.value for o in old])), max(limit, _t975(nu) * math.sqrt(var))


def change(name, now, history):
    """One metric of this run against the mean of the skier's last comparable runs."""
    limit, policy = METRICS[name][1:3]
    m = now.metrics.get(name)
    if m is None or not m.valid:
        return Change("unknown", reason=m.reason if m else NOT_BUILT)
    have = [r for r in history if _val(r, name) is not None]
    if not have:
        return Change("unknown", reason="This is the first run to compare with")
    base = one_per_descent(now, [r for r in have if not unlike(now, r, name)], BASE_RUNS)
    if not base:
        return Change("unknown", reason="No similar earlier run: " + next(iter(unlike(now, have[-1], name)), "only this same descent"))
    ids = [r.run_id for r in base]
    if policy == "trend" and len(base) < LEVEL_RUNS - 1:
        return Change("unknown", runs=ids, reason=f"Needs {LEVEL_RUNS} similar runs")
    d, lim = _difference(name, m, [r.metrics[name] for r in base], limit)
    return Change("same" if abs(d) <= lim else "up" if d > 0 else "down", d, lim, ids, "No clear difference" if abs(d) <= lim else "")


PAIR = ("boot_lag_s", "inside_ski_slope", "wedge_deg", "lr_edge_diff_deg")  # what turns round if the sensors sit on the wrong boots
SURE_LAG = 1.5  # times the limit of a stem. Exchanged strong stems are then noticed on 91 % (edited real motion) and 78 % (drawn) of days, and 0 and 6 % of skiers with a flat inside ski are asked for nothing
SWAP = "The two sensors may be swapped. Check left and right"


def lag_limit(runs):
    """The lag that counts as a stem: 60 ms, more in slow turns, and at least so much that the two boots stand APART deg from each other at the switch. The boot tips by about pi x travel / turn
    time there; in slow, flat turns a few degrees of cuff bend read as a quarter of a second."""
    T = [_val(r, "turn_duration_s") or 0.0 for r in runs]
    rate = [math.pi * a / t for r, t in zip(runs, T) if t and (a := _val(r, "edge_travel_deg"))]
    return max(min(max(LEVELS["boot_lag_s"][0], LAG_SHARE * float(np.mean(T))), LAG_CAP), APART / float(np.mean(rate)) if rate else 0.0)


def swapped(now, history):
    """True if the numbers look like the sensors sit on the wrong boots: the new OUTSIDE boot steadily tips later, or the inside ski steadily tips far more than the outside one. Nobody was seen
    to ski like that, while a late or flat inside ski reads exactly so with left and right exchanged. A skier without either fault cannot be told from an exchanged one, and then it hardly
    matters. The accelerometers know no better: docs/streams/b2-metrics.md."""
    use = one_per_descent(now, [r for r in history if r.mount_id == now.mount_id and not unlike(now, r, None, ALIKE_LEVEL)], LEVEL_RUNS - 1) + [now]
    known = any(c.code == "left_right" for r in use[:-1] for c in r.checks)
    lim = lag_limit(use)
    # A flat inside ski by itself can read a lag of up to about -0.2 s, so a negative lag must be clearer than a positive one
    for name, edge, healthy in (("boot_lag_s", -SURE_LAG * lim, 0.0), ("inside_ski_slope", 1 / LEVELS["inside_ski_slope"][0], 1.0)):
        v = [_val(r, name) for r in use]
        if v[-1] is None or name == "inside_ski_slope" and (_val(now, "boot_lag_s") or 0.0) > lim / 2:  # a clear stem holds the inside ski on its edge longer and reads 2 to 3 by itself
            continue
        over = [(x - healthy) / (edge - healthy) for x in v if x is not None]  # 1 = at the limit
        err = math.sqrt(sum(_err(name, now.metrics[name]))) / abs(edge - healthy)
        if over[-1] > 0.5 and (known or len(over) > 1 and np.mean(over) > 1 and min(over) > 0.5) or over[-1] > max(2.0, 3 * err):
            return True
    return False


def level(name, now, history):
    limit, side = LEVELS[name]
    m = now.metrics.get(name)
    if m is None or not m.valid:
        return Level("unknown", limit=limit, reason=m.reason if m else NOT_BUILT)
    use = one_per_descent(now, [r for r in history if _val(r, name) is not None and not unlike(now, r, name, ALIKE_LEVEL)], LEVEL_RUNS - 1) + [now]
    ids = [r.run_id for r in use]
    if len(use) < LEVEL_RUNS:
        return Level("unknown", None, limit, ids, f"Needs {LEVEL_RUNS} similar runs")
    v = float(np.mean([_val(r, name) for r in use]))
    if name == "boot_lag_s":
        limit = lag_limit(use)
    here = side * (m.value - (limit + HEALTHY[name]) / 2) > 0  # nearer to health than to the limit in this run: then the fault is not there "always", whatever the mean of three says
    return Level("present" if here and side * (v - limit) > 0 else "absent", v, limit, ids)


GENTLER = (4.0, 15.0)  # deg: how much less steep an earlier run must be to serve as the skier's own reference
STEEPER = ("skid_index", "slip_growth_deg", "extra_turning_deg", "edge_travel_deg", "inside_ski_slope", "boot_lag_s", "rhythm_cv", "edge_build_frac")


def steeper(name, now, history):
    """This run against the same skier on gentler ground. Slope changes speed and turn size by itself, so when those moved too the reason says that the cause is open."""
    m = now.metrics.get(name)
    if m is None or not m.valid:
        return Change("unknown", reason=m.reason if m else NOT_BUILT)
    if now.slope_deg is None:
        return Change("unknown", reason="Slope unknown for this run")
    base = one_per_descent(now, [r for r in history if _val(r, name) is not None and r.slope_deg is not None and GENTLER[0] <= now.slope_deg - r.slope_deg <= GENTLER[1]
            and not (name in TILT and r.mount_id != now.mount_id or name in ZERO and r.reference != now.reference)], BASE_RUNS)
    if not base:
        return Change("unknown", reason="No earlier run on gentler ground")
    if name == "edge_travel_deg":
        base = [r for r in base if "a different kind of turn" not in unlike(now, r, name)]
        if not base:
            return Change("unknown", reason="A different kind of turn, where edge travel does not compare")
    d, lim = _difference(name, m, [r.metrics[name] for r in base], METRICS[name][1] or 0.0)
    also = {w[len("different "):] for r in base for w in unlike(now, r, name)} & {"speed", "turn time", "turn size"}
    why = f"Your {' and '.join(sorted(also))} changed too, so the slope may not be the cause" if also else ""
    if not also and any(_val(r, "speed_mps") is None for r in (now, *base)):
        why = "Your speed is not known, so it may be the cause"
    return Change("same" if abs(d) <= lim else "up" if d > 0 else "down", d, lim, [r.run_id for r in base], why)


def against(now, history):
    """Fill now.changes, now.levels and now.steeper from the skier's earlier runs, oldest first, and look whether left and right are exchanged."""
    if not any(c.code == "left_right" for c in now.checks) and swapped(now, history):
        now.checks = [*now.checks, Check("left_right", text=SWAP)]
        withhold(now.metrics, now.turns, PAIR, SWAP)
    now.steeper = {n: steeper(n, now, history) for n in STEEPER}
    now.changes = {n: change(n, now, history) for n, (_, lim, policy, _) in METRICS.items() if lim is not None and policy != "research"}
    now.levels = {n: level(n, now, history) for n in LEVELS}
    return now
