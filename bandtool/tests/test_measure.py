"""Plant a property in the pretend band and see whether the bench finds it. This tests the arithmetic of the report, not a real sensor."""
import argparse
import asyncio
import json

import numpy as np
import pytest
from bandtool import __main__ as cli, bench, decode, keyfile, measure, rawlog
from bandtool.keyfile import BandKey
from bandtool.run import BandRun
from fakeband.band import FakeBand, Sensor, Trouble
from fakeband.clock import run
from fakeband.radio import FakeRadio

SHORT = dict(still=30, turns=25, knock=15, drops=80, buzz=10, long=20)


def session(tmp_path, steps=("still", "turns", "knock", "buzz", "long"), hours=0.0, **bands):
    """Runs the steps with one pretend band per side and returns (numbers, text, takes)."""
    async def job():
        runs = {s: BandRun(FakeRadio(b), BandKey(b.key), s, rawlog.RawLog(tmp_path / f"{s}.sbrl", side=s), lambda s: None) for s, b in bands.items()}
        for r in runs.values():
            r.begin()
        for r in runs.values():
            assert await r.until(lambda s: s.stage == "streaming", 60)
        for name in steps:
            sec = SHORT[name] if name != "long" or not hours else hours * 3600
            for s, b in bands.items():
                b.play(name if name != "long" else "still", asyncio.get_running_loop().time())
                runs[s].mark(phase=name, edge="start")
            await asyncio.sleep(sec)
            for r in runs.values():
                r.mark(phase=name, edge="end")
        await asyncio.gather(*(r.end() for r in runs.values()))

    run(job())
    takes = {s: decode.decode(rawlog.read(tmp_path / f"{s}.sbrl"), b.key) for s, b in bands.items()}
    r, text = bench.report(takes)
    return r, text, takes


def band(i=0, trouble=None, **sensor):
    return FakeBand(bytes([i] * 16), Sensor(seed=i + 1, **sensor), trouble or Trouble(), seed=i)


def test_everything_at_once(tmp_path):
    r, text, _ = session(tmp_path, left=band(rate=98.7, clock_ppm=-80, acc_range=8, gyro_scale=1.04, acc_noise=0.03))
    x = r["left"]
    assert x["clock"]["rate_true"] == pytest.approx(98.7, rel=3e-5)
    assert x["clock"]["drift_ppm"] == pytest.approx(-80, abs=max(15, 4 * x["clock"]["drift_error_ppm"]))
    assert x["resolution"]["acc"]["suggests"] == 8 and x["resolution"]["gyro"]["suggests"] == 2000
    assert x["knock"]["range_g"] == 8 and x["knock"]["knocks"] >= 10
    assert x["turns"]["unit"] == "rad/s" and x["turns"]["scale"] == pytest.approx(1.04, abs=0.002)
    assert x["rest"]["acc"]["sd"][0] == pytest.approx(0.03, rel=0.1) and x["rest"]["gyro_offset_rad_s"][0] == pytest.approx(0.004, abs=2e-4)
    assert "NOT low-passed" in x["low_pass"]["verdict"]
    assert x["buzz"]["seen"] and x["buzz"]["line_hz"] == pytest.approx(131 - 98.7, abs=1)
    assert "[ NO] Gyro right" in text and "[yes] At least 95" in text


def test_a_smoothing_band(tmp_path):
    r, _, _ = session(tmp_path, left=band(filtered=True, acc_range=16))
    x = r["left"]
    assert x["low_pass"]["verdict"] == "low-passed before sending" and not x["buzz"]["seen"] and x["buzz"]["line_m_s2"] < 0.1
    assert x["knock"]["range_g"] is None and "at least" in x["knock"]["range_verdict"]


@pytest.mark.parametrize("rate, landing", [(100, 0.008), (50, 0.018)])
@pytest.mark.parametrize("smooths", [True, False])
def test_drops_show_whether_the_band_smooths(tmp_path, rate, landing, smooths):
    """With 4 ms of jitter and 1 % of the messages lost: jitter cannot matter, and a drop with a hole does not count."""
    b = band(4, rate=rate, landing=landing, filtered=smooths, stamp_jitter_ms=4, trouble=Trouble(lose_frame=0.01))
    r, text, _ = session(tmp_path, ("still", "drops"), left=b)
    d = r["left"]["drops"]
    assert 20 <= d["good"] <= d["seen"] <= 25 and d["verdict"] == ("smoothed first" if smooths else "NOT smoothed first"), d
    assert (d["leftover"] <= 0.15 if smooths else d["leftover"] >= 0.25) and ("HALF the layers" in text) == smooths
    assert r["left"]["low_pass"]["verdict"].startswith("low-passed" if smooths else "NOT low-passed")


def test_a_doubled_50_hz_stream_is_noticed(tmp_path):
    b = band()
    real = b.sensor.feel

    def doubled(t, scene, t0):
        a, w = real(t, scene, t0)
        return np.repeat(a[::2], 2, 0), np.repeat(w[::2], 2, 0)
    b.sensor.feel = doubled
    r, text, _ = session(tmp_path, ("still",), left=b)
    assert r["left"]["stream"]["repeated_samples_percent"] == pytest.approx(50, abs=1) and "[ NO] Samples not simply doubled" in text


def test_losses_are_counted(tmp_path):
    r, text, _ = session(tmp_path, ("still", "long"), left=band(trouble=Trouble(lose_frame=0.05)))
    s = r["left"]["stream"]
    assert s["lost_percent"] == pytest.approx(5, abs=2.5) and s["gaps"] > 10 and "[ NO] Less than 1 %" in text


def test_battery_over_twenty_minutes(tmp_path):
    b = band()
    b.battery_per_hour = 27.0
    r, _, _ = session(tmp_path, ("long",), hours=0.34, left=b)
    x = r["left"]["battery"]
    assert x["percent_per_hour"] == pytest.approx(27, abs=2 * x["error"]) and x["hours"] == pytest.approx(0.34, abs=0.05)


def test_two_bands_and_their_clocks(tmp_path):
    r, text, _ = session(tmp_path, ("still", "knock", "long"), hours=0.1, left=band(1, rate=99.5, clock_ppm=60), right=band(2, rate=100.4, clock_ppm=-40))
    x = r["both"]
    assert x["rates"] == [pytest.approx(99.5, rel=5e-5), pytest.approx(100.4, rel=5e-5)]
    assert x["relative_drift_ppm"] == pytest.approx(-100, abs=20)
    assert abs(x["shared_knock_offset_ms"]) <= 12 and x["shared_knock_windows"] >= 2
    assert "== both at once ==" in text


def test_wrong_number_of_turns_is_not_reported_as_a_scale(tmp_path):
    r, _, _ = session(tmp_path, ("still", "turns"), left=band(gyro_scale=0.6))
    assert r["left"]["turns"]["scale"] is None and "Do it again" in r["left"]["turns"]["note"]


def test_quantum():
    rng = np.random.default_rng(0)
    for q in (0.0047884, 1 / 4096 * 9.80665, 0.0010653):
        x = (np.round(rng.normal(0, 8, 4000)) * q).astype(np.float32)
        assert decode.quantum(x) == pytest.approx(q, rel=1e-5)
        assert decode.quantum((x + 9.81).astype(np.float32)) == pytest.approx(q, rel=1e-4)
    assert decode.quantum(rng.normal(0, 1, 4000).astype(np.float32)) is None


def test_skr_holds_the_same_samples(tmp_path):
    _, _, takes = session(tmp_path, ("still", "knock"), left=band(1, rate=99.0, trouble=Trouble(lose_frame=0.03, drop_link_at=(1020.0,))), right=band(2, acc_range=32))
    p = decode.write_skr(tmp_path / "x.skr", takes)
    rec = decode._recording().read_skr(p)
    assert rec.bad_bytes == 0 and [s.side for s in rec.streams] == ["left", "right"]
    for s in rec.streams:
        t, tm = takes[s.side], decode.times(takes[s.side])
        assert len(s.acc) == len(t.acc) and np.abs(s.acc - t.acc).max() < 0.501 * decode.ACC_SCALE and np.abs(s.gyro - t.gyr).max() < 0.501 * decode.GYRO_SCALE
        assert np.array_equal(s.index, tm.index) and len(set(s.epoch)) == tm.piece[-1] + 1 == 1  # a lost connection is a hole on the same clock
        assert np.abs((s.t_raw - s.t_raw[0]) - tm.t).max() < 2e-6
        assert len(s.host_pairs) and (np.diff(s.index)[np.diff(s.epoch) == 0] >= 1).all()
    assert decode.times(takes["left"]).silences and rec.streams[1].head["acc"]["range_g"] == 32 and any("knock" in e["text"] for e in rec.events)


def test_the_command_itself_and_no_key_anywhere(tmp_path, capsys, monkeypatch):
    out = tmp_path / "bench"
    assert cli.main(["bench", "--fake", "--fast", "--steps", "still,knock", "--band", "left=x", "--band", "right=y", "--out", str(out)]) == 0
    said = capsys.readouterr().out
    assert "PRETEND BAND" in said and "both at once" in said
    assert {p.name for p in out.iterdir()} == {"left.sbrl", "right.sbrl", "left.npz", "right.npz", "report.json", "report.txt", "bench.skr"}
    assert all(p.stat().st_mode & 0o077 == 0 for p in out.iterdir()) and out.stat().st_mode & 0o077 == 0
    for i in (0, 1):
        k = bytes(range(i, i + 16))
        assert k.hex() not in said.lower()
        for p in out.iterdir():
            b = p.read_bytes()
            assert k not in b and k.hex().encode() not in b.lower() and b"SERIAL-SECRET" not in b, p
    assert json.loads((out / "report.json").read_text())["left"]["knock"]["knocks"] >= 10
    assert cli.main(["report", str(out / "left.npz")]) in (0, None)
    key = tmp_path / "left.key"
    key.write_text(bytes(range(16)).hex())
    key.chmod(0o600)
    capsys.readouterr()
    assert not cli.main(["report", str(out / "left.sbrl"), "--band", f"left={key}", "--session", str(tmp_path / "s.json"), "--skr", str(tmp_path / "again.skr")])
    assert "samples in" in capsys.readouterr().out
    assert bytes(range(16)).hex() not in (tmp_path / "s.json").read_text() and (tmp_path / "again.skr").stat().st_size > 10000


def test_the_apps_raw_csv_gives_the_same_report(tmp_path, capsys):
    r, _, takes = session(tmp_path, ("still", "turns"), left=band(3, rate=99.1, gyro_scale=0.98))
    t = takes["left"]
    f = tmp_path / "band_1_left.csv"
    lines = ["arrival_ns,sensor,band_stamp,x,y,z"]
    for b, h in enumerate(t.host_ns):
        for k, x, st, bb in (("a", t.acc, t.acc_stamp, t.acc_batch), ("g", t.gyr, t.gyr_stamp, t.gyr_batch)):
            lines += [f"{h},{k},{st[i]},{x[i][0]},{x[i][1]},{x[i][2]}" for i in np.flatnonzero(bb == b)]
    f.write_text("\n".join(lines) + "\n123,a,5")
    at = [m - t.host[0] for m, x in t.marks if "phase" in x]
    x = bench.analyse(decode.from_phone(f, [("still", at[0], at[1]), ("turns", at[2], at[3])]))
    y = r["left"]
    assert x["clock"] == y["clock"] and x["turns"] == y["turns"] and x["rest"] == y["rest"] and x["resolution"] == y["resolution"]
    assert not cli.main(["report", str(f), "--phase", "still=1-20"]) and "Noise at rest" in capsys.readouterr().out


def test_measure_line_of_fastest_ignores_late_arrivals():
    rng = np.random.default_rng(1)
    d = np.arange(0, 600, 0.1)
    h = 5000 + d * (1 - 50e-6) + 0.01 + rng.exponential(0.02, len(d))
    ppm, se, _, _ = measure.line_of_fastest(d, h)
    assert ppm == pytest.approx(50, abs=4) and se < 4
