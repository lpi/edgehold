"""Contact sheets of the runs, to be looked at: python tests/scenarios/figures/make.py"""
import pathlib

from edgehold.sim.scenarios import make
from edgehold.sim.scenarios.look import sheet

HERE = pathlib.Path(__file__).parent
if __name__ == "__main__":
    sheet([make("drawn", c, "strong", s, 1) for c, s in (("healthy", 1), ("stem", 1), ("flat_inside", 2), ("wedge", 3), ("uneven_rhythm", 5), ("brake_on_purpose", 5), ("traverse", 1), ("skating", 3), ("descent", 6))], HERE / "drawn.png")
    sheet([make("edited", c, "strong", s, 0) for c, s in (("healthy", 0), ("stem", 0), ("flat_inside", 0), ("uneven_rhythm", 0), ("healthy", 13), ("wedge", 13), ("brake_on_purpose", 13))], HERE / "edited.png")
