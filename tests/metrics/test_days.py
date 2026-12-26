"""What surrounds a clean run: a sensor clipped on again, one clock for all, waits, lifts, walks, and one number of turns. Every case failed before b2-metrics (review/r-est 3, 6, 7, 8)."""
import json
import re
from types import SimpleNamespace as N

import numpy as np
import pytest

import days
from edgehold.analysis import align, metrics as M, pipeline, skid, turns
from edgehold.analysis.types import ClockFit
from edgehold.recording import read_skr
from edgehold.report import METRICS, Change, Metric, RunReport, Turn, number_turns, run_report, to_json
from edgehold.sim.scenarios.draw_cases import turn_run


@pytest.fixture(scope="module")
def gentle():
    """A parallel skier whose first run holds a flat reference, and two more runs with the same sensors."""
    out, setup = [], None
    for k in range(3):
        r = days.band(turn_run(10, k, "healthy", 0.5, 104.0, "gentle", flat_reference=k == 0), 1000 + k, **(dict(setup=setup) if setup else {}))
        setup = r.truth["setup"]
        out.append(r)
    return out


def test_a_sensor_clipped_on_again_drops_the_old_zero_and_asks(gentle):
    first, = pipeline.analyse(gentle[0].recording)
    assert first.reference == "flat" and first.mount_id == "day/0" and not first.checks
    hist = [first]
    for r in gentle[1:]:
        hist += pipeline.analyse(read_skr(days.rolled(r, "right", -15.0)), hist)
    a, b = hist[1:]
    assert [c.code for c in a.checks] == ["moved"] and a.checks[0].side in ("right", "") and "clipped on again" in a.checks[0].text
    assert a.mount_id == b.mount_id == "day/0+1" and not b.checks  # asked once
    for x in (a, b):
        assert x.reference != "flat" and not x.metrics["wedge_deg"].valid and x.metrics["wedge_deg"].value is None
    assert run_report(to_json(a)).checks == a.checks


def test_a_sensor_that_stayed_keeps_the_flat_zero(gentle):
    hist = pipeline.analyse(gentle[0].recording)
    for r in gentle[1:]:
        hist += pipeline.analyse(r.recording, hist)
    assert [x.reference for x in hist] == ["flat"] * 3 and not any(x.checks for x in hist) and {x.mount_id for x in hist} == {"day/0"}
    assert all(abs(x.metrics["wedge_deg"].value) < 4 for x in hist if x.metrics["wedge_deg"].valid)


def test_a_sensor_that_slips_during_the_run_is_reported():
    r = days.band(turn_run(1, 1, "healthy", 0.5, 104.0, "normal", flat_reference=False), 1001)
    turn = days.rolled(r, "right", 25.0)
    mid = r.recording.stream("right").t.mean()
    a, b = read_skr(r.skr), read_skr(turn)
    s, q = a.stream("right"), b.stream("right")
    late = s.t > mid
    s.acc[late], s.gyro[late] = q.acc[late], q.gyro[late]
    x, = pipeline.analyse(a)
    assert [c.code for c in x.checks] == ["slipped"] and 0 < x.checks[0].t < x.duration_s and not x.mount
    assert not any(x.metrics[n].valid for n in M.TILT) and x.metrics["turn_duration_s"].valid


def fake(shift, mount=True, **q):
    return {s: N(quality=dict(zero_shift_deg=z, mount=dict(reference="flat"), **q)) for s, z in shift.items()}


def test_a_wedge_is_not_a_moved_sensor():
    assert pipeline._moved(fake(dict(left=10.0, right=-10.0))) == []  # both skis tipped inwards: that is what the flat reference is for
    assert pipeline._moved(fake(dict(left=1.0, right=15.0))) == ["right"] and pipeline._moved(fake(dict(left=-9.0, right=-8.0))) == [""]
    assert pipeline._moved(fake(dict(left=1.0, right=2.0))) == [] and pipeline._moved(fake(dict(left=0.0, right=9.0), zero_shift_err_deg=9.0)) == []
    assert pipeline._moved(fake(dict(left=0.0, right=0.0), axis_shift_deg=20.0, axis_shift_err_deg=5.0)) == ["left", "right"]


def test_a_flat_reference_taken_after_the_button_is_carried_on():
    flat = {s: dict(reference="flat") for s in ("left", "right")}
    later = N(head=dict(session="2027-01-10"), events=[dict(type="mount_changed", t_host_ns=int(1e12))])  # the app repeats the event in every file of that day
    old, new = (RunReport("r", "", 1, 1, "flat", True, mount_id=i, mount=flat) for i in ("2027-01-10/0", "2027-01-10/1"))
    here = pipeline._mount_id(later, 2000.0, [old, new])
    assert here == "2027-01-10/1" and pipeline._flat_mount(here, [old, new]) is flat and pipeline._flat_mount(here, [old]) is None


def test_skid_uses_the_same_clock_as_everybody_else():
    t = np.arange(0, 100, 0.01)
    s = N(t=t, epoch=np.ones(len(t), int), segment=np.zeros(len(t), int), side="left")
    c = [ClockFit("left", 1, 10.0, 1.0, .01, -np.inf, 40.0), ClockFit("left", 1, 10.243, 1.0, .01, 40.0, np.inf)]
    a = skid.host_time(s, c)
    assert np.array_equal(a, align.to_host(c, s)[0]) and a[0] == 10.0 and a[-1] == pytest.approx(t[-1] + 10.243)


@pytest.mark.data
def test_skid_clock_on_the_real_leg_run():
    from edgehold.data.manifest import load
    rec = load("leg", only="run1")[0].recording
    ck = align.align(rec)
    for s in align.boots(rec):
        assert np.nanmax(abs(skid.host_time(s, ck) - align.to_host(ck, s)[0])) == 0  # was 177 and 243 ms


# ---- descents

def test_waits_do_not_make_runs_and_lifts_do():
    r = days.band(days.pieces(3), 3)
    got = pipeline.analyse(r.recording)
    assert len(got) == 1 and got[0].metrics["turn_count"].value >= 33 and got[0].levels["boot_lag_s"].state == "unknown"
    r = days.band(days.pieces(3, n=2, wait=90, lift=True), 3)
    a, b = pipeline.analyse(r.recording)
    assert a.descent != b.descent and b.height[0] - a.height[1] > 25


def rep(i, descent, lag=0.2):
    m = {n: Metric(None, False, "") for n in METRICS} | dict(boot_lag_s=Metric(lag, n=20, sd=.05), turn_duration_s=Metric(2.0, n=20, sd=.1), rhythm_cv=Metric(.1, n=20))
    return RunReport(f"r{i}", "", 60, 1, "boot", True, m, mount_id="d/0", descent=descent)


def test_pieces_of_one_descent_count_once():
    one = [rep(0, "a"), rep(1, "a"), rep(2, "a")]
    assert M.against(one[2], one[:2]).levels["boot_lag_s"].state == "unknown" and one[2].changes["rhythm_cv"].state == "unknown"
    three = [rep(0, "a"), rep(1, "a"), rep(2, "b"), rep(3, "c")]
    v = M.against(three[3], three[:3]).levels["boot_lag_s"]
    assert v.state == "present" and v.runs == ["r1", "r2", "r3"]


def test_a_level_ends_when_the_fault_does():
    h = [rep(0, "a", .4), rep(1, "b", .4), rep(2, "c", 0.0)]
    v = M.against(h[2], h[:2]).levels["boot_lag_s"]
    assert v.state == "absent" and v.value > .2


def test_a_wait_across_two_files_is_one_descent():
    a = RunReport("a", "2027-01-10T10:00:00Z", 60, 1, "boot", True, descent="a", height=[2000., 1900.])
    for start, h, same in (("10:03:00", [1899., 1800.], True), ("10:20:00", [1902., 1800.], True), ("10:03:00", [1995., 1900.], False), ("10:03:00", [], True), ("10:09:00", [], False)):
        r = RunReport("b", f"2027-01-10T{start}Z", 60, 1, "boot", True)
        rec = N(gnss=np.array([[t, 0, 0, z, 5, 0, 0, 0, 0] for t0, z in zip((0, 60), h) for t in (t0, t0 + 1)], float).reshape(-1, 9))
        pipeline._descent(rec, r, 0.0, 60.0, [a])
        assert (r.descent == "a") == same, (start, h)


@pytest.mark.parametrize("phone", [True, False])
def test_a_walk_is_not_a_run(phone):
    for seed in (0, 1):
        r = days.band(days.walk_only(seed), seed)
        rec = read_skr(r.skr if phone else days.edit(r.skr, keep=lambda kind, side: kind not in (b"GNSS", b"BARO")))
        assert (len(rec.gnss) > 0) == phone and pipeline.analyse(rec) == []


@pytest.mark.parametrize("phone", [True, False])
def test_a_run_after_a_walk_is_found(phone):
    """Slow turns after two minutes on foot: forward was learned from the walk, came out backwards, and the run was lost."""
    r = days.band(days.walk_and_run(4), 4)
    got = pipeline.analyse(read_skr(r.skr if phone else days.edit(r.skr, keep=lambda kind, side: kind not in (b"GNSS", b"BARO"))))
    assert len(got) == 1 and 10 <= got[0].metrics["turn_count"].value <= 13 and got[0].metrics["rhythm_cv"].value < 0.15


# ---- one number of turns, and nothing that is only research

def test_one_number_of_turns():
    x = [Turn(i, 2. * i, 2. * i + 2, "left", {}, e) for i, e in enumerate(("low_confidence", "entry", "", "gap", "", "rough", "", "exit"))]
    assert number_turns(x) == 5 and [t.number for t in x] == [None, None, 1, 2, 3, 4, 5, None]


def test_report_names_no_other_number_of_turns(gentle):
    r, = pipeline.analyse(gentle[1].recording)
    n = r.metrics["turn_count"].value
    assert n == len([t for t in r.turns if t.number]) == max(t.number for t in r.turns if t.number)
    assert [int(x) for note in r.notes for x in re.findall(r"(\d+) turns? ?", note)] == [n] and run_report(to_json(r)).turns[2].number == r.turns[2].number


def test_research_numbers_are_printed_only_on_request(gentle):
    r, = pipeline.analyse(gentle[1].recording)
    hidden = [n for n, q in METRICS.items() if q[2] == "research"]
    r.steeper = {n: Change("up", 5.0, 1.0, ["x"], "") for n in hidden}
    r.levels = {}
    assert not any(n in pipeline.text(r) for n in hidden) and "slip_growth_deg" in pipeline.text(r, research=True)
    assert "skid_index" in pipeline.text(r, research=True) and json.loads(to_json(r))


# ---- sensors on the wrong boots

def pair(i, lag, inside=1.0, checks=()):
    r = rep(i, f"d{i}", lag)
    r.metrics["inside_ski_slope"] = Metric(inside, n=20, sd=.1)
    r.checks = list(checks)
    return r


def test_exchanged_sensors_are_asked_about_and_never_coached():
    """A stem of +200 ms read -200 ms with the sensors exchanged, without a word."""
    day = []
    for i in range(4):
        day.append(M.against(pair(i, -.2, .95), day))
    assert not day[0].checks and all([c.code for c in r.checks] == ["left_right"] and "left and right" in r.checks[0].text for r in day[1:])
    assert all(not r.metrics[n].valid for r in day[1:] for n in M.PAIR) and day[3].levels["boot_lag_s"].state == "unknown"
    assert [c.code for c in M.against(pair(0, -.4), []).checks] == ["left_right"]  # so large that one run is enough
    assert [c.code for c in M.against(pair(1, 0.0, 1.8), [pair(0, 0.0, 1.7)]).checks] == ["left_right"]  # an inside ski at 55 to 60 %, exchanged


def test_a_stem_is_not_an_exchange():
    """Edited real motion, stem of 0.13 s in 1.8 s turns: the true inside slope is 2.95."""
    assert not M.against(pair(0, .19, 2.9), []).checks and M.against(pair(0, .19, 2.9), []).metrics["boot_lag_s"].valid


def test_ordinary_runs_are_not_asked_about():
    for lags in ((-.05, -.07, -.05), (-.16, .02, -.08), (-.1, -.1, -.1), (.2, .2, .2), (0, 0, -.09)):
        day = []
        for i, x in enumerate(lags):
            day.append(M.against(pair(i, x, 1.1), day))
        assert not any(r.checks for r in day), lags


def test_exchanged_streams_through_the_chain():
    r = days.band(turn_run(3, 0, "stem", 1.0, 104.0), 5)
    flip = dict(left="right", right="left")
    skr = days.edit(r.skr, head=lambda h: dict(h, streams=[dict(s, side=flip[s["side"]]) for s in h["streams"]]))
    ok, = pipeline.analyse(r.recording)
    bad, = pipeline.analyse(read_skr(skr))
    assert ok.metrics["boot_lag_s"].value > .15 and not ok.checks
    assert [c.code for c in bad.checks] == ["left_right"] and not bad.metrics["boot_lag_s"].valid


def test_a_bridged_hole_is_said_and_drawn_open():
    r = days.band(turn_run(1, 1, "healthy", 0.5, 104.0, "normal", flat_reference=False), 1001, off=("loss", "outage"))
    lost = [0]

    def keep(kind, side):
        lost[0] += kind == b"IMU_" and side == "left"
        return not (kind == b"IMU_" and side == "left" and lost[0] in (120, 160))
    x, = pipeline.analyse(read_skr(days.edit(r.skr, keep=keep)))
    assert len(x.gaps) == len(x.bridged) == 2 and all(b[2] == "left" and 0.02 < b[1] - b[0] < 0.33 and 1 < b[3] < 8 for b in x.bridged)
    left = next(t for t in x.traces if t.side == "left")
    assert all(v is None for a, b, _ in x.gaps for t, v in zip(left.t, left.deg) if a < t < b) and "bridged" in x.notes[-1]
    assert run_report(to_json(x)).bridged == x.bridged
