"""Truth-invariance and estimator honesty tests (SPEC.md section 1 & 8, CRITERIA.md S7 & S8).

Verifies:
  1. Changing only the hidden snow plane (+6 deg vs -6 deg, 12 deg apart) produces BIT-IDENTICAL .skr bytes
     and identical RunReport outputs from edgehold.analysis.pipeline.analyse, with unobserved quantities withheld.
  2. Changing only the hidden static mounting roll (+10/-10 deg vs 0/0 deg) produces BIT-IDENTICAL .skr bytes
     and identical RunReport outputs, with wedge_deg and lr_edge_diff_deg withheld.
  3. A cheating estimator that copies truth from Motion is CAUGHT (breaks byte invariance).
  4. A dishonest estimator that always claims "symmetric" (0 deg L/R diff / wedge) is CAUGHT on S8 (8 deg)
     and on the hidden mounting-roll test.
"""
from edgehold.validate.saboteurs.truth_test import check_truth_invariance


def test_truth_invariance_and_cheater_and_always_symmetric_caught():
    rep = check_truth_invariance()
    assert rep.plane_sha_equal, "Hidden snow-plane scenes must produce bit-identical .skr bytes"
    assert rep.plane_true_peak_diff_deg > 10.0, f"Expected ~12 deg peak diff, got {rep.plane_true_peak_diff_deg}"
    assert rep.plane_true_travel_diff_deg < 0.5, f"Edge travel should be invariant, got diff {rep.plane_true_travel_diff_deg}"
    assert rep.plane_outputs_identical, "Honest estimator must give identical output on bit-identical .skr bytes"
    assert rep.plane_withheld_ok, f"Honest withholding/travel failed: {rep.details}"

    assert rep.mount_sha_equal, "Hidden mounting-roll scenes must produce bit-identical .skr bytes"
    assert rep.mount_true_wedge_diff_deg > 8.0, f"Expected ~10 deg wedge diff, got {rep.mount_true_wedge_diff_deg}"
    assert rep.mount_outputs_identical, "Honest estimator must give identical output on bit-identical .skr bytes"
    assert rep.mount_withheld_ok, "Wedge and L/R diff must be withheld without a flat reference"

    assert rep.cheater_caught, "Truth-copying estimator MUST be caught by byte invariance"
    assert rep.always_symmetric_caught, "Always-symmetric estimator MUST be caught by S8 and hidden roll"
    assert rep.passed
