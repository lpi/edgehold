"""Both sides of rung r5a must be measured by the same code, noise must miss, and the lock must hold."""
import json

import numpy as np
import pytest

from edgehold.sim.roughness import predict, real
from edgehold.validate.api import CRITERIA, LockedError, passes
from edgehold.validate.rungs import r5a_vibration as rung


def fake(level_db, f0=20.0, fs=714.29, seconds=20, seed=0):
    """Ten sensors: 1 g plus a tone on z whose strength grows by level_db per position."""
    t = np.arange(int(seconds * fs)) / fs
    a = np.zeros((len(t), 10, 3))
    a[..., 2] = 1 + 0.3 * 10 ** (np.asarray(level_db) / 20) * np.sin(2 * np.pi * f0 * t)[:, None]
    return a


def test_tone_lands_in_its_band_with_the_right_power():
    for f0, band, gain in ((2.0, 0, 1), (6.0, 1, 1), (12.0, 2, 1)):
        L = real.Levels().add(fake(np.zeros(10), f0) if f0 > 3 else fake(np.zeros(10), f0) + fake(np.zeros(10), 25.0) * [0, 0, 1] - [0, 0, 1], 714.29)
        assert L.level()[band, 0] == pytest.approx(10 * np.log10(0.3 ** 2 / 2), abs=0.15)


def test_same_answer_at_either_sample_rate_and_after_the_same_clip():
    """The simulator runs at 1664 Hz, the recorder at 714 Hz."""
    rng = np.random.default_rng(0)
    f, ph, amp = rng.uniform(0.6, 60, 60), rng.uniform(0, 6.3, 60), rng.uniform(0, 0.3, 60)
    out = []
    for fs in (714.29, 1664.0):
        t = np.arange(int(30 * fs)) / fs
        x = (amp * np.sin(2 * np.pi * f * t[:, None] + ph)).sum(1)
        a = np.zeros((len(t), 10, 3))
        a[..., 2] = 1 + x[:, None] * np.linspace(1, 30, 10)
        L = real.Levels(foot=0, signal="z").add(real.clip(a), fs)
        out.append((L.level(), L.clipped()))
    np.testing.assert_allclose(out[0][0], out[1][0], atol=0.15)
    np.testing.assert_allclose(out[0][1], out[1][1], atol=0.01)
    assert out[0][1][0] == 0 < out[0][1][-1]


def test_perfect_model_passes_and_noise_misses_along_the_ski():
    db = np.array([5, 7, 9, 12, 16, 0, 3, 5, 9, 12.0])
    make = lambda s: {r: real.Levels(signal=s).add(fake(db, 20 + r), 714.29) for r in (4, 5)}
    n, z = make("norm"), make("z")
    good, _ = rung.compare(n[4].level(), z[4].level(), n, z)
    assert good["r5a.along_ski"] < 0.2
    total = 10 * np.log10((10 ** (n[4].level()[:, real.FOOT] / 10)).sum())
    bad, _ = rung.compare(*predict.noise(total, seconds=40), n, z)
    assert not passes("r5a.along_ski", bad["r5a.along_ski"])


def test_clipped_positions_are_dropped():
    a = fake(np.zeros(10))
    g = np.zeros_like(a)
    g[: len(a) // 20, 4] = real.GYRO_CLIP
    L = real.Levels().add(a, 714.29, g)
    assert L.clipped()[4] > 0.01 and L.clipped()[3] == 0 and L.clipped(acc_only=True)[4] == 0


def test_locked_runs_stay_shut():
    with pytest.raises(LockedError):
        real.load(6)
    with pytest.raises(ValueError):
        real.load(2)


@pytest.mark.data
def test_noise_against_the_real_development_runs():
    """White noise of the right strength PASSES the three underfoot rows (the real signal is nearly white there), so those rows can only be WEAK. Along the ski it misses."""
    n, z = predict.real_levels(real.DEV), predict.real_levels(real.DEV, "z")
    dev = np.array([v.level() for v in n.values()])
    v, _ = rung.compare(*predict.noise(float(np.mean(10 * np.log10((10 ** (dev[:, :, real.FOOT] / 10)).sum(1))))), n, z)
    assert not passes("r5a.along_ski", v["r5a.along_ski"])
    assert all(passes(i, v[i]) for i in rung.IDS[:3])


@pytest.mark.skipif(not predict.FILE.exists(), reason="no prediction frozen yet")
def test_prediction_file_is_complete():
    p = json.loads(predict.FILE.read_text())
    assert p["slope"] == 2.0 and len(p["seeds"]) >= 5 and p["crashed"] == 0
    assert np.isfinite(p["norm_db"]).all() and np.shape(p["z_db"]) == (3, 10)
    assert set(rung.IDS) <= set(CRITERIA)
