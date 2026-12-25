"""The checker must find planted faults, name the right one, and stay quiet on a good day. All days here are drawn, not skied."""
import io

import numpy as np
import pytest

from edgehold.data import skiday as sd
from skiday.made_up_day import UNITS, make_day

L, R, K = ("left", "cuff"), ("right", "cuff"), ("right", "ski")


def codes(day, levels=("REDO", "FIX")):
    return {(f.level, f.code) for f in day["findings"] if f.level in levels}


@pytest.mark.parametrize("units,rate", [(UNITS, 104.0), (UNITS[:2], 416.0)])
def test_good_day_is_quiet(tmp_path, units, rate):
    truth = make_day(tmp_path, seed=3, runs=2, units=units, faults={i: dict(write=dict(rate=rate)) for i in (1, 2)})
    day = sd.check_day(tmp_path)
    assert day["findings"] == []
    for i in (1, 2):
        v = day["videos"][f"film{i}"]
        assert abs(v.host(0) + truth[i]["film_offset"]) < v.err_s < 0.03
        for which, r in (("start", day["runs"][str(i)]["start"]), ("end", day["runs"][str(i)]["stop"])):
            assert np.allclose(r.stomps["right"], truth[i]["stomps"][which]["right"], atol=0.02)
    assert day["reclips"][0]["rms_deg"] == pytest.approx(truth["reclip_rms_deg"], abs=1.0)


def test_steps_and_a_failed_set_before_the_run_do_not_confuse(tmp_path):
    truth = make_day(tmp_path, seed=12, runs=1, before=True)
    day = sd.check_day(tmp_path)
    assert not codes(day), [f.text for f in day["findings"]]
    assert np.allclose(day["runs"]["1"]["start"].stomps["left"], truth[1]["stomps"]["start"]["left"], atol=0.02)
    a, b = day["runs"]["1"]["span"]
    assert a < truth[1]["span"][0] + 5 and b > truth[1]["span"][1] - 5


FAULTS = {
    "one pair of labels swapped": (dict(write=dict(relabel={L: R, R: L})), {("FIX", "swapped")}, "left cuff"),
    "all labels swapped": (dict(write=dict(relabel={L: R, R: L, K: ("left", "ski")})), {("FIX", "swapped")}, "Every sensor"),
    "ski and cuff swapped": (dict(write=dict(relabel={R: K, K: R})), {("FIX", "place")}, "labels are swapped"),
    "sensor clock 5 % slow": (dict(write=dict(clock_factor=0.95)), {("FIX", "rate")}, "the phone counts 98.8"),
    "stomp missing": (dict(draw=dict(missing=[("end", "right", 1)])), {("REDO", "stomp")}, "2 stomps"),
    "strap slipped": (dict(draw=dict(slip_deg=15)), {("REDO", "slipped")}, "turned about 1"),
    "hole in the data": (dict(write=dict(gap=(R, 50, 54))), {("REDO", "gap")}, "longest hole"),
    "one sensor 50 ms late": (dict(write=dict(late={R: 0.05})), {("FIX", "clock")}, "+5"),
    "scale 6 % off": (dict(write=dict(gain={K: 1.06})), {("FIX", "gravity")}, "10.4"),
    "no routine at the end": (dict(draw=dict(end=False)), {("REDO", "routine")}, "10 s still"),
}


@pytest.mark.parametrize("name", FAULTS)
def test_planted_fault_is_named(tmp_path, name):
    fault, want, text = FAULTS[name]
    make_day(tmp_path, seed=5, runs=1, faults={1: fault})
    day = sd.check_day(tmp_path)
    assert codes(day) == want
    assert any(text in f.text for f in day["findings"]), [f.text for f in day["findings"]]


def test_small_slip_is_below_what_we_can_see(tmp_path):
    """Stated limit, not a wish: 5 deg passes without a word."""
    make_day(tmp_path, seed=5, runs=1, faults={1: dict(draw=dict(slip_deg=5))})
    assert not codes(sd.check_day(tmp_path))


def test_loggers_without_phone_times_are_lined_up(tmp_path):
    truth = make_day(tmp_path, seed=6, runs=1, faults={1: dict(write=dict(phone_clock=False))})
    day = sd.check_day(tmp_path)
    assert not codes(day) and ("NOTE", "no_phone_clock") in codes(day, ("NOTE",))
    r = day["runs"]["1"]
    assert all(abs(sd.offset_between(r["S"], [K, R], x)) < 0.02 for x in (r["start"], r["stop"]))
    assert np.allclose(np.diff(r["start"].stomps["left"]), np.diff(truth[1]["stomps"]["start"]["left"]), atol=0.02)


def test_wrong_frame_rate_is_worked_out(tmp_path):
    make_day(tmp_path, seed=7, runs=1, wrong_fps=30.0)
    f = [f for f in sd.check_day(tmp_path)["findings"] if f.code == "video"]
    assert len(f) == 1 and "probably 240" in f[0].text


def test_checker_shows_no_angles_of_the_run(tmp_path):
    make_day(tmp_path, seed=8, runs=1, day_number=3)
    out = io.StringIO()
    sd.show(sd.check_day(tmp_path), out)
    assert "travel" not in out.getvalue() and "edge" not in out.getvalue() and "snow" in out.getvalue()


def test_missing_and_broken_files(tmp_path):
    make_day(tmp_path, seed=9, runs=1)
    b = (tmp_path / "run1.skr").read_bytes()
    (tmp_path / "run1.skr").write_bytes(b"not a recording")
    (tmp_path / "clips1.skr").unlink()
    assert codes(sd.check_day(tmp_path)) >= {("REDO", "file"), ("FIX", "video")}
    (tmp_path / "run1.skr").write_bytes(b[:len(b) // 2])  # the phone died half way
    assert ("REDO", "routine") in codes(sd.check_day(tmp_path))


def test_sheets(tmp_path):
    sd.new_day(tmp_path)
    (tmp_path / "tracks.csv").write_text("﻿spot;kind;load_n;length_mm;edge_deg;depth_mm\n1;plate;200;150;45;8,5\n")  # as a German spreadsheet saves it
    sd.new_day(tmp_path)  # must not empty what is filled in
    q, e = sd.track_loads(sd.read_sheets(tmp_path)["tracks.csv"])
    assert e[0] == pytest.approx(8.5e-3) and q[0] == pytest.approx(200 / 0.15 * np.sin(np.pi / 4))
    out = []
    add = lambda *a: out.append(a[:2])
    row = dict(spot="1", load_n="700", length_mm="1300", edge_deg="45", depth_mm="8", width_mm="16")
    sd._check_tracks([row, row | dict(load_n="150")], add)
    assert out == [("NOTE", "track")]  # only: nothing was read twice
    out.clear()
    sd._check_tracks([row | dict(depth_mm="0.08"), row | dict(load_n=""), row | dict(edge_deg="10")], add)
    assert out.count(("FIX", "track")) == 3
    out.clear()
    sd._check_tracks([row, row], add)
    assert ("REDO", "track") in out  # one load at one edge decides nothing
    q, _ = sd.track_loads([row | dict(load_n="", foot="two", edge_deg="25")], dict(mass_with_gear_kg="80", slope_deg="10"))  # standing print: weight, tilted and halved
    assert q[0] == pytest.approx(80 * 9.81 * np.cos(np.radians(15)) / 2 / 1.3 * np.sin(np.radians(25)))
    lab = dict(clip="f", run="1", turn="1", frame="100", dir="left", label="carved", labeller="x", saw_data="yes")
    out.clear()
    sd._check_labels([lab, lab | dict(frame="300")], {}, {}, add)
    assert out == [("FIX", "label"), ("FIX", "blind"), ("FIX", "label")]
    lab = dict(lab, label="clean", saw_data="no")
    ok = [lab | dict(washout="right", washout_frame="200"), lab | dict(frame="300", dir="right", washout="none", washout_frame="")]
    for change, n in (({}, 0), (dict(washout_frame=""), 1), (dict(washout_frame="350"), 1), (dict(washout="tail"), 1)):
        out.clear()
        sd._check_labels([ok[0] | change, ok[1]], {}, {}, add)
        assert len(out) == n, change


def test_bands_give_slip(tmp_path):
    """The three widths b1-skid gave: 5, 12 and 25 deg leave about 0.12, 0.3 and 0.6 m on 1.4 m of contact."""
    assert np.degrees(sd.slip_from_band([122, 291, 592])) == pytest.approx([5, 12, 25], abs=0.1)
    out = []
    add = lambda *a: out.append(a[:2])
    good = dict(run="1", turn="3", ski="left", band_mm="290")
    sd._check_bands([good], dict(ski_contact_mm="1400"), add)
    assert not out
    sd._check_bands([good | dict(band_mm="0.29"), good | dict(ski="outside")], {}, add)
    assert out == [("FIX", "sheet"), ("FIX", "band"), ("FIX", "band")]
    b = sd.host_bands(dict(info=dict(ski_contact_mm="1400"), sheets={"bands.csv": [good | dict(band_again_mm="292")]}))
    assert np.degrees(b["1"][0]["slip"]) == pytest.approx(12, abs=0.1)


def test_constant_delay_is_seen(tmp_path):
    """Saboteur S6: everything 120 ms late. Turn timing alone cannot see it; filmed switches can."""
    truth = make_day(tmp_path, seed=11, runs=2, turns=40)
    day = sd.check_day(tmp_path)
    lab, late = sd.host_labels(day), []
    w = [z for z in lab["1"] if z["washout"] == "right"]
    assert len(w) == 1 and w[0]["t_washout"] - w[0]["t"] == pytest.approx(1.0, abs=0.01)
    for delay in (0.0, 0.12):
        x = [sd.lateness(truth[i]["switches"] + delay + np.random.default_rng(i).normal(0, 0.05, len(truth[i]["switches"])), [z["t"] for z in lab[str(i)]], day["videos"][f"film{i}"].err_s) for i in (1, 2)]
        assert all(abs(m - delay) < b for m, b, _ in x)
        late.append(all(m - b > 0 for m, b, _ in x))
    assert late == [False, True]


def test_pressure_law_names_only_what_the_data_show():
    rng = np.random.default_rng(0)
    q = np.r_[np.repeat([471.0, 943, 1886], 4), np.repeat([75.0, 120, 200, 300, 400, 600, 760], 3)]
    make = lambda law, H, S: sd.depth_of(q, law, H, S) * np.exp(rng.normal(0, 0.05, len(q)))
    fit, verdict, low = sd.pressure_law(q, make("ceiling", 0.16e9, 0.086e6), 0.2e-3, 0.05)
    assert verdict in ("ceiling", "bends") and fit["ceiling"][0] < fit["no ceiling"][0] - 10
    assert fit["ceiling"][2] == pytest.approx(0.086e6, rel=0.3) and low <= 0.086e6
    fit, verdict, low = sd.pressure_law(q, make("no ceiling", 0.16e9, 0), 0.2e-3, 0.05)
    assert verdict == "none needed" and low > 0.2e6 and fit["no ceiling"][1] == pytest.approx(0.16e9, rel=0.15)
    assert sd.pressure_law(q, make("ceiling", 0.21e9, 1.3e6), 0.2e-3, 0.05)[2] < 1.3e6  # a ceiling out of reach is never ruled out


def test_depth_law_is_the_reference_law():
    """depth_of solves the same law as validation/law.py."""
    import pathlib, sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "validation"))
    import law
    for H, S in law.SNOW.values():
        for a in np.radians([20.0, 45, 60]):
            for F in (200.0, 700, 1500):
                e = float(sd.depth_of(F * np.sin(a), "ceiling", H, S))
                if e / np.sin(a) < law.W:
                    assert law.base(e, a, S, H)[0] == pytest.approx(F, rel=1e-9)


def test_power_table_runs():
    rows = sd.power(trials=3)
    assert len({q for q, *_ in rows}) >= 8 and all("nan" not in " ".join(r) for r in rows)
