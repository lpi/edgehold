"""r1.landing with both cores and both starts. Core A's rung starts the 45 deg landing with the sole at 29.1 mm, but the wide ends of the ski touch the snow at 41.9 mm: they begin
12.8 mm below the surface. Here each core runs from its own rung's start and from first touch. Verification, no limit; the scored rows stay as they are.

    python validation/probe_landing.py [a] [b]"""
import math
import sys

from edgehold.sim.api import SNOWS, Ski, Terrain, make_core
from edgehold.sim.guided import guided
from edgehold.validate.rungs import r1_core_a, r1_core_b

ski, flat, T = Ski(), Terrain(), 0.12
depth = dict(a=r1_core_a.track_depth, b=lambda c: r1_core_b._track_depth(c, ski))
for name in sys.argv[1:] or ("a", "b"):
    for deg, rate in ((45, 832), (0, 1664)):
        e = math.radians(deg)
        for start, h0 in (("core A's start", math.sin(e) * ski.waist / 2 + 0.0065 * math.cos(e) + 0.0005), ("first touch", r1_core_b._exact_touch_h(ski, e) + 1e-4)):
            z = []
            for r in (rate, 4 * rate, 40 * rate):
                c = make_core(name, ski, SNOWS["recreational"], flat)
                guided(c, flat, e, lambda t: 0.0, T, 1 / r, 3.0 - ski.mass, h0, sink=0.3, speed=0.0)
                z.append(depth[name](c))
            print(f"core {name}, {deg:2d} deg, {start:14s} sole starts at {h0*1e3:.1f} mm: track {z[0]*1e3:.4f} mm at {rate} steps/s ({z[0]/z[2]-1:+.2%}), "
                  f"{z[1]*1e3:.4f} at {4*rate} ({z[1]/z[2]-1:+.2%}), {z[2]*1e3:.4f} at {40*rate}", flush=True)
