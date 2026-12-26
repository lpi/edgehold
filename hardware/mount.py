# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Parametric boot mount: one base per boot, one insert per kind of sensor.

    uv run hardware/mount.py                                          all standard parts, default boot, into hardware/parts/
    uv run hardware/mount.py --side left --set strap_w=45 cuff_r=62   the base for YOUR left boot, into hardware/my-parts/
    uv run hardware/mount.py --side right --set strap_w=45 cuff_r=60  the base for your right boot. The left one stays as it is
    uv run hardware/mount.py --watch 45 38 12 --name mywatch          an insert for another sensor: length width thickness. No base

NOTHING HERE HAS BEEN PRINTED OR WORN. Default boot sizes are assumptions; measure your boot (docs/build-guide.md).
Beside each base or insert made for you stands a small .json with the sizes it was made with. check.py reads it.

Axes (mm): x across the boot, y up the leg, z out of the rear of the cuff. The cuff is a cylinder about the y axis.
The strap runs through a tunnel between the base plate, which it presses on the cuff, and the bridge, which carries the sensor.
A lip hooks over the top edge of the cuff, so the mount cannot turn about z. Turning about z would read as false edge angle.
"""
import argparse
import json
import math
import os
import re
from dataclasses import asdict, dataclass, fields, replace

import cadquery as cq

HERE = os.path.dirname(os.path.abspath(__file__))
STANDARD, MINE = os.path.join(HERE, "parts"), os.path.join(HERE, "my-parts")     # the second is not in git


@dataclass(frozen=True)
class Boot:
    """Measure the first five on your boot. All defaults are assumptions except strap_w (45 and 50 mm are on sale)."""
    strap_w: float = 50.0       # height of the power strap
    strap_t: float = 3.5        # its thickness
    strap_drop: float = 10.0    # from the top edge of the cuff down to the top edge of the strap
    cuff_wall: float = 5.0      # shell thickness at the top edge
    cuff_r: float = 60.0        # outside radius of the rear of the cuff. If unsure go smaller: two edges touch, no rocking
    lip: bool = True            # False if no lip fits between shell and liner


@dataclass(frozen=True)
class Body:
    """A sensor. Sizes without its strap. bump = raised area on its back (length, width, height)."""
    name: str
    length: float
    width: float
    thick: float
    round: bool = False
    bump: tuple = (0.0, 0.0, 0.0)
    button_gap: float = 0.0     # length of an opening in both side walls


# Sizes from the makers' pages, read 25 Dec 2026. The bump sizes are guesses: measure them.
BAND10 = Body("band10", 46.57, 22.54, 10.95, bump=(20, 16, 1.2))
MOVESENSE = Body("movesense", 36.6, 36.6, 10.6, round=True, bump=(14, 30, 1.2))

AX6 = Body("ax6", 35.3, 24.2, 8.9)     # outline in the datasheet drawing; its table says 32.5 x 23
BODIES = (BAND10, MOVESENSE, AX6)

W = 40.0            # width of base and bridge across the boot
BASE_T = 3.0
BRIDGE_T = 4.5
WALL = 4.0          # above and below the strap
GAP = 1.0           # play around the strap, in height and in thickness
PLATE_T = 6.0       # insert plate
LIP_T = 3.0         # finger behind the shell, and the bar over the edge
LIP_REACH = 10.0
FIT = 0.3           # play per side around a sensor
SHIM_T = 5.0
BOLT_Y = 16.0       # two M3 bolts join insert and bridge
M3_HOLE, M3_HEAD, M3_NUT = 3.4, 6.4, 5.7    # hole, countersunk head, nut across flats incl. play
HL_W, HL_T = 21.0, 2.5                      # channel for a 20 mm hook-and-loop strap

# Hammond 1551WHFL, from its drawing REV 31.08.2023
BOX_L, BOX_W, BOX_H = 60.0, 35.0, 22.0
FL_L, FL_T, FL_SLOT = 80.11, 3.0, 35.0      # flanged lid; slot centres at +-35


def levels(b: Boot):
    """z of: cuff, top of base plate, underside of bridge at the middle, seat for the insert."""
    z1 = b.cuff_r + BASE_T
    z2 = z1 + b.strap_t + GAP
    return b.cuff_r, z1, z2, z2 + BRIDGE_T


def _ring(r, y0, y1):
    return cq.Workplane("XZ", origin=(0, y0, 0)).circle(r).extrude(-(y1 - y0))


def _box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def _hex(af, x, y, z0, z1):
    return cq.Workplane("XY", origin=(x, y, z0)).polygon(6, af / math.cos(math.pi / 6)).extrude(z1 - z0)


def _cyl(d, x, y, z0, z1):
    return cq.Workplane("XY", origin=(x, y, z0)).circle(d / 2).extrude(z1 - z0)


def base(side: str, b: Boot = Boot()):
    """side 'left' has a round ear, 'right' a pointed ear. Print standing on one side face: no supports intended."""
    r0, r1, r2, seat = levels(b)
    hs = b.strap_w / 2 + GAP / 2            # half height of the tunnel
    top = hs + WALL
    edge = max(b.strap_w / 2 + b.strap_drop, top)   # y of the top edge of the cuff

    body = _box(-W / 2, W / 2, -top, top, 0, seat).cut(_ring(r0, -200, 200))
    body = body.cut(_ring(r2, -hs, hs).cut(_ring(r1, -hs, hs)))
    if b.lip or edge > top:                 # base plate goes on up to the edge of the cuff
        neck = _box(-W / 2, W / 2, top, edge + LIP_T + 0.5, 0, seat)
        body = body.union(neck.intersect(_ring(r1, -200, 200).cut(_ring(r0, -200, 200))))
    if b.lip:
        rin = r0 - b.cuff_wall - 0.5        # finger's outer face
        cap = _box(-W / 2, W / 2, edge + 0.5, edge + 0.5 + LIP_T, 0, seat)
        cap = cap.intersect(_ring(r1, -200, 200).cut(_ring(rin - LIP_T, -200, 200)))
        fing = _box(-W / 2, W / 2, edge + 0.5 - LIP_REACH, edge + 0.5 + LIP_T, 0, seat)
        fing = fing.intersect(_ring(rin, -200, 200).cut(_ring(rin - LIP_T, -200, 200)))
        body = body.union(cap).union(fing)
        # rest on the two outer ends only, so a slightly arched edge cannot make it rock
        relief = (cq.Workplane("XY").polyline([(-12, edge + 0.4), (-10.8, edge + 1.6), (10.8, edge + 1.6), (12, edge + 0.4)])
                  .close().extrude(200))
        body = body.cut(relief.intersect(_ring(r0, -200, 200).cut(_ring(rin, -200, 200))))

    # ear for the tether, and the left/right mark you can feel through a glove
    e0, e1, depth = r1 - 0.5, r1 + 4.5, 9.0
    w = cq.Workplane("XY", origin=(0, 0, e0)).moveTo(-W / 2, -top + 1).lineTo(-W / 2, -top)
    w = w.threePointArc((0, -top - depth), (W / 2, -top)) if side == "left" else w.lineTo(0, -top - depth - 2).lineTo(W / 2, -top)
    body = body.union(w.lineTo(W / 2, -top + 1).close().extrude(e1 - e0))
    body = body.cut(_cyl(4.0, 0, -top - 4.0, 0, 200))

    for y in (-BOLT_Y, BOLT_Y):             # captive nuts, open to the tunnel
        body = body.cut(_cyl(M3_HOLE, 0, y, r1 + 0.1, 200)).cut(_hex(M3_NUT, 0, y, r1 + 0.1, r2 + 2.6))
    # letter on the seat's lower corner, cut 0.6 deep; also shows which way is up
    t = cq.Workplane("XY", origin=(-13, 0, seat - 0.6)).text(side[0].upper(), 9, 2, combine=False)
    return body.cut(t)


def _plate(w, l, t=PLATE_T, bolts=True, r=4.0, extra=0.0):
    """extra: more length at the lower end. The bolt holes stay where the base has them."""
    p = _box(-w / 2, w / 2, -l / 2 - extra, l / 2, 0, t).edges("|Z").fillet(r)
    if bolts:                               # heads sink 0.5 mm and the sensor sits on them: they cannot back out
        for y in (-BOLT_Y, BOLT_Y):
            cone = cq.Workplane("XY", origin=(0, y, t - 0.5)).circle(M3_HEAD / 2).workplane(offset=-1.7).circle(M3_HOLE / 2).loft()
            p = p.cut(_cyl(M3_HOLE, 0, y, -1, t + 1)).cut(cone).cut(_cyl(M3_HEAD, 0, y, t - 0.5, t + 1))
    return p


def watch_insert(d: Body, wall=2.4):
    """Open cradle for any small body, held down by a 20 mm hook-and-loop strap that runs under the plate and over the body."""
    pw, pl = d.width + 2 * FIT, d.length + 2 * FIT
    slot_x = pw / 2 + wall + 0.8 + HL_T / 2
    w = 2 * (slot_x + HL_T / 2 + 3.0)
    l = max(pl + 2 * wall, 2 * BOLT_Y + 14)
    h = 0.6 * d.thick
    p = _plate(w, l, r=5.0, extra=11.0)     # room for the tether hole
    if d.round:
        cup = cq.Workplane("XY", origin=(0, 0, PLATE_T)).circle(pw / 2 + wall).circle(pw / 2).extrude(h)
    else:
        cup = (cq.Workplane("XY", origin=(0, 0, PLATE_T)).rect(pw + 2 * wall, pl + 2 * wall).extrude(h).edges("|Z").fillet(3)
               .cut(cq.Workplane("XY", origin=(0, 0, PLATE_T)).rect(pw, pl).extrude(h).edges("|Z").fillet(1.0)))
    # the strap must reach the body: cut the side walls down where it passes
    cup = cup.cut(_box(-w, w, -HL_W / 2, HL_W / 2, PLATE_T + 2.0, PLATE_T + h + 1))
    if d.button_gap:
        cup = cup.cut(_box(-w, w, -d.button_gap / 2, d.button_gap / 2, PLATE_T, PLATE_T + h + 1))
    p = p.union(cup)
    p = p.cut(_box(-w, w, -HL_W / 2, HL_W / 2, -1, HL_T))        # channel under the plate
    for s in (-1, 1):
        p = p.cut(_box(s * slot_x - HL_T / 2, s * slot_x + HL_T / 2, -HL_W / 2, HL_W / 2, -1, PLATE_T + 1))
    if d.bump[2]:
        p = p.cut(_box(-d.bump[1] / 2, d.bump[1] / 2, -d.bump[0] / 2, d.bump[0] / 2, PLATE_T - d.bump[2] - 0.3, PLATE_T + 1))
    return p.cut(_cyl(4.0, 0, -l / 2 - 5.5, -1, PLATE_T + 1))


def recorder_insert(t=PLATE_T, bolts=True, w=None):
    """Seat for the flanged Hammond box, lid side down, fixed with two M3 x 10 pan heads into locking nuts."""
    pw = BOX_W + 2 * FIT
    p = _plate(w or pw + 5, FL_L + 4 + (22 if not bolts else 0), t=t, bolts=bolts, r=8.0)
    for s in (-1, 1):
        x0, x1 = sorted((s * pw / 2, s * (pw / 2 + 2.5)))
        p = p.union(_box(x0, x1, -20, 20, t - 0.5, t + 2.5))
        p = p.cut(_cyl(M3_HOLE, 0, s * FL_SLOT, -1, t + 1)).cut(_hex(M3_NUT, 0, s * FL_SLOT, -1, t - 1.8))
    return p


def ski_plate():
    """Same seat with a flat back and tether holes, to tape on a ski beside the binding. For the first ski day only."""
    p = recorder_insert(t=7.0, bolts=False, w=50.0)
    for s in (-1, 1):
        p = p.cut(_cyl(5.0, 0, s * 46.5, -1, 9))
    return p


def board_shim():
    """Lifts the XIAO 5 mm off the lid so that a USB plug clears the lid's rim. The groove is for the battery wires under the board.
    Stiff on purpose: foam under the sensor would add a spring."""
    p = _box(-9.5, 9.5, -11, 11, 0, SHIM_T).union(_box(-9.5, 9.5, -13, -10.9, 0, SHIM_T + 1.4))    # stop, away from the USB socket
    return p.edges("|Z").fillet(0.6).cut(_box(-5, 5, -20, 20, 1.7, 20))


# ---- things that are not printed, for drawings and collision checks ----

def dummy_body(d: Body):
    if d.round:
        b = cq.Workplane("XY").circle(d.width / 2).extrude(d.thick)
    else:
        b = cq.Workplane("XY").box(d.width, d.length, d.thick, centered=(True, True, False)).edges("|Z").fillet(min(6, d.width / 2 - 1))
    b = b.edges(">Z").fillet(1.5)
    if d.bump[2]:
        b = b.union(_box(-d.bump[1] / 2 + .3, d.bump[1] / 2 - .3, -d.bump[0] / 2 + .3, d.bump[0] / 2 - .3, -d.bump[2], 0.1))
    return b.translate((0, 0, PLATE_T))


def dummy_box(t=PLATE_T):
    lid = cq.Workplane("XY").box(BOX_W, FL_L, FL_T, centered=(True, True, False)).edges("|Z").fillet(16)
    for s in (-1, 1):
        lid = lid.cut(cq.Workplane("XY", origin=(0, s * FL_SLOT, 0)).slot2D(15.58, 3.58).extrude(FL_T))
    body = cq.Workplane("XY", origin=(0, 0, FL_T)).box(BOX_W, BOX_L, BOX_H - FL_T, centered=(True, True, False)).edges("|Z").fillet(3)
    return lid.union(body).translate((0, 0, t))


def dummy_strap(b: Boot):
    """A length of power strap, resting on the base plate."""
    r1 = b.cuff_r + BASE_T
    s = _ring(r1 + b.strap_t, -b.strap_w / 2, b.strap_w / 2).cut(_ring(r1, -99, 99))
    return s.intersect(_box(-38, 38, -99, 99, 20, 99))


def dummy_cuff(b: Boot):
    c = _ring(b.cuff_r, -75, b.strap_w / 2 + b.strap_drop).cut(_ring(b.cuff_r - b.cuff_wall, -99, 99))
    return c.intersect(_box(-99, 99, -99, 99, 8, 99))


def bolts(b: Boot, with_box=False):
    """Two countersunk M3 x 10 with plain nuts; with the box also two pan head M3 x 10 with locking nuts and washers."""
    _, _, r2, seat = levels(b)
    top = seat + PLATE_T - 0.5
    out = None
    for y in (-BOLT_Y, BOLT_Y):
        k = _cyl(2.9, 0, y, top - 10, top).union(cq.Workplane("XY", origin=(0, y, top)).circle(2.8).workplane(offset=-1.6).circle(1.45).loft())
        k = k.union(_hex(5.4, 0, y, r2 + 0.15, r2 + 2.55).cut(_cyl(2.9, 0, y, 0, 200)))
        out = k if out is None else out.union(k)
    if with_box:
        f = seat + PLATE_T + FL_T
        for y in (-FL_SLOT, FL_SLOT):
            k = _cyl(2.9, 0, y, f - 9.5, f + 0.5).union(_cyl(7, 0, y, f, f + 0.5)).union(_cyl(5.5, 0, y, f + 0.5, f + 2.7))
            k = k.union(_hex(5.4, 0, y, f - FL_T - 1.8 - 4.0, f - FL_T - 1.8).cut(_cyl(2.9, 0, y, 0, 200)))
            out = out.union(k)
    return out


def parts(b: Boot = Boot(), bodies=BODIES):
    p = {"base-left": base("left", b), "base-right": base("right", b),
         "insert-recorder": recorder_insert(), "ski-plate": ski_plate(), "board-shim": board_shim()}
    for d in bodies:
        p[f"insert-{d.name}"] = watch_insert(d)
    return p


def print_pose(name, w):
    """Base parts stand on a side face; everything else lies on its back."""
    if name.startswith("base"):
        w = w.rotate((0, 0, 0), (0, 1, 0), 90)
    bb = w.val().BoundingBox()
    return w.translate((-(bb.xmin + bb.xmax) / 2, -(bb.ymin + bb.ymax) / 2, -bb.zmin))


def write(out, name, w, sizes=None):
    """One part as STL and STEP, and the sizes it was made with if they are somebody's own."""
    w = print_pose(name, w)
    cq.exporters.export(w, os.path.join(out, name + ".stl"), tolerance=0.05, angularTolerance=0.15)
    cq.exporters.export(w, os.path.join(out, name + ".step"))
    if sizes:
        with open(os.path.join(out, name + ".json"), "w") as f:
            json.dump(sizes, f, indent=1)
    bb = w.val().BoundingBox()
    print(f"{name:18s} {bb.xlen:5.1f} x {bb.ylen:5.1f} x {bb.zlen:5.1f} mm, {w.val().Volume() / 1000:5.1f} cm3")


def earlier(out, side):
    """Sizes of the base of that side that was made for somebody's boot and lies in this folder, or None."""
    f = os.path.join(out, f"base-{side}.json")
    return json.load(open(f)) if os.path.exists(f) else None


def show(v):
    return ("yes" if v else "no") if isinstance(v, bool) else f"{v:g}"


def boot_sizes(pairs, error):
    """(Boot, names that were given) from NAME=VALUE pairs. A decimal comma is fine."""
    names, given = [f.name for f in fields(Boot)], {}
    for kv in pairs:
        k, eq, v = kv.partition("=")
        if not eq or k not in names:
            error(f"'{kv}' is not one of: " + ", ".join(n + "=..." for n in names))
        if k in given:
            error(f"{k} is given twice")
        if k == "lip":
            if v.lower() not in ("yes", "no"):
                error("lip is yes or no")
            given[k] = v.lower() == "yes"
            continue
        try:
            given[k] = float(v.replace(",", "."))
        except ValueError:
            error(f"'{v}' is not a number of millimetres")
        if not 0 <= given[k] < 1000 or (given[k] == 0 and k != "strap_drop"):
            error(f"{k}={v} cannot be right")
    return replace(Boot(), **given), sorted(given, key=names.index)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--side", choices=("left", "right", "both"), help="which boot the sizes in --set belong to. Only that base is written")
    ap.add_argument("--set", nargs="+", metavar="NAME=VALUE", help="sizes of that boot in mm: " + ", ".join(f.name for f in fields(Boot)))
    ap.add_argument("--watch", nargs=3, type=float, metavar=("LENGTH", "WIDTH", "THICK"), help="writes only an insert for this body")
    ap.add_argument("--bump", nargs=3, type=float, metavar=("LENGTH", "WIDTH", "HEIGHT"), help="raised area on its back")
    ap.add_argument("--buttons", type=float, default=0.0, help="opening in the side walls, mm")
    ap.add_argument("--round", action="store_true")
    ap.add_argument("--name", help="the insert is called insert-NAME")
    ap.add_argument("--out", help="folder; default hardware/parts, or hardware/my-parts for --set and --watch")
    a = ap.parse_args()
    if bool(a.set) != bool(a.side):
        ap.error("--set and --side go together: say which boot the sizes belong to, --side left, right or both")
    if not a.watch and (a.bump or a.buttons or a.round or a.name):
        ap.error("--bump, --buttons, --round and --name need --watch")
    name = a.name or "watch"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or name in ["recorder"] + [d.name for d in BODIES]:
        ap.error(f"--name {name}: letters, digits, - and _ only, and not the name of a standard insert")
    out = a.out or (MINE if a.set or a.watch else STANDARD)
    os.makedirs(out, exist_ok=True)

    if a.set:
        b, given = boot_sizes(a.set, ap.error)
        sides = ("left", "right") if a.side == "both" else (a.side,)
        print(f"Sizes for the {' and the '.join(sides)} boot, mm:")
        for k, v in asdict(b).items():
            print(f"  {k:10s} {show(v):>5s}  {'given by you' if k in given else 'DEFAULT, an assumption'}")
        for side in sides:
            old = earlier(out, side)
            lost = [k for k in old["measured"] if k not in given] if old else []
            if lost:
                ap.error(f"base-{side} there was made with your {', '.join(k + '=' + show(old['boot'][k]) for k in lost)}. Give all your sizes again, "
                         "or they would go back to the default")
        for side in sides:
            old = earlier(out, side)
            for k, v in asdict(b).items():
                if old and old["boot"][k] != v:
                    print(f"  base-{side} there had {k} {show(old['boot'][k])}, now {show(v)}")
        high = GAP / 2 + WALL - b.strap_drop
        if b.lip and high > 0:
            print(f"  CAREFUL: strap_drop is under {GAP / 2 + WALL:g} mm, so the lip reaches the edge of the cuff only if the strap can go {high:.1f} mm lower there.")
        for side in sides:
            write(out, f"base-{side}", base(side, b), dict(side=side, boot=asdict(b), measured=given))
    if a.watch:
        d = Body(name, *a.watch, a.round, tuple(a.bump or (0, 0, 0)), a.buttons)
        write(out, f"insert-{name}", watch_insert(d), dict(body=asdict(d)))
        if not a.set:
            print("Only the insert was written. It fits every base.")
    if not a.set and not a.watch:
        mine = [s for s in ("left", "right") if earlier(out, s)]
        if mine:
            ap.error(f"{out} holds a base made for a measured boot ({', '.join(mine)}). Not replacing it with the default one: use another --out")
        print("Standard parts. Bases for the DEFAULT boot, whose sizes are assumptions: " + ", ".join(f"{k} {show(v)}" for k, v in asdict(Boot()).items()))
        for n, w in parts().items():
            write(out, n, w)
    print("Written to", os.path.relpath(out))


if __name__ == "__main__":
    main()
