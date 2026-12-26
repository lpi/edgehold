"""The first-quarter puzzle (docs/streams/b2-val-skiing.md): the numbers that separate a wrong heading from a real brake must do so on made-up skiers, and the two repairs must come back. Needs the open data, because
the made-up skiers move like the average of a real one."""
import numpy as np
import pytest

import val_skiing.first_quarter as F
from edgehold.data import gs
from edgehold.validate.rungs import r4b_skiing as R

pytestmark = pytest.mark.data


def test_edge_change_tells_a_wrong_heading_from_a_brake():
    clean, heading, brake = (F.pooled(F.world("A", kind, size, seeds=(0,))) for kind, size in (("plain", 0.0), ("heading", np.radians(11)), ("brake", 0.085)))
    assert abs(clean["along"][0] - R.MU) < 0.015  # smoothing and the loader alone make no brake
    assert abs(heading["along"][0] - brake["along"][0]) < 0.02 and heading["along"][0] > clean["along"][0] + 0.05  # both look alike in the quarter ...
    assert brake["n1"][0] > heading["n1"][0] + 0.03  # ... and differ where the side force is zero
    assert heading["n2"][0][1] > brake["n2"][0][1] + 0.06


def test_gear_left_out_looks_like_a_brake():
    """The fault of the files. Before with_gear() the scorer took this for loss."""
    kg = R.with_gear(gs.load_run("A1")).meta["gear_kg"]
    m, s, W = F.made_up_run(kind="plain", skier="A", gear=kg)
    along = lambda s: F.pooled([(s, s["h"]["both feet"], W)])["along"][0]
    assert along(s) > 0.07
    assert abs(along(F.signals(R.with_gear(m, kg))) - R.MU) < 0.015


def test_files_have_the_mass_centre_of_the_bare_body():
    from edgehold.sim.fullbody.inputs import FOOT, body_com
    p, m = gs.pose("B1"), gs.load_run("B1")
    at = lambda k: p["pos"][:, p["names"].index(k)]
    i, j = (int(x * gs.FS) for x in m.meta["skiing"])
    ankles = (at("LeftFoot") + at("RightFoot")) / 2
    feet = (at("LeftFoot") + at("LeftToe") + at("RightFoot") + at("RightToe")) / 4
    body = (1 - 2 * FOOT) * body_com(p) + 2 * FOOT * feet - ankles
    off = lambda x: np.median(np.linalg.norm(p["foot_to_com"] - x, axis=1)[i:j])
    kg = R.with_gear(m).meta["gear_kg"]
    assert off(body) < 0.02 and off(body * m.meta["mass_kg"] / (m.meta["mass_kg"] + kg)) > 0.08


def test_snow_clock_finds_a_planted_shift():
    with F.planted(F.made_up("plain", "A", noise=0.004)[0]):
        lean = gs.alignment("A1")[0] / gs.FS * 1000
        shift, err, _ = gs.snow_clock("A1")
    assert abs(lean + shift - 125.0) < 5 and err < 5


@pytest.mark.slow
def test_two_clocks_without_force_agree_on_real_runs():
    a, b = (np.array([f(r)[0] for r in F.RUNS if F.load(r)]) for f in (gs.snow_clock, F.bob_clock))
    assert np.corrcoef(a, b)[0, 1] > 0.8 and np.abs(a - b).max() < 45
    assert a[[3, 4, 7, 8, 9]].max() < -40  # skiers B and E: the lean of the body is a late clock
