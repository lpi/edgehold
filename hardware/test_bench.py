"""uv run pytest hardware/test_bench.py      Made-up recordings with known faults, through the real file format."""
import os
import sys
from dataclasses import replace

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(__file__))
import bench

from edgehold.grades import BAND10
from edgehold.motion import Motion
from edgehold.recording import SkrWriter, read_skr, stream_head
from edgehold.sim.render import render

RATE = 104.0
OFF, SCALE = np.array([0.30, -0.25, 0.39]), np.array([1.01, 0.985, 1.02])     # datasheet-sized faults: 40 mg, 2 %
ZERO, GAIN = np.radians([2.0, -3.0, 1.0]), 1.04


def record(path, up, w, drop=None, epoch2=None, rate=RATE, gyro=True, seed=0):
    """up: unit vector 'up' in sensor axes, w: true rate in rad/s, both n x 3."""
    rng = np.random.default_rng(seed)
    a = SCALE * (9.81 * up) + OFF + rng.normal(0, 0.02, up.shape)
    g = GAIN * w + ZERO + rng.normal(0, np.radians(0.05), w.shape)
    h = stream_head(0, "left", RATE, gyro_range_dps=2000.0 if gyro else None)
    c = np.hstack([a / h["acc"]["scale"]] + ([g / h["gyro"]["scale"]] if gyro else [])).round().astype(int)
    with SkrWriter(path, dict(format="SKR1", session="bench", created_utc="2026-12-25T00:00:00Z", source="test", app="test", notes="", streams=[h])) as f:
        for k in range(0, len(c), 13):
            if drop and drop[0] <= k < drop[1]:
                continue
            e = 2 if epoch2 and k >= epoch2 else 1
            f.imu(0, k / rate * 1e9, 1e9 / rate, c[k:k + 13], k, epoch=e, temp_c=20 - 30 * k / len(c))
    return read_skr(path).streams[0]


def six_faces(skip=None, tilt_deg=3.0):
    ups, rng = [], np.random.default_rng(3)
    for k in range(6):
        if k == skip:
            continue
        u = np.eye(3)[k % 3] * (1 if k < 3 else -1) + np.radians(tilt_deg) * rng.normal(0, 0.6, 3)
        ups.append(np.repeat([u / np.linalg.norm(u)], int(10 * RATE), 0))
        ups.append(np.linalg.qr(rng.normal(size=(int(3 * RATE), 3, 3)))[0][:, 0])     # handling between faces
    return np.vstack(ups)


def table_turn(turns, seconds=20.0, drop=None, **k):
    n, still = int(seconds * RATE), int(6 * RATE)
    x = np.linspace(0, 1, n)
    speed = np.sin(np.pi * x) ** 2
    speed *= 2 * np.pi * turns / (speed.sum() / RATE)
    w = np.zeros((n + 2 * still, 3))
    w[still:still + n, 2] = speed
    return np.tile([0, 0, 1.0], (len(w), 1)), w


def test_faces(tmp_path):
    up = six_faces()
    r = bench.faces(record(tmp_path / "a.skr", up, np.zeros_like(up)))
    assert r["ok"] and r["positions"] == 6
    assert np.allclose(np.array(r["offset_mg"]) * 9.81e-3, OFF, atol=0.01)
    assert np.allclose(np.array(r["reads_too_much_percent"]) / 100 + 1, SCALE, atol=0.001)
    assert r["worst_after"] < 0.001 < r["worst_g_error_before"]


@pytest.mark.parametrize("skip", range(6))
def test_missing_face_is_named(tmp_path, skip):
    up = six_faces(skip)
    r = bench.faces(record(tmp_path / "a.skr", up, np.zeros_like(up)))
    assert not r["ok"] and ("+-"[skip // 3] + "xyz"[skip % 3]) in r["why"]


def test_turn(tmp_path):
    r = bench.turn(record(tmp_path / "a.skr", *table_turn(5)), 5)
    assert r["ok"] and r["axis"] == "z" and abs(r["reads_too_much_percent"] - 4.0) < 0.15


def test_wrong_number_of_turns_fails(tmp_path):
    s = record(tmp_path / "a.skr", *table_turn(4))
    assert not bench.turn(s, 5)["ok"]


def test_gap_in_turn_fails(tmp_path):
    s = record(tmp_path / "a.skr", *table_turn(5), drop=(1300, 1430))
    assert "missing" in bench.turn(s, 5)["why"]


def test_no_gyro(tmp_path):
    assert not bench.turn(record(tmp_path / "a.skr", *table_turn(5), gyro=False), 5)["ok"]


def test_soak(tmp_path):
    up = np.tile([0, 0, 1.0], (int(120 * RATE), 1))
    good = bench.soak(record(tmp_path / "a.skr", up, 0 * up, rate=RATE * 1.03))
    assert good["ok"] and abs(good["rate_hz"] / RATE / 1.03 - 1) < 1e-3 and good["coldest_c"] < -9
    lost = bench.soak(record(tmp_path / "b.skr", up, 0 * up, drop=(2600, 2730)))
    assert not lost["ok"] and lost["gaps"] == 1 and abs(lost["lost_percent"] - 100 * 130 / len(up)) < 0.01
    assert bench.soak(record(tmp_path / "c.skr", up, 0 * up, epoch2=5200))["restarts"] == 1


def simulated_band(minutes, seed=0, **k):
    """A band lying still, with the losses that grades.py guesses for it: 1 % in small pieces and one hole of 2 s in 3 minutes."""
    t = np.arange(0, 60 * minutes, 0.02)
    z, q, up = np.zeros((len(t), 2, 3)), np.zeros((len(t), 2, 4)), np.zeros((len(t), 2, 3))
    q[..., 0] = up[..., 2] = 1
    m = Motion(t=t, p=z, q=q, v=z, w=z, a=z, dw=z, n=up, meta=dict(kind="analytic", source="standing"))
    return render(m, replace(BAND10["band"], **k), seed).recording.streams


def test_band_limits_let_our_simulated_band_pass():
    """Review r-app 3: 'no gaps, nothing lost' fails every sensor that only streams, our own simulated band included."""
    for s in simulated_band(20):
        assert not bench.soak(s)["ok"]
        r = bench.soak(s, band=True)
        assert r["ok"] and 1 < r["lost_percent"] < 3 and 2 < r["longest_hole_s"] < 2.5, r


def test_band_limits_still_catch_a_bad_band(tmp_path):
    up = np.tile([0, 0, 1.0], (int(660 * RATE), 1))
    band = lambda name, **k: bench.soak(record(tmp_path / name, up, 0 * up, **k), band=True)
    assert band("good.skr")["ok"]
    r = band("hole.skr", drop=(26000, 26000 + 26 * 13))                   # 338 samples, 3.25 s, only 0.5 %
    assert not r["ok"] and "hole" in r["why"] and "lost" not in r["why"] and abs(r["longest_hole_s"] - 3.25) < 0.02
    r = band("slow.skr", rate=52.0)
    assert not r["ok"] and "95 samples" in r["why"]
    r = band("restart.skr", epoch2=26000)
    assert r["ok"] and r["restarts"] == 1 and r["longest_hole_s"] < 0.05       # nothing is missing: said, not failed
    r = band("restart_hole.skr", epoch2=26000, drop=(26000, 26000 + 26 * 13))
    assert not r["ok"] and abs(r["longest_hole_s"] - 3.25) < 0.05                                        # missing time counts across a restart


def test_band_holes_are_counted_from_the_sample_index():
    """Every missing sample counts once, also single ones, and the count agrees with the index of the file (b2-band, board #753)."""
    s = simulated_band(20)[0]
    r = bench.soak(s, band=True)
    jumps = np.diff(s.index)
    assert len(np.unique(s.epoch)) == 1 and r["holes"] == (jumps > 1).sum()
    assert abs(r["lost_percent"] - 100 * (jumps - 1).sum() / (s.index[-1] - s.index[0] + 1)) < 0.01


def test_band_losing_too_much_or_too_short():
    r = bench.soak(simulated_band(20, loss=0.04)[0], band=True)
    assert not r["ok"] and "3 % lost" in r["why"]
    r = bench.soak(simulated_band(2)[0], band=True)
    assert not r["ok"] and "too short" in r["why"]


def test_command_line(tmp_path, capsys):
    record(tmp_path / "a.skr", *table_turn(5))
    assert bench.main(["turn", str(tmp_path / "a.skr")]) == 0 and "PASS" in capsys.readouterr().out
    assert bench.main(["soak", str(tmp_path / "a.skr"), "--band"]) == 1 and "too short" in capsys.readouterr().out
    assert bench.main(["turn", str(tmp_path / "a.skr"), "--turns", "4"]) == 1
