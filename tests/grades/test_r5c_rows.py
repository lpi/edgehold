"""How r5c counts runs without a value and two sessions. Numbers here are made up."""
import numpy as np

from edgehold.validate.rungs import r5c_axis as R


def one(travel, gain=None, axis=None):
    n = len(travel)
    v = np.array(travel, float)
    o = dict(axis=axis or [np.array([1.0, 0, 0])] * n, slope_axis=[], sign=[1.0] * n, travel=v.tolist(), cf=v.tolist(), slope=[], gain=(1.15 * v if gain is None else np.array(gain, float)).tolist(),
             cf_gain=v.tolist(), slope_gain=[], own=v.tolist(), real=(1.15 * v).tolist())
    return dict(left=o, right=dict(o))


def by(rows):
    return {r.id: r for r in rows}


def test_a_run_without_a_value_counts_as_failed_not_as_nan():
    """The locked session gave 'not a number' for r5c.travel_gain, for our estimator and for every baseline, because one interval held no run."""
    nan = float("nan")
    a = by(R.rows(one([40, 41, nan], axis=[np.array([1.0, 0, 0])] * 2 + [np.full(3, nan)]), "dev", "x", 3))
    assert a["r5c.travel_gain"].value == 90 and a["r5c.axis"].value == 90 and a["r5c.null_pairs"].value == 1 / 3
    assert all(np.isfinite(v) for r in a.values() for v in r.baselines.values())
    b = by(R.rows(one([40, 41, 42]), "dev", "x", 3))
    assert b["r5c.travel_gain"].value < 1e-9 and b["r5c.null_pairs"].value == 1


def test_the_worse_session_counts_in_every_row():
    good, bad = R.rows(one([40, 41, 42]), "dev", "good", 3), R.rows(one([40, 50, 60], gain=[40, 50, 60]), "dev", "bad", 3)
    for order in ((good, bad), (bad, good)):
        r = by(R.worse_of(list(zip(("first", "second"), order))))
        assert r["r5c.null_pairs"].value == 0 and abs(r["r5c.travel_gain"].value - 9) < 1e-9 and r["r5c.null_pairs"].split == "dev"
        assert "first" in r["r5c.axis"].note and "second" in r["r5c.axis"].note
