"""Labelled runs from three unrelated sources. See docs/streams/b1-scenarios.md.

    from edgehold.sim import scenarios
    m = scenarios.make("drawn", "stem", "strong", seed=3, run=0)       a Motion with labelled turns
    for e in scenarios.select(role="tune", case="wedge"): m = scenarios.load(e)
"""
from .cases import CASES, CONDITIONS, MIXED, QUIET, STRENGTHS, strength_of  # noqa: F401
from .library import ROOT, build, load, make, manifest, merge, select  # noqa: F401


def main(argv=()):
    from .cli import main as run
    return run(argv)
