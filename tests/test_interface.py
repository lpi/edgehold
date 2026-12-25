"""The shared interface works: frames, recording format, motion, report JSON, stub core, validation runner."""
import json
import math
import struct

import numpy as np
import pytest

import core_conformance
from edgehold import fixture
from edgehold.grades import GRADES
from edgehold.frames import G, X, Y, Z, attack_angle, edge_angle, qaxis, qconj, qexp, qintegrate, qmatrix, qmul, qrot, slope_quat
from edgehold.motion import IMU_IN_CUFF, Motion, ideal_imu, linked_turns
from edgehold.recording import MAGIC, SkrWriter, check_head, read_skr, stream_head
from edgehold.report import Metric, RunReport, review_card, run_report, to_json
from edgehold.validate import api

FIX = fixture.DIR


def test_signs():
    n = Z
    right = qaxis(X, np.radians(30))  # roll forward-axis positive: left side of the ski rises
    assert qrot(right, Y)[2] > 0 and np.isclose(edge_angle(right, n), np.radians(30))
    base = qrot(right, Z)
    assert base[1] < 0 < base[2]  # the base normal leans right, so snow pushes the skier to the right
    down = qrot(slope_quat(np.radians(20)), X)
    assert down[2] < 0 < down[0]
    assert qrot(slope_quat(0, 0.1), Y)[2] > 0  # positive cross fall lifts the left side
    flex = qmul(right, qaxis(Y, 0.2))  # forward cuff flex
    assert qrot(qaxis(Y, 0.2), Z)[0] > 0 and np.isclose(edge_angle(flex, n), np.radians(30))
    assert attack_angle(qaxis(Z, 0.2), np.array([1.0, 0, 0]), n) == pytest.approx(0.2)


def test_quaternions():
    rng = np.random.default_rng(0)
    a, b = (qexp(rng.normal(size=(50, 3))) for _ in range(2))
    v = rng.normal(size=(50, 3))
    assert np.allclose(qrot(a, qrot(b, v)), qrot(qmul(a, b), v)) and np.allclose(qrot(qconj(a), qrot(a, v)), v)
    assert np.allclose(np.einsum("nij,nj->ni", qmatrix(a), v), qrot(a, v)) and np.allclose(qexp(0.3 * X), qaxis(X, 0.3))


def test_linked_turns_derivatives_and_turn_sign():
    m = linked_turns(rate=2000.0, duration=5.0)
    dt = m.t[1]
    d = lambda x: (x[2:] - x[:-2]) / (2 * dt)
    assert np.abs(d(m.p) - m.v[1:-1]).max() < 2e-3 and np.abs(d(m.v) - m.a[1:-1]).max() < 2e-3 and np.abs(d(m.w) - m.dw[1:-1]).max() < 2e-3
    q = m.q[:, 0]
    w = 2 * qmul((q[2:] - q[:-2]) / (2 * dt), qconj(q[1:-1]))[:, 1:]
    assert np.abs(w - m.w[1:-1, 0]).max() < 1e-3
    yaw = (m.w * m.n).sum(-1)
    big = np.abs(m.edge) > 0.2
    assert (np.sign(m.edge[big]) == -np.sign(yaw[big])).all() and np.abs(m.attack).max() < 1e-9
    for t in m.turns:
        i = np.searchsorted(m.t, (t["t0"] + t["t1"]) / 2)
        assert (t["dir"] == "right") == (m.edge[i, 0] > 0)


def test_still_sensor_reads_up():
    m = linked_turns(heading=0.0, edge=0.0, speed=0.0, slope=0.0, duration=1)
    f, w = ideal_imu(m, 0)
    assert np.allclose(f, [0, 0, G]) and np.allclose(w, 0)


def test_fixture_is_reproducible(tmp_path, monkeypatch):
    monkeypatch.setattr(fixture, "DIR", tmp_path)
    fixture.main()
    for n in ("linked_turns.skr", "run_report.json", "review_card.json"):
        assert (tmp_path / n).read_bytes() == (FIX / n).read_bytes(), n


def test_recording_to_edge():
    """Integrating the decoded gyro inside one segment recovers the true edge: codec, units, frames and signs all agree."""
    r, m = read_skr(FIX / "linked_turns.skr"), Motion.load(FIX / "linked_turns.motion.npz")
    for i, side in enumerate(("left", "right")):
        s = r.stream(side)
        assert len(s.segments()) == 1 + i and r.bad_bytes == 0 and not s.clipped.any()
        for g in s.segments():
            t = s.t[g] - {"left": 5.0, "right": 90.0}[side]
            k = round(t[0] * 208)
            dt = np.diff(t)
            q = qintegrate(m.q[k, i], (s.gyro[g][1:] + s.gyro[g][:-1]) / 2, dt)
            j = k + 2 * np.arange(len(t))
            assert np.degrees(np.abs(edge_angle(q, m.n[j, i]) - m.edge[j, i])).max() < 0.05
            f, _ = ideal_imu(m, i)
            assert np.abs(s.acc[g] - f[j]).max() < 0.005
    assert np.isclose(r.stream("right").index[-1] - len(r.stream("right").t) + 1, 13)  # 13 samples known missing, not invented


def _head(**kw):
    return dict(format="SKR1", session="t", created_utc="", source="simulated", app="", notes="",
                streams=[stream_head(0, "left", 50, **kw), stream_head(1, "right", 50, gyro_range_dps=None)])


def test_recording_round_trip_and_damage(tmp_path):
    p, rng = tmp_path / "a.skr", np.random.default_rng(1)
    c = rng.integers(-32768, 32768, (120, 6))
    with SkrWriter(p, _head()) as f:
        f.imu(0, 1000, 2e7, c[:50], 0, temp_c=-3.5)
        f.imu(0, 1000 + 70 * 2e7, 2e7, c[50:70], 70, lost=20)
        f.imu(0, 1000, 2e7, c[:50], 0)  # a resend
        f.imu(1, 0, 2e7, c[:10, :3], 0, offsets_us=np.arange(10) * 20_000 + rng.integers(-900, 900, 10))
        f.imu(0, 5, 2e7, c[70:], 0, epoch=2)  # the sensor restarted
        f.gnss(10**9, 46.5, 7.9, speed=11.0)
        f.baro(10**9, 80000.0)
        f.event(5, "stomp", note="x")
    r = read_skr(p)
    s = r.streams[0]
    assert np.array_equal(np.rint(s.acc / s.head["acc"]["scale"]), c[:, :3]) and np.array_equal(np.rint(s.gyro / s.head["gyro"]["scale"]), c[:, 3:])
    assert [g.stop - g.start for g in s.segments()] == [50, 20, 50] and s.t[50] - s.t[49] == pytest.approx(0.42)
    assert r.streams[1].gyro is None and len(r.streams[1].segments()) == 1 and s.clipped.any()
    assert r.gnss[0, 1] == 46.5 and math.isnan(r.gnss[0, 3]) and r.events[0]["type"] == "stomp" and len(r.baro) == 1
    b = p.read_bytes()
    assert len(read_skr(b[:-3]).events) == 0  # cut off mid-write: only the last chunk goes
    i = b.index(b"IMU_") + 60
    hurt = read_skr(b[:i] + bytes([b[i] ^ 1]) + b[i + 1:])
    assert hurt.bad_bytes > 0 and len(hurt.streams[0].t) == 120 and len(hurt.events) == 1  # the resend repairs it


@pytest.mark.parametrize("name", list(GRADES))
def test_time_stamp_jitter_is_not_a_gap(tmp_path, name):
    """A cheap watch's jittery stamps must not chop its recording into pieces (they did: 3 or 4 samples each)."""
    g, rng, n = GRADES[name], np.random.default_rng(3), 25
    ax = 3 if g.gyro_range_dps is None else 6
    N = int(60 * g.rate_hz) // n
    true = 5 + np.arange(N * n) / g.rate_hz * (1 + 40e-6)
    stamp = np.round((true + rng.normal(0, g.jitter_ms * 1e-3, len(true))) * 1e6) / 1e6
    head = dict(format="SKR1", session="t", created_utc="", source="simulated", app="", notes="",
                streams=[stream_head(0, "left", g.rate_hz, acc_range_g=g.acc_range_g, gyro_range_dps=g.gyro_range_dps)])
    for lost in ((), (N // 2,)):
        with SkrWriter(tmp_path / "j.skr", head) as f:
            for k in range(N):
                if k not in lost:
                    s = stamp[k * n:(k + 1) * n]
                    f.imu(0, round(s[0] * 1e9), 1e9 / g.rate_hz, np.zeros((n, ax), int), k * n, offsets_us=np.round((s - s[0]) * 1e6))
        r = read_skr(tmp_path / "j.skr").streams[0]
        assert len(r.segments()) == 1 + len(lost)
        want = np.delete(true, np.arange(N * n).reshape(N, n)[list(lost)].ravel())
        assert np.abs(r.t - want).max() < 1e-6 + 0.5e-3 * g.jitter_ms and (np.diff(r.t) > 0).all()


def test_gap_without_a_sample_counter(tmp_path):
    """A device that numbers samples only as they arrive: a pause shows in the stamps alone. True uneven times are left as they are."""
    t = np.r_[np.arange(50), 60 + np.arange(50)] * 20_000
    for true in (False, True):
        with SkrWriter(tmp_path / "g.skr", _head()) as f:
            f.imu(0, 0, 2e7, np.zeros((100, 6), int), 0, offsets_us=t + 3000 * (np.arange(100) % 2), true_times=true)
        s = read_skr(tmp_path / "g.skr").streams[0]
        assert [g.stop - g.start for g in s.segments()] == [50, 50] and np.array_equal(s.t, s.t_raw) == true


def test_streams_that_are_not_on_a_boot(tmp_path):
    ok = dict(_head(), streams=[stream_head(0, "none", 10, place="body"), stream_head(1, "left", 100, place="leg"),
                                stream_head(2, "right", 800, place="ski", x_m=-0.6), stream_head(3, "right", 800, place="ski", x_m=0.1)])
    with SkrWriter(tmp_path / "p.skr", ok):
        pass
    r = read_skr(tmp_path / "p.skr")
    assert r.stream("none", "body").head["id"] == 0 and r.stream("right", "ski").head["id"] == 3 and r.stream("right", "ski", x_m=-0.5).head["id"] == 2
    with pytest.raises(ValueError):
        check_head(dict(_head(), streams=[stream_head(0, "left", 100, place="cuff", x_m=0.1)]))


def test_filters():
    from edgehold.analysis.filters import bandpass, find_peaks, lowpass
    t = np.arange(0, 20, 0.01)
    slow, fast = np.sin(2 * np.pi * 0.5 * t), np.sin(2 * np.pi * 12 * t)
    assert np.abs(lowpass(slow + fast, 100, 4)[100:-100] - slow[100:-100]).max() < 0.01
    assert np.abs(bandpass(slow + fast, 100, 6, 20)[200:-200] - fast[200:-200]).max() < 0.05
    assert lowpass(np.stack([slow, fast], 1), 100, 4).shape == (2000, 2) and np.allclose(lowpass(3 + 2 * t[:20], 100, 1), 3 + 2 * t[:20])
    assert len(find_peaks(slow, distance=50, prominence=0.5)) == 10


def test_header_cannot_carry_truth(tmp_path):
    for bad in (dict(_head(), seed=3), dict(_head(), format="X")):
        with pytest.raises(ValueError):
            check_head(bad)
    h = _head()
    h["streams"][0]["mount_roll_deg"] = 5
    with pytest.raises(ValueError):
        check_head(h)
    with SkrWriter(tmp_path / "b.skr", _head()) as f, pytest.raises(ValueError):
        f.imu(0, 0, 1e7, np.zeros((5, 3), int), 0)
    with pytest.raises(ValueError):
        read_skr(b"nonsense" + struct.pack("<I", 3))


def test_motion_round_trip_and_shape_check(tmp_path):
    m = linked_turns(duration=2)
    m.save(tmp_path / "m.motion.npz")
    n = Motion.load(tmp_path / "m.motion.npz")
    assert np.array_equal(m.q, n.q) and n.turns == m.turns and n.meta["kind"] == "analytic" and n.com is None
    with pytest.raises(ValueError, match="mass_kg"):
        Motion(m.t, m.p, m.q, m.v, m.w, m.a, m.dw, m.n, meta=dict(kind="simulated"))
    with pytest.raises(ValueError):
        Motion(m.t, m.p[:-1], m.q, m.v, m.w, m.a, m.dw, m.n)


def test_report_json():
    r = run_report((FIX / "run_report.json").read_text())
    assert r.metrics["lr_edge_diff_deg"].valid is False and to_json(r, indent=1) == (FIX / "run_report.json").read_text()
    assert review_card((FIX / "review_card.json").read_text()).state == "steady"
    assert json.loads(to_json(RunReport("x", "", float("nan"), 1, "none", False)))["duration_s"] is None
    r.metrics["total_score"] = Metric(9)
    with pytest.raises(ValueError):
        run_report(to_json(r))


def test_stub_core_meets_the_contract():
    core_conformance.check("stub", physics=False)


def test_verdicts():
    R = api.Result
    assert api.verdict(R("r2a.press45", 28.0, baselines={"plateau": 157.0})) == "PASS"
    assert api.verdict(R("r2a.press45", 28.0, baselines={"other": 60.0})) == "WEAK"
    assert api.verdict(R("r2a.press45", 80.0)) == "MISS" and api.verdict(R("r2a.press45", float("nan"))) == "MISS"
    assert api.verdict(R("r2a.press45", None, note="no core yet")) == "NOT SCORED" and api.verdict(R("r3a.bend", None)) == "NO DATA"
    assert api.verdict(R("r2a.press45", None, crashed=True)) == "CRASHED" and api.verdict(R("r4b.cut_share", 0.1)) == "INFO"
    with pytest.raises(PermissionError):
        api.require_unlocked("gs")
    with pytest.raises(PermissionError):
        api.check_lock("gs")  # no lock file has been written


def _loss(total, early, late, contrast, helper=0.0, done=1.0, **kw):
    point = dict(zip(("total", "early", "late", "contrast", "helper", "done"), (0.0, 0.065, 0.095, 0.0, 0.0, 1.0)))
    vals = dict(loss_total=(total, "total"), loss_early=(early, "early"), loss_late=(late, "late"), loss_contrast=(contrast, "contrast"), helper_work=(helper, "helper"), completed=(done, "done"))
    return [api.Result(f"r4b.{k}", v, split="dev", baselines={"point mass": point[b]}, **kw) for k, (v, b) in vals.items()]


def test_groups_pass_or_fail_together():
    good = _loss(0.01, 0.02, 0.02, 0.15)
    assert api.verdict(good[0]) == "PASS"  # the tuned point mass passes this row, and only this row: no longer WEAK
    assert [g["verdict"] for g in api.group_verdicts(good)] == ["PASS"]
    assert [g["verdict"] for g in api.group_verdicts(_loss(0.01, 0.02, 0.02, 0.15, helper=0.02))] == ["MISS"]
    assert [g["verdict"] for g in api.group_verdicts(good[:3])] == ["NOT SCORED"]
    silent = dict(null=1.0, speed_only=0.0, strap=0.0, brake_on_purpose=0.0, safety_wedge=0.0, true_asymmetry=0.0, fault_recall=0.0)
    assert [g["verdict"] for g in api.group_verdicts([api.Result(f"r6.{k}", v) for k, v in silent.items()])] == ["MISS"]


def test_runner_keeps_splits_locks_and_crashes_apart(tmp_path, monkeypatch):
    class Fake:
        __name__, IDS = "fake", ["r2a.press45", "r4b.peak_load", "r4b.loss_total", "r5a.band_low"]

        def run(ids):
            if ids == ["r2a.press45", "r4b.peak_load"]:
                return [api.Result("r2a.press45", 28.0), api.Result("r4b.peak_load", 0.1)]
            if ids == ["r5a.band_low"]:
                raise RuntimeError("boom")
            if not api.unlocked("gs"):
                return [api.Result(ids[0], 0.01, split="dev")]
            api.require_unlocked("gs")
            return [api.Result(ids[0], 0.02, split="locked")]

    monkeypatch.setattr(api, "rungs", lambda: [Fake])
    rows = {r["id"]: r for r in api.run(Fake.IDS, tmp_path)}
    assert rows["r4b.loss_total"]["kind"] == "seen" and (tmp_path / "r4b.loss_total.dev.json").exists()
    assert rows["r5a.band_low"]["verdict"] == "CRASHED" and rows["r2a.press45"]["verdict"] == "PASS" and rows["r4b.loss"]["verdict"] == "NOT SCORED"
    monkeypatch.setattr(api, "UNLOCKED", {"gs"})
    assert api.run(["r4b.loss_total"], tmp_path)[0]["kind"] == "held_out" and (tmp_path / "r4b.loss_total.locked.json").exists()
    monkeypatch.setattr(api, "RECORD", tmp_path)
    assert {r["value"] for r in api.report() if r["id"] == "r4b.loss_total"} == {0.01, 0.02}
