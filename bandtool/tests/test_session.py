"""bandtool against the pretend band, in fast time."""
import asyncio

import numpy as np
import pytest
from bandtool import decode, rawlog
from bandtool.allow import ALLOWED
from bandtool.keyfile import BandKey
from bandtool.run import BandRun
from fakeband.band import FakeBand, Sensor, Trouble
from fakeband.clock import run
from fakeband.radio import FakeRadio

KEY = bytes(range(16))


class Out:
    pass


def go(tmp_path, seconds=20, trouble=None, key=KEY, band_key=KEY, fail_first=0, end=True, **band):
    o = Out()
    o.said = []
    o.band = FakeBand(band_key, trouble=trouble or Trouble(), **{"sensor": Sensor(), **band})
    path = tmp_path / "left.sbrl"

    async def job():
        o.run = BandRun(FakeRadio(o.band, fail_first), BandKey(key), "left", rawlog.RawLog(path, side="left"), o.said.append)
        o.run.begin()
        o.streaming = await o.run.until(lambda s: s.stage == "streaming", 250)
        t = o.run.now()
        while o.run.now() < t + seconds and not o.run.stopped.is_set() and o.streaming:
            await asyncio.sleep(0.1)
        await o.run.end()

    run(job())
    o.records = rawlog.read(path)
    o.take = decode.decode(o.records, key)
    o.path = path
    o.asked = {x[:2] for x in o.band.heard if x[0] != "session"}
    assert o.asked <= set(ALLOWED) and not o.band.errors, o.band.errors  # whatever went wrong, only allowed messages went out
    return o


def workouts(o):
    from fakeband.band import dig
    return [(dig(x[2], 10, 20, 3), dig(x[2], 10, 20, 4)) for x in o.band.heard if x[:2] == (8, 26)]


def test_a_quiet_run_and_a_clean_end(tmp_path):
    o = go(tmp_path, 70)
    assert o.streaming and o.run.error is None and o.run.firmware == "9.9.9" and o.run.session.battery in (79, 80)
    w = workouts(o)
    assert w[:2] == [(810, 3), (810, 0)] and w[-2:] == [(810, 1), (810, 3)] and w.count((810, 0)) == 3  # at 0, 24 and 48 s
    assert o.band.open_sport is None and not o.band.connected  # left as it was
    assert o.band.companion[1] == [1] and o.band.companion[3] == [b"Edgehold"]
    tm = decode.times(o.take)
    assert tm.lost == 0 and 6900 < len(o.take.acc) < 7100 and len(o.take.acc) == len(o.take.gyr)


def test_values_arrive_unchanged(tmp_path):
    o = go(tmp_path, 5)
    twin = Sensor()
    first = round((int(o.take.acc_stamp[0]) * 1000 - o.band.boot_ns) / 1e7)
    a, g = zip(*(twin.feel(np.arange(first + i, first + i + 10) / 100, "still", 0.0) for i in range(0, 300, 10)))
    assert np.array_equal(o.take.acc[:300], np.concatenate(a)) and np.array_equal(o.take.gyr[:300], np.concatenate(g))


def test_810_silent_then_812(tmp_path):
    o = go(tmp_path, trouble=Trouble(silent_sports=(810,)))
    assert o.streaming and o.run.sport == 812 and o.band.open_sport is None
    assert (810, 3) in workouts(o)[1:]


def test_no_motion_at_all(tmp_path):
    o = go(tmp_path, trouble=Trouble(silent_sports=(810, 812)))
    assert not o.streaming and "no motion data" in o.run.error and o.band.open_sport is None


def test_a_workout_left_open_is_closed_first(tmp_path):
    assert go(tmp_path, trouble=Trouble(left_open=True)).streaming


def test_wrong_key(tmp_path):
    o = go(tmp_path, band_key=bytes(16))
    assert not o.streaming and "key does not fit" in o.run.error and o.asked == {(1, 26)}


def test_refused_login(tmp_path):
    o = go(tmp_path, trouble=Trouble(refuse_login=10))
    assert "too many phones" in o.run.error and o.asked == {(1, 26)}


def test_silence(tmp_path):
    assert "does not answer" in go(tmp_path, trouble=Trouble(never_answers=True)).run.error


def test_owner_has_to_accept_on_the_band(tmp_path):
    o = go(tmp_path, 5, Trouble(ask_owner=70))
    assert o.streaming and any("LOOK AT THE BAND" in s for s in o.said)
    assert "Nobody confirmed" not in str(o.run.error)


def test_late_proofs_are_forgiven(tmp_path):
    assert go(tmp_path, 5, Trouble(wrong_proofs=2)).streaming
    (tmp_path / "left.sbrl").unlink()
    assert "key does not fit" in go(tmp_path, 5, Trouble(wrong_proofs=3)).run.error


def test_first_connection_refused_is_said_at_once(tmp_path):
    o = go(tmp_path, fail_first=1)
    assert not o.streaming and "did not accept" in o.run.error


def test_broken_links(tmp_path):
    o = go(tmp_path, 60, Trouble(drop_link_at=(1015.0, 1030.0)))
    assert o.run.total["connected"] == 3 and o.take.count["disconnects"] == 3
    tm = decode.times(o.take)
    hole = np.diff(tm.index) > 1  # two holes on one clock, as long as the silences
    assert tm.piece[-1] == 0 and len(tm.silences) == 2 and np.allclose(np.diff(tm.index)[hole], np.array(tm.silences) / tm.period, atol=1) and o.band.open_sport is None
    assert o.take.conn[-1] == 3


def test_the_band_starts_the_session_again(tmp_path):
    o = go(tmp_path, 40, Trouble(session_again_at=1015.0))
    assert o.run.error is None and o.run.total["connected"] == 1 and o.take.host[-1] > 1035


def test_motion_stops_and_comes_back(tmp_path):
    o = go(tmp_path, 60, Trouble(pause_at=(1010.0, 1030.0)))
    assert o.run.error is None and o.run.session.restarts >= 1 and o.take.host[-1] > 1050


def test_bad_radio(tmp_path):
    """Lost and spoilt pieces, frames lost and sent twice. Every sample that comes out must be one the band sent."""
    o = go(tmp_path, 60, Trouble(lose_piece=0.01, spoil_byte=0.01, lose_frame=0.01, repeat_frame=0.05))
    c, tm = o.take.count, decode.times(o.take)
    assert 0 <= len(o.take.acc) - o.run.samples <= 120  # the live counter skips repeats too; it stops at the closing pause, the log goes on for half a second
    assert c["bad_crc"] > 3 and c["frames_twice"] > 10 and tm.lost > 50
    assert (np.diff(o.take.acc_stamp.astype(np.int64)) > 0).all()  # nothing twice, nothing out of order
    assert np.abs(np.linalg.norm(o.take.acc, axis=1) - 9.81).max() < 0.3  # nothing spoilt slipped through
    span = tm.index[-1] + 1
    assert span == len(o.take.acc) + tm.lost and abs(span / 100 - (o.take.host[-1] - o.take.host[0])) < 0.5


@pytest.mark.parametrize("unit,name", [(1, "ns"), (1000, "us"), (1_000_000, "ms")])
@pytest.mark.parametrize("per_batch", [False, True])
def test_time_stamp_units(tmp_path, unit, name, per_batch):
    o = go(tmp_path, 20, stamp_unit_ns=unit, stamp_per_batch=per_batch, sensor=Sensor(rate=99.0))
    tm = decode.times(o.take)
    assert tm.unit == name and tm.per_batch == per_batch and tm.lost == 0 and tm.period == pytest.approx(1 / 99, rel=0.02 if unit == 1_000_000 else 1e-3)


def test_torn_log_is_readable(tmp_path):
    o = go(tmp_path, 5)
    b = o.path.read_bytes()
    o.path.write_bytes(b[:-7])
    assert len(rawlog.read(o.path)) == len(o.records) - 1


def test_two_bands_do_not_mix(tmp_path):
    bands = [FakeBand(bytes([i] * 16), Sensor(tilt=(i, 1, 0)), seed=i) for i in (1, 2)]

    async def job():
        runs = [BandRun(FakeRadio(b), BandKey(b.key), s, rawlog.RawLog(tmp_path / f"{s}.sbrl"), lambda s: None) for b, s in zip(bands, ("left", "right"))]
        for r in runs:
            r.begin()
        for r in runs:
            assert await r.until(lambda s: s.stage == "streaming", 30)
        await asyncio.sleep(20)
        await asyncio.gather(*(r.end() for r in runs))

    run(job())
    for b, s in zip(bands, ("left", "right")):
        t = decode.decode(rawlog.read(tmp_path / f"{s}.sbrl"), b.key)
        assert len(t.acc) > 1900 and t.acc[:, 0].mean() == pytest.approx(9.80665 * b.sensor.tilt[0] / np.hypot(b.sensor.tilt[0], 1), abs=0.01)
