"""Sensor model: each effect has the size asked for, and nothing leaks. All checks read the .skr back; truth is only used to know what to expect."""
import json
from dataclasses import replace

import numpy as np
import pytest
from scipy.signal import welch

from edgehold.data import DATA
from edgehold.frames import G, X, Y, Z, qaxis, qconj, qintegrate, qmul, qrot
from edgehold.grades import GRADES, RED
from edgehold.motion import IMU_IN_CUFF, Motion, ideal_imu, linked_turns
from edgehold.sim.render import IDEAL, RED_ITEMS, draw_setup, mount_quat, render
from edgehold.sim.render.body import at_sensor

D = np.radians


def still(seconds=60.0, rate=104.0):
    t = np.arange(round(seconds * rate)) / rate
    z = np.zeros((len(t), 2, 3))
    q = np.zeros((len(t), 2, 4))
    q[..., 0] = 1
    return Motion(t, z, q, z, z, z, z, z + Z, meta=dict(kind="analytic", source="still"))


def only(m, *names, grade="g0", **kw):
    r = render(m, grade, kw.pop("seed", 3), only=("lever", *names), mount=kw.pop("mount", "straight"), **kw)
    return r, r.recording


def test_all_off_is_the_ideal_sensor():
    m = linked_turns(8.0, rate=416.0)
    for r_imu, on in ((IMU_IN_CUFF, IDEAL), (np.zeros(3), ())):
        rec = render(m, "g0", 0, only=on, mount="straight").recording
        for b in (0, 1):
            s, (f, w) = rec.streams[b], ideal_imu(m, b, r_imu)
            assert len(s.t) == len(m.t)
            assert np.abs(s.acc - f).max() <= 0.51 * s.head["acc"]["scale"]
            assert np.abs(s.gyro - w).max() <= 0.51 * s.head["gyro"]["scale"]


def test_still_sensor_reads_gravity():
    m = still(20.0)
    r = render(m, "g0", 5)
    for b, s in zip(r.truth["boots"].values(), r.recording.streams):
        np.testing.assert_allclose(s.acc.mean(0), qrot(qconj(b["q_ci"]), G * Z), atol=0.01)
        assert np.abs(s.gyro).max() < 1e-3


def test_bend_and_lever_arm_against_differentiated_position():
    """Sensor position and attitude written down directly and differentiated numerically: no formula shared with the code except the frame chain."""
    m = linked_turns(4.0, rate=4000.0)
    k = 2 * np.pi * np.array([0.7, 1.3])
    phi, lam = D(8) * np.sin(k[0] * m.t), D(5) * np.cos(k[1] * m.t)
    m = replace(m, phi=np.stack([phi, phi], 1), lam=np.stack([lam, lam], 1))
    h = lambda ang, ax: np.concatenate([np.cos(ang / 2)[:, None], np.sin(ang / 2)[:, None] * ax], 1)
    r, q_ci = np.array([-0.05, 0.02, 0.3]), mount_quat(12, 15, -20, 7)
    qc = qmul(qmul(m.q[:, 0], h(phi, Y)), h(lam, X))
    # integrate the hinge twice from its exact acceleration would add error; take only the arm by differences
    arm, dt = qrot(qc, np.broadcast_to(r, (len(m.t), 3))), 1 / 4000
    acc = m.a[:, 0].copy()
    acc[1:-1] += (arm[2:] - 2 * arm[1:-1] + arm[:-2]) / dt ** 2
    q = qmul(qc, np.broadcast_to(q_ci, qc.shape))
    dq = qmul(qconj(q[:-2]), q[2:])
    gyro = 2 * dq[:, 1:] / dq[:, :1] / (2 * dt)
    f, w = at_sensor(m, 0, r, q_ci)
    s = slice(50, -50)
    np.testing.assert_allclose(w[1:-1][s], gyro[s], atol=1e-4)
    np.testing.assert_allclose(f[1:-1][s], qrot(qconj(q), acc + G * Z)[1:-1][s], atol=2e-3)


def test_spinning_closed_form():
    """Steady spin about up: the sensor feels w^2 r inwards and nothing else but gravity."""
    m = still(10.0)
    w = 3.0
    c, s = np.cos(w * m.t / 2), np.sin(w * m.t / 2)
    q = np.zeros((len(m.t), 2, 4))
    q[..., 0], q[..., 3] = c[:, None], s[:, None]
    m = replace(m, q=q, w=np.broadcast_to(w * Z, m.w.shape).copy())
    _, rec = only(m)
    np.testing.assert_allclose(rec.streams[0].acc, np.broadcast_to([-w * w * IMU_IN_CUFF[0], 0, G], rec.streams[0].acc.shape), atol=0.006)


def test_noise_density():
    g = replace(GRADES["g0"], rate_hz=104, acc_noise_ug=300, gyro_noise_mdps=15)
    _, rec = only(still(300.0), "noise", grade=g)
    s = rec.streams[0]
    fa, pa = welch(s.acc, 104, nperseg=2048, axis=0)
    fg, pg = welch(s.gyro, 104, nperseg=2048, axis=0)
    band = (fa > 1) & (fa < 50)
    assert np.sqrt(pa[band].mean()) == pytest.approx(300e-6 * 9.80665, rel=0.05)
    # the 16 bit rounding of the ideal 4000 deg/s range adds its own noise, step^2/12 spread to half the rate
    step = s.head["gyro"]["scale"]
    assert np.sqrt(pg[band].mean() - step ** 2 / 12 / 52) == pytest.approx(D(0.015), rel=0.05)


def test_gyro_lag_and_bandwidth():
    """Shake at 5 and 20 Hz: lag and gain against theory and, at 20 Hz, against the LSM6DS3TR-C figure of 10 ms at 104 Hz."""
    m = still(20.0, 832.0)
    for hz in (5.0, 20.0):
        k = 2 * np.pi * hz
        w = np.zeros_like(m.w)
        w[..., 0] = np.sin(k * m.t)[:, None]
        q = np.zeros_like(m.q)
        a = (1 - np.cos(k * m.t)) / k
        q[..., 0], q[..., 1] = np.cos(a / 2)[:, None], np.sin(a / 2)[:, None]
        dw = np.zeros_like(w)
        dw[..., 0] = k * np.cos(k * m.t)[:, None]
        mm = replace(m, q=q, w=w, dw=dw)
        g = replace(GRADES["g0"], name="x", rate_hz=104)
        _, rec = only(mm, "bandwidth", grade=g)
        s = rec.streams[0]
        t = s.t - s.t[0]
        i = t > 1
        c = np.linalg.lstsq(np.stack([np.sin(k * t[i]), np.cos(k * t[i])], 1), s.gyro[i, 0], rcond=None)[0]
        lag, gain = -np.arctan2(c[1], c[0]) / k, np.hypot(*c)
        x = hz / (0.32 * 104)
        assert gain == pytest.approx(1 / np.sqrt(1 + x ** 4), rel=0.01)
        if hz == 20:
            assert lag == pytest.approx(75 / 360 / 20, abs=0.001)


def test_strap_rings_at_the_asked_frequency():
    rng = np.random.default_rng(0)
    m = still(60.0, 1664.0)
    a = np.zeros_like(m.a)
    a[..., 0] = rng.standard_normal(len(m.t))[:, None]
    m = replace(m, a=a)
    st = draw_setup("g0", 3, mount="straight")
    st["boots"]["left"]["strap"] = dict(hz=80.0, damping=0.1)
    g = replace(GRADES["g0"], rate_hz=1664)
    ratio = []
    for on in (("lever",), ("lever", "strap")):
        s = render(m, g, 3, only=on, setup=st).recording.streams[0]
        f, p = welch(s.acc[:, 0], 1664, nperseg=2048)
        ratio.append(p)
    gain = np.sqrt(ratio[1] / ratio[0])
    r = f / 80
    want = np.sqrt((1 + (0.2 * r) ** 2) / ((1 - r ** 2) ** 2 + (0.2 * r) ** 2))
    ok = (f > 5) & (f < 160)
    np.testing.assert_allclose(gain[ok], want[ok], rtol=0.08)
    assert f[np.argmax(gain)] == pytest.approx(80, abs=2)


def test_clip_level_and_flag():
    m = still(5.0)
    a = np.zeros_like(m.a)
    a[200:300, :, 0] = 100.0
    _, rec = only(replace(m, a=a), "clip", grade=replace(GRADES["g0"], acc_range_g=8))
    s = rec.streams[0]
    assert s.acc[:, 0].max() == pytest.approx(8 * 9.80665, rel=1e-3)
    assert s.clipped.sum() > 90


def test_rate_loss_outage_and_scale():
    m = still(1200.0, 10.0)
    g = replace(GRADES["g0"], rate_hz=100, loss=0.03, outage_s=5, rate_err=0.05)
    r, rec = only(m, "rate", "loss", "outage", grade=g)
    for s, b in zip(rec.streams, r.truth["boots"].values()):
        assert (len(s.t) - 1) / (s.t[-1] - s.t[0]) == pytest.approx(b["received"] / 1200, rel=0.01)
        k = np.diff(s.index) == 1
        assert 1 / np.diff(s.t)[k].mean() == pytest.approx(b["rate_true_hz"], rel=1e-4)
        assert abs(b["rate_true_hz"] - 100) <= 5
    assert len(r.truth["outages"]) == 7 or len(r.truth["outages"]) == 6
    r, _ = only(m, "loss", grade=g)
    lost = 1 - np.mean([b["received"] / b["samples"] for b in r.truth["boots"].values()])
    assert lost == pytest.approx(0.03, abs=0.008)


def test_missing_samples_are_exactly_those_in_the_truth():
    r = render(linked_turns(60.0), "g5", 4)
    for s, b in zip(r.recording.streams, r.truth["boots"].values()):
        assert len(s.t) == b["received"] < b["samples"]
        n = sum(round((z - a) * b["rate_true_hz"]) for a, z in b["missing"])
        assert n == b["samples"] - b["received"]


@pytest.mark.parametrize("name", list(GRADES))
def test_without_loss_every_grade_is_one_segment_with_good_times(name):
    r = render(linked_turns(60.0), replace(GRADES[name], loss=0, outage_s=0), 11)
    for s, b in zip(r.recording.streams, r.truth["boots"].values()):
        assert len(s.segments()) == 1
        t_true = b["first_sample_t"] + np.arange(len(s.t)) / b["rate_true_hz"]
        part = b["clock"]["parts"][0]
        host = np.interp(s.t, part["t_device"], part["t_host"])
        assert np.abs(host - t_true).max() < (3e-3 + 1e-3 * GRADES[name].jitter_ms)
        late = s.host_pairs[:, 2] - np.interp(s.host_pairs[:, 1], part["t_device"], part["t_host"])
        assert late.min() > -4e-3 * GRADES[name].jitter_ms - 1e-3


def test_drawn_errors_have_the_grade_spread():
    st = [draw_setup("g4", i)["boots"]["left"] for i in range(400)]
    G4 = GRADES["g4"]
    assert np.std([s["gyro_bias_dps"] for s in st]) == pytest.approx(G4.gyro_bias_dps, rel=0.08)
    assert np.std([s["acc_bias_mg"] for s in st]) == pytest.approx(G4.acc_bias_mg, rel=0.08)
    assert np.std([s["gyro_scale"] for s in st]) == pytest.approx(G4.gyro_scale_err, rel=0.08)
    assert np.std([s["clock_ppm"] for s in st]) == pytest.approx(G4.clock_ppm, rel=0.12)


def test_bias_scale_and_temperature_alone():
    m = still(600.0, 26.0)
    r, rec = only(m, "bias", grade="g4")
    u = r.truth["setup"]["boots"]["left"]
    np.testing.assert_allclose(np.degrees(rec.streams[0].gyro.mean(0)), u["gyro_bias_dps"], atol=0.13)  # half a count of the unclipped 8000 deg/s range
    np.testing.assert_allclose(rec.streams[0].acc.mean(0) - G * Z, np.array(u["acc_bias_mg"]) * 9.80665e-3, atol=0.0101)  # half a count of 64 g
    r, rec = only(m, "temperature", grade="g4")
    s, u, w = rec.streams[0], r.truth["setup"]["boots"]["left"], r.truth["setup"]["weather"]
    fall = (w["start_C"] - w["ambient_C"]) * (1 - np.exp(-1))
    assert s.temp_c[0] - s.temp_c[-1] == pytest.approx(fall, abs=0.5)
    np.testing.assert_allclose(np.degrees(s.gyro[-500:].mean(0) - s.gyro[:500].mean(0)), -fall * np.array(u["gyro_drift_dps_per_C"]), atol=0.26)


def test_restart_is_a_new_epoch():
    r, rec = only(still(60.0), "restart", grade="g2", restarts=[("right", 30.0)])
    a, b = rec.streams
    assert len(set(a.epoch)) == 1 and len(set(b.epoch)) == 2 and len(b.segments()) == 2
    assert b.index[b.segments()[1].start] == 0
    assert len(a.t) - len(b.t) == pytest.approx(3 * 104, abs=2)


def test_phone_speed_error_and_delay():
    m = linked_turns(900.0, rate=20.0)
    v = np.linalg.norm(m.v.mean(1)[:, :2], axis=1)
    err = []
    for seed in range(10):
        r = render(m, replace(GRADES["g3"], rate_hz=5), seed, only=("lever", "gnss"), block_s=10)
        g = r.recording.gnss
        late = r.truth["setup"]["phone"]["delay_s"]
        err.append(np.abs(g[:, 4] - np.interp(g[:, 0] - late, m.t, v)))
    e = np.concatenate(err)
    assert np.median(e) == pytest.approx(0.52, rel=0.1)
    assert np.subtract(*np.percentile(e, (75, 25))) == pytest.approx(0.78, rel=0.15)
    r = render(m, "g0", 1)
    g = r.recording.gnss
    np.testing.assert_allclose(g[:, 4], np.interp(g[:, 0], m.t, v), atol=1e-3)
    # course and position agree with each other, and height falls with the 14 deg slope
    north, east = np.radians(np.diff(g[:, 1])) * 6371e3, np.radians(np.diff(g[:, 2])) * 6371e3 * np.cos(D(46))
    k = np.exp(1j * D(g[:, 5]))
    turn = np.angle((north + 1j * east) / ((k[1:] + k[:-1]) / 2))
    assert np.abs(np.degrees(turn)).max() < 6
    assert np.degrees(np.arctan2(-np.diff(g[:, 3]).mean(), np.hypot(np.sum(north), np.sum(east)) / len(north))) == pytest.approx(14, abs=0.3)


# ---- Red: every item measured back from the bytes, given the undisturbed recording of the same run ----

def pair(item, m=None, on=(), grade="g0", **choice):
    m = linked_turns(32.0, rate=416.0) if m is None else m
    base = render(m, grade, 7, only=("lever", *on), mount="straight")
    r = render(m, grade, 7, only=("lever", *on), mount="straight", red=dict(items=(item,), **choice))
    return m, base, r


def seen_attitude(r, boot=0):
    """Sensor attitude from the recorded rates. Only the first instant comes from the truth, because integration cannot know where it starts."""
    m, w = r.motion, r.recording.streams[boot].gyro
    start = qmul(qmul(m.q[0, boot], qaxis(Y, m.phi[0, boot])), qaxis(X, m.lam[0, boot]))
    return qintegrate(start, (w[1:] + w[:-1]) / 2, 1 / 416)


@pytest.mark.parametrize("phase", RED["cuff_pitch_phases_deg"])
def test_red_pitch(phase):
    m, base, r = pair("pitch", on=("flex",), pitch_phase_deg=phase)
    a, b = seen_attitude(base), seen_attitude(r)
    d = qmul(qconj(a), b)
    ang = 2 * d[:, 2] / d[:, 0]
    k = 2 * np.pi / 4.0
    A = np.stack([-np.cos(k * m.t), np.sin(k * m.t), np.ones(len(m.t)), m.t], 1)  # edge, heading
    e, h = np.linalg.lstsq(A, ang, rcond=None)[0][:2]
    assert np.degrees(np.hypot(e, h)) == pytest.approx(4.6, rel=0.05)
    assert np.degrees(np.arctan2(h, e)) == pytest.approx(phase, abs=3)


def test_red_side_flex_size_sign_and_inside_factor():
    m = linked_turns(32.0, rate=416.0)
    s = np.sin(2 * np.pi * m.t / 4 - np.pi / 2)  # like edge
    mom = -72.0 * s[:, None, None] * qrot(m.q, np.broadcast_to(X, m.p.shape))
    m = replace(m, boot_moment=mom)
    r = render(m, "g0", 7, only=("lever", "flex"), mount="straight", red=dict(items=("side_flex",)))
    right_turn = m.edge[:, 0] > D(44)
    left_turn = m.edge[:, 0] < -D(44)
    lam = np.degrees(r.motion.lam)
    assert lam[right_turn, 0].mean() == pytest.approx(3.0, rel=0.03) and lam[right_turn, 1].mean() == pytest.approx(1.5, rel=0.03)  # left ski is outside
    assert lam[left_turn, 1].mean() == pytest.approx(-3.0, rel=0.03) and lam[left_turn, 0].mean() == pytest.approx(-1.5, rel=0.03)
    # and it is in the bytes: the roll the gyro saw is edge travel plus the bend at both ends
    q = seen_attitude(r)
    q0 = seen_attitude(render(replace(m, boot_moment=None), "g0", 7, only=IDEAL, mount="straight"))
    d = qmul(qconj(q0), q)
    roll = np.degrees(2 * d[:, 1] / d[:, 0])
    assert abs(roll[right_turn].mean() - roll[left_turn].mean()) == pytest.approx(4.5, rel=0.05)


def test_red_strap_roll():
    m = still(10.0)
    for roll in RED["strap_roll_deg"]:
        r = render(m, "g0", 7, only=("lever", "mount"), mount="straight", red=dict(items=("strap_roll",), strap_roll_deg=roll, boot="right"))
        a = [s.acc.mean(0) for s in r.recording.streams]
        assert np.degrees(np.arctan2(a[1][1], a[1][2])) == pytest.approx(roll, abs=0.06)  # one count of the 32 g range
        assert np.degrees(np.arctan2(a[0][1], a[0][2])) == pytest.approx(0, abs=0.06)


def test_red_camber_rolls_boot_and_snow_together():
    m, base, r = pair("camber", on=("camber",), camber_deg=5.0)
    np.testing.assert_allclose(r.motion.edge, m.edge, atol=1e-6)
    a, b = seen_attitude(base), seen_attitude(r)
    d = qmul(qconj(a), b)
    roll = np.degrees(2 * d[:, 1] / d[:, 0])
    assert np.percentile(roll, 99) - np.percentile(roll, 1) == pytest.approx(5.0, rel=0.05)
    change = np.degrees(np.arccos(np.clip((r.motion.n * m.n).sum(-1), -1, 1)))
    assert change.max() == pytest.approx(2.5, rel=0.03)


def test_red_asymmetry_is_real():
    m, base, r = pair("asymmetry", on=("asymmetry",), asymmetry_deg=8.0)
    e = np.degrees(r.motion.edge)
    assert e.max() + e.min() == pytest.approx(8.0, abs=0.1)
    assert np.abs(e - np.degrees(m.edge))[np.abs(m.edge) < D(1)].max() < 0.05  # a flat ski stays flat
    a, b = seen_attitude(base), seen_attitude(r)
    d = qmul(qconj(a), b)
    roll = np.degrees(2 * d[:, 1] / d[:, 0])
    assert np.ptp(roll) == pytest.approx(4.0, rel=0.05)


def test_changed_motion_is_consistent():
    """After camber and asymmetry, rates and accelerations still are the derivatives of attitude and position."""
    m = render(linked_turns(12.0, rate=2000.0), "g0", 1, only=("camber", "asymmetry"), red=True).motion
    s, dt = slice(200, -200), 1 / 2000
    dq = qmul(m.q[2:], qconj(m.q[:-2]))
    np.testing.assert_allclose((dq[..., 1:] / dt)[s], m.w[1:-1][s], atol=2e-3)
    np.testing.assert_allclose(((m.w[2:] - m.w[:-2]) / 2 / dt)[s], m.dw[1:-1][s], atol=1e-2)
    np.testing.assert_allclose(((m.v[2:] - m.v[:-2]) / 2 / dt)[s], m.a[1:-1][s], atol=1e-2)
    np.testing.assert_allclose(np.diff(m.p, axis=0)[s] / dt, ((m.v[1:] + m.v[:-1]) / 2)[s], atol=1e-3)


def test_red_gain_rate_and_clock():
    m, base, r = pair("gain", on=("scale",))
    for b in (0, 1):
        k = np.linalg.lstsq(base.recording.streams[b].gyro, r.recording.streams[b].gyro, rcond=None)[0]
        assert abs(k[0, 0] - 1) == pytest.approx(0.10, abs=1e-3)
    m, base, r = pair("rate", on=("rate",))
    for s in r.recording.streams:
        assert abs(1 / np.diff(s.t).mean() / 416 - 1) == pytest.approx(0.05, abs=1e-4)
    m, base, r = pair("desync", on=("clock",), boot="left")
    s = r.recording.streams[0]
    j = np.diff(s.t_raw)
    assert (j > 0.04).sum() == 1 and j.max() == pytest.approx(0.05 + 1 / 416, abs=1e-3)
    p = s.host_pairs[np.argsort(s.host_pairs[:, 2])]
    off = p[:, 1] - p[:, 2]
    assert off[-50:].mean() - off[:50].mean() == pytest.approx(0.05, abs=1e-3)  # beats and block arrivals show the step
    assert np.ptp((lambda q: q[:, 1] - q[:, 2])(r.recording.streams[1].host_pairs)) < 1e-3


def test_hidden_latency_cannot_be_seen():
    """The other reading of 'desync': one boot's data always arrive 50 ms late. Apart from arrival times the bytes are the same, so nothing in the file can tell it from a clock offset."""
    m, base, r = pair("desync", on=("clock", "arrival"), boot="left", desync_kind="latency")
    a, b = base.recording.streams[0], r.recording.streams[0]
    np.testing.assert_array_equal(a.acc, b.acc)
    np.testing.assert_array_equal(a.t_raw, b.t_raw)
    assert np.median(np.sort(b.host_pairs[:, 2]) - np.sort(a.host_pairs[:, 2])) == pytest.approx(0.05, abs=0.01)


def test_red_covers_every_frozen_number():
    st = draw_setup("g3", 1, red=True)
    c = st["red"]
    assert abs(c["pitch_deg"]) == RED["cuff_pitch_deg"] and c["pitch_phase_deg"] in RED["cuff_pitch_phases_deg"]
    assert st["flex"]["k_lat_Nm_per_deg"] == 24 and st["flex"]["inside_factor"] == 0.5
    assert c["strap_roll_deg"] in RED["strap_roll_deg"] and st["boots"][c["boot"]]["mount"]["roll_deg"] == c["strap_roll_deg"]
    assert all(b["strap"]["hz"] in RED["strap_hz"] and 0.05 <= b["strap"]["damping"] <= 0.2 for b in st["boots"].values())
    assert set(c["items"]) == set(RED_ITEMS)


def test_side_bend_follows_the_edge_whatever_the_rule():
    """No moment known: from snow force, then from body mass and a stated share. Always tipped further into the turn, more on the outside boot, and the rule is in the truth file."""
    m = linked_turns(16.0)
    force = np.zeros_like(m.p)
    force[..., 2] = 1000.0
    for mm, word in ((m, "outside share"), (replace(m, snow_force=force), "snow_force")):
        r = render(mm, "g3", 1)
        assert word in r.truth["flex"]["moment_rule"]
        i = np.abs(m.edge) > D(20)
        assert (np.sign(r.motion.lam) == np.sign(m.edge))[i].all()
    lam = np.degrees(r.motion.lam[:, 0])
    assert lam.max() == pytest.approx(1000 * 0.034 / 25, rel=0.02)
    lam = render(m, "g3", 1).motion.lam
    right = m.edge[:, 0] > D(44)
    assert (lam[right, 0] > 1.3 * lam[right, 1]).all()


def test_own_bend_of_measured_motion_is_kept():
    m = linked_turns(16.0)
    own = D(4) * np.sin(2 * np.pi * m.t / 4)[:, None] * np.ones(2)
    for kind, factor in (("measured", 1), ("simulated", 0)):
        mm = replace(m, lam=own, meta=dict(kind=kind, mass_kg=80))
        clean, red = render(mm, "g0", 1).motion.lam, render(mm, "g0", 1, red=dict(items=("side_flex",))).motion.lam
        np.testing.assert_allclose(clean, own, atol=D(0.02))
        extra = red - factor * own
        i = np.abs(m.edge) > D(30)
        assert (np.sign(extra) == np.sign(m.edge))[i].all()


def test_late_data_are_late_not_lost():
    r = render(still(180.0, 50.0), replace(GRADES["g3"], loss=0, outage_s=0), 1)
    a, b = r.truth["radio_gaps"][0]
    for s in r.recording.streams:
        assert len(s.segments()) == 1
        t = np.sort(s.host_pairs[:, 2])
        assert not ((t > a + 0.01) & (t < b)).any()
        assert ((t >= b) & (t < b + 1)).sum() > 20


def test_careless_stamps_drift():
    """stamps='nominal': the file's own times say 100 Hz while the truth is 5 % off; only arrivals and beats give it away."""
    r = render(still(60.0), "g2", 1, only=("lever", "rate"), red=dict(items=("rate",)), stamps="nominal")
    s, b = r.recording.streams[0], r.truth["boots"]["left"]
    assert 1 / np.diff(s.t).mean() == pytest.approx(104, rel=1e-6)
    blocks = s.host_pairs[-(len(s.t) // 13):]  # beats come first in this array
    assert abs(np.polyfit(blocks[:, 1], blocks[:, 2], 1)[0] - 104 / b["rate_true_hz"]) < 2e-3


def test_chatter_has_the_measured_level_and_bursts():
    from edgehold.sim.render.chatter import BANDS, EDGES
    m = still(240.0, 100.0)
    m = replace(m, v=m.v + 10 * X)
    g = replace(GRADES["g0"], rate_hz=1500)
    a = render(m, g, 1, only=("lever",), mount="straight", chatter=1.0).recording.streams[0]
    f, p = welch(a.acc / 9.80665, 1500, nperseg=1500, axis=0)
    got = np.array([[p[(f >= lo) & (f < hi), k].sum() for k in range(3)] for lo, hi in zip(EDGES[:-1], EDGES[1:])]) ** 0.5
    np.testing.assert_allclose(got, BANDS[:, :3], rtol=0.25)  # the level wanders, so one 4 minute run is not exact
    z = (a.acc[:, 2] - a.acc[:, 2].mean())[:354000].reshape(-1, 6000)
    crest = np.percentile(np.abs(z), 99.9, axis=1) / z.std(1)
    assert np.median(crest) == pytest.approx(5.5, abs=0.7)
    s = render(still(10.0), g, 1, only=("lever",), mount="straight", chatter=1.0).recording.streams[0]
    assert np.abs(s.gyro).max() < 1e-3  # standing still: none


def test_thinning_without_a_filter_folds_vibration_into_the_slow_signal():
    """b1-vibration found this on the real ski signal (#396): 0.40 to 0.45 g at 25 Hz without a filter against 0.06 with one."""
    m = still(240.0, 100.0)
    m = replace(m, v=m.v + 10 * X)
    err = []
    for bw in (None, 0.5):
        a = render(m, replace(GRADES["g0"], name="x", rate_hz=25), 1, only=("lever", "bandwidth"), mount="straight", chip=dict(acc_bw=bw, gyro_bw=bw), chatter=1.0).recording.streams[0].acc
        f, p = welch(a / 9.80665, 25, nperseg=500, axis=0)
        err.append(np.sqrt(p[(f > 0) & (f < 5)].sum(0) * f[1]).mean())
    assert err[0] > 0.2 and err[1] < 0.35 * err[0]


def test_band_and_ways_of_thinning():
    """Default is the Band 10. At 50 Hz: own low pass, every second sample of the 100 Hz stream, or no low pass. Only the kept samples differ in noise and folding."""
    m = linked_turns(60.0)
    r = render(m, seed=1)
    assert r.truth["setup"]["grade"] == "band" and r.recording.streams[0].head["rate_hz"] == 100
    m = replace(still(120.0), v=np.zeros((120 * 104, 2, 3)) + 10 * X)
    low = []
    for lp in (True, 100, False):
        r = render(m, "band50", 1, only=("lever", "bandwidth"), mount="straight", lowpass=lp, chatter=0.5)
        f, p = welch(r.recording.streams[0].acc, 50, nperseg=500, axis=0)
        low.append(np.sqrt(p[(f > 0.2) & (f < 5)].sum()))
    assert low[0] < 0.6 * low[1] < 0.6 * low[2]
    s = render(m, "band50a", 1, lowpass=100).recording.streams[0]
    assert s.gyro is None and s.head["rate_hz"] == 50


def test_gyro_offset_that_only_shows_while_skiing():
    m = still(40.0)
    m = replace(m, v=m.v + np.where(m.t > 20, 12.0, 0.0)[:, None, None] * X)
    s = render(m, "g0", 1, only=("lever", "bias"), mount="straight", chip=dict(gyro_skiing_dps=3.0)).recording.streams[0]
    w = np.degrees(s.gyro)
    assert np.linalg.norm(w[s.t - s.t[0] < 19].mean(0)) < 0.2 and np.linalg.norm(w[s.t - s.t[0] > 21].mean(0)) == pytest.approx(3.0, abs=0.25)


def test_uncounted_loss():
    m, g = still(60.0), replace(GRADES["g2"], loss=0.05)
    for stamps, segments in (("clock", None), ("nominal", 1)):
        r = render(m, g, 1, only=("lever", "loss"), hide_loss=True, stamps=stamps)
        s, b = r.recording.streams[0], r.truth["boots"]["left"]
        assert (np.diff(s.index) == 1).all() and len(s.t) == b["received"] < b["samples"]
        assert len(s.segments()) == (segments or 1 + len([x for x in b["missing"] if x[0] > 0 and x[1] < 59.9]))


@pytest.mark.data
def test_real_motion_at_every_grade():
    m = Motion.load(DATA / "derived/gs/A1.motion.npz")
    for g in GRADES:
        for red in (None, True):
            r = render(m, g, 1, red=red)
            assert all(np.isfinite(s.acc).all() and len(s.t) > 100 for s in r.recording.streams)
            assert r.motion.meta["kind"] == "measured" and r.truth["flex"]["lam_from"].startswith("Motion.lam")


# ---- hygiene ----

def test_same_seed_same_bytes_and_streams_are_independent():
    m = linked_turns(16.0)
    a, b, c = (render(m, "g4", s, red=True) for s in (1, 1, 2))
    assert a.skr == b.skr and a.truth == b.truth and a.skr != c.skr
    x, y = render(m, "g4", 1, off=("loss", "outage")).recording.streams[0], render(m, "g4", 1).recording.streams[0]
    i = np.isin(x.index, y.index)
    np.testing.assert_array_equal(x.acc[i], y.acc)  # losing blocks changes no other draw


def test_no_truth_in_the_file():
    m = linked_turns(16.0)
    r = render(m, "g3", 1, red=True)
    # change only what a sensor cannot feel: labels, snow, names. The bytes must not move
    other = replace(m, turns=[], meta=dict(kind="analytic", source="other"), slip=np.ones((len(m.t), 2)), depth=np.ones((len(m.t), 2)), grip_margin=np.ones((len(m.t), 2)))
    assert render(other, "g3", 1, red=True).skr == r.skr
    n = m.n + np.array([0.0, 0.1, 0.0])
    tilted = replace(m, n=n / np.linalg.norm(n, axis=-1, keepdims=True))
    assert render(tilted, "g3", 1, off=("flex",)).skr == render(m, "g3", 1, off=("flex",)).skr
    head = json.dumps(r.recording.head)
    for word in ("mount", "roll", "red", "seed", "fault", "carve", "linked"):
        assert word not in head, word


def test_setup_carries_a_day():
    m = linked_turns(16.0)
    a = render(m, "g3", 1, red=True)
    b = render(m, "g3", 2, setup=a.truth["setup"])
    assert b.truth["setup"] == a.truth["setup"] and a.skr != b.skr
    with pytest.raises(ValueError):
        render(m, "g3", 2, setup=a.truth["setup"], red=True)
    for bad in (dict(red=dict(nonsense=1)), dict(off=("nonsense",)), dict(flex=dict(nonsense=1))):
        with pytest.raises(ValueError):
            render(m, "g3", 1, **bad)


def test_save_and_command(tmp_path):
    from edgehold.sim.render import main
    linked_turns(8.0).save(tmp_path / "x.motion.npz")
    assert main([str(tmp_path / "x.motion.npz"), "--grade", "g2,g7", "--red", "--out", str(tmp_path / "o")]) == 0
    assert sorted(p.name for p in (tmp_path / "o").iterdir()) == [f"x-{g}-red.{e}" for g in ("g2", "g7") for e in ("motion.npz", "skr", "truth.json")]
    json.loads((tmp_path / "o/x-g2-red.truth.json").read_text())
    Motion.load(tmp_path / "o/x-g7-red.motion.npz")
