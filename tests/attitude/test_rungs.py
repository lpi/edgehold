"""The r5c rung on made-up sessions, so that the one locked run cannot fail on a detail."""
import numpy as np
import pytest

from edgehold.motion import linked_turns
from edgehold.sim.render import render
from edgehold.validate import api
from edgehold.validate.rungs import r5c_axis as R

D = np.pi / 180


def test_travel_and_spread_of_axes():
    t = np.arange(0, 30, 0.01)
    assert R.travel(t, 30 * D * np.sin(t * 1.5) + 0.2, 0, 30) == pytest.approx(30, abs=0.3)
    assert np.isnan(R.travel(t, 0 * t, 0, 30))
    a = R.spread_of_axes([[1, 0, 0], [-1, 0, 0], [np.cos(0.1), np.sin(0.1), 0], [np.nan] * 3])
    assert a[:3].max() < 5 and a[3] == 90


def test_made_up_session_scores_all_rows():
    m = linked_turns(60.0, 208.0, 11.0, 4.0, 35 * D, 40 * D)
    r = render(m, "g1", 1, off=("flex", "loss", "outage")).recording
    for s in r.streams:  # like Hrasko: on skis, device time = host time
        s.t = s.t - np.median(s.host_pairs[:, 1] - s.host_pairs[:, 2])
        s.host_pairs[:, 1] -= np.median(s.host_pairs[:, 1] - s.host_pairs[:, 2])
        s.head["place"] = "ski"
    out = R.session(r, [(2.0, 28.0), (31.0, 57.0)])
    rows = R.rows(out, "dev", "made up", 2)
    assert [x.id for x in rows] == R.IDS
    by = {x.id: x for x in rows}
    assert by["r5c.axis"].value < 1.5 and by["r5c.null_pairs"].value == 1.0
    assert "worst error 0" in by["r5c.travel_gain"].note  # a ski that really rolls further is seen
    assert not api.passes("r5c.travel_gain", by["r5c.travel_gain"].baselines["always 45 deg"])


def test_locked_session_stays_shut():
    from edgehold.data.manifest import load
    with pytest.raises(PermissionError):
        load("hrasko", locked=True)
