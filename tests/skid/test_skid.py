import collections
import dataclasses
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from edgehold.analysis.skid import CLASSES, classify, run_level, skid  # noqa: E402
from edgehold.analysis.types import TurnSeg  # noqa: E402
from sources import draw, sense, truth  # noqa: E402


def many(style, n, grade="g3", red=True, seed=50, **kw):
    out = []
    for k in range(n):
        m = draw(style, np.random.default_rng(seed + k), **kw)
        out.append((m, skid(*sense(m, grade, np.random.default_rng(k), red=red))))
    return out


def test_styles_are_told_apart_and_hardly_ever_swapped():
    for style, want, wrong in (("carve", "carved", "skidded"), ("skid", "skidded", "carved")):
        c = collections.Counter(s.cls for _, r in many(style, 5) for s in r)
        assert c[wrong] < 0.05 * sum(c.values()) and c[want] > 0.4 * sum(c.values()), (style, c)


def test_slip_angle_on_a_clean_sensor():
    e = [s.signals["slip_deg"] - truth(m, t)["slip"] for st in ("carve", "mixed") for m, r in many(st, 3, "g1", False) for t, s in zip(m.turns, r)]
    assert abs(np.mean(e)) < 2 and np.std(e) < 3


def test_wedge_by_the_angle_between_the_skis():
    rows = many("wedge", 2, red=False)
    assert np.mean([s.cls == "wedge" for _, r in rows for s in r]) > 0.7
    e = [s.signals["toe_in_deg"] - truth(m, t)["toe"] for m, r in rows for t, s in zip(m.turns, r) if "toe_in_deg" in s.signals]
    assert np.median(np.abs(e)) < 6


def test_speed_alone_swaps_fewer_than_one_class_in_twenty():
    pairs = []
    for style, b in (("carve", 0.5), ("skid", 24.0)):
        a, z = (many(style, 5, seed=80, speed=v, sidecut=16.0, amp=40.0, beta=b, period=2.4) for v in (7.0, 12.0))
        pairs += [(p.cls, q.cls) for (_, r), (_, s) in zip(a, z) for p, q in zip(r, s)]
    swapped = [x for x in pairs if x[0] != x[1] and "unknown" not in x]
    assert len(pairs) >= 50 and len(swapped) < 0.05 * len(pairs), collections.Counter(pairs)


def test_braking_on_purpose_is_a_skid_and_no_fault():
    rows = many("skid", 3, beta=32.0, period=2.0, speed=11.0)
    runs = [run_level(r) for _, r in rows]
    assert all(q.cls == "skidded" for q in runs)
    words = " ".join(s.reason for _, r in rows for s in r) + " ".join(CLASSES)
    assert not any(w in words.lower() for w in ("fault", "bad", "wrong", "mistake"))


def test_unknown_when_evidence_is_thin():
    m = draw("skid", np.random.default_rng(1), beta=25.0)
    rec, clocks, att, turns = sense(m, "g3", np.random.default_rng(1))
    all_unknown = lambda r: all(s.cls == "unknown" and s.confidence == 0 and s.reason for s in r) and len(r) == len(turns)
    assert all_unknown(skid(rec, [], att, turns))  # no clocks
    no_gyro = dataclasses.replace(rec, streams=[dataclasses.replace(s, gyro=None) for s in rec.streams])
    assert all_unknown(skid(no_gyro, clocks, att, turns)) and "gyro" in skid(no_gyro, clocks, att, turns)[0].reason
    assert all_unknown(skid(rec, clocks, att, [dataclasses.replace(t, excluded="gap") for t in turns]))
    bad = {k: dataclasses.replace(a, axis=np.full(3, np.nan)) for k, a in att.items()}
    assert all_unknown(skid(rec, clocks, bad, turns))
    poor = {k: dataclasses.replace(a, quality=dict(axis_err_deg=25.0)) for k, a in att.items()}
    assert all_unknown(skid(rec, clocks, poor, turns))
    assert skid(rec, clocks, att, []) == [] and run_level([]).cls == "unknown"
    # a hole in the middle of a turn: that turn is unknown, and nothing is invented
    t = turns[2]
    cut = [dataclasses.replace(s, **{k: getattr(s, k)[(s.t < t.t0 + 0.3) | (s.t > t.t0 + 1.3)] for k in ("t", "t_raw", "acc", "gyro", "index", "epoch", "clipped", "temp_c")},
                               segment=(s.t > t.t0 + 0.8).astype(int)[(s.t < t.t0 + 0.3) | (s.t > t.t0 + 1.3)]) for s in rec.streams]
    r = skid(dataclasses.replace(rec, streams=cut), clocks, att, turns)
    assert r[2].cls == "unknown" and "missing" in r[2].reason


def test_turns_outside_or_in_a_long_hole_do_not_crash():
    m = draw("skid", np.random.default_rng(1), beta=25.0)
    rec, clocks, att, turns = sense(m, "g3", np.random.default_rng(1))
    t0, t1 = turns[1].t0 - 0.05, turns[3].t1 + 0.05
    cut = [dataclasses.replace(s, **{k: getattr(s, k)[(s.t < t0) | (s.t > t1)] for k in ("t", "t_raw", "acc", "gyro", "index", "epoch", "clipped", "temp_c")},
                               segment=(s.t > t1).astype(int)[(s.t < t0) | (s.t > t1)]) for s in rec.streams]
    away = [TurnSeg(500.0, 502.0, "left", 1.0), TurnSeg(-9.0, -7.0, "right", 1.0)]
    r = skid(dataclasses.replace(rec, streams=cut), clocks, att, turns + away)
    assert len(r) == len(turns) + 2 and all(x.cls == "unknown" for x in r[1:4] + r[-2:])


def test_straight_glide_and_crawling_are_unknown():
    m = draw("carve", np.random.default_rng(3), amp=6.0, speed=12.0)
    rec, clocks, att, turns = sense(m, "g3", np.random.default_rng(3))
    assert all(s.cls in ("unknown", "carved") for s in skid(rec, clocks, att, turns))
    m = draw("skid", np.random.default_rng(3), speed=1.5, period=3.0)
    rec, clocks, att, turns = sense(m, "g3", np.random.default_rng(3))
    assert all(s.cls == "unknown" for s in skid(rec, clocks, att, turns))


def test_mounting_and_one_boot():
    m = draw("skid", np.random.default_rng(6), beta=25.0)
    a, b = (skid(*sense(m, "g1", np.random.default_rng(2), roll_mount=r, axis_err_deg=0.0)) for r in ((0, 0), (20, -10)))
    assert np.allclose([s.signals["slip_deg"] for s in a], [s.signals["slip_deg"] for s in b], atol=0.6)  # a crooked strap changes nothing
    rec, clocks, att, turns = sense(m, "g1", np.random.default_rng(2))
    one = skid(dataclasses.replace(rec, streams=rec.streams[:1]), clocks, att, turns)
    assert sum(s.cls == "skidded" for s in one) > len(one) / 2 and not any(s.cls == "wedge" for s in one)


def test_a_washing_tail_shows_as_growth():
    g = {w: np.nanmedian([s.signals["slip_growth_outside_deg"] for _, r in many("carve", 2, wash=w) for s in r]) for w in (0.0, 25.0)}
    assert g[25.0] - g[0.0] > 6


def test_rule():
    assert classify(1, 2)[0] == "carved" and classify(20, 4)[0] == "skidded" and classify(6, 1.0)[0] == "mixed"
    assert classify(6, 5)[0] == "unknown" and classify(20, 15)[0] == "unknown" and classify(np.nan, 1)[0] == "unknown"
    assert classify(-20, 3)[0] == "unknown"  # skis turned out of the turn: a bad fit, not a carve
    assert classify(2, 2, 30, 4)[0] == "wedge" and classify(2, 2, 30, 20)[0] == "carved"
    assert all(0 <= classify(s, e)[1] <= 1 for s in range(-10, 40, 5) for e in (0.5, 3, 9))


def test_unlinked_turn_alone():
    m = draw("skid", np.random.default_rng(9), beta=25.0)
    rec, clocks, att, turns = sense(m, "g1", np.random.default_rng(9))
    r = skid(rec, clocks, att, [TurnSeg(turns[2].t0, turns[2].t1, turns[2].dir, 1.0)])
    assert len(r) == 1 and np.isfinite(r[0].signals["slip_deg"])


@pytest.mark.data
@pytest.mark.slow
def test_real_labelled_recordings():
    from labelled import slip_by_recording
    _, s = slip_by_recording(out=lambda x: None)
    assert s["auc"] > 0.85 and s["swapped"] == 0


def test_empty_half_turn_is_unknown_without_a_numeric_warning():
    from edgehold.analysis.skid import _one
    # A gap below MAX_BRIDGE still leaves the entire second half unsampled.
    t = np.r_[np.arange(0., 1.31, .01), np.arange(1.75, 2., .01)]
    xyz = np.zeros((len(t), 3))
    boot = (t, xyz + [0, 0, 9.81], xyz, (t > 1.5).astype(int), np.array([1., 0, 0]), 1.)
    with np.errstate(invalid="raise"):
        r = _one({"left": boot}, [TurnSeg(1., 1.65, "left", 1.)], 0, None)
    assert r.cls == "unknown" and "missing" in r.reason
