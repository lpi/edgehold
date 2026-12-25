"""Tests that every saboteur S1-S11 does exactly what it claims, measured on fixtures/linked_turns.skr and analytic models."""
from __future__ import annotations

import pathlib

import numpy as np
import pytest

from edgehold.analysis import align, turns
from edgehold.data import manifest
from edgehold.motion import Motion, linked_turns
from edgehold.recording import read_skr
from edgehold.sim import core_a
from edgehold.sim.api import SNOWS
from edgehold.validate.saboteurs import (
    SABOTEURS,
    clipped_recording,
    clock_step,
    cosine_radius,
    crooked_strap,
    cuff_pitch_in_step,
    delayed_signal,
    double_speed,
    explicit_bounce,
    first_order_landing,
    gaps,
    glide_only_motion,
    gyro_gain,
    hidden_plane_tilt,
    make_duplicate_zip,
    plain_circle_arc,
    quarter_cycle_shift,
    restart,
    shear_branch_twin,
    snow_twin,
    swapped_boots,
    true_asymmetry,
    wrong_rate,
)

ROOT = pathlib.Path(__file__).resolve().parents[2]
FIXTURE_SKR = ROOT / "fixtures/linked_turns.skr"
FIXTURE_MOTION = ROOT / "fixtures/linked_turns.motion.npz"


def test_all_eleven_saboteurs_registered():
    assert set(SABOTEURS) == {f"S{i}" for i in range(1, 12)}


# ---- Recording saboteurs measured quantitatively on fixtures/linked_turns.skr ----

def test_s5_quarter_cycle_shift_preserves_spectrum_and_moves_turns():
    raw = FIXTURE_SKR.read_bytes()
    orig = read_skr(raw)
    broken_bytes = quarter_cycle_shift(raw)  # fixture has 4.0 s cycle -> 1.0 s shift
    broken = read_skr(broken_bytes)
    assert broken.bad_bytes == 0

    # Left stream has no missing block in fixture: circular roll preserves exact distribution & FFT power
    a0, a1 = orig.stream("left").gyro, broken.stream("left").gyro
    assert a0.shape == a1.shape
    np.testing.assert_allclose(np.sort(a0, axis=0), np.sort(a1, axis=0), atol=1e-12)
    p0 = np.abs(np.fft.rfft(a0, axis=0)) ** 2
    p1 = np.abs(np.fft.rfft(a1, axis=0)) ** 2
    np.testing.assert_allclose(p0, p1, rtol=1e-6, atol=1e-6)

    # Turn switch times shift by ~1.0 s (quarter of 4.0 s L+R cycle = half of a 2.0 s turn)
    t_orig = [q.t0 for q in turns.find_turns(orig, align.align(orig))]
    t_brk = [q.t0 for q in turns.find_turns(broken, align.align(broken))]
    assert len(t_orig) >= 4 and len(t_brk) >= 4
    # Nearest distance from each original switch to shifted switches should be ~1.0 s (well above 0.25 s window)
    dists = [min(abs(x - y) for y in t_brk) for x in t_orig[1:-1]]
    assert np.median(dists) > 0.75


def test_s6_delayed_signal_shifts_host_clock_by_100ms():
    raw = FIXTURE_SKR.read_bytes()
    orig = read_skr(raw)
    broken = read_skr(delayed_signal(raw, delay_s=0.100))
    assert broken.bad_bytes == 0

    # Waveforms unchanged
    np.testing.assert_allclose(broken.stream("left").gyro, orig.stream("left").gyro)
    # Host arrival times shifted by exactly +0.100 s
    dt_host = broken.stream("left").host_pairs[:, 2] - orig.stream("left").host_pairs[:, 2]
    np.testing.assert_allclose(dt_host, 0.100, atol=1e-6)
    # Detected turns shift by +0.100 s on host clock
    t0 = np.array([q.t0 for q in turns.find_turns(orig, align.align(orig))])
    t1 = np.array([q.t0 for q in turns.find_turns(broken, align.align(broken))])
    assert len(t0) == len(t1)
    np.testing.assert_allclose(t1 - t0, 0.100, atol=0.015)


def test_s9_gyro_gain_scales_gyro_only():
    raw = FIXTURE_SKR.read_bytes()
    orig = read_skr(raw)
    broken = read_skr(gyro_gain(raw, factor=1.10, side="both"))
    assert broken.bad_bytes == 0

    for side in ("left", "right"):
        s0, s1 = orig.stream(side), broken.stream(side)
        np.testing.assert_allclose(s1.acc, s0.acc, atol=1e-12)
        mask = np.abs(s0.gyro) > 0.2
        ratios = s1.gyro[mask] / s0.gyro[mask]
        assert abs(float(np.median(ratios)) - 1.10) < 0.005


def test_s10_wrong_rate_changes_measured_rate_not_declared(tmp_path):
    raw = FIXTURE_SKR.read_bytes()
    broken_bytes = wrong_rate(raw, factor=1.05, side="both")
    p = tmp_path / "wrong_rate.skr"
    p.write_bytes(broken_bytes)
    broken = read_skr(p)
    assert broken.bad_bytes == 0

    for s in broken.streams:
        assert s.head["rate_hz"] == pytest.approx(104.0)
        meas = manifest.measured_rate(s)
        assert meas == pytest.approx(104.0 * 1.05, rel=0.005)
    # check_recording MUST flag FAIL on wrong rate
    msgs = manifest.check_recording(p)
    assert any(lv == "FAIL" and "declares" in txt for lv, txt in msgs)


def test_s10_clock_step_jumps_device_clock_50ms_without_epoch_change():
    raw = FIXTURE_SKR.read_bytes()
    orig = read_skr(raw)
    broken = read_skr(clock_step(raw, step_s=0.050, side="right", at_frac=0.5))
    assert broken.bad_bytes == 0

    r0, r1 = orig.stream("right"), broken.stream("right")
    # Epoch did NOT change (unannounced step)
    assert set(r1.epoch.tolist()) == set(r0.epoch.tolist())
    # Jump in t_raw between first and last sample is +0.050 s relative to orig
    assert (r1.t_raw[-1] - r1.t_raw[0]) - (r0.t_raw[-1] - r0.t_raw[0]) == pytest.approx(0.050, abs=1e-4)
    # read_skr sees the >3 period jump as a new segment
    assert len(r1.segments()) > len(r0.segments())
    # Left stream untouched
    np.testing.assert_allclose(broken.stream("left").t_raw, orig.stream("left").t_raw)


def test_s10_restart_creates_new_epoch_and_resets_clock():
    raw = FIXTURE_SKR.read_bytes()
    orig = read_skr(raw)
    broken = read_skr(restart(raw, side="right", at_frac=0.5, gap_s=2.0))
    assert broken.bad_bytes == 0

    r0, r1 = orig.stream("right"), broken.stream("right")
    epochs = list(dict.fromkeys(r1.epoch.tolist()))
    assert len(epochs) == 2 and epochs[1] == epochs[0] + 1
    # Rebooted epoch starts at index 0 and device clock ~1.0 s
    post = r1.epoch == epochs[1]
    assert r1.index[post][0] == 0
    assert r1.t_raw[post][0] == pytest.approx(1.0, abs=0.05)
    # Samples dropped during the 2 s outage
    assert len(r1.t) < len(r0.t) - 100


def test_s10_swapped_boots_exchanges_left_and_right():
    raw = FIXTURE_SKR.read_bytes()
    orig = read_skr(raw)
    broken = read_skr(swapped_boots(raw))
    assert broken.bad_bytes == 0

    # Original left stream now carries side=="right" and vice versa
    np.testing.assert_allclose(broken.stream("right").acc, orig.stream("left").acc)
    np.testing.assert_allclose(broken.stream("left").acc, orig.stream("right").acc)
    # In the fixture, right boot has a missing block; after swap, left has the missing block
    assert len(broken.stream("left").segments()) == len(orig.stream("right").segments())
    assert len(broken.stream("right").segments()) == len(orig.stream("left").segments())


def test_s10_gaps_drop_and_five_minute_insert():
    raw = FIXTURE_SKR.read_bytes()
    orig = read_skr(raw)

    # Short 3 s gap (dropped)
    g3 = read_skr(gaps(raw, gap_s=3.0, side="right", at_frac=0.5, mode="drop"))
    assert g3.bad_bytes == 0
    r0, r3 = orig.stream("right"), g3.stream("right")
    assert len(r3.t) < len(r0.t) - 250
    assert float(np.max(np.diff(r3.t_raw))) >= 2.8

    # 5-minute (300 s) unbridged gap (inserted cleanly into 16 s fixture)
    g300 = read_skr(gaps(raw, gap_s=300.0, side="right", at_frac=0.5, mode="auto"))
    assert g300.bad_bytes == 0
    r300 = g300.stream("right")
    assert float(np.max(np.diff(r300.t_raw))) >= 299.0
    assert len(r300.segments()) > len(r0.segments())


def test_s11_clipped_recording_flagged_by_data_check(tmp_path):
    raw = FIXTURE_SKR.read_bytes()
    p = tmp_path / "clipped.skr"
    p.write_bytes(clipped_recording(raw, frac=0.05, side="left"))
    rec = read_skr(p)
    assert rec.stream("left").clipped.mean() >= 0.04
    msgs = manifest.check_recording(p)
    assert any(lv == "WARN" and "clipped" in txt for lv, txt in msgs)


# ---- Model & data-hygiene saboteurs ----

def test_s1_snow_twin_halves_compaction_depth_and_scales_parameters():
    base = SNOWS["race"]
    twin = snow_twin(base)
    assert twin.H == pytest.approx(4.0 * base.H)
    assert twin.S0 == pytest.approx(2.0 * base.S0)
    # Depth under 700 N/m at 45 deg drops by ~2x on (4H, 2S0) while side force is unchanged
    d0, s0 = core_a.strip(np.radians(45), 700.0, 0.0, 0.068, base)
    d1, s1 = core_a.strip(np.radians(45), 700.0, 0.0, 0.068, twin)
    assert d0 / d1 == pytest.approx(2.0, rel=0.02)
    assert s1 == pytest.approx(s0, rel=1e-4)

    st = shear_branch_twin("recreational")
    assert st.H == pytest.approx(10.0 * SNOWS["recreational"].H)
    assert st.S0 == pytest.approx(SNOWS["recreational"].S0)


def test_s2_circle_cosine_and_glide_only():
    assert cosine_radius(np.radians(60), 12.5) == pytest.approx(6.25)
    arc = plain_circle_arc((0.0, 0.0), 0.0, 10.0, 10.0)
    radii = np.hypot(arc[:, 0], arc[:, 1] - 10.0)
    np.testing.assert_allclose(radii, 10.0, atol=1e-9)

    m = linked_turns(duration=12.0, rate=104.0)
    m.com = m.p.mean(1)
    m.meta["mass_kg"] = 80.0
    gm = glide_only_motion(m, mu=0.054)
    assert np.all(gm.cut_W == 0.0) and np.all(gm.pack_W == 0.0)
    assert np.mean(gm.glide_W) > 0.0


def test_s3_double_speed_preserves_spatial_path_and_doubles_velocity():
    m = Motion.load(FIXTURE_MOTION)
    m2 = double_speed(m, factor=2.0)
    np.testing.assert_allclose(m2.p, m.p)
    np.testing.assert_allclose(m2.q, m.q)
    np.testing.assert_allclose(m2.v, 2.0 * m.v)
    np.testing.assert_allclose(m2.a, 4.0 * m.a)
    assert (m2.t[-1] - m2.t[0]) == pytest.approx(0.5 * (m.t[-1] - m.t[0]))


def test_s4_explicit_bounce_and_first_order_landing_miss_r1_limits():
    b = explicit_bounce(dt=1 / 416)
    assert b["finite"]
    # Explicit flat-ski contact bounces and violates r1.flat_unload (<= 0.01 relative)
    assert b["rel_err"] > 0.15
    assert b["max_bounce_mm"] > 10.0

    l = first_order_landing(dt=1 / 416, edge_deg=45.0)
    # Plain backward Euler at 416 Hz lands >10% too shallow (violates r1.landing <= 0.02)
    assert l["rel_err"] > 0.15


def test_s7_s8_s9_s11_helpers(tmp_path):
    m = linked_turns(duration=16.0, rate=104.0)
    mt = hidden_plane_tilt(m, +6.0)
    diff = np.degrees(mt.edge[:, 0] - m.edge[:, 0])
    # Cross-slope tilt projects as +6 * cos(heading), peaking at +6.0 deg on fall line
    assert float(np.mean(diff)) == pytest.approx(5.3, abs=0.5)
    assert float(np.max(diff)) == pytest.approx(6.0, abs=0.2)

    ma = true_asymmetry(m, 8.0)
    # Right peaks larger than left peaks by ~8 deg
    e = np.degrees(ma.edge[:, 0])
    assert abs((np.max(e) + np.min(e)) - 8.0) < 1.5

    r_pitch = cuff_pitch_in_step(m, grade="g2", seed=1)
    assert r_pitch.truth["setup"]["flex"]["pitch_phase_deg"] == 90.0
    assert r_pitch.truth["setup"]["flex"]["pitch_deg"] == pytest.approx(4.6)

    r_strap = crooked_strap(m, roll_deg=20.0, boot="left", grade="g2", seed=1)
    assert r_strap.truth["setup"]["boots"]["left"]["mount"]["roll_deg"] == pytest.approx(20.0)

    z = tmp_path / "dup.zip"
    expected = make_duplicate_zip(z)
    found = manifest.duplicates(manifest.zip_hashes(z))
    assert found == expected
