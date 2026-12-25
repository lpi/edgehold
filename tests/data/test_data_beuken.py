import numpy as np
import pytest

from edgehold.data import beuken, manifest
from edgehold.recording import read_skr


def made_up(n=2000, seed=0):
    """Rows in the shape of the archive: a stiff ski rolling and pitching. Sensors carry their own axes; one gap, one torn line, one line with letters."""
    rng = np.random.default_rng(seed)
    t = 758830497 + np.cumsum(np.where(np.arange(n) % 2, 1393, 1407))
    t[1200:] += 163510
    w = np.c_[2 * np.sin(np.arange(n) / 90), np.sin(np.arange(n) / 70), 0.5 * np.cos(np.arange(n) / 80)]  # ski axes
    a = np.c_[np.zeros(n), np.zeros(n), np.full(n, 9.81)] + rng.normal(0, 0.05, (n, 3))
    rows = []
    for k in range(n):
        f = [str(t[k])]
        for s in range(1, 11):
            r = beuken.to_ski(s).T
            f += [f"{v:.2f}" for v in np.r_[r @ w[k], r @ a[k]]]
        rows.append(",".join(f + ["0.0000", "0.0000", "0.00"]))
    rows[300] = rows[300][:100]
    rows[400] = rows[400].replace("9.8", "9.x", 1)
    return ("\n".join(rows) + "\n").encode(), t, w


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    d = tmp_path_factory.mktemp("beuken")
    raw, t, w = made_up()
    return beuken.write_run(raw, "run4", d), read_skr(d / "run4.skr"), t, w


def test_true_times_and_gaps(run):
    facts, r, t, _ = run
    s = r.streams[0]
    keep = np.setdiff1d(np.arange(2000), [300, 400])
    assert facts["damaged_lines"] == 2 and facts["gaps"] == 1
    assert np.allclose(s.t * 1e6, t[keep], atol=1.01)  # uneven steps are not smoothed away
    assert s.t[np.flatnonzero(np.diff(s.segment))[-1] + 1] * 1e6 == pytest.approx(t[1200], abs=1.01)


def test_positions_and_axes(run):
    _, r, _, w = run
    assert [round(s.head["x_m"], 3) for s in r.streams] == list(beuken.X_M) and all(s.side == "right" for s in r.streams)
    assert beuken.sensor_of(r.stream("right", "ski")) == 6 and beuken.sensor_of(r.stream("right", "ski", 0.9)) == 5 and beuken.sensor_of(r.stream("right", "ski", -1)) == 10
    for s in r.streams:
        m = beuken.to_ski(beuken.sensor_of(s))
        assert np.linalg.det(m) == pytest.approx(1) and np.allclose(s.gyro[:200] @ m.T, w[:200], atol=0.02)


def test_values_over_the_range_count_as_clipped(tmp_path):
    raw, *_ = made_up(500)
    lines = raw.decode().split("\n")
    f = lines[50].split(",")
    f[1], f[6] = "4.38", "316.50"  # both happen in the real files: calibrated values a little past the range
    lines[50] = ",".join(f)
    beuken.write_run("\n".join(lines).encode(), "run4", tmp_path)
    s = read_skr(tmp_path / "run4.skr").streams[0]
    assert s.clipped.sum() == 1 and s.clipped[50] and s.acc[50, 2] == pytest.approx(32 * 9.80665, rel=1e-3)


@pytest.mark.data
def test_real_runs():
    items = manifest.load("beuken")
    assert [i.name for i in items] == ["run4", "run5"]
    for i in items:
        assert len(i.recording.streams) == 10 and 710 < i.meta["rate_hz"] < 720 and max(i.meta["clipped_acc_percent"]) < 0.2 < 1 < i.meta["clipped_gyro_percent"][4]


@pytest.mark.data
def test_real_sensors_sit_where_we_say():
    """Refit from snow data: below 5 Hz the ski turns almost as one body, so extra acceleration grows with distance from the underfoot sensor. Bending costs a few cm."""
    from scipy.signal import butter, sosfiltfilt
    r = manifest.load("beuken", "run5")[0].recording
    low = butter(3, 5, fs=714, output="sos")
    ski = {}
    seg = max(r.streams[0].segments(), key=lambda s: s.stop - s.start)
    for s in r.streams:
        m = beuken.to_ski(beuken.sensor_of(s))
        c = np.convolve(s.clipped[seg], np.ones(201), "same") > 0
        ski[beuken.sensor_of(s)] = sosfiltfilt(low, s.gyro[seg] @ m.T, axis=0), sosfiltfilt(low, s.acc[seg] @ m.T, axis=0), c
    w, a, c0 = ski[6]
    dw = np.gradient(w, 1 / 714, axis=0)
    for k in (1, 2, 3, 4, 7, 8, 9, 10):
        ok = ~(c0 | ski[k][2])
        assert np.corrcoef(ski[k][0][ok].ravel(), w[ok].ravel())[0, 1] > 0.97, k
        lever = (dw[:, 2] + w[:, 0] * w[:, 1], -dw[:, 1] + w[:, 0] * w[:, 2])  # y and z parts of dw x r + w x (w x r) for r along x
        d = ski[k][1] - a
        num = den = 0
        for j, q in ((1, lever[0]), (2, lever[1])):
            u, v = q[ok] - q[ok].mean(), d[ok, j] - d[ok, j].mean()
            num, den = num + u @ v, den + u @ u
        assert num / den == pytest.approx(beuken.X_M[k - 1], abs=0.08), k
