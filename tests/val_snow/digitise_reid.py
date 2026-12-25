"""Find the measured points of Reid et al. 2020 (Frontiers, doi 10.3389/fspor.2020.00025, CC BY), fig 6: turn radius of the outside ski against edge angle, attack below 5 deg.
The figure is a picture of open circles, so they are found by matching a ring. Input: that picture as PNG (second image of page 8 of the PDF).
python tests/val_snow/digitise_reid.py FIG6.png OUT.csv [CHECK.png]"""
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.ndimage import maximum_filter
from scipy.signal import fftconvolve

d = 1 - plt.imread(sys.argv[1])[..., :3].mean(-1)
PANEL = {"10": (118, 916, 17, 648.5), "13": (120, 924, 703, 1339)}  # frame: x of 0 and 90 deg, y of 160 and 0 m
g = np.mgrid[-11:12, -11:12]
r = np.hypot(*g)
ring = np.exp(-(((r - 7.3) / 1.2) ** 2))
t = ring / ring.sum() - (r < 4) / (r < 4).sum() * 0.6 - ((r > 10) & (r < 11.5)) / ((r > 10) & (r < 11.5)).sum() * 0.1
m = fftconvolve(np.minimum(d, 0.5), t[::-1, ::-1], mode="same")
peak = (m == maximum_filter(m, 5)) & (m > 0.18)
rows = []
for name, (x0, x1, y0, y1) in PANEL.items():
    for y, x in np.argwhere(peak):
        if x0 - 3 < x < x0 + 50 / 90 * (x1 - x0) and y0 - 3 < y < y1 + 3:  # above 50 deg the rings lie on top of each other
            rows.append((name, (x - x0) / (x1 - x0) * 90, (y1 - y) / (y1 - y0) * 160, x, y))
with open(sys.argv[2], "w") as f:
    f.write("# Reid et al. 2020, doi 10.3389/fspor.2020.00025 (CC BY 4.0), fig 6. Outside ski in slalom, 12 trials per course, ski with 14 m sidecut, only moments with attack below 5 deg.\n"
            "# Found by matching rings in the picture: 185 and 298 points are plotted; above 50 deg they lie on top of each other and are left out here, below a few may be missed. Reading error 0.5 deg and 0.5 m. No loads and no speeds are given.\n"
            "course_m,edge_deg,radius_m\n")
    f.writelines(f"{a},{b:.1f},{c:.1f}\n" for a, b, c, *_ in sorted(rows))
print({n: sum(q[0] == n for q in rows) for n in PANEL})
for lo in range(0, 50, 10):
    print(lo, [(int(sum(k)), round(float(np.median(v)), 1)) if len(v := [q[2] for q in rows if q[0] == n and lo <= q[1] < lo + 10]) and (k := [1] * len(v)) else None for n in PANEL])
if len(sys.argv) > 3:
    fig = plt.figure(figsize=(9, 13))
    plt.imshow(1 - d, cmap="gray")
    plt.plot([q[3] for q in rows], [q[4] for q in rows], "r+", ms=5)
    plt.savefig(sys.argv[3], dpi=90, bbox_inches="tight")
