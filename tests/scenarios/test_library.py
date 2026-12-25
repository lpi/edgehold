import json

import numpy as np
import pytest

from edgehold.sim import scenarios as sc
from edgehold.sim.scenarios import library


def test_plan_has_200_runs_per_case_and_partners():
    for src in ("drawn", "edited"):
        t = library.tasks(src)
        n = {c: sum(x[0] == c for x in t) for c in sc.CASES}
        assert min(n.values()) >= 200
        healthy = {(s, r, c) for case, _, s, r, c in t if case == "healthy"}
        assert all((s, r, c) in healthy for case, _, s, r, c in t if case in sc.CASES)
        assert sum(case == "stem" and x == 1.0 for case, x, *_ in t) >= 100
    assert len({library.run_id("drawn", *x) for x in library.tasks("drawn")}) == len(library.tasks("drawn"))


def test_split_is_by_source():
    assert set(library.ROLES.values()) == {"tune", "test"} and library.ROLES["drawn"] == "tune" and library.ROLES["edited"] == library.ROLES["simulated"] == "test"


@pytest.mark.slow
def test_build_load_check(tmp_path, monkeypatch):
    keep = [x for x in library.tasks("drawn", 1, 2) if x[0] in ("healthy", "stem", "wedge", "glide")]
    monkeypatch.setattr(library, "tasks", lambda *a: keep)
    man = library.build("drawn", tmp_path, jobs=2, say=lambda *a, **k: None)
    assert len(man["runs"]) == len(keep) and not man["failed"]
    e = library.select(tmp_path, case="stem", run=1)[0]
    m, h = library.load(e, tmp_path), library.load(e["healthy"], tmp_path)
    assert m.meta["case"] == "stem" and h.meta["case"] == "healthy" and np.allclose(m.t[:500], h.t[:500]) and e["commit"]
    bad, lines = library.check(tmp_path)
    assert not bad and len(lines) == 4
    p = tmp_path / e["path"]
    p.unlink()
    assert any("missing" in b for b in library.check(tmp_path)[0])
    assert library.repair(tmp_path, jobs=1) == (1, []) and not library.check(tmp_path)[0]
    p.write_bytes(p.read_bytes()[:-1] + b"x")
    assert any("hash" in b for b in library.check(tmp_path)[0])


def test_strength_words():
    assert [sc.strength_of(x) for x in ("weak", "strong", .3)] == [0, 1, .3]
    with pytest.raises(ValueError):
        sc.strength_of(1.5)


@pytest.mark.slow
def test_demo_day_in_one_line(tmp_path):
    from edgehold.recording import read_skr
    assert sc.main(["demo", "--out", str(tmp_path)]) == 0
    day = json.loads((tmp_path / "day.json").read_text())
    assert len(day["runs"]) == 6
    for r in day["runs"]:
        rec = read_skr((tmp_path / r["file"]).read_bytes())
        assert "stem" not in json.dumps(rec.head)


def test_simulated_source_is_wired():
    """Wiring only, on the simulator's sketch core: names, labels and thinning, no claim about snow."""
    pytest.importorskip("edgehold.sim.skier")
    from edgehold.sim.scenarios.simulated import HEALTHY, PARTNER
    m = sc.make("simulated", "wedge", "strong", 1, 0, core="fast", duration=2.0)
    assert m.meta["source"] == "simulated" and m.meta["kind"] == "simulated" and m.meta["is_fault"] and abs(m.t[1] - m.t[0] - 1 / 104) < 1e-12
    assert m.meta["truth"]["toe_in_deg"] > 15 and m.meta["truth"]["turns"] == 0
    assert set(PARTNER.values()) <= set(HEALTHY) and set(PARTNER) < set(sc.CASES)
    with pytest.raises(ValueError):
        sc.make("simulated", "asymmetry", 1.0, 0, 0)
