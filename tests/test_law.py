"""The reference law of validation/law.py: its closed forms, its column model and the committed vectors agree."""
import json
import math
import pathlib
import sys

import numpy as np

V = pathlib.Path(__file__).resolve().parents[1] / "validation"
sys.path.insert(0, str(V))
import check_law  # noqa: E402
import law  # noqa: E402
import make_vectors  # noqa: E402


def test_closed_form_matches_columns():
    for H, S0 in law.SNOW.values():
        for deg in (5, 20, 45, 70):
            for e in (0.3e-3, 2e-3, 9e-3):
                a = math.radians(deg)
                F, yc, w = law.base(e, a, S0, H)
                G, Gw, M, _ = law.Place((H, S0), 1e-6).go(a, e, 0.0)
                assert abs(F / G - 1) < 2e-3 and abs(yc / (M / G) - 1) < 2e-3 and abs(law.wall(e, a, S0, H)[0] - Gw) < 2e-3 * G


def test_pressed_straight_down_there_is_no_side_force():
    for H, S0 in law.SNOW.values():
        for deg in (20, 45, 65):
            a, e = math.radians(deg), 3e-3  # shallow enough that neither the base nor the side of the ski is buried
            Fb, Fw = law.base(e, a, S0, H)[0], law.wall(e, a, S0, H)[0]
            up = Fb * math.cos(a) + Fw * math.sin(a)
            assert abs(Fb * math.sin(a) - Fw * math.cos(a)) < 1e-9 * up and abs(Fw * math.sin(a) / up - math.sin(a) ** 2) < 1e-9


def test_vectors_are_what_the_law_gives():
    s, t, p = (json.loads((V / "vectors" / n).read_text()) for n in ("strip.json", "trench.json", "steps.json"))
    assert s["cases"] == json.loads(json.dumps(make_vectors.strips())) and t["substeps"] == make_vectors.SUB
    assert len(t["cases"]) == 22 and len(p["cases"]) == 10
    for c in t["cases"]:
        got, want = np.array(make_vectors.trench(c["snow"], c["points"], 1e-5)), np.array(c["base_wall_moment"])
        assert np.abs(got - want)[:, :2].max() < 2e-3 * want[:, :2].max(), c["name"]
    for c in p["cases"]:
        f, w = make_vectors.follow(c["snow"], c["path"], c["start"], 1e-5)
        assert np.abs(np.array(f) - c["base_wall_moment"])[:, :2].max() < 2e-3 * np.max(c["base_wall_moment"]) and abs(w / c["work_J_per_m"] - 1) < 0.005, c["name"]


def test_retreat_gives_nothing_back():
    """Review finding r-physics 2. A strip that leaves inward and upward must be pushed by nothing but the wall. Marking the snow only at the ends of a step fails."""
    p = json.loads((V / "vectors" / "steps.json").read_text())
    r = p["retreat"]
    for snow in ("recreational", "race"):
        end = r["converged_J_per_m"][snow]
        # by hand: at depth z the side is in contact while it rises by min(side cos a, e - z), and goes (v_in - v_up tan a) / v_up as far inward meanwhile
        z = (np.arange(12000) + 0.5) * 1e-6
        hand = np.minimum(law.SNOW[snow][0] * z, law.SNOW[snow][1]) @ np.minimum(law.SIDEWALL * math.cos(math.pi / 4), 12e-3 - z) * 1e-6 * (4.0 - 1.5) / 1.5
        assert abs(end / hand - 1) < 0.01
        for rate in (416, 1664):
            path = make_vectors.retreat(rate)
            for faults in ({}, dict(path=False)):
                P, w = law.Place(snow, 1e-5, reach=0.2, **faults), [0.0]
                for d, e, y in path:
                    P.go(math.radians(d), e, y)
                    w.append(P.work_end)
                worst, total = min(np.diff(w)[21:]), w[-1] - w[21]
                if faults:
                    assert worst < -0.01 * end and total < 0.2 * end  # the fault is seen
                else:
                    assert worst >= 0 and 0.7 * end < total <= end


def test_work_is_strength_times_newly_swept_area():
    for snow, HS in law.SNOW.items():
        for name, points in check_law.BOOKS.items():
            p = check_law.line(points, 1000)
            w, a = check_law.book(snow, p, dy=1e-5)[0], check_law.swept(p, *HS)
            assert abs(w / a - 1) < 0.02, (snow, name, w, a)


def test_straight_glide_on_edge_pays_for_its_trench():
    """r1.plough: one wall point for all depths loses a quarter of the work, one for every depth loses none."""
    for deg in (10, 23):
        p = check_law.gliding(deg, n=300)
        left = check_law.swept(p, *law.SNOW["race"])
        assert abs(check_law.book("race", p, dy=1e-5)[0] / left - 1) < 0.03
        assert check_law.book("race", p, dy=1e-5, by_depth=False)[0] < 0.8 * left


def test_pressing_twice_in_one_place_costs_once():
    for snow in law.SNOW:
        for deg in (20, 45, 65):
            w = check_law.cycle(math.radians(deg), snow, [(8e-3, 0.0), (-1e-3, 0.0)], 500)
            assert abs(w[1]) < 0.02 and abs(w[2]) < 0.02, (snow, deg, w)


def test_a_resting_ski_does_not_sink():
    """Why loading may not depend on the approach speed: under 700 N/m on ordinary snow the strip must stop, and stay."""
    H, S0 = law.SNOW["recreational"]
    for deg in (0.5, 45):
        a, b = (check_law.run(math.radians(deg), 700.0, 0.0, T, 3.0, 4e-6, H, S0)[0] for T in (0.05, 0.1))
        assert 0 < b - a + 1e-7 < 2e-6


def test_traction_never_pushes_along():
    for deg in (8, 15, 25, 35, 60):
        a = math.radians(deg)
        for out in (0.05, 0.25, 1.0, 4.0):
            for sink in (-1.0, 0.0, 0.1, 1.0, 3.0):
                vt = out * math.cos(a) - sink * math.sin(a)
                assert law.traction(1.0, a, vt, law.cutting_speed(out, sink, a)) * vt >= 0
        assert abs(law.traction(1.0, a, math.cos(a), 1.0) / math.tan(law.tilt(a)) - 1) < 1e-6  # steady cutting keeps its full force tilt


def test_presets_agree_with_the_interface():
    from edgehold.sim.api import SNOWS, Ski, Snow
    assert {k: (s.H, s.S0) for k, s in SNOWS.items()} == law.SNOW
    d = Snow()
    assert (d.S90, d.rate_exp, d.Ku, d.mu, Ski().waist, Ski().sidewall) == (law.S90, law.RATE, law.KU, law.MU, law.W, law.SIDEWALL)
    assert np.allclose(np.radians(np.transpose(d.tilt_deg)), [law.TX, law.TY])
