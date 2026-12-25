"""What a run really was, measured from its own path and never from what was asked for."""
import numpy as np

from ...frames import edge_angle

CARVE_SLIP, CARVE_RATIO = 2.0, (0.60, 1.15)  # SPEC.md 4.7: both must hold before a turn may be called a carve


def switches(o, ctl):
    """[(t0, t1, dir, partial)]. A turn starts when both skis together tip over to its edge: the last zero of their mean edge before it passes 5 deg on the new
    side. The moment the skier decides (ctl.turns) is 0.3 to 1 s earlier and shows in nothing that moves."""
    t, n, dt = o["t"], o["n"], o["dt"]
    q = o["q"][:, 1:]
    e = np.degrees(edge_angle(q, np.broadcast_to(n, q.shape[:-1] + (3,)))).mean(1)
    k = max(1, round(0.05 / dt))
    e = np.convolve(np.pad(e, (k // 2, k - 1 - k // 2), "edge"), np.ones(k) / k, "valid")
    found = []
    for j, turn in enumerate(ctl.turns):
        s = -1 if turn["dir"] == "left" else 1  # a left turn rides the left edges, which is a negative angle
        i0, i1 = np.searchsorted(t, turn["t0"]), len(t) if turn["t1"] is None else min(len(t), np.searchsorted(t, turn["t1"]) + round(0.3 / dt))
        on = np.flatnonzero(s * e[i0:i1] > 5)
        if len(on):
            back = np.flatnonzero(s * e[: i0 + on[0]] <= 0)
            found.append((float(t[back[-1] + 1] if len(back) else t[0]), turn["dir"], j))
    out = []
    for m, (a, d, j) in enumerate(found):
        last = m + 1 == len(found)
        out.append((a, float(t[-1]) if last else found[m + 1][0], d, j == 0 or last))
    return out


def turn_table(o, ctl, ski):
    """One dict per turn. slip_deg, radius_ratio, attack_deg, edge_deg are means over the middle half of the turn, on the outside ski."""
    t, n, dt = o["t"], o["n"], o["dt"]
    if ctl.I.plan != "turns":
        style = "wedge" if ctl.I.toe else "skid"
        m = t > 0.6
        k = 0 if ctl.I.heading <= 0 else 1
        return [dict(t0=float(t[0]), t1=float(t[-1]), dir="left" if ctl.I.heading > 0 else "right", partial=False, **_window(o, m, k, ski, n), style=style)] if m.sum() > 5 else []
    rows = []
    for t0, t1, side, partial in switches(o, ctl):
        a, b = t0 + 0.25 * (t1 - t0), t0 + 0.75 * (t1 - t0)
        m = (t >= a) & (t <= b)
        if m.sum() < 5:
            continue
        w = _window(o, m, 1 if side == "left" else 0, ski, n)
        lo, hi = CARVE_RATIO
        if w["slip_deg"] <= CARVE_SLIP and lo <= w["radius_ratio"] <= hi and w["attack_deg"] < 5:  # attack only guards against windows cut short by the end of the run
            style = "carve"
        else:
            style = "skid" if w["attack_deg"] >= 8 else "mixed"
        rows.append(dict(t0=t0, t1=t1, dir=side, partial=partial, style=style, **w))
    return rows


def _window(o, m, out, ski, n):
    q, v, F, I = o["q"][m][:, 1 + out], o["v"][m][:, 1 + out], o["F"][m][:, out], o["info"][m][:, out]
    v = v - (v @ n)[:, None] * n
    s = np.linalg.norm(v, axis=1)
    N = np.maximum(F @ n, 0)
    w = N / max(N.sum(), 1e-9)
    u = v / np.maximum(s, 1e-6)[:, None]
    turn = np.arctan2(np.cross(u[:-1], u[1:]) @ n, (u[:-1] * u[1:]).sum(1)).sum()
    edge = np.abs(edge_angle(q, np.broadcast_to(n, v.shape)))
    R = float(s.mean() * o["dt"] * (len(s) - 1) / max(abs(turn), 1e-6))
    return dict(slip_deg=float(np.degrees(abs((np.arctan2(I[:, 2], s) * w).sum()))), attack_deg=float(np.degrees((np.abs(I[:, 1]) * w).sum())), edge_deg=float(np.degrees((edge * w).sum())),
                radius=R, radius_ratio=float(R / (ski.sidecut * np.cos((edge * w).sum()))), speed=float(s.mean()))
