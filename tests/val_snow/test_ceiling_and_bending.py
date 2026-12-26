"""The filed pressing ceiling, the bench test of a real ski and the bending causes: what is quoted in docs/streams/b2-val-snow.md."""
import csv
import json
import math

import numpy as np
import pytest

from edgehold.sim.api import SNOWS, Ski
from edgehold.validate.api import ROOT, passes, verdict
from edgehold.validate.rungs import r2_snow as r2
from edgehold.validate.rungs import r3_ski as r3
from edgehold.validate.rungs import r4a_sledge as r4

HERE = ROOT / "validation/predictions"


def needs(*names):
    gone = [n for n in names if not (r2.DATA / n).exists()]
    return pytest.mark.skipif(bool(gone), reason="not in this copy: " + ", ".join(gone))


@needs("federolf2005_press.csv")
def test_the_filed_numbers_are_the_fit_on_the_racing_piste():
    _, a, D, F = r2.plate_runs("68")
    H, P, err = r2.fit_plate(r2.RIVALS["race_plate"], a, D, F)
    assert (r2.PRESET["H_Pa_per_m"], r2.PRESET["P_Pa"]) == (0.96e9, 0.80e6)  # filed in dcd8455 before any score
    assert H == pytest.approx(0.96e9, rel=0.01) and P == pytest.approx(0.80e6, rel=0.01) and err == pytest.approx(0.212, abs=0.003)


@needs("federolf2005_press.csv", "federolf2005_fits.csv", "moessner2013_fig5.csv")
def test_ceiling_table():
    t = {r["law"]: r for r in r2.ceiling_table()}
    ours, now, plain, none = (t[k] for k in r2.RIVALS)
    assert ours["A angle left out"] == pytest.approx(0.286, abs=0.005)
    assert ours["A angle left out"] < min(x["A angle left out"] for x in (now, plain, none))
    assert not passes("r2a.press45", ours["B H fitted, worse side, N"]) and now["B H fitted, worse side, N"] == pytest.approx(278, abs=3)  # better, still a miss
    for k in ("C second hard piste, 30 and 55 deg", "D slope, 19 runs, 15 to 70 deg", "D typical average piste", "E indoor hall"):
        assert ours[k][2] < min(now[k][2], none[k][2]) and ours[k][2] < plain[k][2]
        assert ours[k][1] < 0.3  # not portable: every other snow is at least three times weaker


def test_plate_snow():
    a = math.radians(45)
    s = r2.plate_snow(a, 0.5)
    assert s.S0 == pytest.approx(0.5 * 0.80e6 * (1 + math.pi / 4)) and s.H == pytest.approx(0.48e9) and s.mu == SNOWS["race"].mu
    assert r2.ceiling(1.0, math.pi / 2) == pytest.approx(1)
    assert SNOWS["race"].S0 == 0.40e6 and SNOWS["recreational"].S0 == 0.086e6  # CRITERIA pins them


@needs("moessner2006_fig3_WC.csv")
def test_other_ceiling_reaches_the_sledge(monkeypatch):
    """The first version handed it over as the time step, and every run ended as NaN."""
    seen = {}

    def fake(*a, snow=None, **k):
        seen["snow"] = snow
        return dict(path=np.zeros((3, 2)), t=np.arange(1.0, 3), hard=0)

    monkeypatch.setattr(r4, "sledge", fake)
    r4.score("a", "WC", ceiling="filed")
    assert seen["snow"].S0 == pytest.approx(1.094e6, rel=1e-3) and seen["snow"].H == r4.RUNS["WC"]["H"]
    r4.score("a", "WC")
    assert seen["snow"] is None


@needs("thorwartl2021_bench.csv")
def test_bench_test_can_only_read_weak():
    r = r3.bend()
    assert r.value < 0.04 and verdict(r) == "WEAK"
    x, EI = r3.bench_stiffness()
    assert 500 < EI[np.abs(x) < 0.1].mean() < 620 < Ski().EI_mid
    assert 1e3 * r3.peak_deflection(r3.BenchSki().EI) == pytest.approx(0.25, abs=0.02)  # mm/N; the paper: 58.3 - 25.8 mm for 130 N
    uniform = r3.peak_deflection(lambda x: np.full_like(x, 500.0))
    b, a = r3.SPAN - r3.PRESS_AT, r3.PRESS_AT
    assert uniform == pytest.approx(a * (r3.SPAN**2 - a * a) ** 1.5 / (9 * math.sqrt(3) * r3.SPAN * 500) if a < b else 0, rel=0.01)


@needs("thorwartl2023_curvature.csv", "thorwartl2023_states.csv", "thorwartl2021_bench.csv")
def test_bending_cases():
    real = r3.measured_bending()
    assert set(real) == set(r3.STATES) == {c[0] for c in r3.bending_cases().values()}
    x = np.linspace(-0.8, 0.9, 81)
    assert np.allclose(r3.sensor_curvature(x, 0.1 * x**2, r3.PLACES), 0.2)
    k = r3.even_load(r3.BenchSki(), 831, r3.PLACES)
    assert np.abs(k[1:3] / real["steered"][1:3] - 1).max() < 0.15  # behind the boot a skidding ski bends as if pressed evenly
    assert r3.bend_snow("weak 0.25", 56).S90 == 0.25 * 45e3


def test_bumps():
    h = r3.bumps(0.003, 1)
    g = np.linspace(0, 30, 301)
    assert np.std(h(*np.meshgrid(g, g))) == pytest.approx(0.003, rel=0.1)


def test_dated_predictions_follow_the_preset():
    p = json.loads((HERE / "pressing_ceiling.json").read_text())
    rows = [r for r in csv.DictReader(l for l in open(HERE / "plate_2026-12-26.csv") if l[0] != "#")]
    q = {(r["snow"], r["reading"]): r for r in rows}
    assert float(q["race", "filed"]["ceiling_at_45_MPa"]) == pytest.approx(p["P_Pa"] * (1 + math.pi / 4) / 1e6, abs=1e-3)
    for (s, r), x in q.items():
        if r == "none":
            assert float(x["ratio_40_to_5"]) == pytest.approx(math.sqrt(8), abs=0.01)  # the hardness drops out


def test_core_b_gets_no_case_it_would_ignore(monkeypatch):
    """Core B has the stiffness formula compiled in: with a BenchSki it returned, to the last digit, the numbers of the plain ski."""
    seen = []
    monkeypatch.setattr(r3, "ProcessPoolExecutor", lambda n: type("P", (), dict(__enter__=lambda s: s, __exit__=lambda s, *a: None, map=lambda s, f, jobs: [(seen.append(j), (np.zeros(6), 0.0))[1] for j in jobs]))())
    r3.bending_table("b")
    assert seen and not any(isinstance(j[1][2].get("ski"), r3.BenchSki) or j[1][2].get("attack") for j in seen)
