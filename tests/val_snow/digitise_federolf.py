"""Read the measured curves out of the vector figures of P. Federolf's thesis (ETH 2005, doi 10.3929/ethz-a-005035869) into data/digitised/federolf2005_*.csv.
The PDF is not in git. Run: uv run --no-project --with pymupdf --with numpy python -I tests/val_snow/digitise_federolf.py THESIS.pdf OUTDIR
Axes are calibrated on the printed frame of each figure, so the reading error is about 0.2 % of an axis; the measurements themselves are far less certain."""
import collections
import pathlib
import sys

import numpy as np
import pymupdf

doc, out = pymupdf.open(sys.argv[1]), pathlib.Path(sys.argv[2])
P = 0.75, 1.47, 1.5


def pts(d):
    """End points of all segments of one path."""
    p = []
    for it in d["items"]:
        if it[0] == "l":
            if not p or abs(p[-1] - np.array(it[1])).max() > 0.01:
                p.append(np.array(it[1]))
            p.append(np.array(it[2]))
        elif it[0] in ("re", "qu"):
            r = it[1] if it[0] == "re" else it[1].rect
            p.append(np.array([(r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2]))
        elif it[0] == "c":
            p += [np.array(it[1]), np.array(it[4])]
    return np.array(p)


def frame(rect, x, y):
    """Map page points to axis values. rect: plot frame on the page; x, y: values at its left/right and bottom/top."""
    x0, y0, x1, y1 = rect
    return lambda p: np.c_[x[0] + (p[:, 0] - x0) / (x1 - x0) * (x[1] - x[0]), y[0] + (y1 - p[:, 1]) / (y1 - y0) * (y[1] - y[0])]


def lines(page, rect, colour, width=None, skip=()):
    """Polylines of one colour inside a frame. Excel cuts curves into pieces of 128 points; pieces that touch are joined."""
    x0, y0, x1, y1 = rect
    res = []
    for d in doc[page - 1].get_drawings():
        c = d["color"]
        if c is None or np.abs(np.array(c) - colour).max() > 0.02 or d["fill"] is not None or (width and abs(d["width"] - width) > 0.08):
            continue
        r = d["rect"]
        if r.x0 < x0 - 2 or r.x1 > x1 + 2 or r.y0 < y0 - 8 or r.y1 > y1 + 2 or any(s[0] <= r.x0 and r.x1 <= s[2] and s[1] <= r.y0 and r.y1 <= s[3] for s in skip):
            continue
        p = pts(d)
        if len(p) < 2:
            continue
        if res and np.abs(res[-1][-1] - p[0]).max() < 0.05:
            res[-1] = np.vstack([res[-1], p[1:]])
        else:
            res.append(p)
    return res


def binned(x, y, step, lo):
    k = np.floor((x - lo) / step).astype(int)
    return [(lo + (i + 0.5) * step, y[k == i].mean(), y[k == i].min(), y[k == i].max()) for i in np.unique(k[k >= 0])]


GREY, MID, BLACK = [(0.75,) * 3], [(0.5,) * 3, (0.59,) * 3], [(0.0,) * 3]  # one shade per run; the figure draws one curve of the middle run a little lighter
rows, log = [], []
# Fig 68: hard snow of a racing piste, force against depth of the edge.
f = (144.0, 519.9, 488.52, 695.52)
m = frame(f, (0, 25), (0, 3500))
for deg, cols in {20: [(0, 0, 0)], 30: [(0.5, 0, 0), (0.6, 0.2, 0)], 40: [(0, 0.5, 0)], 45: [(0.2, 0.4, 1), (0, 0, 1)], 55: [(0.6, 0.8, 1)], 60: [(1, 0.4, 0)]}.items():
    n = 0
    for c in cols:
        for p in lines(99, f, c):
            if len(p) < 60:
                continue  # straight simulation lines have 6 points
            q, n = m(p), n + 1
            rows += [("68", f"{deg}-{n}", deg, *r) for r in binned(q[:, 0], q[:, 1], 0.5, 0.0)]
            log.append(("68", deg, n, len(p), q[-1].round(2).tolist()))
# Fig 40a: hard piste, force against travel d of the plate along its own normal; depth of the edge = d cos(edge).
f = (114.3, 396.42, 278.7, 547.68)
m = frame(f, (0, 100), (0, 3000))
i = collections.Counter()
for c in (GREY, MID, BLACK):
    for p in [p for k in c for p in lines(66, f, k, 0.75)]:
        q = m(p)
        deg = 30 if q[:, 0].max() < 30 else 55
        i[deg] += 1
        rows += [("40", f"{deg}-{i[deg]}", deg, *r) for r in binned(q[:, 0] * np.cos(np.radians(deg)), q[:, 1], 0.5, 0.0)]
        log.append(("40", deg, i[deg], len(p), q[-1].round(2).tolist()))
with open(out / "federolf2005_press.csv", "w") as h:
    h.write("# Federolf 2005 (ETH thesis, doi 10.3929/ethz-a-005035869), figs 40a and 68. Metal plate pushed into real groomed pistes at 30 mm/s ALONG ITS OWN NORMAL.\n"
            "# force_N is measured along that normal, so it is the base force and the side of the plate carries nothing. depth_mm: depth of the edge below the surface, middle of a 0.5 mm bin.\n"
            "# Length of the plate along its edge: not printed; see federolf2005_plate.csv. Read from vector figures. min and max are within the bin.\n"
            "fig,series,edge_deg,depth_mm,force_N,min_N,max_N\n")
    h.writelines(f"{a},{b},{c},{d:.2f},{e:.0f},{g:.0f},{k:.0f}\n" for a, b, c, d, e, g, k in rows)
# Fig 40b: the same six runs as mean pressure. Pressure = force sin(edge) / (length * depth) gives the length of the plate.
fb = (349.32, 395.46, 513.0, 548.22)
mb, L = frame(fb, (0, 30), (0, 1000)), []
ma = frame(f, (0, 100), (0, 3000))
for c in (GREY, MID, BLACK):
    A = {30 if ma(p)[:, 0].max() < 30 else 55: ma(p) for k in c for p in lines(66, f, k, 0.75)}
    B = {30 if mb(p)[:, 0].max() < 20 else 55: mb(p) for k in c for p in lines(66, fb, k, 0.75)}
    for deg in (30, 55):
        a, b, r = A[deg], B[deg], np.radians(deg)
        D = np.arange(6, 0.95 * min(b[:, 0].max(), a[:, 0].max() * np.cos(r)), 0.5)
        mean = lambda x, y: np.array([y[(x > v - 0.6) & (x < v + 0.6)].mean() for v in D])
        F, p = mean(a[:, 0] * np.cos(r), a[:, 1]), mean(b[:, 0], b[:, 1])
        L += [(deg, np.median(F * np.sin(r) / (p * 1e3 * D * 1e-3)))]
with open(out / "federolf2005_plate.csv", "w") as h:
    h.write("# Length of the plate along its edge in m, from fig 40a and 40b of the same runs: length = force sin(edge) / (mean pressure x depth of edge).\nedge_deg,length_m\n")
    h.writelines(f"{a},{b:.4f}\n" for a, b in L)
# Fig 49: line fits p = A D + B of 19 runs on one slope.
fa, fb = (113.22, 532.14, 270.78, 679.68), (352.38, 533.16, 514.5, 678.42)
with open(out / "federolf2005_fits.csv", "w") as h:
    h.write("# Federolf 2005, fig 49: 19 runs on one slope, mean pressure = A x depth + B, fitted above 3 mm. The two graphs do not say which A goes with which B.\n"
            "# Below them tables 4 and 5: typical snows and the indoor hall of Neuss (the run in federolf2005_run.csv).\nwhat,edge_deg,value,unit\n")
    for name, fr, y, u in (("A", fa, (0, 0.05), "MPa/mm"), ("B", fb, (0, 1), "MPa")):
        g = frame(fr, (0, 90), y)
        for d in doc[74].get_drawings():
            r = d["rect"]
            if d["fill"] is not None and max(d["fill"]) < 0.1 and 1 < r.width < 7 and fr[0] - 3 < r.x0 < fr[2] and fr[1] - 3 < r.y0 < fr[3] + 3:
                q = g(np.array([[(r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2]]))[0]
                h.write(f"{name},{q[0]:.0f},{q[1]:.4f},{u}\n")
    for s, a1, a2, b in (("soft", 0.005, 0.002, 0), ("average", 0.025, 0.015, 0.2), ("hard", 0.04, 0.02, 0.4), ("neuss", 0.0066, 0.0005, 0.065)):
        h.write(f"A_{s},<=40,{a1},MPa/mm\nA_{s},>40,{a2},MPa/mm\nB_{s},all,{b},MPa\n")
# The run: figs 12, 13 (position), 24 (edge), 34 (force along the ski normal), 32 (moment about the cross axis).
RED, GREEN, BLUE = (1, 0, 0), (0.2, 0.6, 0.4), (0, 0, 1)


def curve(page, rect, x, y, colour, width, skip=()):
    p = max((np.vstack([frame(rect, x, y)(q) for q in lines(page, rect, colour, width, skip)]),), key=len)
    return p[np.argsort(p[:, 0], kind="stable")]


t = np.arange(0.18, 3.1601, 0.02)
cols = {"t_s": t}
smooth = lambda p, half=0.02: np.array([p[np.abs(p[:, 0] - s) <= half, 1].mean() if (np.abs(p[:, 0] - s) <= half).any() else np.interp(s, p[:, 0], p[:, 1]) for s in t])
for side, c in (("right", RED), ("left", GREEN)):
    leg12, leg13, leg24, leg34, leg32 = (184, 104, 262, 156), (182, 440, 262, 492), (340, 284, 448, 332), (226, 336, 396, 372), (201, 92, 314, 155)
    cols[f"x_{side}_m"] = smooth(curve(41, (136.8, 94.14, 488.64, 240.9), (0, 3.5), (-20, 20), c, 1.47, [leg12]))
    cols[f"y_{side}_m"] = smooth(curve(41, (130.26, 430.08, 488.64, 576.84), (0, 3.5), (-5, 5), c, 1.47, [leg13]))
    cols[f"edge_{side}_deg"] = smooth(curve(47, (134.64, 270.6, 488.64, 416.64), (0, 3.5), (-90, 90), c, 1.47, [leg24]))
    cols[f"fz_{side}_N"] = smooth(curve(57, (140.82, 337.44, 496.8, 525.9), (0, 3.5), (-250, 2250), c, 0.75, [leg34]))
    cols[f"my_{side}_Nm"] = smooth(curve(56, (147.24, 88.92, 451.56, 315.42), (0, 3.5), (-300, 300), c, 1.5, [leg32]))
with open(out / "federolf2005_run.csv", "w") as h:
    h.write("# Federolf 2005, figs 12, 13, 24, 32, 34. Two carved giant slalom turns in the ski hall of Neuss, slope 11.8 deg, skier 88 kg, Stoeckli Spirit Fun 170 cm.\n"
            "# x: down the fall line, y: across, both of the ankle, from video (error 0.18 and 0.08 m). edge: from the shank (error 5 deg), positive in the first turn.\n"
            "# fz: force between boot and ski along the ski's normal, from force plates. my: moment on the ski, positive = load towards the tip.\n"
            "# Ski: 117 / 67 / 99.7 mm wide, 1.55 m between the widest points, sidecut radius 14.5 m; measured centre stiffness 4.7 / 1.15 = 4.1 N/mm. Snow: federolf2005_fits.csv, 'neuss'.\n")
    h.write(",".join(cols) + "\n")
    h.writelines(",".join(f"{v[i]:.3f}" for v in cols.values()) + "\n" for i in range(len(t)))
# Fig 80: surveyed points of both tracks (squares).
f = (126.66, 157.8, 494.64, 337.26)
with open(out / "federolf2005_track.csv", "w") as h:
    h.write("# Federolf 2005, fig 80: points of both ski tracks in the snow, surveyed after the run. Same axes as federolf2005_run.csv.\nski,x_m,y_m\n")
    for d in doc[117].get_drawings():
        r = d["rect"]
        if d["fill"] is None or not 3 < r.width < 9 or not 3 < r.height < 9:
            continue
        side = "right" if d["fill"][0] > 0.9 and d["fill"][1] < 0.1 else "left" if d["fill"][2] > 0.5 and d["fill"][0] < 0.1 else None
        c = np.array([[(r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2]])
        if side and not (327 < c[0, 0] < 486 and 268 < c[0, 1] < 333):
            h.write(f"{side},{frame(f, (-20, 20), (-5, 5))(c)[0, 0]:.3f},{frame(f, (-20, 20), (-5, 5))(c)[0, 1]:.3f}\n")
# Fig 69: edge of a ski pressed on snow with 3000 N, seen from above.
f = (313.2, 381.6, 480.0, 611.1)
with open(out / "federolf2005_shape.csv", "w") as h:
    h.write("# Federolf 2005, fig 69: lower edge of a Stoeckli Laser GS with binding, pressed on a piste with 3000 N along the ski normal. Position in the snow plane\n"
            "# relative to a line from the tail to a point near the shovel. Reading of the experimenter about 3 mm. Snow measured beside it but not printed.\nedge_deg,from_tail_mm,offset_mm\n")
    for d in doc[99].get_drawings():
        r, c = d["rect"], d["fill"]
        if c is None or max(c) < 0.9 or min(c) > 0.5 or not 2 < r.width < 8 or not 2 < r.height < 8 or r.y1 < 435 and r.x0 < 345:
            continue
        q = frame(f, (40, 0), (0, 2000))(np.array([[(r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2]]))[0]
        h.write(f"{39 if c[0] > 0.9 else 53},{q[1]:.0f},{q[0]:.1f}\n")
for l in log:
    print(*l)
print("plate length", L)
