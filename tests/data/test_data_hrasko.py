import numpy as np
import pytest

from edgehold.data import hrasko, manifest
from edgehold.recording import read_skr


@pytest.fixture
def folder(tmp_path):
    t2, t1 = np.arange(2000) * 0.005, np.arange(1000) * 0.01
    for u, sign in (("YQR", 1), ("JOR", -1)):
        with open(tmp_path / f"{u}-Acc.csv", "w") as f:
            f.write("time;X;Y;Z\n" + "".join(f"{t};{sign * (k % 200)};0;2048\n" for k, t in enumerate(t2)))
        with open(tmp_path / f"{u}-Gyro.csv", "w") as f:
            f.write("time;X;Y;Z\n" + "".join(f"{t};{sign * 100};{k % 50};0\n" for k, t in enumerate(t1)))
    (tmp_path / "gps.track").write_text("#GPStrack_v:1\n#time,latitude,longitude,altitude,accuracy,bearing,speed\n" + "".join(f"{1700000000000 + 1000 * k},45.0,10.0,600,5.0,146,{k}\n" for k in range(10)))
    (tmp_path / "run_intervals.csv").write_text("runIndex,idxStart,idxStop,tStart,tStop,distanceKm\n1,200,1000,2.0,8.0,0.3\n")
    return tmp_path


def test_session(folder):
    f = hrasko.write_session(folder, "x", folder)
    r = read_skr(folder / "x.skr")
    left, right = r.stream("left", "ski"), r.stream("right", "ski")
    assert np.allclose(np.degrees(left.gyro[:, 0]), 100 * 1000 / 32768) and np.allclose(np.degrees(right.gyro[:, 0]), -100 * 1000 / 32768)
    assert left.acc[0, 2] == pytest.approx(9.80665) and np.allclose(np.diff(left.t), 0.01) and len(left.t) == 1000
    assert r.gnss[3, 0] == pytest.approx(3) and r.gnss[3, 4] == 3 and [e["type"] for e in r.events] == ["run_start", "run_end"] and f["runs"] == 1


def test_half_rate_has_no_delay():
    a = np.c_[np.arange(20), np.arange(20) * 2, np.zeros(20)]
    assert np.array_equal(hrasko.half_rate(a)[1:, 0], np.arange(2, 20, 2))


def test_wrong_rate_is_refused(folder):
    s = (folder / "JOR-Gyro.csv").read_text().split("\n")
    (folder / "JOR-Gyro.csv").write_text("\n".join([s[0]] + s[1::2]))
    with pytest.raises(ValueError, match="200 Hz"):
        hrasko.write_session(folder, "x", folder)


@pytest.mark.data
def test_real_rate_agrees_with_gps():
    """Yaw rate of each ski against GPS heading rate: the lag must not change over 42 minutes. A rate wrong by 1 % would move it by 25 s."""
    from scipy.interpolate import PchipInterpolator
    from scipy.signal import butter, sosfiltfilt
    i = manifest.load("hrasko")[0]
    g = i.recording.gnss
    u = np.arange(0, g[-1, 0], 0.05)
    low, band = butter(2, 0.4, fs=20, output="sos"), butter(2, [0.05, 0.35], "band", fs=20, output="sos")
    v = [np.gradient(sosfiltfilt(low, PchipInterpolator(g[:, 0], x)(u)), 0.05) for x in (np.radians(g[:, 2]) * 6.371e6 * np.cos(np.radians(g[0, 1])), np.radians(g[:, 1]) * 6.371e6)]
    course = np.where(np.hypot(*v) > 2.5, np.gradient(np.unwrap(np.arctan2(v[1], v[0])), 0.05), 0)
    for s in i.recording.streams:
        mid, lag = [], []
        for a, b in i.meta["run_times"]:
            m, k = (s.t > a) & (s.t < b), (u > a - 40) & (u < b + 40)
            up = np.median(s.acc[m], 0)
            yaw = np.interp(u[k] - np.arange(-3, 3, 0.05)[:, None], s.t, sosfiltfilt(butter(2, [0.05, 0.35], "band", fs=100, output="sos"), s.gyro @ up / np.linalg.norm(up)))
            c, q = sosfiltfilt(band, course[k]), (u[k] > a) & (u[k] < b)
            mid.append((a + b) / 2)
            lag.append(np.arange(-3, 3, 0.05)[np.argmax([np.corrcoef(y[q], c[q])[0, 1] for y in yaw])])
        assert abs(np.polyfit(mid, lag, 1)[0]) < 2e-4 and np.std(lag) < 0.15, s.side
