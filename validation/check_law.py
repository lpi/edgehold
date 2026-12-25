"""Does the contact law of SPEC.md 4.2 and 4.3 behave? Three brute-force checks of the equations before anyone builds on them. Not a ski simulator, and no
evidence about snow. Run: python validation/check_law.py
1. One metre of ski at a fixed edge angle, free to sink and to move sideways, loaded at a tilt: it must hold below the edge angle and run away above edge + tilt.
2. Closed cycles: the law must not create energy beyond what its elastic part can hold.
3. A bent ski gliding straight: the backward pull of the base must equal the work of compacting the snow it leaves behind."""
import math

import numpy as np
from numba import njit

import law
from law import SNOW, KU, SIDEWALL, W, base, columns, cutting_speed, strength, traction, wall


@njit
def run(a, N, side, T, m, dt, H, S0):
    """Outward y and depth e under a constant load. Returns end state, dissipated energy, smallest face force, largest force jump after 10 ms."""
    ca, sa, KR = math.cos(a), math.sin(a), max(KU, 10 * H)
    dy, y0 = 2e-5, -0.02
    z = np.zeros(int(0.32 / dy))
    e, y, ve, vy, rg = 1e-6, 0.0, 0.0, 0.0, 0.0
    diss = small = jump = 0.0
    old = -1.0
    for i in range(int(T / dt)):
        vc = cutting_speed(vy, ve, a)
        Fb, _ = columns(z, y0, dy, e, y, a, strength(a, vc, S0), H, S0, KR)
        r = y * ca - e * sa  # position along n_w: falling r presses the wall
        Fw, l = wall(e, a, S0, H)
        if r <= rg:
            rg = r
        else:
            Fw = max(0.0, Fw - KR * l * (r - rg))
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


@njit
def cycle(a, H, S0, path, n):
    """Quasi-static closed path through waypoints (e, y). Returns work done on the snow for each lap."""
    ca, sa, KR = math.cos(a), math.sin(a), max(KU, 10 * H)
    dy, y0 = 1e-5, -0.02
    z = np.zeros(int(0.08 / dy))
    out = np.zeros(3)
    rg = 0.0
    e, y = path[0]
    for lap in range(3):
        for k in range(len(path)):
            e1, y1 = path[(k + 1) % len(path)]
            de, dyy = (e1 - e) / n, (y1 - y) / n
            for _ in range(n):
                e += de
                y += dyy
                Fb, _ = columns(z, y0, dy, e, y, a, S0, H, S0, KR)
                r = y * ca - e * sa
                Fw, l = wall(e, a, S0, H)
                if r <= rg:
                    rg = r
                else:
                    Fw = max(0.0, Fw - KR * l * (r - rg))
                out[lap] += (Fb * ca + Fw * sa) * de - (-Fb * sa + Fw * ca) * dyy
            e, y = e1, y1
    return out


def plough(a, H, S0, dip=8e-3, half=0.7, nx=700):
    """Rigid ski, base curved like a rocker (deepest in the middle), gliding straight at constant depth. All strips share the snow columns, front strips first.
    Returns backward force of the base (friction off) and the compaction work per metre of track, computed from the snow it leaves behind."""
    KR, dy = max(KU, 10 * H), 2e-5
    z = np.zeros(int(0.08 / dy))
    x = np.linspace(half, -half, nx)
    drag = 0.0
    for xi in x:
        e = dip * (1 - (xi / half) ** 2)
        F, _ = columns(z, -0.005, dy, e, 0.0, a, S0, H, S0, KR)
        slope = 2 * dip * xi / half**2  # the base rises towards the tip
        drag += F * math.cos(a) * slope * (x[0] - x[1])  # n_b has the part -slope cos(a) along the ski
    return drag, sum(law.I0(d, H, S0) for d in z) * dy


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
                p, q = (run(a, 700.0, s, T, 3.0, 1e-6, H, S0) for T in (0.25, 0.5))
                o.append(f"{d:+d}: {p[1]*1e3:.1f} > {q[1]*1e3:.1f} mm")
                small = q[4]
                assert small >= 0
            print(f"  {name:12s} {deg} deg, tilt {math.degrees(law.tilt(a)):.1f} | " + " | ".join(o) + f" | depth {q[0]*1e3:.1f} mm")
    print("2. press, slide down the face, lift, return above and repeat: work per lap, J/m")
    for name in SNOW:
        H, S0 = SNOW[name]
        for deg in (20, 45, 65):
            a = math.radians(deg)
            t = 1 / math.tan(a)
            for tag, path in (("slide down", [(5e-3, 0.0), (15e-3, -10e-3 * t), (-1e-3, -10e-3 * t), (-1e-3, 0.0)]), ("press, lift", [(8e-3, 0.0), (-1e-3, 0.0)])):
                w = cycle(a, H, S0, np.array(path), 20000)
                print(f"  {name:12s} {deg} deg {tag:12s}", np.round(w, 4), f"created / first lap {max(0, -w[1:].min()) / w[0]:.2%}")
    H = 90e9
    print("   hard snow H = 90 N/mm3, flat, press and lift:", np.round(cycle(1e-3, H, 0.4e6, np.array([(4e-6, 0.0), (-1e-6, 0.0)]), 4000), 7))
    print("3. rocker-shaped ski gliding straight: backward pull of the base, against compaction work left in the snow, N")
    for name in SNOW:
        H, S0 = SNOW[name]
        print(f"  {name:12s}", " | ".join("%d deg: %.1f / %.1f" % (d, *plough(math.radians(d), H, S0)) for d in (10, 30, 45, 60)))
