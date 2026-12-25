"""align.py and turns.py: exact on drawn turns, honest about clocks, silent where nobody turns, never across a gap."""
import copy
from types import SimpleNamespace as NS

import numpy as np
import pytest

from edgehold import fixture
from edgehold.analysis import align as A
from edgehold.analysis.turns import find_descents, find_turns
from edgehold.motion import Motion, linked_turns
from edgehold.recording import read_skr
from edgehold.sim.render import render
from edgehold.validate.rungs import r5b_turns as R

FIX = fixture.DIR


def found(rec):
    return find_turns(rec, A.align(rec))


def real(turns):
    return [x for x in turns if x.excluded != "low_confidence"]


def only_acc(rec):
    q = copy.copy(rec)
    q.streams = [copy.copy(s) for s in rec.streams]
    for s in q.streams:
        s.gyro = None
    return q


def one_boot(rec, side):
    q = copy.copy(rec)
    q.streams = [s for s in rec.streams if s.side == side]
    return q


# ---- turns

@pytest.mark.parametrize("sides", ["both", "left", "right"])
def test_fixture_is_exact_to_20_ms(sides):
    rec, m = read_skr(FIX / "linked_turns.skr"), Motion.load(FIX / "linked_turns.motion.npz")
    x = real(found(rec if sides == "both" else one_boot(rec, sides)))
    good = 0
    for t in m.turns:
        q = min(x, key=lambda q: abs(q.t0 - t["t0"]))
        if q.excluded == "gap":
            continue  # the lost block, or the end of the recording
        good += 1
        assert q.dir == t["dir"] and abs(q.t0 - t["t0"]) < 0.02 and abs(q.t1 - t["t1"]) < 0.02
    assert good >= (3 if sides == "right" else 5)


@pytest.mark.parametrize("grade", ["g1", "g2", "g3", "g4", "g5"])
def test_every_gyro_grade_finds_the_same_turns(grade):
    r = render(linked_turns(40.0), grade, seed=4, off=("outage", "loss"))
    x = [q for q in found(r.recording) if q.excluded == ""]
    want = [t for t in r.motion.turns if 5 < t["t0"] < 34]
    for t in want:
        q = min(x, key=lambda q: abs(q.t0 - t["t0"]))
        assert q.dir == t["dir"] and abs(q.t0 - t["t0"]) < 0.1


def test_direction_and_lag_signs():
    from edgehold.validate.rungs.r5e_lag import errors
    for lag in (-0.08, 0.12):  # positive: the right boot is later
        e, _ = errors(linked_turns(40.0), lag, "g2", 3, None)
        assert len(e) > 8 and np.abs(e).max() < 0.03


def test_accelerometer_only_counts_brisk_turns():
    """Drawn turns at constant speed on a slope still load and unload. Direction is not asked for: it cannot be known."""
    r = render(linked_turns(60.0, speed=12, period=4.0), "g6", seed=2, off=("outage", "loss"))
    x = real(found(r.recording))
    inside = [q for q in x if 6 < q.t0 < 54]
    assert 22 <= len(inside) <= 26 and max(q.confidence for q in x) <= 0.7


def test_nothing_is_bridged():
    """Both boots silent for 3 s: no turn may contain any of it, unless it is marked 'gap'."""
    m = linked_turns(60.0)
    r = render(m, "g2", seed=1, off=("loss", "outage")).recording
    for s in r.streams:
        th, _ = A.to_host(A.align(r), s)
        k = (th < 30) | (th > 33)
        for f in ("t", "t_raw", "acc", "index", "epoch", "clipped", "temp_c", "gyro"):
            setattr(s, f, getattr(s, f)[k])
        s.segment = np.r_[0, np.cumsum(np.diff(s.index) > 1)]
    x = real(found(r))
    assert not [q for q in x if q.t0 < 32.9 and q.t1 > 30.1]
    assert {q.excluded for q in x if 26 < q.t0 < 35} >= {"gap"}
    assert all(q.t1 > q.t0 for q in x) and all(a.t1 <= b.t0 + 0.03 for a, b in zip(x[:-1], x[1:]))


@pytest.mark.parametrize("case", ["glide", "chairlift", "surface_lift", "skating", "traverse"])
def test_no_turns_where_nobody_turns(case):
    from edgehold.sim import scenarios
    m = scenarios.make("drawn", case, seed=5)
    for g in ("g2", "g5", "g6"):
        r = render(m, g, seed=5)
        x = [q for q in found(r.recording) if q.excluded == "" and not any(min(q.t1, t["t1"]) > max(q.t0, t["t0"]) for t in r.motion.turns)]
        assert len(x) / (m.t[-1] / 60) < 1, (case, g, x)


def test_wedge_turns_are_found():
    from edgehold.sim import scenarios
    k = n = 0
    for seed in range(3):
        r = render(scenarios.make("drawn", "wedge", "strong", seed=seed), "g3", seed=seed)
        x = real(found(r.recording))
        half = 0.5 * np.median([t["t1"] - t["t0"] for t in r.motion.turns])
        k += sum(any(q.dir == t["dir"] and abs(q.t0 - t["t0"]) < half for q in x) for t in r.motion.turns)
        n += len(r.motion.turns)
    assert k / n > 0.8


def test_small_and_empty_recordings():
    for seconds in (0.6, 1.5, 3.0, 5.0):
        assert isinstance(found(render(linked_turns(seconds), "g3", seed=1, off=("loss", "outage")).recording), list)
    rec = read_skr(FIX / "linked_turns.skr")
    for s in rec.streams:
        for f in ("t", "t_raw", "acc", "index", "epoch", "clipped", "temp_c", "gyro", "segment"):
            setattr(s, f, getattr(s, f)[:0])
    assert found(rec) == [] and find_descents(rec, A.align(rec)) == []


def test_descents():
    rec = read_skr(FIX / "linked_turns.skr")
    (a, b), = find_descents(rec, A.align(rec))
    assert a < 1.1 and b > 14.9


# ---- clocks

def fake(x, y, epoch=1):
    e = np.full(len(x), epoch)
    s = NS(t=x, epoch=e, segment=np.zeros(len(x), int), side="left", head=dict(place="cuff"), host_pairs=np.c_[e, x, y])
    return NS(streams=[s]), s


def delays(rng, x):
    """Radio in slots of 30 ms, never under 5 ms, and one long backlog that is worked off."""
    d = 0.005 + rng.uniform(0, 0.03, len(x))
    a, n = rng.uniform(x[0], x[-1] - 10), rng.uniform(2, 10)
    m = (x > a) & (x < a + n)
    d[m] += a + n - x[m]
    return d


@pytest.mark.parametrize("step", [0.0, 0.05, 0.4])
def test_bound_is_honest_with_backlog_drift_and_a_step(step):
    rng, inside, err, n_fits = np.random.default_rng(7), [], [], []
    for _ in range(25):
        x = rng.uniform(0, 50) + np.arange(0, 180, 0.25)
        true = 1234.5 + (1 + rng.normal(0, 1e-4)) * x + step * (x > x[0] + rng.uniform(50, 130))
        rec, s = fake(x, true + delays(rng, x))
        fits = A.align(rec)
        t, e = A.to_host(fits, s)
        inside.append(np.mean(np.abs(t - true) <= e))
        err.append(np.median(np.abs(t - true)))
        n_fits.append(len(fits))
    assert np.mean(inside) > 0.95 and np.median(err) < 0.01
    assert np.mean(np.array(n_fits) == (2 if step else 1)) > 0.8


def test_clocks_that_cannot_be_tied_are_refused():
    x = np.arange(0, 60, 0.01)
    rec, s = fake(x, x)
    s.host_pairs = s.host_pairs[:0]
    c = A.align(rec)
    assert len(c) == 1 and np.isinf(c[0].err_s) and np.isnan(A.to_host(c, s)[0]).all() and A.pieces(c, s) == []
    with pytest.raises(A.ClockError, match="left"):
        A.require(c)
    with pytest.raises(A.ClockError):
        A.require([])


def test_restarts_get_their_own_fit():
    x = np.r_[np.arange(0, 90, 0.25), np.arange(0, 20, 0.25)]
    ep = np.r_[np.full(360, 5), np.full(80, 9)]
    host = np.where(ep == 5, 100.0, 300.0) + x
    s = NS(t=x, epoch=ep, segment=(ep == 9).astype(int), side="right", head=dict(place="leg"), host_pairs=np.c_[ep, x, host + 0.004])
    c = A.align(NS(streams=[s]))
    assert [q.epoch for q in c] == [5, 9] and np.abs(A.to_host(c, s)[0] - host).max() < 0.005 and len(A.pieces(c, s)) == 2


# ---- the score itself

def test_matching_is_one_to_one_and_needs_the_direction():
    t, s = np.arange(10.0), np.arange(10) % 2 == 0
    assert R.hits(np.array([0.0, 0.1]), np.array([0.05]), 0.2) == 1 and R.hits(np.array([1.0, 2.0]), np.array([1.1, 1.2]), 0.25) == 1
    assert R.f1([(t, s, t, s)], 0.25)[0] == 1 and R.f1([(t, s, t, ~s)], 0.25)[0] == 0
    assert R.f1([(t, s, np.repeat(t, 2), np.repeat(s, 2))], 0.25)[0] == pytest.approx(2 / 3)


def test_damaged_input_drops_the_score():
    r = render(linked_turns(90.0), "g2", seed=6)
    e, d = R.events(r.recording, "t0")
    t, s = np.array([q["t0"] for q in r.motion.turns]), np.array([q["dir"] == "left" for q in r.motion.turns])
    f = R.broken([(t, s, e, d)], 0.25, 2.0)
    assert f["right"] > 0.95 and f["quarter_cycle"] < 0.1 and f["swapped"] < 0.1 and f["rate_5_percent"] < 0.35 and f["late_150_ms"] > 0.9


@pytest.mark.data
def test_the_camera_offset_cannot_hide_a_quarter_cycle():
    """Saboteur S5 on the recording itself (board #582). The fitted offset may take up 150 ms, no more."""
    from edgehold.data.manifest import load
    from edgehold.validate.rungs.r5b_turns import leg_rows
    from edgehold.validate.saboteurs.recording import quarter_cycle_shift
    run = load("leg", only="run1")[0]
    good, period = leg_rows(run)
    run.recording = read_skr(quarter_cycle_shift(run.path.read_bytes(), period_s=2 * period))
    bad, _ = leg_rows(run)
    assert min(good[k]["skill"] for k in ("left", "right")) >= 0.8 and max(bad[k]["skill"] for k in ("left", "right")) < 0.3


@pytest.mark.data
def test_real_lifts_and_queues_hold_no_turns():
    """Hrasko, development session: nine runs with lifts, queues and stops between them."""
    from edgehold.data.manifest import load
    r = load("hrasko")[0]
    x, s = found(r.recording), r.recording.streams[0]
    runs = np.array([list(q.values())[:2] if isinstance(q, dict) else q[:2] for q in r.meta["run_times"]], float)
    out = [q for q in x if q.excluded == "" and not ((q.t0 > runs[:, 0] - 10) & (q.t0 < runs[:, 1] + 10)).any()]
    minutes = (s.t[-1] - s.t[0] - (runs[:, 1] - runs[:, 0]).sum()) / 60
    assert len(out) / minutes < 1 and len(x) - len(out) > 80


@pytest.mark.data
def test_accelerometer_only_on_real_legs():
    from edgehold.data.manifest import load
    for r in load("leg"):
        rec = only_acc(r.recording)
        x = real(found(rec))
        t = np.array([q["t"] for q in r.labels["turns"]])
        e = np.array([q.t0 for q in x])
        assert abs(len(x) - len(t)) < 0.1 * len(t)
        assert max(2 * R.hits(t, e + o, 0.25) / (len(t) + len(e)) for o in np.arange(-0.5, 0.51, 0.05)) > 0.8
