"""What each case changes, and by how much. SPEC.md table 4.7 plus a few cases that must NOT trigger advice. Shared by all sources, so that a fault means the same everywhere.

strength runs from 0 (weak) to 1 (strong). A fault changes one named number and nothing else; its healthy partner has the same skier, speed, path plan and random draws."""
from __future__ import annotations

D = 3.141592653589793 / 180

# case: (named number, weak, strong, unit, is it a fault?, conditions of the run and of its healthy partner)
CASES = {
    "healthy": (None, 0, 0, "", False, "normal"),
    "stem": ("lag", 0.05, 0.40, "s", True, "normal"),
    "stem_one_side": ("lag", 0.05, 0.40, "s", True, "normal"),
    "stem_push": ("push", 8 * D, 28 * D, "rad", True, "normal"),
    "wedge": ("toe", 10 * D, 45 * D, "rad", True, "gentle"),
    "flat_inside": ("inside", 0.80, 0.55, "ratio", True, "normal"),
    "late_load": ("late_load", 0.10, 0.20, "s", True, "normal"),
    "skidded_entry": ("pivot", 8 * D, 30 * D, "rad", True, "normal"),
    "uneven_rhythm": ("cvT", 0.15, 0.25, "ratio", True, "normal"),
    "speed_only": ("speed_factor", 1.10, 1.40, "ratio", False, "normal"),
    "brake_on_purpose": ("attack", 15 * D, 45 * D, "rad", False, "normal"),
    "safety_wedge": ("toe", 15 * D, 45 * D, "rad", False, "steep_slowing"),
    "asymmetry": ("asym", 4 * D, 12 * D, "rad", False, "normal"),
}
# The tail of the ski washes out in the second half of the turn: the ski swings round a point WASH_PIVOT m ahead of the boot. The number is the peak swing
# (#427). HOW EACH CAUSE LOOKS IS DECIDED HERE, not found: these runs test whether a wash-out is seen, not which causes look alike. "edge": both skis too flat all through the
# turn; "early": edge let go before the swing; "late": edges changed late, swing at the very end; "load": outside ski swings, inside ski hardly (load forward or inside),
# edges as before; "ice": short swings anywhere in some turns.
WASHOUT = {"washout_edge": "edge", "washout_early": "early", "washout_late": "late", "washout_load": "load", "washout_ice": "ice"}
WASH_PIVOT = 0.5
CASES.update({k: ("wash", 4 * D, 20 * D, "rad", True, "steep") for k in WASHOUT})

# stem: whichever leg becomes the inside leg changes edge late, in every turn. stem_one_side: the same, but only in turns to one side. A fixed leg that is late at
# every switch is not offered, because it looks exactly like a clock error between the two sensors (b1-metrics, #319).
# stem_push: around each switch the new outside ski is pushed open (tail out) by this angle and tipped onto its inside edge, while the other ski does what it did. Not in SPEC 4.7.
# Added because the one open recording of a real stem christie (skipose, one skier on a carpet slope) looks like this and not like one tilt trace running late.
# asymmetry: right turns are edged this much more than left turns, on both skis.

# Runs without linked turns: a turn finder must stay quiet here. strength has no meaning.
QUIET = ("glide", "traverse", "stand", "chairlift", "surface_lift", "skating", "fall")
MIXED = ("descent",)  # flat reference, turns, traverse, a pause, more turns, a stop: everything in one recording
STRENGTHS = {"weak": 0.0, "medium": 0.5, "strong": 1.0}
# steep = the same skier and the same run as "normal" on a slope 6 to 10 deg steeper, and nothing else. gentle and steep_slowing are other skiers.
CONDITIONS = ("normal", "gentle", "steep_slowing", "steep")


def amount(case, strength):
    """The value the case gives to its named number."""
    _, lo, hi, *_ = CASES[case]
    return lo + (hi - lo) * strength


def strength_of(x):
    s = float(STRENGTHS.get(x, x)) if isinstance(x, str) else float(x)
    if not 0 <= s <= 1:
        raise ValueError(f"strength {x!r}: use weak, medium, strong or a number from 0 to 1")
    return s


def is_fault(case):
    return case in CASES and CASES[case][4]


def fault_name(case):
    """What the turns are labelled with. The five causes of a wash-out share one name; the cause is kept beside it."""
    return "washout" if case in WASHOUT else case


def push_out(phase, sides, boot, size, env):
    """stem_push: how far this ski is open, a Jet: rises from 0.3 turns before the switch into a turn in which it is the outside ski, gone 0.45 turns after it."""
    from math import pi

    from .jets import bump
    w = env * 0.0
    for i, s in enumerate(sides):
        if (s > 0) == (boot == 0):
            w = w + bump(phase, (i - .30) * pi, .75 * pi)
    return w * env * size


PUSH_EDGE = 0.45  # degrees of edge that come with each degree of opening
