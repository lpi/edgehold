"""The bench test: one command walks through the steps, then writes the report."""
from __future__ import annotations

import json

import numpy as np

from . import measure as m
from .decode import times

STEPS = [  # name, seconds, what to do
    ("still", 60, "Lay the band on a solid table, screen up, and do not touch the table."),
    ("turns", 30, "Put a tape mark on the table and on the band. Press Enter, wait 5 s, then turn the band flat on the table through exactly FIVE full turns, "
                  "always the same way, in about 15 s. Stop on the mark and leave it still."),
    ("knock", 20, "Wrap one layer of cloth round the band. Press Enter, wait 3 s, then knock its back hard on a wooden table, about once a second."),
    ("drops", 90, "Put the band's face up over {surface}. Hold it flat, 3 mm above it (two coins high), let go, leave it for 2 s. Do this 25 times. Press Enter first, take your time."),
    ("buzz", 15, "Optional. Lay the band on something that buzzes fast (electric toothbrush, shaver). Switch it on, then press Enter. Nothing at hand: type s to skip."),
    ("long", 60, "Lay the band down again and leave it. This part is for the clock."),
]


def phase(take, tm, to_host, big, name):
    """Samples of the last run of that phase: (mask, true time)."""
    at = [(t, x) for t, x in take.marks if "phase" in x]
    start = [t for t, x in at if x["phase"] == name and x["edge"] == "start"]
    stop = [t for t, x in at if x["phase"] == name and x["edge"] == "end"]
    if not start or not stop or stop[-1] <= start[-1]:
        return None, None
    h = np.where(tm.piece == big, to_host(tm.t), np.nan)
    k = (h >= start[-1] + 0.3) & (h <= stop[-1])
    return (k, h[k]) if k.sum() > 100 else (None, None)


def analyse(take) -> dict:
    """The report as numbers. Missing steps are missing in the result, not filled in."""
    tm = times(take)
    c, to_host, big = m.clock(take, tm)
    info = {k: v for _, x in take.marks for k, v in x.items() if k in ("firmware", "model", "sport")}
    out = dict(band=info, clock=c, stream=m.losses(take, tm), gyro_later_by_ms=m.gyro_offset(take, tm),
               resolution=dict(acc=m.resolution(take.acc, m.G, m.RANGES_G), gyro=m.resolution(take.gyr, np.pi / 180, m.RANGES_DPS)))
    if len(take.acc) != len(take.gyr):
        out["warning"] = f"{len(take.acc)} accelerometer but {len(take.gyr)} gyro samples: they are not pairs"
        return out
    fs = c["rate_true"]
    still, _ = phase(take, tm, to_host, big, "still")
    if still is None:
        still, _ = phase(take, tm, to_host, big, "long")
    n = k = None
    if still is not None:
        n = out["rest"] = m.noise(take.acc[still], take.gyr[still], fs)
    kn, _ = phase(take, tm, to_host, big, "knock")
    if kn is not None:
        k = out["knock"] = m.knocks(take.acc[kn], fs)
    dr, _ = phase(take, tm, to_host, big, "drops")
    if dr is not None:
        found = [r for r in (k and k["range_g"], out["resolution"]["acc"]["suggests"]) if r]
        out["drops"] = m.drops(take.acc[dr], tm.index[dr], fs, found[0] if found else 8)
    if n or k or dr is not None:
        out["low_pass"] = m.filter_verdict(n, k, out.get("drops"))
    bz, _ = phase(take, tm, to_host, big, "buzz")
    if bz is not None and still is not None:
        out["buzz"] = m.buzz(take.acc[bz], take.acc[still], fs)
    tu, h = phase(take, tm, to_host, big, "turns")
    if tu is not None:
        out["turns"] = m.turns(take.gyr[tu], h, take.gyr[still].mean(0) if still is not None else None)
        if np.diff(tm.index[tu]).max() > 1:
            out["turns"]["note"] = (out["turns"]["note"] + " Samples were lost during the turns.").strip()
    out["battery"] = m.battery([(t, x["battery"]) for t, x in take.marks if "battery" in x])
    return out


def goals(r: dict) -> list:
    """(question, answer, verdict). Limits come from docs/streams/band-desk.md, section 5; the others are only reported."""
    c, s = r["clock"], r["stream"]
    tick = lambda ok: "yes" if ok else "NO"
    out = [("Do motion data arrive?", f"{s['samples']} samples in {c['seconds']} s", tick(s["samples"] > 1000)),
           ("At least 95 samples a second?", f"{c['rate_true']:.2f} per second", tick(c["rate_true"] >= 95)),
           ("Less than 1 % lost?", f"{s['lost_percent']} % in {s['gaps']} gaps, longest {s['longest_gap_s']} s", tick(s["lost_percent"] < 1)),
           ("Samples not simply doubled?", f"{s['repeated_samples_percent']} % equal to the one before", tick(s["repeated_samples_percent"] < 5))]
    if "rest" in r:
        g = r["rest"]["acc_length"]
        out.append(("Does it read gravity at rest?", f"{g} m/s2 (9.81 expected)", tick(9.4 < g < 10.2)))
    if "knock" in r:
        out.append(("Range", r["knock"]["range_verdict"], "see text"))
    if "turns" in r:
        t = r["turns"]
        out.append(("Gyro right within 3 %?", f"{t['error_percent']} % off, unit {t['unit']}" if t["scale"] else t["note"], tick(t["scale"] and abs(t["error_percent"]) < 3)))
    return out


def text(name, r, fake=False) -> str:
    c, s, res = r["clock"], r["stream"], r["resolution"]
    L = [f"== {name} ==" + ("   PRETEND BAND: these numbers say nothing about a real one" if fake else "")]
    if r["band"]:
        L.append("  " + ", ".join(f"{k} {v}" for k, v in r["band"].items()))
    L += [f"  [{v:>3}] {q:<34} {a}" for q, a, v in goals(r)]
    d = c["drift_ppm"]
    L.append("  Clock: " + ("too short to tell" if d is None else f"the band's runs {abs(d)} ppm {'fast' if d > 0 else 'slow'} (+-{c['drift_error_ppm']}), {abs(c['drift_ms_per_hour'])} ms per hour")
             + f"; arrival varies by {c['delay_spread_ms']} ms, longest wait "
             f"{c['longest_wait_ms']} ms")
    L.append(f"  Stamps: {s['stamps']}, unit {s['stamp_unit']}, jitter {s['stamp_jitter_ms']} ms; gyro later than accelerometer by {r['gyro_later_by_ms']} ms")
    L.append(f"  Twice: {s['frames_sent_twice']} frames; missing: {s['frames_missing']}; damaged: {s['damaged_frames']}; connection lost {s['disconnects']} times, {s['silence_without_connection_s']} s without it")
    for k, u in (("acc", "g"), ("gyro", "deg/s")):
        q = res[k]
        L.append(f"  Resolution {k}: " + (f"step {q['step']}, which for 16 bits means +-{q['full_range_if_16_bit']} {u} ({q['note']})" if q["step"] else q["note"]))
    if "rest" in r:
        n = r["rest"]
        L.append(f"  Noise at rest: accelerometer {n['acc']['sd']} m/s2, gyro {n['gyro']['sd']} rad/s; gyro offset {n['gyro_offset_rad_s']} rad/s")
    if "low_pass" in r:
        L.append(f"  Smoothed before sending? {r['low_pass']['verdict']} ({r['low_pass']['because']})")
    if "drops" in r:
        d = r["drops"]
        L.append(f"  Drops: {d['good']} of {d['seen']} count, leftover {d['leftover']}, {d['rising']} end up rising: {d['verdict']}"
                 + ("; do it once more on HALF the layers, to be sure that the surface was not too soft" if d["verdict"] == "smoothed first" else ""))
    if "buzz" in r:
        b = r["buzz"]
        L.append(f"  Buzz: " + (f"a line at {b['line_hz']} Hz, {b['line_m_s2']} m/s2. If the thing buzzes faster than {c['rate_true'] / 2:.0f} Hz, this is folded vibration, so it is NOT "
                               "filtered out" if b["seen"] else f"only a faint line ({b['line_m_s2']} m/s2 at {b['line_hz']} Hz): mostly filtered out, or hardly felt" if b["faint"]
                               else "no line: filtered out, or the band did not feel it"))
    if "turns" in r and r["turns"]["scale"]:
        t = r["turns"]
        L.append(f"  Five turns: scale {t['scale']}, unit {t['unit']}; stopping 5 degrees off the mark alone is {t['hand_error_percent']} %")
    b = r.get("battery", {})
    L.append("  Battery: " + (f"{b['percent_per_hour']} % per hour (+-{b['error']})" if b.get("percent_per_hour") is not None else f"{b.get('levels')} %; {b.get('note')}"))
    if "warning" in r:
        L.append("  WARNING: " + r["warning"])
    return "\n".join(L)


def report(takes: dict, folder=None, fake=False) -> tuple[dict, str]:
    """takes: {side: Take}. Writes report.json and report.txt when a folder is given."""
    r, parts = {}, []
    for side, t in takes.items():
        try:
            r[side] = analyse(t)
            parts.append(text(side, r[side], fake))
        except ValueError as e:
            r[side] = dict(failed=str(e), count=dict(t.count))
            parts.append(f"== {side} ==\n  No report: {e}. Received: {dict(t.count)}")
    if len(takes) == 2 and not any("failed" in x for x in r.values()):
        two = r["both"] = m.two_bands(*takes.values())
        parts.append(f"== both at once ==\n  Rates {two['rates']} per second, lost {two['lost_percent']} %. Clocks drift apart by {two.get('drift_apart_ms_per_hour')} ms per hour."
                     + (f"\n  Shared knocks differ by {two['shared_knock_offset_ms']} ms after lining up by arrival times ({two['shared_knock_windows']} windows)."
                        if "shared_knock_offset_ms" in two else ""))
    s = "\n\n".join(parts) + "\n"
    if folder:
        (folder / "report.json").write_text(json.dumps(r, indent=1))
        (folder / "report.txt").write_text(s)
    return r, s
