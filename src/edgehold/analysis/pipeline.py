"""Recording in, one RunReport per descent out. `python -m edgehold analyse FILE.skr --out DIR`.

Order: align -> attitude -> turns -> skid -> metrics -> comparison with earlier runs (SPEC.md section 8). numpy and the standard library only.
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import struct
import sys
import traceback
from dataclasses import replace

import numpy as np

from ..recording import read_skr
from ..report import METRICS, Check, RunReport, Trace, run_report, to_json
from . import align, attitude, skid, turns
from . import metrics as M

MIN_TURNS_RUN = 4  # fewer turns than this are not a run
SHORTEST = 6.0  # s of recording; nothing shorter holds four turns
TRACE_HZ = 10
SAME_DAY = 4 * 3600.0  # s: a longer pause is never a wait
ZERO_ERR = dict(wedge_deg=5.0, lr_edge_diff_deg=8.0)  # a flat reference worse than this cannot support the number


def _coverage(boots, host, t0, t1):
    """Share of expected samples present, and the gaps [t0, t1, side] from the start of the run."""
    share, gaps = [], []
    for side, s in boots.items():
        h = host[side]
        k = np.flatnonzero((h >= t0) & (h <= t1))
        if len(k) < 3:
            share.append(0.0)
            gaps.append([0.0, float(t1 - t0), side])
            continue
        dt = float(np.median(np.diff(s.t[k])))
        share.append(min(1.0, len(k) * dt / (t1 - t0)))
        x = np.r_[t0 - dt, h[k], t1 + dt]
        cut = np.r_[h[k[0]] - t0 > 1.0, np.diff(s.segment[k]) != 0, t1 - h[k[-1]] > 1.0]
        gaps += [[float(max(x[i] - t0, 0)), float(min(x[i + 1], t1) - t0), side] for i in np.flatnonzero(cut)]
    return (float(np.mean(share)) if share else 0.0), sorted(gaps)


def _bridged(boots, host, t0, t1):
    out = []
    for side, s in boots.items():
        k = align.holes(s)
        a, b = host[side][k], host[side][k + 1]
        out += [[float(x - t0), float(y - t0), side, round(float(align.carry_error_deg(y - x)), 1)] for x, y in zip(a, b) if x >= t0 and y <= t1]
    return sorted(out)


def _utc(rec, t):
    """The host clock is Unix time on a phone. Test files start near 0; then created_utc is taken as time 0."""
    try:
        base = datetime.datetime.fromtimestamp(0, datetime.timezone.utc) if t > 1e9 else datetime.datetime.fromisoformat(rec.head["created_utc"].replace("Z", "+00:00"))
        return (base + datetime.timedelta(seconds=t)).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (KeyError, ValueError, OverflowError, AttributeError):
        return ""


# ---------------------------------------------------------------- how the sensors sit

def _mount_id(rec, t, history=()):
    """SESSION/how often the skier said "I clipped a sensor on again", and +k if a sensor was found moved k times without a word."""
    base = f"{rec.head.get('session') or 'day'}/{sum(e['type'] == 'mount_changed' and e['t_host_ns'] * 1e-9 <= t for e in rec.events)}"
    return next((r.mount_id for r in reversed(history) if r.mount_id.split("+")[0] == base), base)


def _flat_mount(mount_id, history):
    """A flat reference holds until a sensor is clipped on again. The middle-of-the-range zero is not carried over: each recording may still find a flat one."""
    for r in reversed(history):
        if r.mount_id == mount_id and r.mount and all(m.get("reference") == "flat" for m in r.mount.values()):
            return r.mount
    return None


def _best_mount(mount_id, history):
    """The surest mounting learned today, whatever its zero: per boot the one with the smallest stated error of the long axis."""
    out = {}
    for r in history:
        for side, m in (r.mount if r.mount_id == mount_id else {}).items():
            err = m.get("axis_err_deg")
            if err is not None and np.isfinite(err) and err < out.get(side, m)["axis_err_deg"] + 1e-9:
                out[side] = m
    return {side: dict(m, reference="boot") for side, m in out.items()}


ZERO_FLOOR, AXIS_FLOOR = 3.0, 8.0  # deg: smaller shifts than this are never called a moved sensor


def _moved(att):
    """Which boots no longer sit as the carried mounting says: list of sides, [""] if one of the two moved and it cannot be told which.

    The long axis can be judged boot by boot. The middle of the range cannot: a steady wedge moves it too, by the same amount on both boots in opposite directions, and that is what the flat
    reference is for. A sensor clipped on again moves one boot. So the part that both boots share, half the sum, must stay within its error."""
    out = []
    for side, a in att.items():
        q = a.quality
        shift, err = q.get("axis_shift_deg", np.nan), q.get("axis_shift_err_deg", np.nan)
        if q.get("moved") or shift > max(AXIS_FLOOR, err if np.isfinite(err) else 0.0):
            out.append(side)
    z = {side: a.quality.get("zero_shift_deg", np.nan) for side, a in att.items() if a.quality.get("mount")}
    if out or not z or not np.isfinite(list(z.values())).all():
        return out
    err = float(np.sqrt(sum(np.nan_to_num(att[side].quality.get("zero_shift_err_deg", 0.0)) ** 2 for side in z))) / len(z)
    if abs(sum(z.values())) / len(z) <= max(ZERO_FLOOR, err):
        return []
    big = max(z, key=lambda k: abs(z[k]))
    return [big] if all(abs(z[k]) < abs(z[big]) / 2 for k in z if k != big) else [""]


def _again(sides):
    return f"The {sides[0]} sensor" if len(sides) == 1 and sides[0] else "A sensor" if sides == [""] else "Both sensors"


def _count(n, one, many=None):
    return f"{n} {one if n == 1 else many or one + 's'}"


WHY_OUT = dict(gap="with missing signal", rough="on rough snow", slow="too slow")


# ---------------------------------------------------------------- the run

def analyse(recording, history=(), mount=None):
    """List of RunReport, one per descent, oldest first; empty if no skiing was found. history: earlier RunReports, oldest first.
    mount: what attitude.learn_mount() returned for this mounting, or None. Every new run is also compared with the ones before it in the same recording."""
    boots = {s.side: s for s in align.boots(recording) if s.side != "none"}
    if not boots or max(s.t[-1] - s.t[0] for s in boots.values()) < SHORTEST:
        return []
    clocks = align.align(recording)
    host, err = {}, {}
    for side, s in boots.items():
        host[side], e = align.to_host(clocks, s)
        good = e <= M.CLOCK_S  # a stretch whose clock is worse than this is left out of everything that needs both boots, see _one
        err[side] = float(e[good].max()) if good.mean() > 0.5 else np.inf
    if not any(np.isfinite(h).any() for h in host.values()):
        return []
    start = min(float(h[np.isfinite(h)][0]) for h in host.values() if np.isfinite(h).any())
    first = _mount_id(recording, start, history)
    carried, checks, att = mount or _flat_mount(first, history), [], {}
    whole = align.carry(recording)
    if any(s.gyro is not None for s in boots.values()):
        att = attitude.attitude(whole, clocks, mount=carried)
        moved = _moved(att) if carried else []
        if moved:  # the old zero does not hold any more. Work out this recording by itself and ask the skier
            att = attitude.attitude(whole, clocks)
            base, _, k = first.partition("+")
            first = f"{base}+{int(k or 0) + 1}"
            carried = None
            checks = [Check("moved", moved[0] if len(moved) == 1 else "", None, f"{_again(moved)} sits differently than before. Was it clipped on again?")]
        best = _best_mount(first, history) if not carried and any(a.reference == "none" for a in att.values()) else None
        if best:  # this run alone does not show how the sensors sit, an earlier one of the day did
            again = attitude.attitude(whole, clocks, mount=best)
            if not _moved(again) and sum(a.reference != "none" for a in again.values()) > sum(a.reference != "none" for a in att.values()):
                att = again
    segs = turns.find_turns(whole, clocks, att or None)
    out, hist = [], list(history)
    for a, b in turns.find_descents(recording, clocks, segs):
        mine = [s for s in segs if a - 0.5 <= s.t0 and s.t1 <= b + 0.5]
        if len([s for s in mine if not s.excluded]) >= MIN_TURNS_RUN:
            t0, t1 = min(a, mine[0].t0), max(b, mine[-1].t1)
            r = _one(recording, boots, host, clocks, max(err.values()), _placed(att, whole, clocks) if max(err.values()) < np.inf else att, mine, t0, t1, len(hist))
            here = _mount_id(recording, t0, hist)
            if here.split("+")[0] == first.split("+")[0]:
                here = first
                r.checks += checks
            r.mount_id = here
            _descent(recording, r, t0, t1, hist)
            hist.append(M.against(r, hist))
            out.append(r)
    return out


def _slipped(slips, t0):
    """slips: [(boot, host s)]. Both boots at the same moment means that one of them moved and nobody can tell which."""
    if len(slips) == 2 and abs(slips[0][1] - slips[1][1]) < 1.0:
        slips = [("", slips[0][1])]
    return [Check("slipped", b, float(max(t - t0, 0)), f"{f'The {b}' if b else 'A'} sensor seems to have moved during this run. Check that it sits firmly") for b, t in slips]


def _placed(att, rec, clocks):
    """Attitudes without the stretches where a boot's clock is so unsure that its tilt could belong to another turn."""
    out = {}
    for s in align.boots(rec):
        if s.side in att:
            bad = align.to_host(clocks, s)[1] > M.CLOCK_S
            a = att[s.side]
            out[s.side] = replace(a, t=np.where(bad, np.nan, a.t)) if bad.any() else a
    return out


def _descent(rec, r, t0, t1, history):
    """Height at both ends, and the name of the descent: that of the report before, if nothing but a wait lies between them."""
    h = [turns.height_at(rec, t) for t in (t0, t1)]
    r.height = [] if None in h else h
    r.descent = r.run_id
    if history and history[-1].t0_utc and r.t0_utc:
        last = history[-1]
        sec = lambda x: datetime.datetime.fromisoformat(x.replace("Z", "+00:00")).timestamp()
        pause = sec(r.t0_utc) - sec(last.t0_utc) - last.duration_s
        climb = r.height[0] - last.height[1] if r.height and last.height else None
        if -2 < pause < SAME_DAY and turns.same_descent(climb, pause):
            r.descent = last.descent or last.run_id


def _one(rec, boots, host, clocks, err, att, segs, t0, t1, number):
    grid = np.arange(t0, t1, M.DT)
    slips = [(b, a.quality["slip_t"]) for b, a in att.items() if a.quality.get("slip_t") is not None and a.quality["slip_t"] < t1]
    att = {b: a for b, a in att.items() if a.reference != "none"}
    tilt = {b: M.on_grid(a.t, np.degrees(a.tilt), a.segment, grid) for b, a in att.items()}
    heading = {b: M.on_grid(a.t, a.heading, a.segment, grid) for b, a in att.items()}
    track = M.Track(rec.gnss, rec.baro, t0, t1)
    M.mark_ends(segs, tilt, grid)
    try:
        slip = skid.skid(rec, clocks, att, segs) if att else None
    except Exception as e:  # research only: it may never cost the skier the rest of the report
        slip = None
        print(f"skid part skipped: {type(e).__name__}: {e}", file=sys.stderr)
    gyro = any(s.gyro is not None for s in boots.values())
    found = M.turn_metrics(segs, tilt, heading, grid, track, err, slip, M.NO_TILT if gyro else M.NO_GYRO)
    ref = "none" if not att else "flat" if all(a.reference == "flat" for a in att.values()) else "boot"
    # Zero errors are 95 % figures per boot. A wedge is half the difference between the boots, so it is off by the larger one at most. The left/right number holds the zero of one
    # boot plus that of the other, and a flat place that slopes sideways moves both the same way: there they add.
    each = [a.quality.get("zero_err_deg", np.inf) for a in att.values()] or [np.inf]
    zero = dict(wedge_deg=max(each), lr_edge_diff_deg=sum(each))
    for name, worst in ZERO_ERR.items():
        why = M.NO_GYRO if not gyro else M.ONE_BOOT if len(boots) < 2 else M.NO_FLAT if ref != "flat" else "Today's flat reference is not exact enough for this" if not zero[name] <= worst else ""
        for t in found if why else ():
            t.metrics[name] = M.no(why)
    for name in {n for a in att.values() for n in a.quality.get("withheld", ())} & M.TILT:
        for t in found:
            if t.metrics[name].valid:
                t.metrics[name] = M.no(M.NO_TILT)
    if len(boots) > 1 and len(tilt) == 1:
        lost = f"How far the {({'left', 'right'} - set(tilt)).pop()} ski tips could not be worked out for this run"
        for q in (q for t in found for q in t.metrics.values() if q.reason == M.ONE_BOOT):
            q.reason = lost
    run = M.run_metrics(found)
    if slip and any(not t.excluded for t in found):
        whole = skid.run_level([q for q, t in zip(slip, found) if not t.excluded])
        for name, v in (("skid_class", whole.cls), ("skid_index", whole.index)):
            m, q = run[name], whole.signals
            if whole.cls == "unknown":
                run[name] = M.no(whole.reason or "Not enough evidence to tell")
            elif m.valid:
                run[name] = M.Metric(v, n=m.n, sd=m.sd)
            else:  # too few single turns were clear by themselves; the whole run is, and it rests on the turns that run_level used
                run[name] = M.Metric(v, n=q["turns"], sd=q["index_sd"] if name == "skid_index" else None)
    M.by_kind_of_turn(run)
    clean = [t for t in found if not t.excluded]
    faster = track.change(clean[0].t0, clean[-1].t1) if clean else None
    for t in found:
        t.t0, t.t1 = t.t0 - t0, t.t1 - t0
    share, gaps = _coverage(boots, host, t0, t1)
    step = round(1 / TRACE_HZ / M.DT)
    traces = []
    for b, x in tilt.items():
        at, x = grid[::step] - t0, x[::step].copy()
        for p, q, side in gaps:  # also those that were bridged: the screen shows what was measured
            if side == b:
                x[(at > p) & (at < q)] = np.nan
        traces.append(Trace(b, np.round(at, 2).tolist(), [None if not np.isfinite(v) else round(float(v), 1) for v in x]))
    notes = [_count(run["turn_count"].value, "turn")]
    left_out = [t.excluded for t in found if t.excluded and t.number]
    if left_out:
        notes.append("Not used for the other numbers: " + ", ".join(f"{left_out.count(w)} {WHY_OUT.get(w, w)}" for w in dict.fromkeys(left_out)))
    if gaps:
        notes.append(f"{_count(len(gaps), 'gap')} in the signal, {sum(g[1] - g[0] for g in gaps):.1f} s in all. Only holes of up to {align.CARRY:.1f} s are bridged")
    if len(boots) < 2:
        notes.append(f"Only the {next(iter(boots))} boot was recorded")
    if not gyro:
        notes.append("No gyro in this sensor: turn count, turn time, rhythm and speed only, and they are right only for brisk linked turns")
    if rec.bad_bytes:
        notes.append("Part of the file was damaged and was skipped")
    if slips:
        M.withhold(run, found, M.TILT, M.SLIPPED)
    return RunReport(f"{rec.head.get('session') or 'run'}-{number + 1}", _utc(rec, t0), float(t1 - t0), share, ref, gyro, run, found, traces, gaps, notes, "", track.steep,
                     bridged=_bridged(boots, host, t0, t1), speed_change=[] if faster is None else list(faster), mount={} if slips else {b: a.quality["mount"] for b, a in att.items() if a.quality.get("mount")},
                     checks=_slipped(slips, t0))


def explain(rec):
    """Why analyse() found no run, in one sentence for the skier. Never blames."""
    if not rec.streams or not any(len(s.t) for s in rec.streams):
        return "This file has no sensor data in it."
    boots = {s.side: s for s in align.boots(rec) if s.side != "none"}
    if not boots:
        return "This recording has no sensor marked as left or right, so there is nothing to analyse."
    d = max(s.t[-1] - s.t[0] for s in boots.values())
    if d < 15:
        return f"This recording is only {d:.0f} seconds long. A run needs at least a few linked turns."
    holes = max(len(s.segments()) - 1 for s in boots.values())
    if holes > d / 5:
        return f"The signal has {holes} gaps, too many to find enough whole turns. Try with the phone closer to the sensors."
    return "No linked turns were found in this recording."


def analyse_bytes(data, history=(), mount=None):
    """For the phone and the command line: (reports, message). Never raises on a broken, empty or tiny file; message is empty when there are reports."""
    try:
        rec = read_skr(data)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error) as e:
        return [], "This file is empty." if isinstance(data, (bytes, bytearray)) and not len(data) else f"This file cannot be read as a ski recording ({e})."
    try:
        out = analyse(rec, history, mount)
    except Exception as e:  # a fault of ours; the skier gets a sentence and the developer the type
        traceback.print_exc()
        return [], f"This recording could not be analysed. Please keep the file, it helps to find the fault ({type(e).__name__})."
    return out, "" if out else explain(rec)


def load_history(folder):
    """Earlier reports in a folder, oldest first. Files that are something else are ignored."""
    out = []
    for p in sorted(pathlib.Path(folder).glob("*.json")) if folder else ():
        try:
            out.append(run_report(p.read_text()))
        except (ValueError, KeyError, TypeError):
            pass
    return sorted(out, key=lambda r: r.t0_utc)


def text(r, research=False):
    """A short plain summary for the terminal. research: also the numbers that no skier is shown."""
    m = r.metrics
    f = lambda n, d=1: "withheld: " + m[n].reason if not m[n].valid else f"{m[n].value:.{d}f}" + (f" (turn to turn {m[n].sd:.{d}f}, {m[n].n} turns)" if m[n].sd is not None else "")
    rows = [("turns", "turn_count", 0), ("turn time, s", "turn_duration_s", 2), ("rhythm spread", "rhythm_cv", 2), ("edge travel, deg", "edge_travel_deg", 1), ("speed, m/s", "speed_mps", 1), ("turn radius, m", "turn_radius_m", 1),
            ("boot lag, s", "boot_lag_s", 3), ("inside ski", "inside_ski_slope", 2), ("wedge, deg", "wedge_deg", 1), ("left/right edge, deg", "lr_edge_diff_deg", 1)]
    may = lambda n: research or METRICS[n][2] != "research"
    if research:
        rows += [(n, n, 2) for n, q in METRICS.items() if q[2] == "research" and n in m and not isinstance(m[n].value, str)]
    s = [f"{r.run_id}  {r.t0_utc}  {r.duration_s:.0f} s, {100 * r.received:.1f} % of samples, zero: {r.reference}" + ("" if r.slope_deg is None else f", slope {r.slope_deg:.0f} deg")]
    s += [f"  {a:22s} {f(n, d)}" for a, n, d in rows]
    s += [f"  changed: {n} {c.state} by {abs(c.delta):.2g} against {len(c.runs)} earlier" for n, c in r.changes.items() if c.state in ("up", "down") and may(n)]
    s += [f"  than on gentler ground: {n} {c.state} by {abs(c.delta):.2g}. {c.reason}" for n, c in r.steeper.items() if c.state in ("up", "down") and may(n)]
    s += [f"  in every run: {n} {v.value:.2g}" for n, v in r.levels.items() if v.state == "present"]
    return "\n".join(s + [f"  {c.text}" for c in r.checks] + [f"  {x}" for x in r.notes])


def main(argv):
    p = argparse.ArgumentParser(prog="edgehold analyse", description="Turn recordings into run reports (JSON, one per descent).")
    p.add_argument("files", nargs="+", metavar="FILE.skr", help="recordings, oldest first")
    p.add_argument("--out", default="out/reports", help="folder for the reports")
    p.add_argument("--history", help="folder with earlier reports to compare with")
    p.add_argument("--research", action="store_true", help="also print the numbers that are not ready to be shown to a skier")
    a = p.parse_args(argv)
    hist, bad = load_history(a.history), 0
    out = pathlib.Path(a.out)
    for f in a.files:
        try:
            data = pathlib.Path(f).read_bytes()
        except OSError as e:
            print(f"{f}: cannot be opened ({e.strerror})", file=sys.stderr)
            bad += 1
            continue
        reports, message = analyse_bytes(data, hist)
        if message:
            print(f"{f}: {message}", file=sys.stderr)
            bad += 1
        for r in reports:
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{r.run_id}.json").write_text(to_json(r, indent=1))
            print(text(r, a.research))
        hist += reports
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
