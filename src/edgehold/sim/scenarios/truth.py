"""Labels measured on the motion itself, the same way for every source. A label is what the skis did, not what the author meant them to do."""
from __future__ import annotations

import numpy as np

from ...frames import X, attack_angle, qrot
from ...motion import HINGE_IN_SKI
from .cases import fault_name

D = np.pi / 180
CARVE_ATTACK, CARVE_RATIO = 2 * D, (0.60, 1.15)  # SPEC.md 4.7
SKID_ATTACK, WEDGE_TOE = 10 * D, 8 * D  # ours: above these a turn is called skid or wedge; everything between is "mixed"


def ski_velocity(m):
    return m.v + np.cross(m.w, qrot(m.q, np.broadcast_to(-HINGE_IN_SKI, m.p.shape)))


def toe_in(m):
    """Angle between the skis in the snow plane, rad. Positive when the tips are closer than the tails."""
    x = qrot(m.q, np.broadcast_to(X, m.p.shape))
    n = m.n.mean(1)
    return attack_angle(m.q[:, 1], x[:, 0], n)  # from left ski to right ski, anticlockwise


def path_curvature(m):
    """Signed curvature of the middle of the two skis' paths in the snow plane, 1/m, left positive."""
    v, n = m.v.mean(1), m.n.mean(1)
    sp = np.linalg.norm(v, axis=1)
    return (np.cross(v, m.a.mean(1)) * n).sum(1) / np.maximum(sp, 0.5) ** 3


def switch(t, tilt, guess, reach, middle=True):
    """When this boot passes through the middle between its two neighbouring tilts, near guess. middle=False: when the ski is flat on the snow."""
    i = np.flatnonzero(abs(t - guess) <= reach)
    if len(i) < 5:
        return None
    y = tilt[i] - ((tilt[i].max() + tilt[i].min()) / 2 if middle else 0)
    k = np.flatnonzero(y[1:] * y[:-1] <= 0)
    if not len(k) or np.ptp(tilt[i]) < 2 * D:
        return None
    x = t[i][k] + y[k] / np.where(y[k] == y[k + 1], 1, y[k] - y[k + 1]) * (t[1] - t[0])
    return float(x[np.argmin(abs(x - guess))])


def label(m, sidecut=None, case=None, fault=False):
    """Fill style, fault and truth numbers of every turn, and return the run's own numbers. sidecut None: nothing can be called a carve."""
    t, e, att = m.t, m.edge, m.attack
    sp, toe, kap = np.linalg.norm(ski_velocity(m), axis=-1).mean(1), toe_in(m), path_curvature(m)
    for tr in m.turns:
        i = np.flatnonzero((t >= tr["t0"]) & (t < tr["t1"]))
        T = tr["t1"] - tr["t0"]
        mid = i[(t[i] >= tr["t0"] + T / 4) & (t[i] < tr["t1"] - T / 4)]
        o = 0 if tr["dir"] == "right" else 1
        sg = 1 if tr["dir"] == "right" else -1
        A = float((-sg * att[mid, o]).mean())  # positive: tip turned into the turn, tail sliding out
        w = np.abs(att[mid, o]).mean()
        E = float((sg * e[mid, o]).mean())
        k = float((-sg * kap[mid]).mean())
        both = np.abs(e[mid]).max(0)
        pk = np.abs(e[i]).argmax(0)
        L = [switch(t, e[:, b], tr["t0"], 0.6 * T) for b in (0, 1)]
        F = [switch(t, e[:, b], tr["t0"], 0.6 * T, False) for b in (0, 1)]
        ratio = 1 / (max(k, 1e-6) * sidecut * np.cos(E)) if sidecut else None
        tm = float(toe[mid].mean())
        if tm >= WEDGE_TOE:
            style = "wedge"
        elif ratio is not None and w <= CARVE_ATTACK and CARVE_RATIO[0] <= ratio <= CARVE_RATIO[1]:
            style = "carve"
        elif A >= SKID_ATTACK:
            style = "skid"
        else:
            style = "mixed"
        half = np.flatnonzero(np.abs(e[i, o]) >= np.abs(e[i, o]).max() / 2)
        x = -sg * att[i, o]  # how much further the ski points into the turn late in the turn than early in it
        early, late = x[int(.2 * len(i)):int(.45 * len(i))], x[int(.45 * len(i)):int(.97 * len(i))]
        tr.update(style=style, fault=fault_name(case) if fault and not (tr.get("entry") or tr.get("exit") or tr.get("clean")) else None, truth=dict(
            attack_deg=A / D, abs_attack_deg=float(w / D), toe_in_deg=tm / D, opening_deg=float((toe[i[:max(2, len(i) // 3)]].max() - np.median(toe[mid])) / D), late_swing_deg=float((late.max() - np.median(early)) / D) if len(early) and len(late) else None, radius_m=min(1 / max(k, 1e-6), 1e4), carve_ratio=None if ratio is None else min(float(ratio), 1e3),
            speed_mps=float(sp[i].mean()), edge_outside_deg=float(sg * e[i[pk[o]], o] / D), edge_inside_deg=float(sg * e[i[pk[1 - o]], 1 - o] / D),
            inside_ratio=float(np.median(sg * e[mid, 1 - o]) / max(np.median(sg * e[mid, o]), 1 * D)) if both[o] > 2 * D else None,
            lag_s=None if None in L else L[0] - L[1], lag_flat_s=None if None in F or tm >= WEDGE_TOE else F[0] - F[1], edge_build_frac=float(half[0] / len(i)) if len(half) else None))
    full = [x for x in m.turns if not (x.get("entry") or x.get("exit"))]
    d = np.array([x["t1"] - x["t0"] for x in full])
    peak = {s: [x["truth"]["edge_outside_deg"] for x in full if x["dir"] == s] for s in ("left", "right")}
    lag, lag0 = ([abs(x["truth"][k]) for x in full if x["truth"][k] is not None] for k in ("lag_s", "lag_flat_s"))
    styles = {s: sum(x["style"] == s for x in full) for s in ("carve", "mixed", "skid", "wedge")}
    moving = sp > 1
    med = lambda k: float(np.median([x["truth"][k] for x in full if x["truth"][k] is not None])) if any(x["truth"][k] is not None for x in full) else None
    return dict(turns=len(full), styles=styles, duration_s=float(t[-1]), speed_mps=float(sp[moving].mean()) if moving.any() else 0.0,
                turn_duration_s=float(d.mean()) if len(d) else None, rhythm_cv=float(d.std(ddof=1) / d.mean()) if len(d) > 2 else None,
                lag_s=float(np.median(lag)) if lag else None, lag_flat_s=float(np.median(lag0)) if lag0 else None, toe_in_deg=med("toe_in_deg"), inside_ratio=med("inside_ratio"), attack_deg=med("attack_deg"), late_swing_deg=med("late_swing_deg"), opening_deg=med("opening_deg"),
                lr_edge_diff_deg=float(np.mean(peak["right"]) - np.mean(peak["left"])) if peak["left"] and peak["right"] else None)
