"""Exact values on drawn tilt curves: what each number means, what a crooked strap or a late clock does to it, and when it is withheld."""
import numpy as np
import pytest

from edgehold.analysis import metrics as M
from edgehold.analysis.types import TurnSeg
from edgehold.report import METRICS, Metric, RunReport

GRID = np.arange(0, 60, M.DT)


def drawn(period=4.0, edge=45.0, n=20, strap=(0.0, 0.0), inside=1.0, lag=0.0, clock=0.0, wedge=0.0, asym=0.0, gain=(1.0, 1.0)):
    """Both boots' tilt (deg), positive to the right. inside: how far the inside ski tips, as a share of the outside. lag: the new inside boot is that much later."""
    k = 2 * np.pi / period
    t0 = period / 4 + np.arange(n) * period / 2
    segs = [TurnSeg(float(a), float(a + period / 2), "right" if i % 2 == 0 else "left", 1.0, float(clock + (-lag if i % 2 == 0 else lag))) for i, a in enumerate(t0)]

    def boot(side):
        s = lag / 2 * np.sin(k * GRID) * (1 if side == "right" else -1)  # late into its inside turns, early into the others
        e = -edge * np.cos(k * (GRID - s - (clock / 2 if side == "left" else -clock / 2)))
        e = e + asym / 2 * np.abs(e) / edge
        inner = (e < 0) if side == "left" else (e > 0)
        return np.where(inner, inside, 1.0) * e
    L, R = boot("left"), boot("right")
    tilt = dict(left=gain[0] * (L + wedge) + strap[0], right=gain[1] * (R - wedge) + strap[1])
    psi = np.radians(35) * np.sin(k * GRID)
    return segs, tilt, dict(left=psi, right=psi)


def track(v=10.0):
    t = np.arange(0, 60.0)
    g = np.full((60, 9), np.nan)
    g[:, 0], g[:, 4], g[:, 1], g[:, 2] = t, v * np.cos(np.radians(14)), 46 - t * v * np.cos(np.radians(14)) / 111194.9, 7.0
    g[:, 3] = 2000 - t * v * np.sin(np.radians(14))
    return M.Track(g, np.empty((0, 3)), 0, 60)


def run(**kw):
    segs, tilt, head = drawn(**kw)
    return M.run_metrics(M.turn_metrics(segs, tilt, head, GRID, track()))


def test_plain_run():
    m = run()
    want = dict(turn_count=20, turn_duration_s=2.0, rhythm_cv=0.0, edge_travel_deg=45.0, speed_mps=10.0, turn_radius_m=10 * 2 / np.radians(70), boot_lag_s=0.0,
                inside_ski_slope=1.0, wedge_deg=0.0, lr_edge_diff_deg=0.0, edge_build_frac=1 / 6, edge_rate_dps=45 * np.pi / 2, peak_edge_deg=45.0)
    for k, v in want.items():
        assert m[k].valid and m[k].value == pytest.approx(v, abs=0.012 * max(1, abs(v))), k
    assert track().slope_deg() == pytest.approx(14, abs=0.05)


def test_crooked_straps_change_nothing_they_should_not():
    a, b = run(inside=0.8), run(inside=0.8, strap=(20, -10))
    assert abs(a["edge_travel_deg"].value - b["edge_travel_deg"].value) < 0.5
    assert abs(a["inside_ski_slope"].value - b["inside_ski_slope"].value) < 0.02 and abs(b["boot_lag_s"].value - a["boot_lag_s"].value) < 0.003
    assert b["wedge_deg"].value == pytest.approx(15, abs=1)  # which is why wedge needs a flat reference


@pytest.mark.parametrize("s", [0.5, 0.6, 0.8, 1.0, 1.2])
def test_flat_inside_ski(s):
    m = run(inside=s, gain=(1.1, 0.95))  # unequal gyros drop out between left and right turns
    assert m["inside_ski_slope"].value == pytest.approx(s, abs=0.03)
    assert m["edge_travel_deg"].value == pytest.approx(45 * (1 + s) / 2 * 1.025, abs=0.6)


def test_late_inside_boot_is_not_a_clock_error():
    """How much of a lag is read depends on how the late boot catches up: 60 to 100 %."""
    late, clock = run(lag=0.12), run(clock=0.12)
    assert 0.06 < late["boot_lag_s"].value < 0.13 and clock["boot_lag_s"].value == pytest.approx(0, abs=0.003)
    assert late["inside_ski_slope"].value > 0.95 and clock["inside_ski_slope"].value == pytest.approx(1, abs=0.03)
    assert abs(run(inside=0.55)["boot_lag_s"].value) < 0.02  # a flat inside ski is not a late one
    segs, tilt, head = drawn()
    assert M.turn_metrics(segs, tilt, head, GRID, track(), clock_err_s=0.3)[3].metrics["boot_lag_s"].reason == M.NO_CLOCK


def test_wedge_and_true_asymmetry_are_seen_with_a_true_zero():
    assert run(wedge=7)["wedge_deg"].value == pytest.approx(7, abs=0.3)
    assert run(wedge=7, inside=0.8)["wedge_deg"].value == pytest.approx(7, abs=1.0)
    m = run(asym=8)
    assert m["lr_edge_diff_deg"].value == pytest.approx(8, abs=0.3) and abs(m["wedge_deg"].value) < 0.5


def test_nothing_is_bridged():
    segs, tilt, head = drawn()
    tilt["left"][(GRID > 7.0) & (GRID < 8.3)] = np.nan  # turn 3 runs from 7 to 9 s; one half of it would be enough for wedge and inside ski, a third is not
    t = M.turn_metrics(segs, tilt, head, GRID, None)
    assert not t[3].metrics["wedge_deg"].valid and t[10].metrics["wedge_deg"].valid and t[3].metrics["wedge_deg"].reason == M.GAP and t[3].metrics["edge_travel_deg"].valid  # the other boot is whole
    assert t[3].metrics["speed_mps"].reason == M.NO_SPEED
    x = M.on_grid(np.r_[0:200, 300:500] / 100, np.ones(400), np.repeat([0, 1], 200), GRID)
    assert np.isnan(x[(GRID > 2.0) & (GRID < 2.99)]).all() and np.isfinite(x[GRID < 1.98]).all()


def test_unknown_clock_time_is_a_hole():
    t = np.arange(0, 20, 0.02)
    t[400:600] = np.nan
    x = M.on_grid(t, np.ones(1000), np.zeros(1000, int), GRID)
    assert np.isnan(x[(GRID > 8) & (GRID < 12)]).all() and np.isfinite(x[(GRID < 7.9) | ((GRID > 12.1) & (GRID < 19.9))]).all()


def test_excluded_turns_do_not_count_and_few_turns_are_withheld():
    segs, tilt, head = drawn(n=20)
    segs[4].excluded, segs[9].excluded = "gap", "low_confidence"
    segs[4].t1 += 0.2
    m = M.run_metrics(M.turn_metrics(segs, tilt, head, GRID, track()))
    assert m["turn_count"].value == 19 and m["turn_duration_s"].n == 18 and m["turn_duration_s"].value == pytest.approx(2) and m["rhythm_cv"].value == pytest.approx(0)
    m = M.run_metrics(M.turn_metrics(segs[:3], tilt, head, GRID, track()))
    assert m["rhythm_cv"].reason == "Only 3 clean turns in this run; this needs 8" and m["turn_duration_s"].valid
    m = M.run_metrics([])
    assert m["turn_count"].value == 0 and not any(q.valid for n, q in m.items() if n != "turn_count")


def test_one_boot_and_no_gyro():
    segs, tilt, head = drawn()
    m = M.run_metrics(M.turn_metrics(segs, dict(left=tilt["left"]), head, GRID, None))
    assert m["edge_travel_deg"].value == pytest.approx(45, abs=0.2) and {m[k].reason for k in ("boot_lag_s", "inside_ski_slope", "wedge_deg")} == {M.ONE_BOOT}
    m = M.run_metrics(M.turn_metrics(segs, {}, {}, GRID, track()))
    assert {k for k, q in m.items() if q.valid} == {"turn_count", "turn_duration_s", "rhythm_cv", "speed_mps"} and m["edge_travel_deg"].reason == M.NO_GYRO


# ---- comparison

def report(i, mount="a", slope=15.0, reference="boot", **v):
    base = dict(turn_duration_s=(2.0, .3), edge_travel_deg=(45, 5), speed_mps=(10, 1), turn_radius_m=(16, 3), rhythm_cv=(.15, None), boot_lag_s=(.01, .05), inside_ski_slope=(.95, .15))
    return RunReport(f"r{i}", "", 60, 1, reference, True, {k: Metric(x, n=20, sd=s) for k, (x, s) in (base | v).items()}, mount_id=mount, slope_deg=slope)


def test_change_needs_the_limit_and_the_spread():
    a = report(0)
    f = lambda **v: M.against(report(1, **v), [a]).changes["edge_travel_deg"]
    assert f(edge_travel_deg=(48, 5)).state == "same" and f(edge_travel_deg=(54, 5)).state == "up" and f(edge_travel_deg=(36, 5)).state == "down"
    noisy = f(edge_travel_deg=(52, 14))
    assert noisy.state == "same" and noisy.limit > METRICS["edge_travel_deg"][1] and noisy.reason == "No clear difference"
    assert M.against(report(0), []).changes["rhythm_cv"].reason == "This is the first run to compare with"


def test_only_alike_runs_are_compared():
    a = report(0)
    for kw, word in ((dict(speed_mps=(13, 1)), "speed"), (dict(slope=22.0), "slope"), (dict(turn_duration_s=(2.7, .3)), "turn time"), (dict(turn_radius_m=(25, 3)), "turn size")):
        c = M.against(report(1, **kw), [a]).changes["rhythm_cv"]
        assert c.state == "unknown" and word in c.reason
    c = M.against(report(1, mount="b"), [a]).changes
    assert c["edge_travel_deg"].state == "unknown" and "clipped" in c["edge_travel_deg"].reason and c["rhythm_cv"].state == "same"
    c = M.against(report(1, reference="flat", wedge_deg=(1, 1)), [report(0, wedge_deg=(1, 1))]).changes  # a new zero matters to a wedge, not to edge travel
    assert "zero" in c["wedge_deg"].reason and c["edge_travel_deg"].state == "same"
    assert M.against(report(1, speed_mps=(12, .5)), [a]).changes["speed_mps"].state == "up"  # a quantity is not held against itself


def test_trends_and_levels_need_three_runs():
    late = [report(i, boot_lag_s=(.15, .04)) for i in range(4)]
    for i in (0, 1):
        r = M.against(late[i], late[:i])
        assert r.levels["boot_lag_s"].state == "unknown" and r.changes["boot_lag_s"].state == "unknown"
    r = M.against(late[3], late[:3])
    assert r.levels["boot_lag_s"].state == "present" and len(r.levels["boot_lag_s"].runs) == 3 and r.changes["boot_lag_s"].state == "same"  # always there: no change
    assert r.levels["inside_ski_slope"].state == "absent" and r.levels["wedge_deg"].state == "unknown"
    assert set(r.changes) == {"turn_duration_s", "edge_travel_deg", "speed_mps", "rhythm_cv", "boot_lag_s", "inside_ski_slope", "wedge_deg", "lr_edge_diff_deg"}


def test_steeper_against_the_skiers_own_gentle_runs():
    skid = lambda v: dict(skid_index=(v, .08))
    gentle = [report(i, slope=11, **skid(.03)) for i in range(2)]
    a = M.against(report(5, slope=19, **skid(.25)), gentle)
    assert a.steeper["skid_index"].state == "up" and a.steeper["skid_index"].reason == "" and a.steeper["edge_travel_deg"].state == "same" and a.changes["rhythm_cv"].state == "unknown"
    b = M.against(report(5, slope=19, speed_mps=(13, 1), **skid(.25)), gentle)
    assert b.steeper["skid_index"].reason == "Your speed changed too, so the slope may not be the cause"
    assert M.against(report(5, slope=12, **skid(.25)), gentle).steeper["skid_index"].reason == "No earlier run on gentler ground"


def test_a_run_value_without_clear_single_turns_can_be_compared():
    """Boards #583 and #587: skid_index of a run may be valid although no single turn was; n was 0 then, and the next steeper run crashed the whole report."""
    old, new = [report(i, slope=8, skid_index=(.05, None)) for i in range(2)], report(3, slope=15, skid_index=(.3, None))
    for r in (*old, new):
        r.metrics["skid_index"].n = 0
    assert M.against(new, old).steeper["skid_index"].state == "up"


def test_extra_turning_sees_a_tail_that_washes_out():
    """A carve at any speed reads 0; a tail that swings by 15 deg over the second half of the turn reads about half of that, whatever the edge does."""
    u = np.arange(0, 100) / 100
    for edge, v in ((30, 8), (55, 8), (55, 16)):
        th = np.radians(edge) * np.sin(np.pi * u) ** 0.5
        carve = np.cumsum(v / (15 * np.cos(th))) * M.DT
        swing = np.radians(15) * np.clip(2 * u - 1, 0, 1)
        for sg in (1, -1):
            assert abs(M.extra_turning(sg * np.degrees(th), -sg * carve, 0, 100, sg).value) < 0.7
            assert 4 < M.extra_turning(sg * np.degrees(th), -sg * (carve + swing), 0, 100, sg).value < 8.5


def test_wedge_turns_give_no_false_fault_and_skids_no_false_edge():
    m = run(inside=0.6)
    m["skid_class"] = Metric("wedge", n=20)
    M.by_kind_of_turn(m)
    assert not any(m[k].valid for k in ("boot_lag_s", "inside_ski_slope", "edge_travel_deg")) and m["rhythm_cv"].valid and "wedge" not in m["boot_lag_s"].reason
    skid, carve = report(1, edge_travel_deg=(60, 5), skid_class=("skidded", None)), report(0)
    assert M.against(skid, [carve]).changes["edge_travel_deg"].reason == "No similar earlier run: a different kind of turn"
    steep = report(2, slope=22, edge_travel_deg=(60, 5), skid_class=("skidded", None))
    assert M.against(steep, [carve]).steeper["edge_travel_deg"].state == "unknown"


def test_slowing_down_is_read_from_positions_too():
    """A phone's speed that wanders by 1 m/s within seconds must not turn a steady run into a braking one, nor hide a real slowing."""
    def fixes(fall, wander):
        t = np.arange(0, 30.0)
        v = 10 + fall * (t / 30 - .5)
        g = np.full((30, 9), np.nan)
        s = np.cumsum(np.r_[0, (v[1:] + v[:-1]) / 2])
        g[:, 0], g[:, 1], g[:, 2], g[:, 3], g[:, 4], g[:, 6] = t, 46 - s / 111194.9, 7.0, 2000 - s * .2, v + wander * np.where(t < 8, 1, np.where(t > 22, -1, 0)), 3.0
        return M.Track(g, np.empty((0, 3)), 0, 29).change(0, 29)
    steady, err = fixes(0.0, 1.3)
    assert abs(steady) < 0.9 and err < 1 and fixes(-4.0, 0.0)[0] < -3 and M.Track(np.empty((0, 9)), np.empty((0, 3)), 0, 29).change(0, 29) is None


def test_a_clear_wedge_is_not_hidden_by_a_lag():
    """Wedges of 15 deg were withheld on a third of the days because one boot seemed 0.1 s late. A stem alone must still not read as a wedge. With both, the wedge reads
    too large by what the stem adds, here 4.6 deg."""
    both, stem = run(wedge=15, lag=0.25), run(lag=0.35)
    assert both["boot_lag_s"].value > 0.1 and both["wedge_deg"].value == pytest.approx(17.5, abs=2.6)
    assert not stem["wedge_deg"].valid and not run(lag=0.5)["wedge_deg"].valid
