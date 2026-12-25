"""The harness of the sensor-grade study: does it notice what it should?"""
import csv
import dataclasses
import pathlib

import numpy as np
import pytest

from edgehold.grades import BAND10, GRADES
from edgehold.motion import linked_turns
from edgehold.sim.render import IDEAL, render
from edgehold.validate.grades import estimators as E
from edgehold.validate.grades.motions import SCORED
from edgehold.validate.grades.score import LIMIT, cell, pair, score

ALL = {**GRADES, **BAND10}
CELLS = pathlib.Path(__file__).resolve().parents[2] / "validation/grades/cells.csv"


def motion():
    m = linked_turns(48.0, 104.0)
    m.meta["source"] = "drawn"
    for t in m.turns:
        t["style"] = "carve"
    return m


def rows(estimator, grade="g0", **kw):
    out, hist = [], []
    for run in range(3):
        r = render(motion(), grade, 10 + run, session="day", **kw)
        a = estimator(r.recording, hist)
        hist.append(a)
        out.append(score(r.motion, dict(real=a), out) | dict(source="drawn", run=run))
    return out


@pytest.mark.parametrize("name", list(ALL))
def test_a_recording_without_loss_is_one_segment(name):
    g = dataclasses.replace(ALL[name], loss=0, outage_s=0)
    for s in render(motion(), g, 3, chatter=0.5, lowpass=False).recording.streams:
        assert len(s.segments()) == 1 and len(s.t) > 40 * g.rate_hz


def test_ideal_sensor_has_almost_no_error():
    rs = rows(E.real, only=IDEAL, mount="straight")
    # 1 deg is a quarter of the smallest meaningful change; the estimator reads 0.6 deg off here (45 deg turns), which is its own smoothing
    small = dict(turn_duration_s=.02, rhythm_cv=.02, edge_travel_deg=1.0, speed_mps=.1, boot_lag_s=.005, inside_ski_slope=.02, edge_build_frac=.03)
    for n, lim in small.items():
        c = cell(rs, n)
        assert c["err90"] < lim and c["cover"] == 1 and c["ok"], (n, c)
    c = cell(rs, "turn_count")
    assert c["recall"] == 1 and c["precision"] > 0.9


def test_a_broken_estimator_fails():
    """Half a turn late, tilt a third too large, everything else doubled."""
    rs = rows(E.broken, only=IDEAL, mount="straight")
    assert not cell(rs, "turn_count")["ok"]
    for n in ("turn_duration_s", "edge_travel_deg", "rhythm_cv", "speed_mps"):
        c = cell(rs, n)
        assert not c["ok"] and "error" in c["why"], (n, c)


def test_switches_follow_the_true_edge_not_the_label():
    """Red's true asymmetry moves the middle between the two tilts: turns to the side that tips further are really shorter by the definition of SPEC section 3 and types.TurnSeg."""
    from edgehold.sim.render.body import tip
    from edgehold.validate.grades.motions import retimed
    m = motion()
    same = np.array([t["t0"] for t in retimed(m).turns]) - [t["t0"] for t in m.turns]
    assert np.abs(same).max() < 0.02
    d = {k: np.mean([t["t1"] - t["t0"] for t in retimed(tip(m, 8.0, 0.0)).turns[2:-2] if t["dir"] == k]) for k in ("left", "right")}
    assert d["left"] - d["right"] > 0.05 and sum(d.values()) == pytest.approx(4.0, abs=0.02)


def test_silence_is_not_survival():
    rs = rows(lambda rec, hist: E.Answer(), only=IDEAL, mount="straight")
    assert not any(cell(rs, n)["ok"] for n in ("turn_count", "edge_travel_deg", "rhythm_cv"))


def test_pairs_are_one_to_one_and_mind_direction():
    t = [dict(t0=float(k), t1=k + 1.0, dir="left" if k % 2 else "right") for k in range(4)]
    f = lambda d, dirs: [E.Found(x["t0"] + d, x["t1"] + d, q) for x, q in zip(t, dirs)]
    right = [x["dir"] for x in t]
    assert pair(t, f(0.2, right)) == [0, 1, 2, 3]
    assert pair(t, f(0.5, right)) == [None] * 4  # a quarter of a left-right cycle late
    assert pair(t, f(0.2, right[::-1])) == [None] * 4
    assert pair(t, f(0.2, [""] * 4)) == [0, 1, 2, 3]


def test_false_change_is_counted_and_a_true_one_is_not():
    m = motion()
    r = render(m, "g0", 1, only=IDEAL, mount="straight")
    a = E.real(r.recording)
    first = score(r.motion, dict(real=a), [])
    v = first["true"]["edge_travel_deg"]
    a.changes = dict(edge_travel_deg="up")
    assert score(r.motion, dict(real=a), [first])["est"]["real"]["null"] == dict(edge_travel_deg=False)
    first["true"]["edge_travel_deg"] = v - 20  # it really changed: saying so is no false alarm
    assert score(r.motion, dict(real=a), [first])["est"]["real"]["null"] == {}


def test_every_source_counts_the_same():
    r = lambda s, e: dict(source=s, inner=10, true=dict(edge_travel_deg=40.0), eligible={n: 10 for n in SCORED}, est=dict(real=dict(value=dict(edge_travel_deg=40.0 + e), got=dict(edge_travel_deg=10), null={}, hit=10, false=0, found=10)))
    c = cell([r("drawn", 0.0)] * 90 + [r("gs", 6.0)] * 10, "edge_travel_deg")
    assert c["med"] in (0.0, 6.0) and c["bias"] == pytest.approx(3.0) and c["err90"] == 6.0 and not c["ok"]


def test_thinning_a_recording_keeps_time_and_marks_losses():
    from edgehold.validate.grades.real import worse
    s = render(motion(), "g1", 2, off=("radio",)).recording.streams[0]
    half = worse(s, 2, True)
    assert len(half.segments()) == 1 and np.allclose(np.diff(half.t), 2 * np.median(np.diff(s.t)), rtol=.02)
    lost = worse(s, 1, loss=.1)
    assert len(lost.segments()) > 3 and 0.8 < len(lost.t) / len(s.t) < 0.97
    assert np.abs(worse(s, acc_g=2).acc).max() <= 2 * 9.80665 + 1e-9 and worse(s, gyro=False).gyro is None


@pytest.mark.skipif(not CELLS.exists(), reason="no table yet")
def test_worse_sensors_do_not_look_better():
    """On the committed table: from g1 to g3 to g5 no error falls by more than the day-to-day noise and a tenth of the limit; and every cell has a number."""
    d = {(r["set"], r["metric"]): r for r in csv.DictReader(open(CELLS)) if r["estimator"] == "real" and r["group"] == "all"}
    f = lambda x: float(x) if x else None
    for tail in ("red|raw", "plain|raw"):
        for m in LIMIT:
            good, bad = d[f"g1|{tail}", m], d[f"g5|{tail}", m]
            assert good["coverage"] and bad["coverage"]
            if f(good["err90"]) is not None and f(bad["err90"]) is not None and f(bad["coverage"]) > 0.5:
                assert f(bad["err90_hi"]) >= f(good["err90_lo"]) - 0.1 * LIMIT[m], (tail, m, good, bad)


def test_filling_short_holes_puts_back_what_was_there():
    m = motion()
    g = dataclasses.replace(ALL["band"], loss=.05, outage_s=0, jitter_ms=0)
    full = render(m, dataclasses.replace(g, loss=0), 4, only=IDEAL).recording.streams[0]
    s0 = render(m, g, 4, only=(*IDEAL, "loss"), burst=1.0).recording
    s1 = E.bridge(s0).streams[0]
    s0 = s0.streams[0]
    assert len(s0.segments()) > 10 > 3 * len(s1.segments()) / 2 and np.all(np.diff(s1.index) >= 1)
    k = np.isin(full.index - full.index[0], s1.index - full.index[0])
    assert k.sum() == len(s1.t) and np.abs(s1.gyro - full.gyro[k]).max() < 0.1 and np.abs(s1.t - s1.t[0] - full.t[k] + full.t[k][0]).max() < 1e-4
