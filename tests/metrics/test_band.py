"""A Smart Band 10 file with everything that can go wrong on a ski day gives a sensible report or a clear sentence, never a crash (#435)."""
import dataclasses
import json

import numpy as np
import pytest
from test_pipeline import strip

from edgehold.analysis import pipeline
from edgehold.grades import BAND10
from edgehold.motion import linked_turns
from edgehold.report import METRICS, run_report, to_json
from edgehold.sim.render import render

TURNS = linked_turns(duration=60, edge=np.radians(35), period=5.0, meta=dict(mass_kg=75.0))
WORDS = dict(edge_travel_deg=35, turn_duration_s=2.5)


def check(data, message_ok=False):
    reports, message = pipeline.analyse_bytes(data)
    assert reports or (message_ok and message.endswith("."))
    for r in reports:
        assert run_report(to_json(r)) is not None and json.loads(to_json(r))
        assert 0 <= r.received <= 1 and r.duration_s > 0 and r.run_id and r.notes
        for n, m in r.metrics.items():
            assert n in METRICS and (m.value is not None if m.valid else m.value is None and len(m.reason) > 8), (n, m)
            assert not isinstance(m.value, float) or np.isfinite(m.value), n
        for t in r.turns:
            assert 0 <= t.t0 < t.t1 <= r.duration_s + 0.1
        assert not r.metrics["wedge_deg"].valid or r.reference == "flat"
    return reports


@pytest.mark.parametrize("grade", list(BAND10))
def test_plain_band(grade):
    r, = check(render(TURNS, grade, seed=1, chatter=0.5).skr)
    assert r.metrics["turn_duration_s"].value == pytest.approx(2.5, abs=0.15) and r.metrics["rhythm_cv"].valid
    if grade == "band50a":
        assert r.metrics["edge_travel_deg"].reason.startswith("This sensor has no gyro") and not r.metrics["boot_lag_s"].valid and not r.traces
    else:
        assert r.metrics["edge_travel_deg"].value == pytest.approx(35, abs=4)


HARD = dict(gaps=(dataclasses.replace(BAND10["band"], loss=0.10, outage_s=15), {}), restart=("band", dict(restarts=[("left", 22.0)])), uncounted=("band", dict(hide_loss=True)),
            careless=("band50", dict(stamps="nominal", hide_loss=True)), raw50=("band50", dict(lowpass=False, chatter=1.0)), red=("band", dict(red=True)))


@pytest.mark.slow
@pytest.mark.parametrize("name", list(HARD))
def test_hard_band_files(name):
    grade, kw = HARD[name]
    for seed in range(4):
        for r in check(render(TURNS, grade, seed=seed, **(dict(chatter=0.5) | kw)).skr, message_ok=name == "gaps"):
            if r.metrics["edge_travel_deg"].valid:
                assert abs(r.metrics["edge_travel_deg"].value - 35) < 10
            assert name != "gaps" or r.gaps


def test_too_many_gaps_say_so():
    r = render(TURNS, dataclasses.replace(BAND10["band"], loss=0.3), seed=0)
    reports, message = pipeline.analyse_bytes(r.skr)
    assert reports or "gaps, too many" in message


def test_one_band_only(tmp_path):
    r = render(TURNS, "band", seed=2, chatter=0.5)
    (tmp_path / "a.skr").write_bytes(r.skr)
    q, = check(strip(tmp_path / "a.skr", tmp_path / "b.skr", sides=("right",)).read_bytes())
    assert q.metrics["edge_travel_deg"].value == pytest.approx(35, abs=4) and q.metrics["boot_lag_s"].reason == "Needs a sensor on both boots"


@pytest.mark.slow
def test_damaged_bytes():
    b, rng = render(TURNS, "band", seed=3).skr, np.random.default_rng(0)
    for _ in range(12):
        x = bytearray(b)
        for i in rng.integers(0, len(b), 20):
            x[i] ^= int(rng.integers(1, 256))
        check(bytes(x), message_ok=True)
        check(b[int(rng.integers(0, len(b))):], message_ok=True)
        check(b[:int(rng.integers(0, len(b)))], message_ok=True)
