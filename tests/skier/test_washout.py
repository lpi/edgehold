from edgehold.sim.skier.washout import tell_apart


def test_separation_uses_no_load_or_slip_features_and_needs_both_classes():
    def row(case, seed):
        t = dict(edge_peak_at=.4, inside_over_outside=.7, turn_s=2, boot_turn_deg=65, edge_jerk=4)
        return dict(case=case, seed=seed, turns=[t])

    a = [row("a", i) for i in range(3)]
    b = [row("b", i) for i in range(3)]
    assert tell_apart(a+b, "a", "b") == (.5, 6)
    assert tell_apart(a+b[:2], "a", "b")[1] == 0
    assert tell_apart([], "a", "b")[1] == 0


def test_onset_is_measured_and_not_assigned_from_the_case_name():
    import pytest
    from edgehold.sim.skier.washout import report

    late = dict(slip_first_deg=1, slip_second_deg=8, slip_growth_deg=7, slip_from=.65, slide_deg=8,
                edge_first_deg=35, edge_second_deg=15, edge_peak_at=.4, turn_s=2, speed=8)
    early = dict(late, slip_from=.2)
    row = dict(case="washout_edge", strength=.8, base="carve", turns=[late, early], fall=None, seed=0)
    assert "| washout_edge | 0.8 | 2 | 2 | 2 | 1 |" in report([row])
    assert "| washout_edge | 0.8 | 1 | 0 | 1 | 0 |" in report([dict(row, turns=[dict(late, slip_first_deg=-8, slip_growth_deg=16)])])
    with pytest.raises(ValueError, match="baseline"):
        report([row, dict(row, base="steep")])
