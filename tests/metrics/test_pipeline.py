"""The whole chain on files: fixture, accelerometer only, one boot, broken, tiny and empty files."""
import json
import pathlib
import time

import numpy as np
import pytest

from edgehold import fixture
from edgehold.analysis import pipeline
from edgehold.motion import linked_turns
from edgehold.recording import SkrWriter, read_skr, stream_head
from edgehold.report import run_report, to_json

FIX = fixture.DIR / "linked_turns.skr"


@pytest.fixture(scope="module")
def minute(tmp_path_factory):
    p = tmp_path_factory.mktemp("d") / "minute.skr"
    m = linked_turns(duration=60)
    fixture.record(m, p)
    return p, m


def strip(src, dst, gyro=True, sides=("left", "right")):
    """Rewrite a recording without its gyro, or with one boot only."""
    r = read_skr(src)
    keep = [s for s in r.streams if s.side in sides]
    heads = [dict(s.head, gyro=s.head["gyro"] if gyro else None) for s in keep]
    with SkrWriter(dst, dict(r.head, streams=heads)) as f:
        for s in keep:
            x = np.hstack([s.acc / s.head["acc"]["scale"]] + ([s.gyro / s.head["gyro"]["scale"]] if gyro else []))
            late, dt = np.min(s.host_pairs[:, 2] - s.host_pairs[:, 1]), np.median(np.diff(s.t))
            for g in s.segments():
                for a in range(g.start, g.stop, 100):
                    b = min(a + 100, g.stop)
                    f.imu(s.head["id"], s.t[a] * 1e9, 1e9 * dt, np.rint(x[a:b]), int(s.index[a]), int(s.epoch[a]), t_host_ns=(s.t[b - 1] + late + 0.02) * 1e9)
    return dst


def test_fixture_end_to_end(tmp_path, capsys):
    assert pipeline.main([str(FIX), "--out", str(tmp_path)]) == 0
    r = run_report(next(tmp_path.glob("*.json")).read_text())
    m = r.metrics
    assert m["turn_count"].value >= 5 and m["turn_duration_s"].value == pytest.approx(2, abs=0.05) and m["edge_travel_deg"].value == pytest.approx(45, abs=1.5)
    assert len(r.gaps) == 1 and r.gaps[0][2] == "right" and 0.99 < r.received < 1 and r.reference == "boot"
    assert m["wedge_deg"].value is None and m["wedge_deg"].reason == m["lr_edge_diff_deg"].reason == "Needs a flat reference today"
    assert m["speed_mps"].reason == "No speed from the phone for this run"
    right = next(t for t in r.traces if t.side == "right")
    assert abs(len(right.t) / r.duration_s - 10) < 1 and "edge travel" in capsys.readouterr().out


def test_minute_long_run_and_directions(minute):
    r, = pipeline.analyse(read_skr(minute[0]))
    m = r.metrics
    assert m["rhythm_cv"].value < 0.03 and m["edge_travel_deg"].value == pytest.approx(45, abs=1.5) and abs(m["boot_lag_s"].value) < 0.02
    assert m["inside_ski_slope"].value == pytest.approx(1, abs=0.05)
    for t in (t for t in r.turns if not t.excluded):
        true = min(minute[1].turns, key=lambda q: abs(q["t0"] - t.t0))
        assert t.dir == true["dir"]


def test_accelerometer_only_gives_timing_only(minute, tmp_path):
    r, = pipeline.analyse(read_skr(strip(minute[0], tmp_path / "a.skr", gyro=False)))
    assert r.gyro is False and r.reference == "none" and not r.traces
    assert {k for k, q in r.metrics.items() if q.valid} <= {"turn_count", "turn_duration_s", "rhythm_cv", "speed_mps"} and r.metrics["turn_duration_s"].valid
    assert "no gyro" in r.metrics["edge_travel_deg"].reason


def test_one_boot(minute, tmp_path):
    r, = pipeline.analyse(read_skr(strip(minute[0], tmp_path / "l.skr", sides=("left",))))
    assert r.metrics["edge_travel_deg"].valid and r.metrics["boot_lag_s"].reason == "Needs a sensor on both boots" and "Only the left boot was recorded" in r.notes


def test_broken_empty_and_tiny_files(tmp_path, capsys):
    b = FIX.read_bytes()
    head = dict(format="SKR1", session="t", created_utc="", source="t", app="", notes="", streams=[stream_head(0, "left", 100)])
    with SkrWriter(tmp_path / "none.skr", head):
        pass
    with SkrWriter(tmp_path / "tiny.skr", head) as f:
        f.imu(0, 0, 1e7, np.zeros((3, 6), int), 0, t_host_ns=0)
    with SkrWriter(tmp_path / "still.skr", head) as f:
        f.imu(0, 0, 1e7, np.tile([0, 0, 2048, 0, 0, 0], (6000, 1)), 0, t_host_ns=60e9)
    with SkrWriter(tmp_path / "body.skr", dict(head, streams=[stream_head(0, "none", 100, place="body")])) as f:
        f.imu(0, 0, 1e7, np.zeros((3000, 6), int), 0, t_host_ns=0)
    files = dict(empty=b"", junk=b"hello, this is not it", head_only=b[:8], hurt_head=b[:20] + b"xx" + b[22:200])
    for k, v in files.items():
        (tmp_path / f"{k}.skr").write_bytes(v)
    say = {}
    for p in sorted(tmp_path.glob("*.skr")):
        reports, say[p.stem] = pipeline.analyse_bytes(p.read_bytes())
        assert reports == [] and say[p.stem].endswith(".") and len(say[p.stem]) > 15, p.stem
    assert "empty" in say["empty"] and "cannot be read" in say["junk"] and "no sensor data" in say["none"] and "left or right" in say["body"] and "No linked turns" in say["still"]
    assert pipeline.main([str(tmp_path / "junk.skr"), str(tmp_path / "missing.skr"), "--out", str(tmp_path / "o")]) == 2
    assert "Traceback" not in capsys.readouterr().err


def test_every_cut_of_a_file_is_survived():
    b = FIX.read_bytes()
    for n in np.linspace(0, len(b), 25).astype(int):
        reports, message = pipeline.analyse_bytes(b[:n])
        assert bool(reports) != bool(message)
        for r in reports:
            json.loads(to_json(r))


def test_history_and_same_input_same_output(minute, tmp_path):
    out = tmp_path / "o"
    assert pipeline.main([str(minute[0])] * 3 + ["--out", str(out)]) == 0
    runs = pipeline.load_history(out)
    assert [r.run_id for r in sorted(runs, key=lambda r: r.run_id)] == ["fixture-1", "fixture-2", "fixture-3"]
    last = next(r for r in runs if r.run_id == "fixture-3")
    assert last.changes["rhythm_cv"].state == "same" and last.levels["boot_lag_s"].state == "absent" and len(last.levels["boot_lag_s"].runs) == 3
    a, b = (pipeline.analyse(read_skr(minute[0]))[0] for _ in range(2))
    assert to_json(a) == to_json(b)


def test_three_minutes_in_under_five_seconds(tmp_path):
    p = tmp_path / "long.skr"
    fixture.record(linked_turns(duration=180), p)
    b = p.read_bytes()
    took = []
    for _ in range(3):  # CPU time of this thread, best of three: other jobs on the machine must not decide
        t = time.thread_time()
        assert pipeline.analyse_bytes(b)[0]
        took.append(time.thread_time() - t)
    assert min(took) < 5, took
