# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["cadquery==2.8.0", "trimesh==5.2.6", "scipy", "numpy", "rtree"]
# ///
"""Geometry checks for the printed parts: uv run hardware/check.py      (about 2 minutes)

For every part and several boots and watches: one closed valid solid; STL watertight with the same volume as the solid;
thinnest wall; no two parts in the same space; bolts line up; the mount is held against turning. It also breaks the design
on purpose and expects to be told. This is geometry only: it says nothing about strength, cold, fit on a real boot or printing.
"""
import os
import sys
import tempfile

import cadquery as cq
import numpy as np
import trimesh

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mount as m

MIN_WALL = 1.6      # mm, four lines of a 0.4 mm nozzle
TOUCH = 0.5         # mm3 of overlap that counts as touching, not colliding
bad = []


def say(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        bad.append(what)


def overlap(a, b):
    return a.val().intersect(b.val()).Volume() if a.val().BoundingBox() else 0.0


def to_mesh(w):
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "p.stl")
        cq.exporters.export(w, f, tolerance=0.05, angularTolerance=0.15)
        return trimesh.load(f)


def thinnest(mesh, n=6000, seed=1):
    """1st percentile and minimum of material thickness along the inward normal, away from sharp edges."""
    pts, face = trimesh.sample.sample_surface(mesh, n, seed=seed)
    d = -mesh.face_normals[face]
    o = pts + d * 1e-3
    loc, ray, tri = mesh.ray.intersects_location(o, d, multiple_hits=True)
    t = np.full(n, np.inf)
    # count only walls whose far side faces away (parallel within 30 deg); wedges at edges are not walls
    far = (mesh.face_normals[tri] * d[ray]).sum(1) > np.cos(np.radians(30))
    dist = np.linalg.norm(loc - o[ray], axis=1)
    first = np.full(n, np.inf)
    np.minimum.at(first, ray, dist)
    keep = far & (dist <= first[ray] + 1e-6)
    np.minimum.at(t, ray[keep], dist[keep])
    t = t[np.isfinite(t)]
    return float(np.percentile(t, 1)), float(t.min())


def check_part(name, w):
    s = w.solids().vals()
    say(len(s) == 1 and w.val().isValid(), f"{name}: one valid solid ({len(s)})")
    me = to_mesh(w)
    v = w.val().Volume()
    say(me.is_watertight and me.is_winding_consistent and abs(me.volume / v - 1) < 0.01,
        f"{name}: STL closed, volume {me.volume / 1000:.2f} cm3 against {v / 1000:.2f}")
    p1, lo = thinnest(me)
    say(p1 >= MIN_WALL - 1e-3, f"{name}: 1 % of walls thinner than {p1:.2f} mm, thinnest {lo:.2f} (limit {MIN_WALL} on the 1 %)")


def assembly(b, insert, device, with_box=False, side="left"):
    seat = m.levels(b)[3]
    up = lambda w: w.translate((0, 0, seat))
    a = {"base": m.base(side, b), "insert": up(insert), "device": up(device), "bolts": m.bolts(b, with_box),
         "power strap": m.dummy_strap(b), "cuff": m.dummy_cuff(b)}
    return a


def clashes(a):
    k = list(a)
    return [(x, y, round(v, 1)) for i, x in enumerate(k) for y in k[i + 1:] if (v := overlap(a[x], a[y])) > TOUCH]


def turn_play(b, lift):
    """Degrees the lip can turn on the edge of the cuff when the mount sits `lift` mm too high. Found by turning the real shapes.
    Only the bar over the edge is used, because the curved seat resists turning as well and would hide a missing lip."""
    edge = b.strap_w / 2 + b.strap_drop
    if not b.lip:
        return 90.0
    bar = m.base("left", b).intersect(m._box(-50, 50, edge, edge + 20, 0, 200)).translate((0, lift - 0.5, 0))    # drawn 0.5 mm high
    for deg in np.arange(0.1, 20, 0.1):
        if overlap(bar.rotate((0, edge, 0), (0, edge, 1), float(deg)), m.dummy_cuff(b)) > TOUCH:
            return float(deg)
    return 90.0


BOOTS = {"default": m.Boot(), "45 mm strap, thick shell": m.Boot(strap_w=45, cuff_wall=6.5, cuff_r=70, strap_drop=20),
         "small boot, thin strap": m.Boot(strap_w=40, strap_t=2.0, strap_drop=0, cuff_r=48, cuff_wall=4),
         "no lip": m.Boot(lip=False)}
BODIES = [*m.BODIES, m.Body("square45", 45, 38, 12, bump=(18, 18, 1.0), button_gap=16),
          m.Body("small", 35, 18, 9)]


def main():
    for name, w in m.parts().items():
        check_part(name, w)
    for n, b in BOOTS.items():
        if n != "default":
            check_part(f"base-right [{n}]", m.base("right", b))
        c = clashes(assembly(b, m.recorder_insert(), m.dummy_box(), True, "right"))
        say(not c, f"recorder on boot '{n}': nothing collides {c or ''}")
    for d in BODIES:
        if d.name not in ("band10", "movesense", "ax6"):
            check_part(f"insert-{d.name}", m.watch_insert(d))
        c = clashes(assembly(m.Boot(), m.watch_insert(d), m.dummy_body(d)))
        say(not c, f"{d.name}: nothing collides {c or ''}")
    down, up = turn_play(m.Boot(), 0.0), turn_play(m.Boot(), 0.5)
    say(down <= 0.6 and up <= 2.0, f"turning on the cuff: {down:.1f} deg of play when pushed down, {up:.1f} deg if left 0.5 mm high")

    # inside of the recorder box, from the Hammond drawing: floor 54.9 x 29.9, corner bosses leave 43.9 x 18.9, height 17.3, posts 4 high
    cell, xiao, shim, lid = (36, 19.6, 5.2), (21, 17.8, 4.5), m.SHIM_T, 0.4     # Adafruit 2750; board height is an estimate
    need = cell[2] + 1.0 + xiao[2] + shim + lid
    say(cell[0] <= 43.88 and cell[1] <= 29.92 and need <= 17.3, f"box: cell, foam, board and shim need {need:.1f} of 17.3 mm height")
    say(xiao[0] <= 41 and xiao[1] <= 29, "box: XIAO fits the lid's inner face, 41 x 29 mm between the bosses")
    usb = 2.5 + 0.4 + m.SHIM_T + 1.0 + 1.6        # lid, thin tapes, shim, board, half the socket: centre of the plug above the lid's outside
    say(usb - 3.5 > 6.0, f"box: USB plug (7 mm thick) clears the lid's 6 mm rim by {usb - 3.5 - 6.0:.1f} mm")
    print(f"note  box: with its four 4 mm posts left in, {need + 4:.1f} mm would be needed, so the posts must be cut off")

    print("\nBroken on purpose; each must be caught:")
    b, d = m.Boot(), m.BAND10
    from dataclasses import replace
    fat = replace(d, width=d.width + 1.5)
    say(bool(clashes(assembly(b, m.watch_insert(d), m.dummy_body(fat)))), "watch 1.5 mm too wide is noticed")
    say(bool(clashes(assembly(b, m.watch_insert(d).translate((0, 7, 0)), m.dummy_body(d).translate((0, 7, 0))))), "bolt holes 7 mm off are noticed")
    a = assembly(b, m.watch_insert(d), m.dummy_body(d))
    a["power strap"] = m.dummy_strap(replace(b, strap_w=54))
    say(turn_play(replace(b, lip=False), 0) > 10, "a missing lip is noticed")
    say(bool(clashes(a)), "strap 4 mm too tall for the tunnel is noticed")
    say(thinnest(to_mesh(cq.Workplane("XY").box(20, 20, 1.0)))[0] < MIN_WALL, "a 1 mm wall is noticed")
    hole = to_mesh(m.board_shim())
    hole.update_faces(np.arange(len(hole.faces)) != 3)
    say(not hole.is_watertight, "a missing triangle is noticed")
    print(f"\n{'ALL CHECKS PASS' if not bad else str(len(bad)) + ' FAILED'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
