"""The four faults of review/r-est.md that sat in attitude.py. Every test here failed on commit 387f7cb (those on slips and carried
mountings because there was nothing that could say so). Where the estimator is not sure it may refuse; it may not be wrong."""
import numpy as np
import pytest
from motions import about, append, band, one_stand, skidded, turn_sensor, walk_and_ski, walk_only

from edgehold.analysis.align import align
from edgehold.analysis.attitude import attitude, learn_mount
from edgehold.data import DATA
from edgehold.frames import qmatrix
from edgehold.motion import Motion, linked_turns
from edgehold.recording import read_skr
from edgehold.validate.rungs.r5e_suit import travel_errors, turn_peaks

SIDES = ("left", "right")


def solve(skr, phone=True, **kw):
    rec = read_skr(skr) if isinstance(skr, bytes) else skr
    if not phone:
        rec.gnss = rec.gnss[:0]
    return attitude(rec, align(rec), **kw)


def axis_off(a, r, side):
    x = qmatrix(np.array(r.truth["boots"][side]["q_ci"])).T[:, 0]
    return np.degrees(np.arccos(np.clip(a[side].axis @ x, -1, 1)))


def travel_off(a, r, side):
    m, i = r.motion, SIDES.index(side)
    return float(np.median(travel_errors(turn_peaks(a[side].t, a[side].tilt, np.interp(a[side].t, m.t, m.edge[:, i]), m.turns))))


def shown(a, side):
    return a[side].reference != "none" and "edge_travel_deg" not in a[side].quality["withheld"]


# ------------------------------------------------------------ 1. walking in the same file
@pytest.mark.parametrize("seed,where,phone", [(0, "before", True), (1, "after", False), *(pytest.param(s, w, p, marks=pytest.mark.slow) for s in (2, 3, 4) for w in ("before", "after") for p in (True, False))])
def test_two_minutes_of_walking_do_not_turn_the_axis(seed, where, phone):
    r = band(walk_and_ski(seed, 120, where), seed)
    a = solve(r.skr, phone)
    for s in SIDES:
        assert a[s].reference == "none" or axis_off(a, r, s) < 10, (s, axis_off(a, r, s))
    assert any(shown(a, s) for s in SIDES)
    assert all(abs(travel_off(a, r, s)) < 4 for s in SIDES if shown(a, s))


@pytest.mark.parametrize("phone", [True, False])
def test_a_walk_alone_teaches_nothing(phone):
    a = solve(band(walk_only(2, 120), 2).skr, phone)
    assert all(x.reference == "none" and x.quality["mount"] is None and "edge_travel_deg" in x.quality["withheld"] for x in a.values())


@pytest.mark.data
@pytest.mark.slow
@pytest.mark.parametrize("minutes", [2, 5])
@pytest.mark.parametrize("name", ["A1", "B1", "C1"])
def test_walking_beside_real_giant_slalom(name, minutes):
    m = Motion.load(DATA / f"derived/gs/{name}.motion.npz")
    r = band(m, 1)
    w = band(walk_only(1, 60 * minutes), 1, chatter=0.0, setup=r.truth["setup"])
    for skr in (append(w.skr, r.skr, 60 * minutes + 12 - float(m.t[0])), append(r.skr, w.skr, float(m.t[-1]) + 4)):
        for phone in (True, False):
            a = solve(skr, phone)
            for s in SIDES:
                assert a[s].reference == "none" or axis_off(a, r, s) < 10


# ------------------------------------------------------------ 2. skidded turns and the forward bend of the cuff
@pytest.mark.parametrize("seed", range(5))
def test_skidded_turns_do_not_read_too_much_edge(seed):
    r = band(skidded(seed), seed)
    a = solve(r.skr)
    for s in SIDES:
        assert not shown(a, s) or abs(travel_off(a, r, s)) < 4 and axis_off(a, r, s) < a[s].quality["axis_err_deg"]
        assert a[s].quality["axis_err_deg"] > 5  # small tilts cannot fix the axis better than this, and the code has to say so
    assert any(shown(a, s) for s in SIDES)


@pytest.mark.slow
@pytest.mark.parametrize("bend,phase", [(0, None), (10, None), (3, 0), (3, 45), (3, 90), (3, 135), (3, 180)])
def test_size_and_phase_of_the_bend(bend, phase):
    """The size of the bend is a guess. 10 deg is twice our sensor model, and there travel may be up to 5 deg off."""
    flex = dict(pitch_load_deg=float(bend)) if phase is None else dict(pitch_deg=float(bend), pitch_phase_deg=float(phase))
    for seed in range(3):
        r = band(skidded(seed), seed, flex=flex)
        a = solve(r.skr)
        assert all(abs(travel_off(a, r, s)) < (5 if bend == 10 else 4) for s in SIDES if shown(a, s))


# ------------------------------------------------------------ 3. one stand is not many
@pytest.mark.parametrize("minutes,shuffle", [(10, ()), pytest.param(10, (25, -35, 40, -25), marks=pytest.mark.slow), pytest.param(20, (), marks=pytest.mark.slow)])
def test_one_stand_is_no_flat_reference(minutes, shuffle):
    a = solve(band(one_stand(3, minutes, shuffle), 3).skr)
    assert all(x.reference != "flat" and "wedge_deg" in x.quality["withheld"] for x in a.values())


@pytest.mark.slow
def test_true_flat_references_are_found_and_right():
    """Skis flat at opposite headings before the run. Skier 1 on steep ground ends in a stop on edge: it lies on another slope and must not join in (once 8.6 deg off)."""
    from edgehold.sim.scenarios.draw_cases import turn_run
    found = []
    for seed in (0, 1, 2, 4):
        for ground in ("gentle", "steep"):
            r = band(turn_run(seed, 0, "healthy", .5, 104.0, ground, flat_reference=True), seed)
            a, m = solve(r.skr), r.motion
            for i, s in enumerate(SIDES):
                if a[s].reference == "flat":
                    p = [q for q in turn_peaks(a[s].t, a[s].tilt, np.interp(a[s].t, m.t, m.edge[:, i]), m.turns) if q]
                    middle = [np.median([q[j] for q in p if q[2] > 0]) + np.median([q[j] for q in p if q[2] < 0]) for j in (0, 1)]
                    found.append(np.degrees(middle[0] - middle[1]) / 2)
    assert len(found) >= 10 and np.abs(found).max() < 5


# ------------------------------------------------------------ 4. a sensor that slips
def turns(seed):
    return linked_turns(48.0, 208.0, 11.0, 4.0, np.radians(35), np.radians(45))


@pytest.mark.parametrize("axis", [(1, 0, 0), (0, 1, 0), (0, 0, 1)])
def test_a_sensor_that_turns_in_mid_run_is_noticed(axis):
    r = band(turns(0), 5)
    C = qmatrix(np.array(r.truth["boots"]["right"]["q_ci"]))
    still = solve(r.skr)
    assert all(x.quality["slip_t"] is None and x.quality["trust"] == "ok" for x in still.values())
    a = solve(turn_sensor(r.skr, "right", C.T @ about(axis, 20) @ C, 24.0))["right"]
    q = a.quality
    assert a.reference == "none" and q["trust"] == "no" and abs(q["slip_t"] - 24) < 10 and 10 < q["slip_deg"] < 35
    assert "moved" in q["reasons"][0] and {"boot_lag_s", "inside_ski_slope", "edge_travel_deg"} <= set(q["withheld"]) and q["mount"] is None


@pytest.mark.data
@pytest.mark.parametrize("name", ["run1", "run2"])
def test_slips_on_real_boots(name):
    """Real recordings, one sensor turned by calculation in mid-run: 20 deg either way, about each axis. The untouched files must stay quiet."""
    skr = (DATA / f"derived/boots/{name}.skr").read_bytes()
    a = solve(skr)
    assert all(x.quality["slip_t"] is None for x in a.values())
    mid = dict(run1=88.0, run2=33.0)[name]
    for s in SIDES:
        x, up = a[s].axis, read_skr(skr).stream(s).acc.mean(0)
        y = np.cross(up, x)
        for axis in (x, y, np.cross(x, y)):
            for deg in (20, -20):
                assert solve(turn_sensor(skr, s, about(axis, deg), mid))[s].quality["slip_t"] is not None, (s, axis, deg)


@pytest.mark.data
@pytest.mark.slow
@pytest.mark.parametrize("name", ["A1", "A2", "A3", "B1", "B2", "C1"])
def test_no_slip_is_seen_in_healthy_giant_slalom(name):
    """B1 with seed 0 once read a roll of 363 deg: a tilt trace that began a full turn off."""
    m = Motion.load(DATA / f"derived/gs/{name}.motion.npz")
    for seed in range(2):
        assert all(x.quality["slip_t"] is None for x in solve(band(m, seed).skr).values())


# ------------------------------------------------------------ what b2-metrics reads
def test_a_carried_mounting_that_no_longer_fits():
    r = band(turns(0), 6)
    mount = learn_mount([r.recording], [align(r.recording)])
    C = qmatrix(np.array(r.truth["boots"]["right"]["q_ci"]))
    same = solve(r.skr, mount=mount)
    assert not any(x.quality["moved"] for x in same.values()) and all(abs(x.quality["zero_shift_deg"]) < 2 for x in same.values())
    a = solve(turn_sensor(r.skr, "right", C.T @ about((1, 0, 0), 15) @ C, -1.0), mount=mount)
    assert abs(abs(a["right"].quality["zero_shift_deg"]) - 15) < 3 and a["right"].quality["zero_shift_err_deg"] < 10
    assert abs(a["left"].quality["zero_shift_deg"]) < 2 and not a["right"].quality["moved"]  # a roll leaves the axis where it was
    a = solve(turn_sensor(r.skr, "right", C.T @ about((0, 0, 1), 30) @ C, -1.0), mount=mount)
    assert a["right"].quality["moved"] and a["right"].quality["trust"] == "unsure" and "clipped on again" in a["right"].quality["reasons"][0]
    assert not a["left"].quality["moved"]


def test_a_mounting_is_carried_into_files_that_repeat_an_old_event():
    """The phone writes every earlier mount_changed into each new file, so a later file starts in its second mounting period."""
    r = band(turns(0), 7)
    mount = learn_mount([r.recording], [align(r.recording)])
    for x in mount.values():  # a little off, so that "carried" differs from "learned again"
        x["axis"] = (np.array(x["axis"]) @ about(x["left"], 4)).tolist()
    rec = read_skr(r.skr)
    rec.events = [dict(type="mount_changed", t_host_ns=-int(1e12))]
    a = attitude(rec, align(rec), mount=mount)
    assert all(np.allclose(a[s].axis, mount[s]["axis"]) for s in SIDES)
