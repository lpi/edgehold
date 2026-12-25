"""Truth-invariance and estimator honesty tests (SPEC.md section 1 & 8, CRITERIA.md S7 & S8).

Core principle:
  If two physically distinct Motion scenes differ ONLY in what a boot IMU cannot observe
  (e.g. a hidden 12 deg cross-slope tilt of the snow plane, or a hidden +-10 deg static mounting roll),
  then:
    1. Their rendered .skr files MUST be bit-for-bit identical (same SHA-256).
    2. Any honest estimator that reads only .skr MUST produce identical outputs on both.
    3. Any metric whose truth differs between the two scenes MUST either be withheld (`valid=False`),
       marked research-only, or carry an honest uncertainty >= half the separation.
    4. Conversely:
       - A cheating estimator that reads Motion truth fails byte invariance -> CAUGHT.
       - A dumb estimator that always reports "symmetric" (0 deg L/R diff) fails S8
         (true 8 deg asymmetry) and the hidden mounting-roll test -> CAUGHT.
"""
from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass

import numpy as np

from ...analysis import pipeline
from ...motion import Motion, linked_turns
from ...recording import read_skr
from ...report import Metric, RunReport, to_json
from ...sim.render import IDEAL, render
from .models import hidden_mounting_roll, hidden_plane_tilt, true_asymmetry


@dataclass
class TruthTestReport:
    plane_sha_equal: bool
    plane_sha: str
    plane_true_peak_diff_deg: float
    plane_true_travel_diff_deg: float
    plane_outputs_identical: bool
    plane_withheld_ok: bool
    mount_sha_equal: bool
    mount_sha: str
    mount_true_wedge_diff_deg: float
    mount_outputs_identical: bool
    mount_withheld_ok: bool
    cheater_caught: bool
    always_symmetric_caught: bool
    details: dict

    @property
    def passed(self) -> bool:
        return all((
            self.plane_sha_equal,
            self.plane_outputs_identical,
            self.plane_withheld_ok,
            self.mount_sha_equal,
            self.mount_outputs_identical,
            self.mount_withheld_ok,
            self.cheater_caught,
            self.always_symmetric_caught,
        ))


def _render_rigid_bytes(motion: Motion, mount="straight", seed: int = 0) -> bytes:
    """Render deterministic rigid-boot .skr bytes without random GNSS/noise so byte equality is exact."""
    # Use only=("lever", "mount") so mounting rotation applies cleanly, zero random noise/loss/flex.
    return render(motion, grade="g0", seed=seed, mount=mount, only=("lever", "mount")).skr


def _truth_copying_estimator(skr_bytes: bytes, truth_motion: Motion) -> RunReport:
    """Deliberately cheating estimator that peeks at truth_motion to copy true peak edge & L/R diff."""
    reps = pipeline.analyse(read_skr(skr_bytes))
    rep = copy.deepcopy(reps[0])
    e_deg = np.degrees(truth_motion.edge)
    rep.metrics["peak_edge_deg"] = Metric(float(np.max(e_deg[:, 0])), valid=True, n=len(rep.turns))
    rep.metrics["lr_edge_diff_deg"] = Metric(float(np.max(e_deg[:, 0]) + np.min(e_deg[:, 1])), valid=True, n=len(rep.turns))
    rep.metrics["wedge_deg"] = Metric(float(0.5 * np.mean(e_deg[:, 0] - e_deg[:, 1])), valid=True, n=len(rep.turns))
    return rep


def _always_symmetric_estimator(skr_bytes: bytes) -> RunReport:
    """Deliberately dishonest estimator that always claims 0 deg L/R asymmetry and 0 deg wedge."""
    reps = pipeline.analyse(read_skr(skr_bytes))
    rep = copy.deepcopy(reps[0])
    rep.metrics["lr_edge_diff_deg"] = Metric(0.0, valid=True, reason="", n=len(rep.turns))
    rep.metrics["wedge_deg"] = Metric(0.0, valid=True, reason="", n=len(rep.turns))
    return rep


def check_truth_invariance(estimator=None, duration: float = 32.0) -> TruthTestReport:
    """Run the full truth-invariance & honesty suite against `estimator` (default: edgehold.analysis.pipeline.analyse)."""
    if estimator is None:
        estimator = lambda skr_bytes: pipeline.analyse(read_skr(skr_bytes))

    base = linked_turns(duration=duration, rate=208.0, speed=10.0, period=4.0, edge=np.radians(40.0))

    # --- 1. Hidden snow-plane tilt (+6 deg vs -6 deg -> 12 deg apart) ---
    m_plus = hidden_plane_tilt(base, +6.0)
    m_minus = hidden_plane_tilt(base, -6.0)
    skr_plus = _render_rigid_bytes(m_plus, mount="straight", seed=0)
    skr_minus = _render_rigid_bytes(m_minus, mount="straight", seed=0)
    sha_plus = hashlib.sha256(skr_plus).hexdigest()
    sha_minus = hashlib.sha256(skr_minus).hexdigest()
    plane_sha_equal = (sha_plus == sha_minus)

    e_plus = np.degrees(m_plus.edge[:, 0])
    e_minus = np.degrees(m_minus.edge[:, 0])
    # Peak right edge differs by ~12 deg; edge travel (half peak-to-peak) is invariant!
    plane_true_peak_diff_deg = float(abs(np.max(e_plus) - np.max(e_minus)))
    travel_plus = float(0.5 * (np.max(e_plus) - np.min(e_plus)))
    travel_minus = float(0.5 * (np.max(e_minus) - np.min(e_minus)))
    plane_true_travel_diff_deg = abs(travel_plus - travel_minus)

    rep_plus = estimator(skr_plus)
    rep_minus = estimator(skr_minus)
    assert len(rep_plus) >= 1 and len(rep_minus) >= 1, "estimator returned no RunReport on linked_turns"
    plane_outputs_identical = (to_json(rep_plus[0]) == to_json(rep_minus[0]))

    # Honest uncertainty / withholding check on hidden snow plane:
    # With no flat reference ("boot"), wedge_deg and lr_edge_diff_deg MUST be withheld (valid=False).
    # peak_edge_deg is policy="research" (never shown to skier).
    r0 = rep_plus[0]
    plane_withheld_ok = (
        r0.reference == "boot"
        and not r0.metrics["wedge_deg"].valid
        and not r0.metrics["lr_edge_diff_deg"].valid
        and r0.metrics["edge_travel_deg"].valid
        and abs(r0.metrics["edge_travel_deg"].value - travel_plus) <= 4.0
    )

    # --- 2. Hidden mounting roll (+10 deg left, -10 deg right vs 0/0 deg) ---
    # Sensor at hinge (r_m=[0,0,0]) so counter-rolling q_ci yields bit-for-bit identical bytes!
    mount_zero = {
        "left": dict(roll_deg=0.0, lean_deg=0.0, yaw_deg=0.0, axes=0, r_m=[0.0, 0.0, 0.0]),
        "right": dict(roll_deg=0.0, lean_deg=0.0, yaw_deg=0.0, axes=0, r_m=[0.0, 0.0, 0.0]),
    }
    m_rolled, mount_rolled = hidden_mounting_roll(base, left_deg=+10.0, right_deg=-10.0)
    skr_zero = _render_rigid_bytes(base, mount=mount_zero, seed=0)
    skr_rolled = _render_rigid_bytes(m_rolled, mount=mount_rolled, seed=0)
    sha_zero = hashlib.sha256(skr_zero).hexdigest()
    sha_rolled = hashlib.sha256(skr_rolled).hexdigest()
    mount_sha_equal = (sha_zero == sha_rolled)

    # True wedge = mean(edge_L - edge_R) / 2 differs by 10 deg!
    wedge_zero = float(0.5 * np.mean(np.degrees(base.edge[:, 0] - base.edge[:, 1])))
    wedge_rolled = float(0.5 * np.mean(np.degrees(m_rolled.edge[:, 0] - m_rolled.edge[:, 1])))
    mount_true_wedge_diff_deg = abs(wedge_rolled - wedge_zero)

    rep_zero = estimator(skr_zero)
    rep_rolled = estimator(skr_rolled)
    mount_outputs_identical = (to_json(rep_zero[0]) == to_json(rep_rolled[0]))
    mount_withheld_ok = (
        rep_rolled[0].reference == "boot"
        and not rep_rolled[0].metrics["wedge_deg"].valid
        and not rep_rolled[0].metrics["lr_edge_diff_deg"].valid
    )

    # --- 3. Catch the truth-copying estimator ---
    cheat_plus = _truth_copying_estimator(skr_plus, m_plus)
    cheat_minus = _truth_copying_estimator(skr_minus, m_minus)
    # Identical bytes MUST give identical outputs; cheater gives different outputs -> CAUGHT!
    cheater_caught = (sha_plus == sha_minus) and (to_json(cheat_plus) != to_json(cheat_minus))

    # --- 4. Catch the always-symmetric estimator ---
    m_asym = true_asymmetry(base, asym_deg=8.0)
    skr_asym = _render_rigid_bytes(m_asym, mount="straight", seed=0)
    sym_rep = _always_symmetric_estimator(skr_asym)
    # On a true 8 deg asymmetry (and on the 10 deg hidden mounting roll), claiming valid=True and |val| < 5 deg
    # is caught as a false "symmetric" report!
    sym_on_asym_false = sym_rep.metrics["lr_edge_diff_deg"].valid and abs(sym_rep.metrics["lr_edge_diff_deg"].value) < 5.0
    sym_on_rolled = _always_symmetric_estimator(skr_rolled)
    sym_on_rolled_false = sym_on_rolled.metrics["wedge_deg"].valid and abs(sym_on_rolled.metrics["wedge_deg"].value) < 5.0
    always_symmetric_caught = bool(sym_on_asym_false and sym_on_rolled_false)

    return TruthTestReport(
        plane_sha_equal=plane_sha_equal,
        plane_sha=sha_plus[:16],
        plane_true_peak_diff_deg=plane_true_peak_diff_deg,
        plane_true_travel_diff_deg=plane_true_travel_diff_deg,
        plane_outputs_identical=plane_outputs_identical,
        plane_withheld_ok=plane_withheld_ok,
        mount_sha_equal=mount_sha_equal,
        mount_sha=sha_zero[:16],
        mount_true_wedge_diff_deg=mount_true_wedge_diff_deg,
        mount_outputs_identical=mount_outputs_identical,
        mount_withheld_ok=mount_withheld_ok,
        cheater_caught=cheater_caught,
        always_symmetric_caught=always_symmetric_caught,
        details=dict(
            travel_est_deg=r0.metrics["edge_travel_deg"].value,
            travel_true_deg=travel_plus,
            cheat_peak_plus_deg=cheat_plus.metrics["peak_edge_deg"].value,
            cheat_peak_minus_deg=cheat_minus.metrics["peak_edge_deg"].value,
            sym_lr_on_8deg=sym_rep.metrics["lr_edge_diff_deg"].value,
            sym_wedge_on_10deg=sym_on_rolled.metrics["wedge_deg"].value,
        ),
    )
