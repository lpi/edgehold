"""Sensor model: true boot motion in, the recording of a cheap, badly strapped sensor out. SPEC.md section 6; write-up in docs/streams/b1-sensor-model.md.

    r = render(motion, "g3", seed=1, red=True)
    r.skr        bytes of the .skr file, all an estimator may see            r.recording   the same, decoded
    r.motion     what really happened, with Red's camber and asymmetry and the cuff bend applied: SCORE AGAINST THIS, not against the input
    r.truth      everything injected or assumed, plain JSON                  r.save("dir/run1") writes .skr, .truth.json and .motion.npz

Order: camber and asymmetry (Red only) > cuff bend > lever arm > strap ringing > mounting > bandwidth, delay, scale, bias, temperature, noise, clipping,
rounding > true rate, clock, stamp jitter > loss, outage, restart > late arrival, clock beats, phone fixes. Each is switched with off=(...) or only=(...).
Host time in the file is Motion.t. The same seed gives the same bytes.
"""
from __future__ import annotations

import io
import json
from dataclasses import dataclass, replace

import numpy as np

from ...frames import qrot
from ...grades import DEFAULT
from ...motion import Motion
from ...recording import MAGIC, SkrWriter, check_head, read_skr, stream_head
from .body import at_sensor, bend, tip
from .chatter import shake
from .chip import G0, counts, errors, sample
from .phone import fixes
from .radio import Clock, arrivals, delay, lose, spells
from .setup import CHIP, EFFECTS, FLEX, GROUPS, RED_ITEMS, SIDES, draw_mount, draw_setup, effects, gen, grade_of, mount_quat

__all__ = ["render", "Rendered", "IDEAL", "EFFECTS", "GROUPS", "RED_ITEMS", "FLEX", "CHIP", "draw_mount", "draw_setup", "mount_quat", "main"]
IDEAL = ("lever",)  # only=IDEAL: a perfect sensor on a rigid boot, straight on the cuff at its usual place
VERSION = 1


class _Memory(SkrWriter):
    """SkrWriter into memory."""

    def __init__(self, head):
        self.head = check_head(dict(head))
        self._s = {s["id"]: s for s in head["streams"]}
        self.f = io.BytesIO()
        self.f.write(MAGIC)
        self._chunk(b"HEAD", json.dumps(self.head, sort_keys=True, separators=(",", ":")).encode())


@dataclass
class Rendered:
    skr: bytes
    truth: dict
    motion: Motion

    @property
    def recording(self):
        return read_skr(self.skr)

    def save(self, stem, motion=True):
        stem = str(stem)
        with open(stem + ".skr", "wb") as f:
            f.write(self.skr)
        with open(stem + ".truth.json", "w") as f:
            json.dump(self.truth, f, indent=1, allow_nan=False)
        if motion:
            self.motion.save(stem + ".motion.npz")


def render(motion, grade=DEFAULT, seed=0, red=None, mount=None, *, off=(), only=None, flex=None, chip=None, setup=None, block_s=None, burst=2.0, restarts=0,
           radio_gap_s=8.0, stamps="clock", hide_loss=False, chatter=0.0, lowpass=None, events=(), session=None, created_utc="2026-12-25T09:00:00Z", path=None):
    """Two boot sensors and a phone recording `motion`.

    grade     name from grades.GRADES or BAND10 (default: the band at 100 Hz), or a Grade (dataclasses.replace(GRADES["g3"], loss=0) for sweeps)
    seed      int, or a numpy Generator from which one is drawn
    red       None, True (one case drawn from grades.RED) or a dict that forces choices: items=("pitch", "camber"), pitch_phase_deg=90, strap_roll_deg=20, boot="left",
              desync_kind="latency", ...
    mount     None (drawn, crooked, any axes), "straight", or {"left": dict(roll_deg, lean_deg, yaw_deg, axes, r_m), "right": ...}
    off, only names from EFFECTS or GROUPS. only=IDEAL is the perfect sensor
    flex      changes to FLEX: pitch_deg, pitch_phase_deg (0 = in step with edge, 90 = with heading), k_lat_Nm_per_deg, ...
    chip      changes to CHIP: acc_bw, gyro_bw, gyro_delay, gyro_g_dps_per_g, ...
    setup     truth["setup"] of an earlier run: same day, same mounting, same sensors. Then red, mount, flex and chip may not be given
    restarts  number of random restarts, or [("left", time), ...]
    stamps    "clock": block times read from the sensor's crystal. "nominal": sample number / declared rate, as careless devices do
    hide_loss the sensor does not count what it lost: the sample index runs on, as in the public leg recordings (b1-data, #371). With stamps="clock" the
              times still show the hole; with "nominal" nothing does
    lowpass   True (default): low pass for the rate that is sent. A number: the chip runs and filters at that rate and samples are then dropped, so
              render(m, "band50", lowpass=100) sends every second sample of the 100 Hz stream. False: no low pass at all, the worst case. Shows only with chatter
    chatter   0 to 1: share of real ski vibration added at the boot, for motion that has none (drawn, motion capture). Needed for any question about range,
              clipping or thinning out without a filter: chip=dict(acc_bw=None, gyro_bw=None). See chatter.py
    """
    if isinstance(seed, np.random.Generator):
        seed = int(seed.integers(2 ** 62))
    G, on = grade_of(grade), effects(off, only)
    if setup is None:
        if lowpass is False:
            chip = dict(acc_bw=None, gyro_bw=None, gyro_delay=0.0) | (chip or {})
        elif lowpass not in (None, True):
            chip = dict(native_hz=float(lowpass)) | (chip or {})
        setup = draw_setup(G, seed, red, mount, flex, chip)
    elif red is not None or mount is not None or flex or chip or lowpass is not None:
        raise ValueError("setup already fixes red, mount, flex, chip and lowpass")
    elif setup["grade"] != G.name:
        raise ValueError(f"setup was drawn for {setup['grade']}, not {G.name}")
    if stamps not in ("clock", "nominal"):
        raise ValueError("stamps is 'clock' or 'nominal'")
    ter = setup["terrain"]
    m = tip(motion, ter["asymmetry_deg"] if "asymmetry" in on else 0, ter["camber_deg"] if "camber" in on else 0)
    if "flex" in on:
        phi, lam, flex_note = bend(m, setup["flex"])
    else:
        phi, lam, flex_note = np.zeros((len(m.t), 2)), np.zeros((len(m.t), 2)), dict(phi_from="off", lam_from="off")
    m = replace(m, phi=phi, lam=lam)

    t0, t1 = float(m.t[0]), float(m.t[-1])
    w = setup["weather"]
    temp = lambda t: w["ambient_C"] + (w["start_C"] - w["ambient_C"]) * np.exp(-(np.asarray(t, float) - t0) / w["tau_s"])
    block_s = block_s or (10 / G.rate_hz if G.name.startswith("band") else 0.125 if G.rate_hz > 100 else 0.25)  # the band sends 10 samples at a time
    clip = "clip" in on  # off: a range nothing reaches. The .skr format always has a range
    acc_g, dps, bits = (G.acc_range_g if clip else 64.0), (None if G.gyro_range_dps is None else G.gyro_range_dps if clip else 8000.0), (G.bits if "round" in on else 16)
    res = 1000.0 if G.name == "g0" else 1e6 if G.jitter_ms else 1e9 / 32768
    heads = [stream_head(b, s, G.rate_hz, "cuff", f"simulated {G.name}", acc_g, dps, bits, res, G.clock_ppm or None) for b, s in enumerate(SIDES)]
    f = _Memory(dict(format="SKR1", session=session or f"s{gen(seed, 'session').integers(16 ** 8):08x}", created_utc=created_utc, source="edgehold.sim.render", app="edgehold", streams=heads, notes=""))
    lost_on, late_on = "loss" in on, "arrival" in on
    outages = spells(t0, t1, G.outage_s if "outage" in on else 0, gen(seed, "outage"))  # both boots: the phone is what goes away
    gaps = spells(t0, t1, radio_gap_s if late_on and G.name != "g0" else 0, gen(seed, "radio gap"))
    if isinstance(restarts, int):
        g = gen(seed, "restart")
        restarts = [(str(g.choice(SIDES)), float(g.uniform(t0 + 0.1 * (t1 - t0), t0 + 0.9 * (t1 - t0)))) for _ in range(restarts)]
    restarts = restarts if "restart" in on else []
    step = setup["desync"] if "clock" in on else None
    step_t = float(gen(seed, "desync").uniform(t0 + 0.2 * (t1 - t0), t0 + 0.8 * (t1 - t0)))
    out, boots = [], {}  # out: (arrival, order, write function, arguments)
    ns = lambda t: round(float(t) * 1e9)
    for b, s in enumerate(SIDES):
        u = setup["boots"][s]
        mt = u["mount"]
        r = np.array(mt["r_m"]) if "mount" in on else np.array(draw_setup("g0", 0, mount="straight")["boots"][s]["mount"]["r_m"])
        q_ci = mount_quat(**{k: mt[k] for k in ("roll_deg", "lean_deg", "yaw_deg", "axes")}) if "mount" in on else np.array([1.0, 0, 0, 0])
        acc, gyro = at_sensor(m, b, r if "lever" in on else np.zeros(3), q_ci)
        rate = G.rate_hz * (1 + (u["rate_err"] if "rate" in on else 0.0))
        c = setup["chip"] if "bandwidth" in on else dict(acc_bw=None, gyro_bw=None, gyro_delay=0.0, native_hz=None)
        inner = rate if c["native_hz"] is None else rate * max(1.0, c["native_hz"] / G.rate_hz)  # the chip's own rate
        bw = {k: c[k] and c[k] * inner for k in ("acc_bw", "gyro_bw")}
        clock = Clock(t0, t1, temp, u["clock_ppm"], gen(seed, "clock", b), "clock" in on, (step_t, step["step_s"]) if step and step["side"] == s else None,
                      [t for side, t in restarts if side == s])
        g_noise, g_jit, g_loss, g_late = (gen(seed, k, b) for k in ("noise", "jitter", "loss", "arrival"))
        phase = float(gen(seed, "phase", b).uniform(0, 1 / rate)) if "rate" in on and G.rate_err else 0.0
        n_block = max(1, round(block_s * G.rate_hz))
        floor = u["radio_floor_s"] + u["extra_latency_s"]
        t_off = u["temp_reading_off_C"] if "temperature" in on else 0.0
        missing, clipped, total, got, saturated = [], 0, 0, 0, 0.0
        for part in clock.parts:
            t = part[0] + phase + np.arange(max(0, int(np.floor((part[1] - part[0] - phase) * rate + 1e-6)) + 1)) / rate
            if not len(t):
                continue
            extra = None
            if chatter:
                def extra(fine, fs, b=b, q=q_ci * [1, -1, -1, -1]):
                    v = np.interp(fine, m.t, np.linalg.norm(m.v[:, b], axis=1))
                    return tuple(qrot(q, x) for x in shake(len(fine), fs, v, chatter, gen(seed, "chatter", b)))
            fa, fw, full = sample(m.t, acc, gyro, t, u["strap"] if "strap" in on else None, bw["acc_bw"], bw["gyro_bw"], c["gyro_delay"] / inner, extra,
                                  (G.acc_range_g * G0, None if dps is None else np.radians(dps)) if clip else None)
            saturated += full
            T = temp(t)
            fa, fw = errors(fa, fw, u, T, w["start_C"], inner, G, on, g_noise, np.minimum(1, np.interp(t, m.t, np.linalg.norm(m.v[:, b], axis=1)) / 10))
            x = counts(fa, heads[b]["acc"]["scale"], bits)
            top = np.full(3, 2 ** (bits - 1) - 1)
            if dps is not None:
                x, top = np.hstack([x, counts(fw, heads[b]["gyro"]["scale"], bits)]), np.full(6, 2 ** (bits - 1) - 1)
            hit = (x >= top) | (x <= -top - 1)
            clipped += int(hit.any(1).sum())
            total += len(t)
            dev = clock.read(t, part)
            if stamps == "nominal":
                dev = part[3] + np.arange(len(t)) / G.rate_hz
            jit = G.jitter_ms * 1e-3 if "jitter" in on else 0.0
            if jit:  # cut at 3.5 sigma: a late stamp must not look like a gap
                dev = dev + jit * np.clip(g_jit.standard_normal(len(t)), -3.5, 3.5)
            tick = lambda d: np.rint(d * 1e9 / res) * res
            period = 1e9 / G.rate_hz if stamps == "nominal" else 1e9 / rate * float(np.interp(t[0], clock.grid, clock.gain))
            i0 = np.arange(0, len(t), n_block)
            i1 = np.minimum(i0 + n_block, len(t))
            dead = lose(len(i0), G.loss if lost_on else 0, burst, g_loss)
            for a, z in outages:
                dead |= (t[i1 - 1] >= a) & (t[i0] < z)
            keep = np.flatnonzero(~dead)
            last = t[i1 - 1]
            arr = arrivals(last[keep], floor, gaps, g_late) if late_on else last[keep]
            lost = hidden = 0
            it = iter(arr)
            for k in range(len(i0)):
                n = int(i1[k] - i0[k])
                if dead[k]:
                    if hide_loss:
                        hidden += n
                    else:
                        lost += n
                    if missing and abs(missing[-1][1] - t[i0[k]]) < 1.5 / rate:
                        missing[-1][1] = float(last[k] + 1 / rate)
                    else:
                        missing.append([float(t[i0[k]]), float(last[k] + 1 / rate)])
                    continue
                sl = slice(i0[k], i1[k])
                back = hidden / G.rate_hz if stamps == "nominal" else 0.0
                d0 = tick(dev[i0[k]] - back)
                offs = np.rint((tick(dev[sl] - back) - d0) / 1e3).astype(int) if jit else None
                ta = float(next(it))
                got += n
                out.append((ta, len(out), f.imu, dict(stream=b, t_dev0_ns=d0, period_ns=period, counts=x[sl], index0=int(i0[k]) - hidden, epoch=part[2], lost=lost,
                                                      temp_c=round((float(T[i0[k]]) + t_off) * 4) / 4, t_host_ns=ns(ta), offsets_us=offs)))
                lost = 0
            g = gen(seed, "beats", b)
            tb = np.arange(part[0], part[1], 1.0)
            tb = tb + g.uniform(0, 0.9, len(tb)) if late_on else tb
            tb = tb[tb <= part[1]]
            for away in [*outages, *gaps]:
                tb = tb[(tb < away[0]) | (tb >= away[1])]
            hb = tb + delay(len(tb), floor, g) if late_on else tb
            for x_, y_ in zip(clock.read(tb, part), hb):
                out.append((float(y_), len(out), f.beat, dict(stream=b, t_dev_ns=int(tick(x_)), t_host_ns=ns(y_), epoch=part[2])))
        boots[s] = dict(q_ci=q_ci.tolist(), r_m=r.tolist() if "lever" in on else [0.0, 0.0, 0.0], rate_true_hz=rate, first_sample_t=t0 + phase, clock=clock.truth(),
                        acc_bw_hz=bw["acc_bw"], gyro_bw_hz=bw["gyro_bw"], gyro_extra_delay_s=c["gyro_delay"] / inner, missing=missing,
                        samples=total, received=got, clipped_samples=clipped, saturated_s=saturated, radio_floor_s=floor if late_on else 0.0)
    for row in fixes(m, setup["phone"], gen(seed, "gnss"), "gnss" in on):
        ta = row[0]
        out.append((ta, len(out), f.gnss, dict(zip(("t_host_ns", "lat", "lon", "alt", "speed", "course_deg", "h_acc", "v_acc", "speed_acc"), (ns(ta), *row[1:])))))
    for e in events:
        e = dict(e)
        ta = e.pop("t")
        out.append((ta, len(out), f.event, dict(t_host_ns=ns(ta), **e)))
    for _, _, write, kw in sorted(out, key=lambda o: o[:2]):
        write(**kw)
    truth = dict(format="truth1", version=VERSION, seed=int(seed), grade=vars(G) if hasattr(G, "__dict__") else {}, effects_on=[e for e in EFFECTS if e in on], stamps=stamps, hide_loss=hide_loss, chatter=float(chatter),
                 setup=setup, flex=flex_note, boots=boots, outages=outages, radio_gaps=gaps, restarts=[list(x) for x in restarts],
                 motion=dict(kind=m.meta.get("kind"), source=m.meta.get("source"), t0=t0, t1=t1),
                 note="setup lists what was drawn; an effect applies only if it is in effects_on. Host time = Motion.t")
    m = replace(m, meta={**m.meta, "rendered": dict(grade=G.name, seed=int(seed), red=setup["red"])})
    out = Rendered(f.f.getvalue(), json.loads(json.dumps(truth)), m)
    if path is not None:
        out.save(path)
    return out


def main(argv):
    import argparse
    import pathlib

    from ...grades import BAND10, GRADES
    p = argparse.ArgumentParser(prog="python -m edgehold render", description="Turn .motion.npz files into .skr recordings, each with its .truth.json and the motion to score against.")
    p.add_argument("motion", nargs="+", help=".motion.npz files, or 'drawn' for built-in linked turns")
    p.add_argument("--grade", default="band", help="comma list of g0 to g7, band, band50, band50a; all = every one of them (default band)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--red", action="store_true", help="add the frozen Red perturbation")
    p.add_argument("--phase", type=float, help="with --red: phase of the cuff bend, deg; 90 = in step with heading")
    p.add_argument("--straight", action="store_true", help="sensor axes along the cuff instead of a crooked strap")
    p.add_argument("--chatter", type=float, default=0.0, help="0 to 1: share of real ski vibration that reaches the cuff, for motion that has none")
    p.add_argument("--lowpass", help="'no' for none, or the chip's own rate in Hz when samples are dropped after its filter")
    p.add_argument("--off", default="", help="comma list: " + ", ".join([*EFFECTS, *GROUPS]))
    p.add_argument("--only", help="comma list; 'lever' alone is the perfect sensor")
    p.add_argument("--out", default="out/render")
    p.add_argument("--plot", action="store_true", help="also draw STEM.png")
    a = p.parse_args(argv)
    words = lambda x: tuple(w for w in x.split(",") if w)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for f in a.motion:
        if f == "drawn":
            from ...motion import linked_turns
            m, name = linked_turns(60.0), "drawn"
        else:
            m, name = Motion.load(f), pathlib.Path(f).name.removesuffix(".npz").removesuffix(".motion")
        for g in [*GRADES, *BAND10] if a.grade == "all" else words(a.grade):
            red = (dict(pitch_phase_deg=a.phase) if a.phase is not None else True) if a.red else None
            r = render(m, g, a.seed, red=red, mount="straight" if a.straight else None, off=words(a.off), only=None if a.only is None else words(a.only), chatter=a.chatter,
                       lowpass=None if a.lowpass is None else False if a.lowpass == "no" else float(a.lowpass))
            stem = out / f"{name}-{g}{'-red' if a.red else ''}"
            r.save(stem)
            if a.plot:
                from .plot import figure
                figure(r, f"{stem}.png")
            print(f"{stem}.skr  {len(r.skr) / 1e3:.0f} kB  " + "  ".join(f"{s} {b['received']}/{b['samples']} samples" for s, b in r.truth["boots"].items()))
    return 0
