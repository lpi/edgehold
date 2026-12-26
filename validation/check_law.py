"""Does the contact law of SPEC.md 4.2 and 4.3 behave? Brute-force checks of the equations before anyone builds on them. Not a ski simulator, and no
evidence about snow. Run: python validation/check_law.py        (about 25 minutes, most of it part 1)
1. One metre of ski at a fixed edge angle, free to sink and to move sideways, loaded at a tilt: it must hold below the edge angle and run away above edge + tilt.
2. Closed cycles: the law must not create energy beyond what its elastic part can hold.
3. The energy book of the law itself: with friction off, the work done on the snow must be the strength min(H z, S0) times the cross-section that the base and the side of the
   ski have newly swept, whatever the path. The swept area is counted by a separate program (`swept`), cell by cell.
4. A stiff ski with sidecut gliding straight on its edge, deepest behind the boot: a place in the snow meets a wide shallow shovel, a narrow middle and a wide, deeper tail."""
import math

import numpy as np
from numba import njit

import law
from law import SNOW, KU, SIDEWALL, W, Place, cutting_speed, press, strength, sweep, traction


@njit
def run(a, N, side, T, m, dt, H, S0):
    """Outward y and depth e under a constant load. Returns end state, dissipated energy, smallest face force, largest force jump after 10 ms."""
    ca, sa, KR = math.cos(a), math.sin(a), max(KU, 10 * H)
    dy, y0 = 2e-5, -0.02
    z, yw = np.zeros(int(0.32 / dy)), np.full((2, int(0.1 / dy)), np.inf)
    e, y, ve, vy = 1e-6, 0.0, 0.0, 0.0
    diss = small = jump = 0.0
    old = -1.0
    A = law._corners(1, a, e, y, W)
    A = np.array(A)
    for i in range(int(T / dt)):
        vc = cutting_speed(vy, ve, a)
        B = np.array(law._corners(1, a, e, y, W))
        sweep(z, yw, y0, dy, dy, A, B, SIDEWALL)
        A = B
        Fb, Fw, _, _ = press(z, yw, y0, dy, dy, 1, a, e, y, strength(a, vc, S0), H, S0, KR, W, SIDEWALL)
        vt = vy * ca - ve * sa
        Tt = traction(Fb, a, vt, vc)
        up, out = Fb * ca + Fw * sa - Tt * sa, -Fb * sa + Fw * ca - Tt * ca
        if i * dt > 0.01:
            jump = max(jump, abs(Fb - old))
        old = Fb
        small = min(small, Fb, Fw)
        ve += dt * (N - up) / m
        vy += dt * (side + out) / m
        e += dt * ve
        y += dt * vy
        diss += dt * (up * ve - out * vy)
        if y > 0.2:
            break
    return e, y, vy, diss, small, jump


def cycle(a, snow, path, n, laps=3):
    """Quasi-static closed path through waypoints (depth, y). Returns work done on the snow for each lap."""
    P, out = Place(snow, 1e-5, reach=0.08), []
    P.go(a, *path[0])
    for lap in range(laps):
        w = P.work
        for p, q in zip(path, path[1:] + path[:1]):
            for f in np.arange(1, n + 1) / n:
                P.go(a, p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f)
        out.append(P.work - w)
    return out


@njit
def _triangle(cells, h, y0, a, b, c):
    """Mark the cells whose middle lies in a triangle; points are (position, depth)."""
    for i in range(max(0, int((min(a[0], b[0], c[0]) - y0) / h)), min(cells.shape[0], int((max(a[0], b[0], c[0]) - y0) / h) + 1)):
        for j in range(max(0, int(min(a[1], b[1], c[1]) / h)), min(cells.shape[1], int(max(a[1], b[1], c[1]) / h) + 1)):
            u, v = y0 + (i + 0.5) * h, (j + 0.5) * h
            p = (b[0] - a[0]) * (v - a[1]) - (b[1] - a[1]) * (u - a[0])
            q = (c[0] - b[0]) * (v - b[1]) - (c[1] - b[1]) * (u - b[0])
            r = (a[0] - c[0]) * (v - c[1]) - (a[1] - c[1]) * (u - c[0])
            if (p >= 0 and q >= 0 and r >= 0) or (p <= 0 and q <= 0 and r <= 0):
                cells[i, j] = True


def swept(path, H, S0, start=0, h=4e-5, reach=0.1, side=SIDEWALL):
    """Work of removing what the base and the inside wall sweep after step `start`, J per metre. path: rows of (edge rad, depth, y, width). Only for paths on one edge,
    and only while the side of the ski sticks out of the snow: the law says nothing about snow lifted by the top of the ski, and this count would include it."""
    cells, before = np.zeros((int(2 * reach / h), int(0.02 / h)), bool), 0.0
    p0 = np.minimum(H * (np.arange(cells.shape[1]) + 0.5) * h, S0) * h * h
    total, last = lambda: float(cells.sum(0) @ p0), None
    for k, (d, e, y, w) in enumerate(path):
        s, a = (1 if d >= 0 else -1), abs(d)
        edge, far = np.array([y, e]), np.array([y + s * w * math.cos(a), e - w * math.sin(a)])
        top = np.array([y - s * side * math.sin(a), e - side * math.cos(a)])
        if last:
            for p, q, r in ((last[0], edge, far), (last[0], last[1], far), (last[0], edge, top), (last[0], last[2], top)):
                _triangle(cells, h, -reach, p, q, r)
        last = edge, far, top
        before = total() if k == start else before
    return total() - before


def line(points, n):
    """Straight moves through (edge deg, depth, y) in n steps each, as rows for `swept`."""
    p = np.array([(math.radians(d), e, y, W) for d, e, y in points])
    return np.vstack([p[:1]] + [a + (b - a) * np.arange(1, n + 1)[:, None] / n for a, b in zip(p, p[1:])])


def gliding(deg, depth=6e-3, sidecut=15.0, n=600):
    """What one place in the snow sees of a stiff ski gliding straight, tip to tail: deepest 0.2 m behind the boot."""
    x = np.linspace(0.75, -0.75, n)
    b = W / 2 + x * x / 2 / sidecut
    a = math.radians(deg)
    return np.stack([np.full(n, a), depth * (1 - ((x + 0.2) / 0.95) ** 2), -b * math.cos(a), 2 * b], 1)


def book(snow, rows, start=0, dy=1e-5, **faults):
    """Work done by the law along a path (friction off) after step `start`, J per metre."""
    P, w = Place(snow, dy, **faults), 0.0
    for k, (d, e, y, width) in enumerate(rows):
        P.go(d, e, y, width)
        w = P.work if k == start else w
    return P.work - w, P


mm = 1e-3
BOOKS = {
    "straight down, 45 deg": [(45, -1 * mm, 0), (45, 8 * mm, 0)],
    "retreat inward and up": [(45, -1 * mm, 0), (45, 8 * mm, 0), (45, -1 * mm, -24 * mm)],
    "sink while sliding out": [(30, -1 * mm, 0), (30, 8 * mm, 40 * mm)],
    "sink inward along the base": [(20, -1 * mm, 0), (20, 6 * mm, -19.2 * mm)],
    "shallow mark, deeper tail": [(15, -0.5 * mm, -10 * mm), (15, 1 * mm, -10 * mm), (15, 4 * mm, 0), (15, 4.5 * mm, -5 * mm), (15, 4 * mm, -14 * mm)],
    "roll up, roll down, in place": [(15, -1 * mm, 0), (15, 5 * mm, 0), (50, 5 * mm, 0), (25, 5 * mm, 0), (50, 5 * mm, 0)],
}

if __name__ == "__main__":
    print("1. 700 N/m down with a side load at (edge + d): moved outward by 0.25 s > by 0.5 s")
    for name in ("recreational", "race"):
        H, S0 = SNOW[name]
        for deg in (20, 45, 65):
            a, o = math.radians(deg), []
            for d in (-deg, -10, -2, 2, 5, 8, 11):
                if deg + d > 78:
                    continue
                s = 700 * math.tan(math.radians(deg + d))
                p, q = (run(a, 700.0, s, T, 3.0, 4e-6, H, S0) for T in (0.25, 0.5))
                o.append(f"{d:+d}: {p[1]*1e3:.1f} > {q[1]*1e3:.1f} mm")
                small = q[4]
                assert small >= 0
            print(f"  {name:12s} {deg} deg, tilt {math.degrees(law.tilt(a)):.1f} | " + " | ".join(o) + f" | depth {q[0]*1e3:.1f} mm")
    print("2. press, slide down the face, lift, return above and repeat: work per lap, J/m")
    for name in SNOW:
        for deg in (20, 45, 65):
            a = math.radians(deg)
            t = 1 / math.tan(a)
            for tag, path in (("slide down", [(5e-3, 0.0), (15e-3, -10e-3 * t), (-1e-3, -10e-3 * t), (-1e-3, 0.0)]), ("press, lift", [(8e-3, 0.0), (-1e-3, 0.0)])):
                w = cycle(a, name, path, 1000)
                print(f"  {name:12s} {deg} deg {tag:12s}", np.round(w, 4), f"created / first lap {max(0, -min(w[1:])) / max(w[0], 1e-9):.2%}")
    print("3. work on the snow against strength x newly swept area, J/m; in brackets with the snow marked only at the ends of steps of 1 to 4 mm, and with one wall point for all depths")
    for name in ("recreational", "race"):
        for tag, pts in BOOKS.items():
            p, c = line(pts, 1000), line(pts, 10)
            print(f"  {name:12s} {tag:29s} {book(name, p)[0]:7.3f} / {swept(p, *SNOW[name]):7.3f}   ({book(name, c, path=False)[0]:7.3f}, {book(name, p, by_depth=False)[0]:7.3f})")
    print("4. straight glide on edge: backward pull of the ski / work left in the snow, N; in brackets the pull with one wall point for all depths (SPEC 2.2)")
    for name in SNOW:
        print(f"  {name:12s}", " | ".join("%d deg: %.1f / %.1f (%.1f)" % (d, book(name, gliding(d))[0], swept(gliding(d), *SNOW[name]), book(name, gliding(d), by_depth=False)[0]) for d in (5, 10, 23, 45, 60)))
