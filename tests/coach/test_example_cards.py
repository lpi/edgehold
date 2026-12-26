"""12 example ReviewCards covering diverse skiers, verified by the text checker and printable for reading aloud."""
from __future__ import annotations

from edgehold.coach import cards, words
from edgehold.report import Change, Level, Metric, ReviewCard, RunReport, Trace, Turn, review_card, to_json


def _rep(run_id: str, **kw) -> RunReport:
    from test_rules_and_words import make_report

    return make_report(run_id, **kw)


def build_twelve_example_cards() -> list[tuple[str, ReviewCard]]:
    """Build 12 distinct, realistic skier scenarios and generate their ReviewCards."""
    h1 = _rep("skier-1")
    h2 = _rep("skier-2")
    examples: list[tuple[str, ReviewCard]] = []

    # 1. Nervous beginner — Run 1 warm-up
    r1 = _rep("beg-1", n_turns=10, dur_s=3.2, speed_mps=4.5, slope_deg=7.0, reference="flat", wedge_deg=14.0, mount_id="beg/0")
    examples.append(("1. Nervous beginner — first run warm-up", cards.card(r1, [])))

    # 2. Nervous beginner — steady wedge on easy green slope with flat reference across 3 gentle runs
    bg2 = _rep("beg-2", n_turns=12, dur_s=3.1, speed_mps=4.8, slope_deg=7.5, reference="flat", wedge_deg=13.0, mount_id="beg/0")
    bg3 = _rep("beg-3", n_turns=12, dur_s=3.1, speed_mps=4.8, slope_deg=7.5, reference="flat", wedge_deg=13.0, mount_id="beg/0")
    r2 = _rep(
        "beg-4",
        n_turns=12,
        dur_s=3.1,
        speed_mps=4.8,
        slope_deg=7.5,
        reference="flat",
        wedge_deg=13.0,
        mount_id="beg/0",
        levels={"wedge_deg": Level("present", 13.0, 5.0, ["beg-2", "beg-3", "beg-4"])},
    )
    examples.append(("2. Nervous beginner — steady wedge on easy slope (flat ref)", cards.card(r2, [bg2, bg3])))

    # 3. Cautious beginner — safety wedge while slowing on steeper blue/red pitch
    slowing = [7.2 - 0.25 * i for i in range(12)]
    r3 = _rep(
        "beg-5",
        n_turns=12,
        dur_s=2.9,
        speed_mps=5.6,
        turn_speeds=slowing,
        slope_deg=17.0,
        reference="flat",
        wedge_deg=18.0,
        mount_id="beg/0",
        levels={"wedge_deg": Level("present", 18.0, 5.0, ["beg-3", "beg-4", "beg-5"])},
    )
    examples.append(("3. Cautious beginner — safety wedge while slowing on steeper ground", cards.card(r3, [h1, h2])))

    # 4. Beginner on accelerometer-only watch (no gyro)
    r4 = _rep("watch-2", n_turns=14, dur_s=2.6, speed_mps=6.2, slope_deg=10.0, gyro=False, reference="none", mount_id="watch/0")
    examples.append(("4. Beginner on accelerometer-only watch (no gyro)", cards.card(r4, [h1])))

    # 5. Developing intermediate — boot-to-boot lag over 3 comparable runs
    r5 = _rep(
        "int-3",
        n_turns=16,
        dur_s=2.3,
        speed_mps=9.2,
        slope_deg=14.0,
        boot_lag_s=0.17,
        mount_id="int/0",
        levels={"boot_lag_s": Level("present", 0.17, 0.06, ["int-1", "int-2", "int-3"])},
    )
    examples.append(("5. Developing intermediate — boot-to-boot lag across 3 runs", cards.card(r5, [h1, h2])))

    # 6. Developing intermediate — inside ski flat + genuine boot-lag win!
    r6 = _rep(
        "int-5",
        n_turns=18,
        dur_s=2.2,
        speed_mps=9.6,
        slope_deg=14.5,
        boot_lag_s=0.05,
        inside_ski_slope=0.61,
        mount_id="int/0",
        changes={"boot_lag_s": Change("down", -0.115, 0.06, ["int-1", "int-2", "int-3"])},
        levels={"inside_ski_slope": Level("present", 0.61, 0.70, ["int-3", "int-4", "int-5"])},
    )
    examples.append(("6. Developing intermediate — inside ski focus with boot-lag win", cards.card(r6, [h1, h2, h1, h2])))

    # 7. Intermediate (steady run, small changes -> no clear difference)
    r7 = _rep(
        "mid-2",
        n_turns=18,
        dur_s=2.0,
        speed_mps=10.5,
        slope_deg=13.0,
        rhythm_cv=0.13,
        mount_id="mid/0",
        changes={"rhythm_cv": Change("same", 0.01, 0.10, ["mid-1"], "No clear difference")},
    )
    examples.append(("7. Intermediate — steady run, small change (no clear difference)", cards.card(r7, [h1])))

    # 8. Intermediate — uneven rhythm after 3 steady runs
    r8 = _rep(
        "mid-4",
        n_turns=18,
        dur_s=2.1,
        speed_mps=10.2,
        slope_deg=15.0,
        rhythm_cv=0.29,
        mount_id="mid/0",
        changes={"rhythm_cv": Change("up", 0.17, 0.10, ["mid-1", "mid-2", "mid-3"])},
    )
    examples.append(("8. Intermediate — uneven rhythm against own earlier runs", cards.card(r8, [h1, h2, h1])))

    # 9. Strong skier — speed-only jump (+4 m/s, +13 deg edge travel) -> steady, no edge win
    r9 = _rep(
        "adv-3",
        n_turns=22,
        dur_s=1.7,
        speed_mps=15.2,
        slope_deg=19.0,
        edge_travel_deg=56.0,
        rhythm_cv=0.09,
        mount_id="adv/0",
        changes={
            "edge_travel_deg": Change("up", 13.0, 4.0, ["adv-1", "adv-2"]),
            "speed_mps": Change("up", 4.2, 1.0, ["adv-1", "adv-2"]),
            "rhythm_cv": Change("same", -0.01, 0.10, ["adv-1", "adv-2"]),
        },
    )
    examples.append(("9. Strong skier — faster lap with bigger edge travel (no edge praise)", cards.card(r9, [h1, h2])))

    # 10. Strong skier — deliberate braking skids on a steep black pitch (27 deg)
    r10 = _rep(
        "adv-4",
        n_turns=16,
        dur_s=1.9,
        speed_mps=8.5,
        slope_deg=27.0,
        boot_lag_s=0.14,
        mount_id="adv/0",
        levels={"boot_lag_s": Level("present", 0.14, 0.06, ["adv-2", "adv-3", "adv-4"])},
        extra_metrics={"skid_class": Metric("skidded", n=16)},
    )
    examples.append(("10. Strong skier — braking on steep black pitch (stays quiet)", cards.card(r10, [h1, h2, h1])))

    # 11. Any skier — bumpy moguls with too few clean turns (not_enough)
    r11 = _rep("mogul-3", n_turns=10, excluded_turns=7, dur_s=1.6, speed_mps=6.5, slope_deg=22.0, reference="none", mount_id="mogul/0")
    examples.append(("11. Any skier — bumpy moguls, too few clean turns", cards.card(r11, [h1, h2])))

    # 12. Any skier — chairlift sync still in progress (waiting)
    r12 = _rep("lift-6", n_turns=8, received=0.72, notes=["Right boot syncing (72%)."], mount_id="lift/0")
    examples.append(("12. Any skier — chairlift sync still in progress (waiting)", cards.card(r12, [h1, h2])))

    return examples


def test_twelve_example_cards_all_valid():
    examples = build_twelve_example_cards()
    assert len(examples) == 12
    states = {c.state for _, c in examples}
    assert states == {"warmup", "focus", "steady", "not_enough", "waiting"}
    focuses = {c.rule_id for _, c in examples if c.state == "focus"}
    assert focuses == {"wedge", "rhythm", "boot_lag", "inside_ski"}
    for label, c in examples:
        assert words.check_card(c) == [], f"{label}: {words.check_card(c)}"
        assert review_card(to_json(c)) == c


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    for label, c in build_twelve_example_cards():
        print(f"=== {label} ===")
        print(cards.format_card(c))
        print()
