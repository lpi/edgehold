"""The drop test for 'does the band smooth before it thins out'. All drops are made up."""
import numpy as np
import pytest

from edgehold.validate.grades import desk as D


def test_a_drop_adds_up_to_zero_before_any_sensor_sees_it():
    rng = np.random.default_rng(1)
    for _ in range(20):
        a = D.drop(rng) - D.G
        assert abs(a.sum() / D.HI) < 0.02 * np.abs(a).sum() / D.HI


@pytest.mark.parametrize("rate, touch", [(100, (.005, .012)), (50, (.012, .025))])
def test_smoothing_and_not_smoothing_are_told_apart(rate, touch):
    """A plain mean smooths as well as a sharp filter, but the noise and knock checks in bandtool took it for no filter at all."""
    rng = np.random.default_rng(2)
    say = lambda c: [D.sitting(rng, c, rate, 16.0, touch=touch)[0] for _ in range(4)]
    folds = []
    for c, (_, _, _, smooths) in D.CHAINS.items():
        if smooths is True:
            assert set(say(c)) == {"smoothed first"}, c
        elif smooths is False:
            folds += say(c)
    assert "smoothed first" not in folds and folds.count("NOT smoothed first") >= 8


def test_a_landing_that_was_cut_off_is_not_taken_for_folding():
    assert D.verdict([-0.6] * 20) == ("landing too hard, use something softer", 0.6)
    assert D.verdict([-0.6] * 15 + [0.6] * 5)[0] == "NOT smoothed first" and D.verdict([0.02, None] * 20)[0] == "smoothed first"
    assert D.verdict([0.2] * 20)[0] == "cannot tell" and D.verdict([0.5] * 19 + [None] * 9)[0] == "too few good drops"
    rest = np.full(200, D.G)
    assert D.leftover(rest, 100) is None
    knocked = rest.copy()
    knocked[100] = 7.9 * D.G
    assert D.leftover(knocked, 100) is None  # near the end of the range
