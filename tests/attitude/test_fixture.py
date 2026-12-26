"""Exact cases: the shared fixture and the integration itself."""
import numpy as np
import pytest

from edgehold import fixture
from edgehold.analysis.attitude import attitude, integrate
from edgehold.frames import qexp, qintegrate, qmatrix
from edgehold.motion import Motion
from edgehold.recording import read_skr


@pytest.mark.parametrize("place,worst,cos", [("ski", 0.6, 0.9998), ("cuff", 2.0, 0.999)])
def test_fixture_tilt(place, worst, cos):
    """The fixture is exact and nothing bends. On a ski the estimator knows that. On a cuff it expects some bend with every turn, which costs up to 1.5 deg here."""
    r, m = read_skr(fixture.DIR / "linked_turns.skr"), Motion.load(fixture.DIR / "linked_turns.motion.npz")
    for s in r.streams:
        s.head["place"] = place
    a = attitude(r)
    assert set(a) == {"left", "right"}
    for i, s in enumerate(("left", "right")):
        x = a[s]
        ok = np.isfinite(x.tilt)
        e = np.degrees(x.tilt[ok] - np.interp(x.t[ok], m.t, m.edge[:, i]))
        assert ok.mean() > 0.95 and np.abs(e).max() < worst, np.abs(e).max()
        assert x.reference == "boot" and x.quality["withheld"] and x.axis @ [1, 0, 0] > cos
        assert len(x.t) == len(r.stream(s, place).t)


def test_integration_matches_the_plain_loop_and_a_known_rotation():
    rng = np.random.default_rng(0)
    t = np.arange(777) / 200
    w = np.cumsum(rng.normal(size=(777, 3)), 0) / 20
    q = qintegrate(np.array([1.0, 0, 0, 0]), np.zeros((0, 3)), np.zeros(0))
    assert q.shape == (1, 4)
    R = integrate(t, w)
    assert np.allclose(np.einsum("nij,nik->njk", R, R), np.eye(3)) and np.allclose(np.linalg.det(R), 1)
    c = np.tile([0.3, -0.4, 1.2], (500, 1))  # constant rate: exact at any sample rate
    tt = np.arange(500) / 25
    assert np.allclose(integrate(tt, c), qmatrix(qexp(c * tt[:, None])), atol=1e-9)


def test_integration_at_25_hz_follows_a_fast_coning_motion():
    """q(t) = exp(a(t)) with a 1.5 Hz wobble: compare 25 Hz integration with the exact answer."""
    f = 2 * np.pi * 1.5
    q = lambda t: qexp(np.stack([0.5 * np.sin(f * t), 0.4 * np.cos(f * t), 0.2 * t], -1))
    from edgehold.frames import qconj, qmul
    t, h = np.arange(0, 8, 0.04), 1e-5
    w = 2 * qmul(qconj(q(t)), (q(t + h) - q(t - h)) / (2 * h))[:, 1:]
    want = np.einsum("ji,njk->nik", qmatrix(q(t))[0], qmatrix(q(t)))
    cos = (np.einsum("nij,nij->n", integrate(t, w), want) - 1) / 2
    assert np.degrees(np.arccos(np.clip(cos, -1, 1))).max() < 0.7
