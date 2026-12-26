"""Late and early time stamps are not lost samples; lost samples are. Every stream here is made up: no band has been measured, the sizes of jitter are a sweep."""
import json

import numpy as np
import pytest
from bandtool import bench, decode, measure
from fakeband.band import Trouble
from test_measure import band, session


def stream(rate=100.0, jitter=0.0, together=0.0, seconds=60, per=10, keep=None, drop_messages=0.0, one_stamp=False, numbered=True, unit=1000, seed=0):
    """A Take without any radio. keep: function of the sample numbers. Returns (take, true sample numbers)."""
    rng = np.random.default_rng(seed)
    k = np.arange(int(seconds * rate))
    m = k // per
    here = np.ones(len(k), bool) if keep is None else keep(k, rng)
    here &= ~(rng.random(m[-1] + 1) < drop_messages)[m]
    stamp = 5e12 + k / rate * 1e9 + rng.normal(0, jitter * 1e6, len(k)) + rng.normal(0, together * 1e6, m[-1] + 1)[m]
    if one_stamp:
        stamp = stamp[np.minimum(m * per + per - 1, len(k) - 1)]
    names, batch = np.unique(m[here], return_inverse=True)
    k, stamp = k[here], (stamp[here] / unit).astype(np.uint64)
    host = np.round((1000 + (names * per + per - 1) / rate + 0.03 + rng.exponential(0.006, len(names))) * 1e9).astype(np.int64)
    x = np.c_[np.sin(k / rate), np.cos(k / rate), 9.8 + 0 * k].astype(np.float32)
    missing = np.diff(names, prepend=-1) - 1 if numbered else np.zeros(len(names), int)
    return decode.Take(x, x, stamp, stamp, batch, batch, host * 1e-9, np.ones(len(host), int), host, missing, head=dict(epoch=7)), k


def check(take, k, room=0.0):
    tm = decode.times(take)
    true = k[-1] - k[0] + 1 - len(k)
    assert abs(tm.lost - true) <= max(2, room * true), (tm.lost, true)
    return tm


@pytest.mark.parametrize("jitter", [0, 1, 2, 3, 4, 5])
def test_the_reviews_case_nothing_lost(jitter):
    """review/r-fw/band_jitter.py: 300 s, nothing lost. Before: 1188 lost in 1041 pieces at 2 ms, 5080 in 2687 at 4 ms."""
    take, k = stream(jitter=jitter, seconds=300)
    tm = check(take, k)
    assert measure.losses(take, tm)["lost_percent"] < 0.05 and len(decode.blocks(take)) >= 3000 and tm.losses <= 2
    assert np.abs(tm.t - k / 100).max() < 0.021 and tm.jitter * 1e3 == pytest.approx(jitter, abs=0.1 + 0.05 * jitter)


@pytest.mark.parametrize("rate", [50, 100, 104, 120])
@pytest.mark.parametrize("how", ["inside", "messages", "both", "quietly"])
def test_true_losses_at_every_rate(rate, how):
    single = (lambda k, rng: rng.random(len(k)) >= (0.03 if how == "inside" else 0.015)) if how in ("inside", "both") else None
    take, k = stream(rate, jitter=4, keep=single, drop_messages=dict(inside=0, messages=0.03, both=0.015, quietly=0.03)[how], numbered=how != "quietly", seed=rate)
    tm = check(take, k, room=0.02)
    assert 1 / tm.period == pytest.approx(rate, rel=2e-4)


@pytest.mark.parametrize("rate", [50, 98, 104, 120, 200])
def test_one_stamp_per_message(rate):
    """review/r-fw.md, finding 4: spread at a fixed 100 Hz, 10 % of the samples were thrown away at 120 Hz. In a good message nothing is, at any rate."""
    for per in (10, 25, 50):
        take, k = stream(rate, one_stamp=True, per=per, jitter=1)
        tm = check(take, k)
        assert tm.per_batch and 1 / tm.period == pytest.approx(rate, rel=3e-4) and sum(len(b["counts"]) for b in decode.blocks(take)) == len(k)


def test_holes_inside_a_message_are_in_the_file(tmp_path):
    """Finding 4: five of every hundred missing inside a message gave an index without a jump."""
    take, k = stream(keep=lambda k, rng: ~np.isin(k % 100, range(3, 8)))
    b = decode.blocks(take)
    assert np.array_equal(np.concatenate([x["index0"] + np.arange(len(x["counts"])) for x in b]), k - k[0])
    assert sum(x["lost"] for x in b) == k[-1] - k[0] + 1 - len(k) == 300
    s = decode._recording().read_skr(decode.write_skr(tmp_path / "x.skr", dict(left=take))).streams[0]
    assert np.array_equal(s.index, k - k[0]) and len(s.segments()) == 61 and s.head["rate_hz"] == 100


def test_a_whole_message_late_or_a_wild_stamp_is_no_loss():
    take, k = stream(jitter=1)
    late = take.acc_stamp.copy()
    late[2000:2010] += 35_000  # us: one message 35 ms late
    late[4005] += 80_000
    take.acc_stamp = take.gyr_stamp = late
    assert decode.times(take).lost == 0


def test_a_message_sent_twice_is_dropped_and_counted(tmp_path):
    f = tmp_path / "band.csv"
    take, k = stream(seconds=20)
    rows = ["arrival_ns,sensor,band_stamp,x,y,z"]
    for b, h in enumerate(take.host_ns):
        for again in range(2 if b == 50 else 1):
            for s in "ag":
                rows += [f"{h + again},{s},{take.acc_stamp[i]},{','.join(map(repr, take.acc[i].tolist()))}" for i in np.flatnonzero(take.acc_batch == b)]
    f.write_text("\n".join(rows))
    x = decode.from_phone(f)
    assert len(x.acc) == 2000 and x.count["batches_twice"] == 1 and decode.times(x).lost == 0


def test_gyro_and_accelerometer_in_separate_messages_are_said_and_not_hidden(tmp_path):
    take, _ = stream(seconds=20)
    b = np.repeat(np.arange(2 * len(take.host)), 10)
    take.acc_batch, take.gyr_batch, take.host_ns, take.host, take.conn = b[(b % 2) == 0], b[(b % 2) == 1], *(np.repeat(x, 2) for x in (take.host_ns, take.host, take.conn))
    take.missing = np.zeros(len(take.host), int)
    with pytest.raises(ValueError, match="do not come together"):
        decode.write_skr(tmp_path / "x.skr", dict(left=take))
    assert not (tmp_path / "x.skr").exists() and decode.times(take).lost == 0


def test_the_clock_starting_over_and_a_pause():
    a, _ = stream(seconds=20, jitter=2)
    b, _ = stream(seconds=20, jitter=2, seed=1)
    for shift, epochs, pauses in ((-3_000_000_000, 2, 0), (50_003_700, 1, 1)):  # us
        st = np.r_[a.acc_stamp, (b.acc_stamp.astype(np.int64) + shift).astype(np.uint64)]
        n = len(a.host)
        host = np.r_[a.host_ns, b.host_ns + 50_000_000_000]
        take = decode.Take(np.r_[a.acc, b.acc], np.r_[a.gyr, b.gyr], st, st, np.r_[a.acc_batch, b.acc_batch + n], np.r_[a.gyr_batch, b.gyr_batch + n], host * 1e-9, np.ones(2 * n, int), host, np.zeros(2 * n, int))
        tm = decode.times(take, "us")
        assert tm.piece[-1] + 1 == epochs and len(tm.silences) == pauses and tm.lost == 0
        if pauses:
            assert abs(tm.index[2000] - 5000) <= 1 and measure.losses(take, tm)["lost_samples"] == pytest.approx(3000, abs=2)


@pytest.mark.parametrize("rate", [50, 100, 104, 120])
def test_through_the_radio(tmp_path, rate):
    """The same through login, encryption and the report, with late messages as well."""
    b = band(rate=float(rate), stamp_jitter_ms=4, trouble=Trouble(late_message=0.02))
    (tmp_path / "good").mkdir()
    r, text, _ = session(tmp_path / "good", ("still", "long"), left=b)
    assert r["left"]["stream"]["lost_percent"] < 0.1 and "[yes] Less than 1 %" in text
    b = band(rate=float(rate), stamp_jitter_ms=4, trouble=Trouble(late_message=0.02, lose_sample=0.015, lose_frame=0.015))
    r, text, takes = session(tmp_path, ("still", "long"), left=b)
    s = r["left"]["stream"]
    true = 100 * (1 - len(takes["left"].acc) / (decode.times(takes["left"]).index[-1] + 1))
    assert s["lost_percent"] == pytest.approx(3, abs=1.3) and s["lost_percent"] == pytest.approx(true, abs=0.01) and "[ NO] Less than 1 %" in text
    assert r["left"]["clock"]["rate_true"] == pytest.approx(rate, rel=3e-4)
    json.dumps(bench.analyse(takes["left"]))


def test_the_file_both_programs_must_write():
    """vectors/same_file.json holds hard streams and bandtool's .skr of each. The app's test (SameFileTests.swift) makes the same bytes from the same radio pieces."""
    import pathlib
    import sys
    folder = pathlib.Path(__file__).resolve().parents[1] / "vectors"
    sys.path.insert(0, str(folder))
    import session as vectors
    kept = json.loads((folder / "same_file.json").read_text())
    new = json.loads(json.dumps(vectors.same_file()))
    assert new == kept, "run vectors/session.py same, and let the app's test pass with it before you commit"
    theirs = json.loads((folder.parents[1] / "ios/vectors/band_session.json").read_text())
    got = vectors.check(theirs)
    assert got["chunks_equal_byte_for_byte"] and got["samples_in_chunks"] == got["samples"]


def test_from_the_band_to_the_drawn_turns(tmp_path):
    """Two pretend bands feel the drawn turns of fixtures/, with 4 ms of jitter and 3 % of the messages lost. Before the fix the analysis found no run at 2 ms and nothing lost."""
    import pathlib
    import sys
    root = pathlib.Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "bandtool/vectors"))
    import skis
    decode._recording()
    from edgehold.analysis.pipeline import analyse
    found = []
    for trouble in (dict(), dict(lose_frame=0.03), dict(lose_sample=0.03)):
        takes, _ = skis.ski(root / "fixtures/linked_turns.skr", 4.0, **trouble)
        rec = decode._recording().read_skr(decode.write_skr(tmp_path / "x.skr", takes))
        run, = analyse(rec)
        found.append(len(run.turns))
        assert abs(run.metrics["edge_travel_deg"].value - 45) < 1 and abs(run.metrics["turn_duration_s"].value - 2) < 0.05
    assert found[0] in (8, 9) and min(found) >= found[0] - 1, found  # nine are drawn; the first or last can be cut by the edges of the skiing
