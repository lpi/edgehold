"""What the estimator must get right, and what it must refuse, on drawn turns through the sensor model. Truth is r.motion, never the estimator's input."""
import json
from dataclasses import replace

import numpy as np
import pytest

from edgehold.analysis.align import align
from edgehold.analysis.attitude import attitude, learn_mount
from edgehold.frames import qaxis, qconj, qmatrix, qmul
from edgehold.motion import Motion, linked_turns
from edgehold.recording import read_skr
from edgehold.sim.render import IDEAL, render
from edgehold.validate.rungs.r5e_suit import peak_errors, travel_errors, turn_peaks

D = np.pi / 180
CLEAN = dict(off=("flex", "loss", "outage"))


@pytest.fixture(scope="module")
def turns():
    return linked_turns(48.0, 208.0, 11.0, 4.0, 35 * D, 45 * D)


def errors(r, att=None, boots=("left", "right")):
    att = att or attitude(r.recording, align(r.recording))
    out = {}
    for i, s in enumerate(("left", "right")):
        if s in boots:
            a = att[s]
            p = turn_peaks(a.t, a.tilt, np.interp(a.t, r.motion.t, r.motion.edge[:, i]), r.motion.turns)
            out[s] = travel_errors(p), peak_errors(p)
    return out


def true_axis(r, side):
    return qmatrix(np.array(r.truth["boots"][side]["q_ci"])).T[:, 0]


def join(parts, pause=0.0):
    """Motions one after the other, with the boots held still in between."""
    dt = parts[0].t[1] - parts[0].t[0]
    names = ("p", "q", "v", "w", "a", "dw", "n", "phi", "lam")
    cols, turns, t0 = {k: [] for k in names}, [], 0.0
    for m in parts:
        turns += [dict(k, t0=k["t0"] + t0, t1=k["t1"] + t0) for k in m.turns]
        for k in names:
            cols[k].append(getattr(m, k))
        t0 += len(m.t) * dt
        n = round(pause / dt)
        if n:
            for k in names:
                x = getattr(m, k)[-1:]
                cols[k].append(np.repeat(0 * x if k in ("v", "w", "a", "dw") else x, n, 0))
            t0 += n * dt
    c = {k: np.concatenate(v) for k, v in cols.items()}
    return Motion(np.arange(len(c["p"])) * dt, turns=turns, meta=dict(kind="analytic", source="test"), **c)


def test_perfect_sensor_in_any_position(turns):
    for seed in range(3):
        r = render(turns, "g0", seed, off=("flex",))
        for s, (tr, pk) in errors(r).items():
            assert np.abs(tr).max() < 0.8 and np.abs(pk).max() < 0.8, (seed, s)
        a = attitude(r.recording, align(r.recording))
        assert all(a[s].axis @ true_axis(r, s) > np.cos(3 * D) for s in a)


@pytest.mark.parametrize("phase", [0, 30, 60, 90])
def test_forward_bend_at_every_phase_leaves_travel_alone(turns, phase):
    r = render(turns, "g1", 1, off=("loss", "outage"), red=dict(items=("pitch",), pitch_phase_deg=phase))
    for tr, _ in errors(r).values():
        assert np.median(np.abs(tr)) < 2.0


def test_crooked_strap_cancels(turns):
    base = {s: np.median(e[0]) for s, e in errors(render(turns, "g1", 2, **CLEAN)).items()}
    for roll in (-10, 5, 20):
        r = render(turns, "g1", 2, red=dict(items=("strap_roll",), strap_roll_deg=roll, boot="left"), **CLEAN)
        for s, (tr, _) in errors(r).items():
            assert abs(np.median(tr) - base[s]) < 1.0  # 0.5 until b2: the axis now also leans on the accelerometer, whose offset does not turn with the strap


def test_gain_error_is_mostly_undone_when_the_bias_is_known(turns):
    """The ski must turn about the snow normal, so the ratio of the rates fixes the tilt. Without a stop the run cannot tell gain from bias."""
    still = linked_turns(12.0, 208.0, 0.0, 4.0, 0.0, 0.0)
    m = join([still, turns])
    for gain in (0.1, -0.1):
        r = render(m, "g1", 3, red=dict(items=("gain",), gyro_gain=[gain, gain]), **CLEAN)
        for tr, _ in errors(r).values():
            assert np.median(np.abs(tr)) < 2.0  # 4.5 would be the whole gain error


def test_long_stop_with_drifting_bias_does_no_harm(turns):
    """4 minutes of standing while the bias walks by 0.3 deg/s, then more turns: the prior project got 3.6 deg worse here."""
    m = join([turns, turns], pause=240.0)
    seed = 4
    quiet = render(m, "g2", seed, off=("flex", "loss", "outage", "temperature"))
    s = json.loads(json.dumps(quiet.truth["setup"]))
    for b in s["boots"].values():
        cooling = (s["weather"]["ambient_C"] - s["weather"]["start_C"]) * (1 - np.exp(-240 / s["weather"]["tau_s"]))
        b["gyro_drift_dps_per_C"] = [0.3 / cooling] * 3
    drift = render(m, "g2", seed, setup=s, **CLEAN)
    second = lambda e: np.median(np.abs(e[0][len(e[0]) // 2:]))
    for side in ("left", "right"):
        a, b = second(errors(quiet)[side]), second(errors(drift)[side])
        assert b < 1.5 and b < a + 0.5


def lean(m, left=0.0, right=0.0):
    """The same turns with a constant extra roll of each ski: a true left/right difference, or a wedge."""
    q = m.q.copy()
    for i, r in enumerate((left, right)):
        q[:, i] = qmul(q[:, i], np.broadcast_to(qaxis(np.array([1.0, 0, 0]), r), q[:, i].shape))
    return replace(m, q=q)


def test_true_asymmetry_and_wedge_are_withheld_never_zero(turns):
    for m in (lean(turns, 8 * D), lean(turns, 8 * D, -8 * D)):
        a = attitude(render(m, "g1", 5, **CLEAN).recording)
        for x in a.values():
            assert x.reference == "boot" and {"wedge_deg", "lr_edge_diff_deg", "peak_edge_deg"} <= set(x.quality["withheld"])
            assert any("not measured" in r for r in x.quality["reasons"])


def swing(q0, q1, n):
    """Turn from one attitude to another in n samples with zero speed and acceleration at both ends: q, w, dw of one boot."""
    T, u = n / 208, np.arange(n) / n
    s, ds, dds = 10 * u**3 - 15 * u**4 + 6 * u**5, (30 * u**2 - 60 * u**3 + 30 * u**4) / T, (60 * u - 180 * u**2 + 120 * u**3) / T**2
    d = qmul(qconj(q0), q1)
    d = d * (np.sign(d[0]) or 1)
    ang, ax = 2 * np.arccos(np.clip(d[0], -1, 1)), d[1:] / max(np.linalg.norm(d[1:]), 1e-9)
    w = qmatrix(q0) @ ax * ang
    return qmul(np.broadcast_to(q0, (n, 4)), qaxis(ax, ang * s)), w * ds[:, None], w * dds[:, None]


def flat_day(turns, headings, side_slope=0.0, seed=0):
    """Stops of 6 s at the given headings with both skis flat on gentle, uneven ground, turning on the spot in between, then the turns."""
    g = np.random.default_rng(seed)
    out, stand, spin = [], linked_turns(6.0, 208.0, 0.0, 4.0, 0.0, 0.0, slope=0.0), linked_turns(3.0, 208.0, 0.0, 4.0, 0.0, 0.0)
    q = [qmul(qmul(qaxis(np.array([1.0, 0, 0]), side_slope + g.normal(0, 1.5) * D), qaxis(np.array([0, 1.0, 0]), 0.0)), qaxis(np.array([0, 0, 1.0]), h)) for h in headings]
    for k, a in enumerate(q):
        out.append(replace(stand, q=np.broadcast_to(a, stand.q.shape).copy()))
        b = [q[k + 1]] * 2 if k + 1 < len(q) else turns.q[0]
        x = [swing(a, b[i], len(spin.t)) for i in (0, 1)]
        out.append(replace(spin, **{name: np.stack([x[0][c], x[1][c]], 1) for c, name in enumerate(("q", "w", "dw"))}))
    return join([*out, turns])


def middle(a, r, turns):
    p = [q[0] for q in turn_peaks(a.t, a.tilt, a.tilt, turns) if q]
    return (np.median([x for x in p if x > 0]) + np.median([x for x in p if x < 0])) / 2 / D


def test_flat_reference_finds_a_true_difference(turns):
    """Skis flat on the ground at six headings: the zero is real, and 8 deg between the boots while skiing survive."""
    r = render(flat_day(lean(turns, 0.0, 8 * D), np.radians([0, 170, 20, -160, 90, -80])), "g1", 6, **CLEAN)
    a = attitude(r.recording, align(r.recording))
    assert [a[s].reference for s in ("left", "right")] == ["flat", "flat"]
    assert "lr_edge_diff_deg" not in a["left"].quality["withheld"] and a["left"].quality["zero_err_deg"] < 6
    left, right = (middle(a[s], r, r.motion.turns) for s in ("left", "right"))
    assert abs(left) < 3 and abs(right - left - 8) < 3


def test_stops_that_all_face_one_way_give_no_flat_reference(turns):
    r = render(flat_day(turns, np.radians([0, 5, -5, 8, 3, -8]), side_slope=6 * D), "g1", 7, **CLEAN)
    a = attitude(r.recording, align(r.recording))
    assert all(x.reference == "boot" for x in a.values())


def test_restart_and_gaps_are_never_bridged(turns):
    r = render(turns, "g3", 8, restarts=[("left", 20.0)])
    rec = r.recording
    a = attitude(rec, align(rec))
    s = rec.stream("left")
    assert len(np.unique(s.epoch)) == 2 and len(np.unique(a["left"].segment)) >= len(s.segments())
    for tr, _ in errors(r).values():
        assert np.median(np.abs(tr)) < 3


def test_refused_clock_gives_nothing_rather_than_a_guess(turns):
    rec = render(turns, "g1", 9, **CLEAN).recording
    clocks = [c for c in align(rec) if c.side == "right"]
    a = attitude(rec, clocks)
    assert np.isnan(a["left"].tilt).all() and np.isnan(a["left"].t).all() and np.isfinite(a["right"].tilt).mean() > 0.9


def test_swapped_boots_change_nothing_but_the_name(turns):
    rec = render(lean(turns, 5 * D), "g1", 10, **CLEAN).recording
    a = attitude(rec)
    for s in rec.streams:
        s.head["side"] = {"left": "right", "right": "left"}[s.side]
    b = attitude(rec)
    assert np.allclose(a["left"].tilt, b["right"].tilt, equal_nan=True) and np.allclose(a["right"].tilt, b["left"].tilt, equal_nan=True)


def test_mount_changed_starts_a_new_axis(turns):
    m = join([turns, turns], pause=10.0)
    r1 = render(turns, "g1", 11, **CLEAN)
    r2 = render(turns, "g1", 12, **CLEAN)
    assert true_axis(r1, "left") @ true_axis(r2, "left") < 0.95
    a = render(m, "g1", 11, **CLEAN, events=[dict(t=53.0, type="mount_changed")]).recording
    x = attitude(a)["left"]
    assert x.quality["mountings"] == 2 and np.isfinite(x.tilt).mean() > 0.7


def test_mount_survives_json_and_keeps_the_day_together(turns):
    r1 = render(turns, "g3", 13)
    r2 = render(turns, "g3", 14, setup=r1.truth["setup"])
    mount = json.loads(json.dumps(learn_mount([r1.recording, r2.recording])))
    a = attitude(r2.recording, None, mount)
    for s in a:
        assert np.allclose(a[s].axis, mount[s]["axis"])
        assert np.degrees(np.arccos(a[s].axis @ true_axis(r1, s))) < 8


def test_no_gyro_no_turns_no_data():
    m = linked_turns(20.0, 208.0)
    a = attitude(render(m, "g6", 1).recording)
    assert all(np.isnan(x.tilt).all() and x.reference == "none" and "edge_travel_deg" in x.quality["withheld"] for x in a.values())
    still = linked_turns(20.0, 208.0, 0.0, 4.0, 0.0, 0.0)
    b = attitude(render(still, "g1", 1).recording)
    assert all(np.isnan(x.tilt).all() and x.reference == "none" for x in b.values())
    r = render(m, "g1", 1).recording
    for s in r.streams:
        for k in ("t", "t_raw", "acc", "gyro", "index", "epoch", "segment", "clipped", "temp_c"):
            setattr(s, k, getattr(s, k)[:3])
    assert all(x.reference == "none" for x in attitude(r).values())


@pytest.mark.parametrize("grade,limit", [("band", 2.5), ("band50", 3.0), ("g5", 5.0)])
def test_low_rates(turns, grade, limit):
    """25 and 50 Hz with the chip's own low pass. What unfiltered thinning costs is in docs/streams/b1-attitude.md."""
    e = [x for seed in range(3) for x in errors(render(turns, grade, seed, off=("flex",))).values()]
    assert np.median(np.abs(np.concatenate([tr for tr, _ in e]))) < limit


@pytest.mark.data
def test_real_boots_agree_with_each_other():
    from edgehold.data.manifest import load
    for r in load("boots"):
        a = attitude(r.recording)
        t0, t1 = r.meta["run_times"][0]
        g = np.arange(t0 + 1, t1 - 1, 0.04)
        x, y = (np.interp(g, a[s].t, a[s].tilt) for s in ("left", "right"))
        assert np.corrcoef(x, y)[0, 1] > 0.93
