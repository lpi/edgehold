import json

import numpy as np
import pytest

from data_helpers import write_xlsx
from edgehold.data import leg, manifest
from edgehold.recording import read_skr

hms = lambda s: f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{s % 60:06.3f}"


def made_up(path, rate=98.9, n=3000, gyro=True, lose=None):
    """Two units, each really at `rate`, whose chip counter claims 10 ms steps and whose samples arrive late in bursts."""
    rng = np.random.default_rng(1)
    rows = [["Time", "Device name", "Chip Time()", "Acceleration X(g)", "Acceleration Y(g)", "Acceleration Z(g)"] + [f"Angular velocity {a}(°/s)" for a in "XYZ"] * gyro]
    for unit in ("ca:d6:8d:98:ee:75", "e6:a7:c1:29:a5:ca"):
        true = 0.2 + np.arange(n) / rate
        if lose and unit.startswith("e6"):  # the radio drops samples and the counter does not show it
            true[lose[0]:] += lose[1] / rate
        burst = np.arange(n) // 10 * 10 + 9
        arrive = (true[np.minimum(burst, n - 1)] + rng.exponential(0.02, n)[burst // 10])
        for k in range(n):
            ms = 20000 + 10 * k
            rows.append([hms(36026 + arrive[k]), unit, f"2024-11-29 20:52:{ms // 1000:02d}:{ms % 1000:03d}" if ms < 60000 else f"2024-11-29 20:53:{ms // 1000 - 60:02d}:{ms % 1000:03d}",
                         0.1, 1.0, float(k % 7) / 10] + [10.0, -20.0, 30.0] * gyro)
    garmin = [["ns1:Time", "lat", "lon", "alt", "dist", "HR(bpm)", "speed"]] + [[f"2025-01-15T10:00:{s:02d}.000Z", 46.5, 10.1, 2400.0, 1.0, 100, 5.0] for s in (26, 27, 27, 28)]
    video = [["Arc number", "top"], ["L1", "00:00:09.560"], ["R2", "00:00:11.400"], ["L3", "00:00:13.160"]]
    write_xlsx(path, {"Acceleration": rows, "Garmin": garmin, "VideoTurns": video})


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    import pandas as pd
    d = tmp_path_factory.mktemp("leg")
    made_up(d / "x.xlsx")
    facts = leg.write_run(pd.read_excel(d / "x.xlsx", sheet_name=None, engine="calamine"), "run1", d)
    return d, facts, read_skr(d / "run1.skr"), json.loads((d / "run1.labels.json").read_text())


def test_rate_comes_from_the_host_not_the_counter(run):
    _, facts, r, _ = run
    for side in ("left", "right"):
        s = r.stream(side, "leg")
        assert facts[f"rate_{side}_hz"] == pytest.approx(98.9, abs=0.05)
        assert 1 / np.median(np.diff(s.t)) == pytest.approx(98.9, abs=0.05)
        assert len(s.segments()) == 1 and len(s.t) == 3000


def test_arrivals_are_kept_and_never_early(run):
    s = run[2].stream("left", "leg")
    late = s.host_pairs[:, 2] - s.host_pairs[:, 1]
    assert len(late) > 50 and late.min() > -0.02 and np.median(late) > 0


def test_units_and_values(run):
    s = run[2].stream("right", "leg")
    assert s.acc[0] == pytest.approx([0.980665, 9.80665, 0], abs=0.005)
    assert np.degrees(s.gyro[0]) == pytest.approx([10, -20, 30], abs=0.05)


def test_labels_name_the_turn_that_starts(run):
    """The file's L is the switch into a right turn."""
    t = run[3]["turns"]
    assert [x["dir"] for x in t] == ["right", "left", "right"]
    assert [x["t"] for x in t] == pytest.approx(np.array([9.56, 11.40, 13.16]) + leg.OFFSET["run1"])


def test_repeated_watch_stamps_are_dropped(run):
    assert len(run[2].gnss) == 3


def test_hidden_loss_becomes_a_gap(tmp_path):
    """20 samples vanish in the left unit only. Without this the legs drift apart by 0.2 s."""
    import pandas as pd
    made_up(tmp_path / "x.xlsx", lose=(1500, 20))
    leg.write_run(pd.read_excel(tmp_path / "x.xlsx", sheet_name=None, engine="calamine"), "run1", tmp_path)
    r = read_skr(tmp_path / "run1.skr")
    s, o = r.stream("left", "leg"), r.stream("right", "leg")
    assert len(o.segments()) == 1 and len(s.segments()) == 2
    cut = s.segments()[1].start
    assert abs(cut - 1500) <= 10 and abs(s.index[-1] - 3019) <= 2
    assert abs((s.t[-1] - s.t[0]) - (3019 / 98.9)) < 0.03 and abs(s.t[-1] - o.t[-1] - 20 / 98.9) < 0.03


@pytest.mark.data
def test_real_runs():
    items = manifest.load("leg")
    assert [len(i.labels["turns"]) for i in items] == [146, 160, 156]
    for i in items:
        for s in i.recording.streams:
            assert s.head["place"] == "leg" and 98.7 < s.head["rate_hz"] < 99.4 and (s.gyro is not None) == (i.name == "run1")


@pytest.mark.data
def test_real_losses_come_at_a_steady_interval():
    """Nobody told the finder this: in all four Bluetooth streams the losses are 154 s apart, so they are real and in the right place."""
    for i in manifest.load("leg"):
        for side in ("left", "right"):
            at = [x[0] for x in i.meta[f"lost_{side}"]]
            assert len(at) >= 2 if i.name != "run3" else not at
            assert np.allclose(np.diff(at), 154.4, atol=0.6)


def roll_switches(s):
    """Times of switches into right (+1) and left (-1) turns, from the roll rate about the leg's forward direction. The sensor's x axis is horizontal."""
    from scipy.signal import butter, sosfiltfilt
    up = np.median(s.acc, 0)
    up /= np.linalg.norm(up)
    x = np.array([1.0, 0, 0]) - up * up[0]
    x *= (1 if s.side == "left" else -1) / np.linalg.norm(x)
    u = np.arange(s.t[0], s.t[-1], 0.01)
    rate = sosfiltfilt(butter(2, [0.1, 0.8], "band", fs=100, output="sos"), np.interp(u, s.t, s.gyro @ x))
    angle = sosfiltfilt(butter(2, 0.1, "high", fs=100, output="sos"), np.cumsum(rate) / 100)
    k = np.flatnonzero(np.diff(np.sign(angle)))
    return u[k], np.sign(angle[k + 1])


@pytest.mark.data
def test_real_labels_are_switches_into_the_named_turn():
    i = manifest.load("leg", "run1")[0]
    t, d = np.array([x["t"] for x in i.labels["turns"]]), np.array([1 if x["dir"] == "right" else -1 for x in i.labels["turns"]])
    for s in i.recording.streams:
        at, into = roll_switches(s)
        near = lambda sign: np.mean([np.abs(at[into == sign * b] - a).min() < 0.25 for a, b in zip(t, d)])
        assert near(1) > 0.8 and near(-1) < 0.2


@pytest.mark.data
def test_real_legs_stay_in_step():
    """Impacts reach both legs together. Before the losses were found this lag wandered by up to 0.28 s."""
    from scipy.signal import butter, sosfiltfilt
    for i in manifest.load("leg"):
        a, b = (i.recording.stream(x, "leg") for x in ("left", "right"))
        u = np.arange(3, min(a.t[-1], b.t[-1]) - 3, 0.01)
        z = [np.interp(u, s.t, sosfiltfilt(butter(2, [0.1, 2], "band", fs=99, output="sos"), np.abs(sosfiltfilt(butter(2, [8, 30], "band", fs=99, output="sos"), np.linalg.norm(s.acc, axis=1))))) for s in (a, b)]
        lag = [np.argmax([np.corrcoef(z[0][k + 100:k + 2400], z[1][k + 100 + m:k + 2400 + m])[0, 1] for m in range(-80, 81)]) - 80 for k in range(0, len(u) - 2500, 2500)]
        assert abs(np.median(lag)) <= 5 and max(np.abs(lag)) <= 16, (i.name, lag)


def boots_file(n=600, swap=True):
    """Two boots, z up, turning; the app has swapped y and z of the right accelerometer. Stamps are whole milliseconds, late in bursts."""
    rng = np.random.default_rng(2)
    r = dict(runStartTime="2026-01-02T14:00:00", turnCount=2, segments=[dict(startIndexLeft=100, endIndexLeft=200), dict(startIndexLeft=200, endIndexLeft=500)])
    for s in ("Left", "Right"):
        true = np.arange(n) / 24.82
        t = np.maximum.accumulate(true[np.minimum(np.arange(n) // 2 * 2 + 1, n - 1)] + rng.exponential(0.01, n))
        a = [0.1, -0.2, 0.97] if s == "Left" or not swap else [0.1, 0.97, -0.2]
        r[f"processed{s}Samples"] = [dict(timestamp=1767387690000 + int(1000 * x), ax=a[0], ay=a[1], az=a[2], gx=1.0, gy=2.0, gz=30.0) for x in t]
    return dict(analysisResults=r)


def test_boots_right_accelerometer_is_put_back(tmp_path):
    f = leg.write_boots(boots_file(), "run1", tmp_path)
    r = read_skr(tmp_path / "run1.skr")
    left, right = r.stream("left"), r.stream("right")
    assert np.allclose(left.acc[0], right.acc[0], atol=0.01) and left.acc[0, 2] == pytest.approx(0.97 * 9.80665, abs=0.01) and np.allclose(left.gyro[0], right.gyro[0])
    assert f["rate_left_hz"] == pytest.approx(24.82, abs=0.03) and len(left.segments()) == 1
    assert [e["type"] for e in r.events] == ["run_start", "run_end"] and f["run_times"][0][0] == pytest.approx(100 / 24.82, abs=0.1)


@pytest.mark.data
def test_real_boots_agree_axis_by_axis():
    """During the run both gyros see the same turns on the same axes, and gravity lies on the same axis, which it does not in the raw file."""
    from scipy.signal import butter, sosfiltfilt
    for i in manifest.load("boots"):
        a, b = i.meta["run_times"][0]
        u = np.arange(a, b, 0.04)
        x, y = (sosfiltfilt(butter(2, [0.05, 2], "band", fs=25, output="sos"), np.stack([np.interp(u, s.t, s.gyro[:, k]) for k in range(3)], 1), axis=0) for s in i.recording.streams)
        c = np.corrcoef(x.T, y.T)[1:3, 3:]  # left y and z against right x, y, z
        assert c.argmax(1).tolist() == [1, 2] and c[0, 1] > 0.85 and c[1, 2] > 0.7
        for s in i.recording.streams:
            assert np.argmax(np.median(s.acc[:200], 0)) == 2 and 24.8 < s.head["rate_hz"] < 24.85
