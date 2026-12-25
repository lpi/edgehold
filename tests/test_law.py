"""The reference law of validation/law.py: its closed forms, its column model and the committed vectors agree."""
import json
import math
import pathlib
import sys

import numpy as np

V = pathlib.Path(__file__).resolve().parents[1] / "validation"
sys.path.insert(0, str(V))
import law  # noqa: E402
import make_vectors  # noqa: E402


def test_closed_form_matches_columns():
    for H, S0 in law.SNOW.values():
        for deg in (5, 20, 45, 70):
            for e in (0.3e-3, 2e-3, 9e-3):
                a, z = math.radians(deg), np.zeros(80000)
                F, yc, w = law.base(e, a, S0, H)
                G, M = law.columns(z, -0.005, 1e-6, e, 0.0, a, S0, H, S0, max(law.KU, 10 * H))
                assert abs(F / G - 1) < 2e-3 and abs(yc / (M / G) - 1) < 2e-3


def test_pressed_straight_down_there_is_no_side_force():
    for H, S0 in law.SNOW.values():
        for deg in (20, 45, 65):
            a, e = math.radians(deg), 3e-3  # shallow enough that neither the base nor the side of the ski is buried
            Fb, Fw = law.base(e, a, S0, H)[0], law.wall(e, a, S0, H)[0]
            up = Fb * math.cos(a) + Fw * math.sin(a)
            assert abs(Fb * math.sin(a) - Fw * math.cos(a)) < 1e-9 * up and abs(Fw * math.sin(a) / up - math.sin(a) ** 2) < 1e-9


def test_vectors_are_what_the_law_gives():
    s, t = (json.loads((V / "vectors" / n).read_text()) for n in ("strip.json", "trench.json"))
    assert s["cases"] == json.loads(json.dumps(make_vectors.strips())) and t["substeps"] == make_vectors.SUB
    for c in t["cases"][:4]:
        assert np.allclose(make_vectors.trench(c["snow"], c["points"]), c["base_wall_moment"], rtol=1e-9, atol=1e-9)


def test_presets_agree_with_the_interface():
    from edgehold.sim.api import SNOWS, Ski, Snow
    assert {k: (s.H, s.S0) for k, s in SNOWS.items()} == law.SNOW
    d = Snow()
    assert (d.S90, d.rate_exp, d.Ku, d.mu, Ski().waist, Ski().sidewall) == (law.S90, law.RATE, law.KU, law.MU, law.W, law.SIDEWALL)
    assert np.allclose(np.radians(np.transpose(d.tilt_deg)), [law.TX, law.TY])
