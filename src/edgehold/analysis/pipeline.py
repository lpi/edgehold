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

import numpy as np

from ..recording import read_skr
from ..report import RunReport, Trace, run_report, to_json
from . import align, attitude, skid, turns
from . import metrics as M

MIN_TURNS_RUN = 4  # fewer turns than this are not a run
SHORTEST = 6.0  # s of recording; nothing shorter holds four turns
TRACE_HZ = 10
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


def _utc(rec, t):
    """The host clock is Unix time on a phone. Test files start near 0; then created_utc is taken as time 0."""
    try:
        base = datetime.datetime.fromtimestamp(0, datetime.timezone.utc) if t > 1e9 else datetime.datetime.fromisoformat(rec.head["created_utc"].replace("Z", "+00:00"))
        return (base + datetime.timedelta(seconds=t)).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (KeyError, ValueError, OverflowError, AttributeError):
        return ""


def _mount_id(rec, t):
    return f"{rec.head.get('session') or 'day'}/{sum(e['type'] == 'mount_changed' and e['t_host_ns'] * 1e-9 <= t for e in rec.events)}"


def _flat_mount(rec, history):
    """A flat reference holds until the sensor is clipped on again. The middle-of-the-range zero is not carried over: each recording may still find a flat one."""
    for r in reversed(history):
        if r.mount_id == _mount_id(rec, -np.inf) and r.mount and all(m.get("reference") == "flat" for m in r.mount.values()):
            return r.mount
    return None


def _count(n, one, many=None):
    return f"{n} {one if n == 1 else many or one + 's'}"


WHY_OUT = dict(entry="at the start of the run", exit="at the end of the run", gap="with missing signal", rough="on rough snow", slow="too slow", low_confidence="not clear enough")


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
        err[side] = float(np.max(e[np.isfinite(e)], initial=0.0)) if np.isfinite(host[side]).any() else np.inf
    if not any(np.isfinite(h).any() for h in host.values()):
        return []
    att = attitude.attitude(recording, clocks, mount=mount or _flat_mount(recording, history)) if any(s.gyro is not None for s in boots.values()) else {}
    segs = turns.find_turns(recording, clocks, att or None)
    out, hist = [], list(history)
    for a, b in turns.find_descents(recording, clocks, segs):
        mine = [s for s in segs if a - 0.5 <= s.t0 and s.t1 <= b + 0.5]
        if len([s for s in mine if not s.excluded]) >= MIN_TURNS_RUN:
            r = _one(recording, boots, host, clocks, max(err.values()), att, mine, min(a, mine[0].t0), max(b, mine[-1].t1), len(hist))
            hist.append(M.against(r, hist))
            out.append(r)
    return out


def _one(rec, boots, host, clocks, err, att, segs, t0, t1, number):
    grid = np.arange(t0, t1, M.DT)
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
    for t in found:
        t.t0, t.t1 = t.t0 - t0, t.t1 - t0
    share, gaps = _coverage(boots, host, t0, t1)
    step = round(1 / TRACE_HZ / M.DT)
    traces = [Trace(b, np.round(grid[::step] - t0, 2).tolist(), [None if not np.isfinite(v) else round(float(v), 1) for v in x[::step]]) for b, x in tilt.items()]
    notes = [f"{_count(len(found), 'turn')} found, {len([t for t in found if not t.excluded])} used"]
    left_out = [t.excluded for t in found if t.excluded]
    if left_out:
        notes.append("Left out: " + ", ".join(f"{left_out.count(w)} {WHY_OUT.get(w, w)}" for w in dict.fromkeys(left_out)))
    if gaps:
        notes.append(f"{_count(len(gaps), 'gap')} in the signal, {sum(g[1] - g[0] for g in gaps):.1f} s in all. Gaps are not filled in")
    if len(boots) < 2:
        notes.append(f"Only the {next(iter(boots))} boot was recorded")
    if not gyro:
        notes.append("No gyro in this sensor: turn count, turn time, rhythm and speed only, and they are right only for brisk linked turns")
    if rec.bad_bytes:
        notes.append("Part of the file was damaged and was skipped")
    return RunReport(f"{rec.head.get('session') or 'run'}-{number + 1}", _utc(rec, t0), float(t1 - t0), share, ref, gyro, run, found, traces, gaps, notes, _mount_id(rec, t0), track.steep,
                     mount={b: a.quality["mount"] for b, a in att.items() if a.quality.get("mount")})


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


def text(r):
    """A short plain summary for the terminal."""
    m = r.metrics
    f = lambda n, d=1: "withheld: " + m[n].reason if not m[n].valid else f"{m[n].value:.{d}f}" + (f" (turn to turn {m[n].sd:.{d}f}, {m[n].n} turns)" if m[n].sd is not None else "")
    rows = [("turns", "turn_count", 0), ("turn time, s", "turn_duration_s", 2), ("rhythm spread", "rhythm_cv", 2), ("edge travel, deg", "edge_travel_deg", 1), ("speed, m/s", "speed_mps", 1), ("turn radius, m", "turn_radius_m", 1),
            ("boot lag, s", "boot_lag_s", 3), ("inside ski", "inside_ski_slope", 2), ("wedge, deg", "wedge_deg", 1), ("left/right edge, deg", "lr_edge_diff_deg", 1)]
    s = [f"{r.run_id}  {r.t0_utc}  {r.duration_s:.0f} s, {100 * r.received:.1f} % of samples, zero: {r.reference}" + ("" if r.slope_deg is None else f", slope {r.slope_deg:.0f} deg")]
    s += [f"  {a:22s} {f(n, d)}" for a, n, d in rows]
    s += [f"  changed: {n} {c.state} by {abs(c.delta):.2g} against {len(c.runs)} earlier" for n, c in r.changes.items() if c.state in ("up", "down")]
    s += [f"  than on gentler ground: {n} {c.state} by {abs(c.delta):.2g}. {c.reason}" for n, c in r.steeper.items() if c.state in ("up", "down")]
    s += [f"  in every run: {n} {v.value:.2g}" for n, v in r.levels.items() if v.state == "present"]
    return "\n".join(s + [f"  {x}" for x in r.notes])


def main(argv):
    p = argparse.ArgumentParser(prog="edgehold analyse", description="Turn recordings into run reports (JSON, one per descent).")
    p.add_argument("files", nargs="+", metavar="FILE.skr", help="recordings, oldest first")
    p.add_argument("--out", default="out/reports", help="folder for the reports")
    p.add_argument("--history", help="folder with earlier reports to compare with")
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
            print(text(r))
        hist += reports
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
