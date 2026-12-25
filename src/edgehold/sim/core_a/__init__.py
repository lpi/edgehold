"""Core A: one flexible ski on groomed snow, solved implicitly. SPEC.md sections 4.2 to 4.5; notes and results in docs/streams/b1-core-a.md."""
from ..api import Ski, Snow, Terrain
from .core import CoreA
from .steady import steady_carve, steady_skid
from .strips import strip, strip_path


def make(ski=Ski(), snow=Snow(), terrain=Terrain(), nodes=41, **options):
    return CoreA(ski, snow, terrain, nodes, **options)
