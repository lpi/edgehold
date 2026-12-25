"""From boot tilt and turns to the few numbers of SPEC.md section 8, and an honest comparison between runs.

Everything here works on a common 50 Hz host-time grid. Withheld values are Metric(None, False, reason): the reason is written for a skier.
"""
from __future__ import annotations

import math

import numpy as np

from ..report import METRICS, Change, Level, Metric, Turn
from .filters import lowpass

DT = 0.02  # s, grid step
SMOOTH_HZ = 3.0  # turns live below 1.5 Hz; chatter must not raise the peaks
FULL = 0.9  # share of a turn that must have data
CLOCK_S = 0.15  # the two boots may be this far apart in time; a constant error below it drops out of boot lag and inside-ski slope
SWITCH = 0.6  # a late boot shows within this share of a turn on either side of the switch, fading as cos^2 (chosen on drawn stems, docs/streams/b1-metrics.md)
BUMP = -0.05  # ... around this point, in shares of a turn after both boots together pass the middle: a late boot moves that moment back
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
NOT_BUILT = "Not worked out in this version"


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
    """The first and last turns of a run, and those beside a hole, are often a run-in or a stop. Such a turn that tips less than 60 % of the usual, or lasts far longer
    or shorter, is left out as 'entry' or 'exit'. Turns in the middle are never judged by their size. Changes segs."""
    def size(s):
        i, j = np.searchsorted(grid, (s.t0, s.t1))
        v = [np.nanmax(x[i:j]) if s.dir == "right" else -np.nanmin(x[i:j]) for x in tilt.values() if np.isfinite(x[i:j]).any()]
        return float(np.mean(v)) if v else np.nan
    good = [s for s in segs if not s.excluded]
    if len(good) < 6:
        return
    usual = {d: np.median([size(s) for s in good if s.dir == d] or [np.nan]) for d in ("left", "right")}
    time = np.median([s.t1 - s.t0 for s in good])
    odd = {id(s): size(s) < 0.6 * usual[s.dir] or not 0.5 < (s.t1 - s.t0) / time < 1.7 for s in good}
    for order, word in ((segs, "entry"), (segs[::-1], "exit")):
        edge = True
        for s in order:
            if s.excluded:
                edge = True
            elif edge and odd[id(s)]:
                s.excluded = word
            else:
                edge = False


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
        whole = len(i) and use[i].mean() >= FULL
        i = i[ok[i]]
        if k in span:
            t.metrics["boot_lag_s"] = Metric(float(lag[k]))
        if whole:  # this turn's own departure from the run's line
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
    m = dict(turn_count=Metric(len([t for t in turns if t.excluded not in ("entry", "exit", "low_confidence")]), n=len(turns)))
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
    if m["wedge_deg"].valid and m["boot_lag_s"].valid and m["boot_lag_s"].value > 0.1:  # a late inside boot is a short wedge at every switch: the two cannot be told apart then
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
                m[name] = no("Not measured well in this kind of turn", m[name].n)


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
RUN_ERROR = dict(boot_lag_s=0.036, inside_ski_slope=0.093)  # SD of the error a whole run shares, which its turns do not show: measured through the band model (docs/streams/b1-metrics.md)
SE = dict(edge_travel_deg=math.sqrt(2), lr_edge_diff_deg=math.sqrt(2), boot_lag_s=1.25, inside_ski_slope=1.25, wedge_deg=1.25)  # neighbours share a peak: sqrt 2. Medians: 1.25
LEVELS = dict(boot_lag_s=(0.06, 1), inside_ski_slope=(0.70, -1), wedge_deg=(5.0, 1))  # limit, side on which it counts
LEVEL_RUNS, BASE_RUNS = 3, 5
LAG_SHARE = 0.05  # a boot lag must also exceed this share of the turn time: instructors read 0 to 80 ms in 1.8 s turns, and the same movement done twice as slowly reads twice that
LAG_CAP = 0.15  # s; beyond this a lag counts however slow the turns are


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


def _t975(nu):
    return 1.96 + 2.5 / nu + 2.0 / nu**2  # within 6 % of Student's t from 3 degrees of freedom


def _err(name, m):
    """Variance of a run value from turn-to-turn spread alone, and the part that belongs to the run as a whole."""
    n = max(m.n, 1)  # reports saved before 25 December 2026 may hold a valid skid_index with n = 0
    if name == "rhythm_cv":
        within, sd2 = m.value**2 * (0.5 + m.value**2) / n, m.value**2 / 2
    else:
        sd2 = (m.sd or 0.0) ** 2
        within = SE.get(name, 1.0) ** 2 * sd2 / n
    return within, SHARED_BY.get(name, SHARED) * sd2 + RUN_ERROR.get(name, 0.0) ** 2


def _difference(name, m, old, limit):
    """This value minus the mean of the old ones, and what it must exceed: the smallest meaningful change AND what the turn-to-turn spread allows."""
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
    base = [r for r in have if not unlike(now, r, name)][-BASE_RUNS:]
    if not base:
        return Change("unknown", reason="No similar earlier run: " + unlike(now, have[-1], name)[0])
    ids = [r.run_id for r in base]
    if policy == "trend" and len(base) < LEVEL_RUNS - 1:
        return Change("unknown", runs=ids, reason=f"Needs {LEVEL_RUNS} similar runs")
    d, lim = _difference(name, m, [r.metrics[name] for r in base], limit)
    return Change("same" if abs(d) <= lim else "up" if d > 0 else "down", d, lim, ids, "No clear difference" if abs(d) <= lim else "")


def level(name, now, history):
    limit, side = LEVELS[name]
    m = now.metrics.get(name)
    if m is None or not m.valid:
        return Level("unknown", limit=limit, reason=m.reason if m else NOT_BUILT)
    use = [r for r in history if _val(r, name) is not None and not unlike(now, r, name, ALIKE_LEVEL)][-(LEVEL_RUNS - 1):] + [now]
    ids = [r.run_id for r in use]
    if len(use) < LEVEL_RUNS:
        return Level("unknown", None, limit, ids, f"Needs {LEVEL_RUNS} similar runs")
    v = float(np.mean([_val(r, name) for r in use]))
    if name == "boot_lag_s":
        limit = min(max(limit, LAG_SHARE * float(np.mean([_val(r, "turn_duration_s") or 0.0 for r in use]))), LAG_CAP)
    return Level("present" if side * (v - limit) > 0 else "absent", v, limit, ids)


GENTLER = (4.0, 15.0)  # deg: how much less steep an earlier run must be to serve as the skier's own reference
STEEPER = ("skid_index", "slip_growth_deg", "extra_turning_deg", "edge_travel_deg", "inside_ski_slope", "boot_lag_s", "rhythm_cv", "edge_build_frac")


def steeper(name, now, history):
    """This run against the same skier on gentler ground. Slope changes speed and turn size by itself, so when those moved too the reason says that the cause is open."""
    m = now.metrics.get(name)
    if m is None or not m.valid:
        return Change("unknown", reason=m.reason if m else NOT_BUILT)
    if now.slope_deg is None:
        return Change("unknown", reason="Slope unknown for this run")
    base = [r for r in history if _val(r, name) is not None and r.slope_deg is not None and GENTLER[0] <= now.slope_deg - r.slope_deg <= GENTLER[1]
            and not (name in TILT and r.mount_id != now.mount_id or name in ZERO and r.reference != now.reference)][-BASE_RUNS:]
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
    """Fill now.changes, now.levels and now.steeper from the skier's earlier runs, oldest first."""
    now.steeper = {n: steeper(n, now, history) for n in STEEPER}
    now.changes = {n: change(n, now, history) for n, (_, lim, policy, _) in METRICS.items() if lim is not None and policy != "research"}
    now.levels = {n: level(n, now, history) for n in LEVELS}
    return now
