"""Draws the skier, the run and the case, and assembles source 1. The same draws are used for a fault and for its healthy partner."""
from __future__ import annotations

import numpy as np

from .cases import CASES, MIXED, QUIET, amount, is_fault, strength_of
from .drawn import D, Bad, Phase, Track
from .jets import Jet, bump, step
from .truth import label

G = 9.81
SOURCE = "drawn"


def rng_for(*key):
    """Independent, repeatable random numbers from a list of ints and words."""
    return np.random.default_rng([k if isinstance(k, int) else int.from_bytes(k.encode()[:8].ljust(8, b" "), "little") for k in key])


def same_person(conditions):
    """"steep" is the skier of "normal", with the same draws, on a steeper slope: nothing else changes."""
    return "normal" if conditions == "steep" else conditions


def steeper(seed):
    return float(rng_for(7, seed).uniform(6, 10)) * D


def skier(seed, conditions):
    """Numbers that belong to a person and a kind of slope. Ranges are guesses informed by docs/background.md; they are wide on purpose."""
    r = rng_for(1, seed, same_person(conditions))
    u = r.uniform
    s = dict(mass=u(50, 95), sidecut=u(12, 20), stance=u(.24, .42), inside=u(.90, 1.0), build=u(-.35, .45), diverge=u(0, 3) * D, ripple=u(.01, .05), cvT=u(.04, .10),
             cvE=u(.04, .10), cvA=u(.08, .2), stem_side=int(r.integers(2)), slope_top=u(0, 2.5) * D, wobble=u(.5, 1.4) * D)
    kind = r.choice(["carve", "mixed", "skid"], p=[.4, .25, .35])
    if conditions == "gentle":
        s.update(kind="skid", V=u(3, 6), E=u(7, 15) * D, H=u(20, 42) * D, attack=u(5, 14) * D, slope=u(4, 9) * D)
    elif conditions == "steep_slowing":
        s.update(kind="skid", V=u(5, 9), E=u(10, 20) * D, H=u(28, 48) * D, attack=u(10, 22) * D, slope=u(14, 22) * D)
    elif kind == "carve":
        s.update(kind=kind, E=u(33, 60) * D, H=u(24, 48) * D, attack=u(0, .8) * D, slope=u(9, 18) * D, diverge=u(0, .8) * D, wobble=u(.3, .8) * D)
    elif kind == "mixed":
        s.update(kind=kind, V=u(8, 14), E=u(28, 48) * D, H=u(26, 48) * D, attack=u(3, 9) * D, slope=u(9, 20) * D)
    else:
        s.update(kind=kind, V=u(5, 11), E=u(14, 34) * D, H=u(28, 50) * D, attack=u(11, 32) * D, slope=u(8, 22) * D)
    if conditions == "steep":
        s["slope"] = min(s["slope"] + steeper(seed), 28 * D)
    s["rho"] = u(.78, 1.0)
    s["margin"] = u(0, 5) * D
    return s


def plan(p):
    """Radius, speed and turn time that fit together: lean balances speed and radius at the middle of the turn."""
    lat = np.tan(max(p["E"] - p["margin"], 5 * D)) if p["kind"] == "carve" else np.tan(p["E"] + 4 * D) * np.cos(p["attack"])
    y = np.sin(np.linspace(.01, 3.13, 200))
    if p["kind"] == "carve":
        p["path"], p["radius"] = "sidecut", p["rho"] * p["sidecut"]
        p.setdefault("V", np.sqrt(G * lat * p["radius"] * np.cos(p["E"])))
        mean = (np.tanh(p["E"] * y / (10 * D)) / np.cos(p["E"] * y)).mean() / p["radius"]
        p["gain"] = p["rho"] / 1.08, p["rho"] / .66
    else:
        p["path"], p["radius"] = "drawn", p["V"] ** 2 / (G * lat)
        mean = y.mean() / p["radius"]
        p["gain"] = .6, 1.7
    p["T"] = 2 * p["H"] / (p["V"] * mean)
    return p


def params(seed, run, case, strength, conditions, n_turns):
    """Every number of one run of linked turns."""
    p = skier(seed, conditions)
    r = rng_for(2, seed, run, same_person(conditions))
    z = r.standard_normal((5, n_turns + 3)).clip(-2, 2)
    q = rng_for(5, seed, run, same_person(conditions))
    while True:  # a rhythm that can also be stretched to the strongest uneven case, so that a fault and its partner share it
        zT = q.standard_normal(n_turns).clip(-1.8, 1.8)
        try:
            Phase(0.0, 1 + .25 * np.r_[0, (zT - zT.mean()) / zT.std(ddof=1), 0])
            break
        except Bad:
            pass
    p.update(n=n_turns, zT=(zT - zT.mean()) / zT.std(ddof=1), zE=z[1], zA=z[2], zH=z[3], first=int(r.choice([-1, 1])), lag=0.0, wash=0.0, push=0.0, case=case, wash_rng=rng_for(6, seed, run), toe=0.0, late_load=0.0, pivot=0.0, asym=0.0, slowing=0.0,
             wedge_edge=0.0, speed_factor=1.0)
    day = r.standard_normal(4).clip(-2, 2)  # the same skier is not quite the same on the next run
    for k, d, sd in zip(("E", "H", "attack", "inside"), day, (.03, .04, .06, .01)):
        p[k] *= 1 + sd * d
    p["late_legs"] = [p["stem_side"]] if case == "stem_one_side" else [0, 1]
    p["inside"] = min(p["inside"], 1.0)
    if "V" in p:
        p["V"] *= 1 + .04 * float(r.standard_normal())
    we = r.uniform(.28, .42)
    if conditions == "steep_slowing":
        p["slowing"] = r.uniform(.3, .5)
    p["still"], p["wedge_stop"], p["stop_side"] = r.uniform(3, 6), conditions not in ("normal", "steep"), int(r.choice([-1, 1]))
    name = CASES[case][0]
    if name:
        a = amount(case, strength)
        if name == "speed_factor":  # lean must follow speed; that is physics, not a second change
            q = plan(dict(p))
            if p["kind"] == "carve":  # sin(edge) goes with V^2 / sidecut radius, and there is little room above, so carving skiers are made SLOWER
                p["E"], p["V"] = np.arcsin(np.sin(p["E"]) / a**2), q["V"] / a
                p["slope"] -= 3 * D * strength
            else:
                p["E"], p["V"] = np.arctan(np.tan(q["E"]) * a), q["V"] * a  # same turn time and heading, so sideways acceleration goes with speed
                p["slope"] += 3 * D * strength
            p["speed_factor"] = p["V"] / q["V"]
        else:
            p[name] = a
        if name == "toe":
            p["wedge_edge"] = we * a  # edge that comes with a wedge, per ski; 0.28 to 0.42 of the angle between the skis
        if case == "brake_on_purpose":
            q = plan(dict(p, attack=skier(seed, conditions)["attack"]))
            p.update(kind="skid", V=q["V"], E=min(p["E"], 32 * D))
            p["H"] = max(p["H"], 30 * D)
    return plan(p)


def turn_run(seed, run, case, strength, rate, conditions=None, n_turns=16, flat_reference=None, overrides=None, first_attempt=0):
    conditions = conditions or CASES[case][5]
    for attempt in range(first_attempt, 30):
        try:
            p = params(seed, run + 1000 * attempt, case, strength, conditions, n_turns)
            p.update(overrides or {})
            flat = flat_reference if flat_reference is not None else (conditions in ("gentle", "steep_slowing") or run % 3 == 0)
            pre = p["still"] + (20.0 if flat else 0.0)
            acc = float(np.clip(p["V"] / 2, 2, 6))
            T = p["T"] * (n_turns + 2)
            total = pre + acc + 1.5 + 1.15 * T + max(1.6, p["V"] / 3.5) + 8
            tk = Track(total, rate, rng_for(3, seed, run, same_person(conditions)), p["slope"], p["slope_top"], max(3.0, p["V"] * acc / 2), p["stance"], p["sidecut"], p["mass"], p["wobble"])
            tk.seg("still", 0, p["still"])
            t = p["still"]
            if flat:
                t = tk.flat_reference(t)
            tk.speed(t, acc, p["V"])
            tk.seg("glide", t, t + acc + 1)
            t = tk.turn_block(t + acc + 1, p)
            V_end = p["V"] * (1 - p["slowing"])
            t2 = tk.stop(t + .5, p["V"], p["stop_side"], p["wedge_stop"])
            keep = int(min(len(tk.t), round((t2 + 4) * rate)))
            tk.seg("still", t2, (keep - 1) / rate)
            m = tk.motion(dict(source=SOURCE))
            m = cut(m, keep)
            info = dict(attempt=attempt, conditions=conditions, flat_reference=bool(flat), end_speed=V_end,
                        params={k: v if isinstance(v, (int, str)) else float(v) for k, v in p.items() if isinstance(v, (int, float, str))})
            return finish(m, info, p["sidecut"], case)
        except Bad as e:
            why = e
    raise RuntimeError(f"no plausible run for skier {seed}, run {run}, {case} {strength}: {why}")


def cut(m, n):
    from dataclasses import fields
    for f in fields(m):
        x = getattr(m, f.name)
        if isinstance(x, np.ndarray):
            setattr(m, f.name, x[:n])
    return m


def finish(m, info, sidecut, case):
    m.meta.update(info, sidecut_m=sidecut, case=case, is_fault=is_fault(case))
    m.meta["truth"] = label(m, sidecut, case, is_fault(case))
    return m


def quiet_run(seed, run, case, rate):
    """Runs without linked turns, and the long mixed descent."""
    r = rng_for(4, seed, run, case)
    u = r.uniform
    s = skier(seed, "normal")
    mk = lambda T, slope, top=None, flat=6.0: Track(T, rate, r, slope, slope if top is None else top, flat, s["stance"], s["sidecut"], s["mass"], s["wobble"])
    pm = lambda: float(r.choice([-1, 1]))
    info = dict(conditions="", flat_reference=False)
    if case == "glide":
        V, T = u(4, 16), u(25, 45)
        tk = mk(T + 20, u(3, 9) * D)
        tk.speed(4, 6, V)
        tk.seg("glide", 4, 10 + T)
        tk.speed(14, T - 5, u(-.3, .3) * V)
        tk.stop(10 + T, V, pm(), True)
    elif case == "traverse":
        V, T, a = u(3, 9), u(12, 25), pm()
        n = int(r.integers(2, 4))
        tk = mk(n * (T + 8) + 20, u(8, 20) * D)
        tk.speed(4, 4, V)
        t, h = 9.0, 0.0
        for _ in range(n):
            new = a * u(55, 75) * D
            tk.head(t, 3.0, new - h, u(8, 16) * D)
            up = -a * u(4, 10) * D
            hold = step(tk.t, t + 2, 1.5) - step(tk.t, t + 3 + T, 1.5)
            tk.both("edge", hold * up)
            tk.seg("traverse", t + 3.5, t + 3 + T)
            t, h, a = t + 4 + T, new, -a
        tk.stop(t, V, np.sign(h), True)
    elif case == "stand":
        T = float(r.choice([30, 60, 120, 240], p=[.4, .3, .2, .1]))
        tk = mk(T + 26, u(4, 14) * D)
        V = u(4, 10)
        tk.speed(3, 4, V)
        t = tk.stop(9, V, pm())
        tk.seg("still", t, t + T)
        while (t := t + u(5, 25)) < T + 8:  # weight shifts and shuffles while waiting
            b, L = int(r.integers(2)), u(.5, 1.2)
            tk.lift[b] = tk.lift[b] + bump(tk.t, t, L) * u(.02, .10)
            tk.edge[b] = tk.edge[b] + bump(tk.t, t, L) * u(-8, 8) * D
            tk.yaw[b] = tk.yaw[b] + bump(tk.t, t, L) * u(-10, 10) * D
    elif case == "chairlift":
        T, V = u(60, 150), u(2.2, 4.5)
        tk = mk(T + 26, u(0, 2) * D)
        tk.chi = tk.chi + np.pi
        tk.up = (step(tk.t, 6, 2.0) - step(tk.t, 6 + T, 2.5)) * V
        on = step(tk.t, 6, 3.0) - step(tk.t, 4 + T, 3.0)
        w = 2 * np.pi * u(.22, .4)
        for b in (0, 1):
            sway = (Jet(tk.t * w, w) + u(0, 6)).sin() * u(1, 4) * D
            tk.pitch[b] = tk.pitch[b] + on * (sway + u(5, 20) * D)
            tk.edge[b] = tk.edge[b] + on * ((Jet(tk.t * w * .6, w * .6) + u(0, 6)).sin() * u(1, 5) * D + (1 if b == 0 else -1) * u(-2, 6) * D)
            tk.yaw[b] = tk.yaw[b] + on * ((Jet(tk.t * w * .37, w * .37) + u(0, 6)).sin() * u(1, 6) * D)
        t = 8.0
        while (t := t + u(8, 16)) < T:  # the chair rolls over a tower
            tk.both("lift", bump(tk.t, t, .9) * u(.02, .06))
        tk.seg("still", 0, 5)
        tk.seg("chairlift", 6, 8 + T)
        tk.speed(T + 9, 2, 2.0)
        tk.speed(T + 15, 3, -2.0)
    elif case == "surface_lift":
        T, V = u(60, 120), u(2, 3.5)
        tk = mk(T + 20, -u(5, 16) * D)
        tk.speed(5, 2.5, V)
        t = 9.0
        while (t := t + u(4, 12)) < T:
            tk.both("yaw", bump(tk.t, t, 1.5) * u(-6, 6) * D)
            tk.both("edge", bump(tk.t, t + .2, 1.6) * u(-7, 7) * D)
        tk.seg("surface_lift", 5, 8 + T)
        tk.speed(T + 8, 3, -V)
    elif case == "skating":
        T, V, per = u(20, 40), u(3, 6), u(1.3, 2.2)
        tk = mk(T + 20, u(0, 2) * D)
        on = step(tk.t, 4, 2.0) - step(tk.t, 4 + T, 2.0)
        ph = Jet(tk.t * 2 * np.pi / per, 2 * np.pi / per)
        tk.speed(4, 4, V)
        tk.V = tk.V * (Jet(np.ones(len(tk.t))) + on * (ph * 2).sin() * .08)
        yaw, edge, wide = u(12, 26) * D, u(12, 26) * D, u(.12, .22)
        for b, sg in ((0, 1), (1, -1)):
            push = ((ph * 1.0).sin() * sg + 1) * .5
            tk.yaw[b] = tk.yaw[b] + on * yaw * sg
            tk.edge[b] = tk.edge[b] + on * push ** 3 * edge * sg
            tk.lift[b] = tk.lift[b] + on * (1 - push) ** 3 * .10
            tk.side[b] = tk.side[b] + on * push ** 2 * wide * sg
        tk.seg("skating", 5, 5 + T)
        tk.speed(T + 8, 4, -V)
    elif case == "fall":
        return fall_run(seed, run, rate, r, s)
    elif case == "descent":
        return descent(seed, run, rate, r)
    else:
        raise ValueError(f"unknown case {case!r}")
    return finish(tk.motion(dict(source=SOURCE)), info, s["sidecut"], case)


def fall_run(seed, run, rate, r, s):
    for attempt in range(30):
        try:
            u = r.uniform
            p = params(seed, run + 1000 * attempt, "healthy", 0.0, "normal", 6)
            t0 = p["still"] + 5
            T = p["T"] * 8 * 1.2
            tk = Track(t0 + T + 32, rate, r, p["slope"], p["slope_top"], 8.0, p["stance"], p["sidecut"], p["mass"], p["wobble"])
            tk.speed(p["still"], 4, p["V"])
            t = tk.turn_block(t0, p)
            tk.V = tk.V * (1 - step(tk.t, t, max(1.5, p["V"] / 5)))
            tk.seg("fall", t, t + 4)
            for b in (0, 1):
                ax = r.standard_normal(3)
                k = float(r.choice([0, 1])) * 2 * np.pi
                t1 = t + u(0, .4)
                tk.spin[b].append((ax / np.linalg.norm(ax), step(tk.t, t1, u(1.0, 2.0)) * (k + u(30, 110) * D) - step(tk.t, t + 14, 3.0) * (k + 0.0)))
                tk.lift[b] = tk.lift[b] + bump(tk.t, t1, u(.8, 1.6)) * u(.3, 1.0) + (step(tk.t, t1, 1.0) - step(tk.t, t + 14, 3.0)) * .15
            # standing up again brings the ski back to flat
            for b in (0, 1):
                ax, a = tk.spin[b][0]
                tk.spin[b][0] = (ax, a - step(tk.t, t + 14, 3.0) * (a.x[-1]))
            tk.seg("lying", t + 4, t + 14)
            tk.seg("still", t + 18, t + 24)
            m = tk.motion(dict(source=SOURCE))
            m = cut(m, min(len(tk.t), round((t + 24) * rate)))
            m.meta["falls"] = [round(t, 3)]
            return finish(m, dict(attempt=attempt, conditions="normal", flat_reference=False), p["sidecut"], "fall")
        except Bad:
            continue
    raise RuntimeError("no plausible fall")


def descent(seed, run, rate, r):
    """Flat reference, turns, traverse, a pause, more turns, stop."""
    for attempt in range(30):
        try:
            u = r.uniform
            p = params(seed, run + 1000 * attempt, "healthy", 0.0, "normal", 10)
            q = params(seed, run + 1000 * attempt + 500, "healthy", 0.0, "normal", 10)
            q["V"] = p["V"]
            q = plan(q)
            pause = u(15, 60)
            tk = Track(110 + pause + 12 * 1.2 * (p["T"] + q["T"]), rate, r, p["slope"], p["slope_top"], 10.0, p["stance"], p["sidecut"], p["mass"], p["wobble"])
            tk.seg("still", 0, 4)
            t = tk.flat_reference(4)
            tk.speed(t, 5, p["V"])
            t = tk.turn_block(t + 6, p)
            a = float(r.choice([-1, 1]))
            h = a * u(50, 65) * D
            tk.head(t + 1, 3, h, 14 * D)
            L = u(8, 15)
            tk.both("edge", (step(tk.t, t + 3, 1.5) - step(tk.t, t + 4 + L, 1.0)) * (-a * u(4, 9) * D))
            tk.seg("traverse", t + 4.5, t + 4 + L)
            tk.V = tk.V * (1 - step(tk.t, t + 4, 3 + L))
            t = t + 7 + L
            tk.seg("still", t, t + pause)
            t = t + pause
            tk.speed(t, 5, p["V"])
            tk.head(t + 1, 3, -h, 14 * D)
            t = tk.turn_block(t + 6, q)
            t = tk.stop(t + .5, p["V"], a)
            tk.seg("still", t, t + 4)
            m = tk.motion(dict(source=SOURCE))
            m = cut(m, min(len(tk.t), round((t + 4) * rate)))
            return finish(m, dict(attempt=attempt, conditions="normal", flat_reference=True), p["sidecut"], "descent")
        except Bad:
            continue
    raise RuntimeError("no plausible descent")


def make(case, strength=0.5, seed=0, run=0, rate=104.0, conditions=None, **kw):
    """One drawn run. seed is the skier, run the repeat; the same pair gives the healthy partner when case is 'healthy' and conditions are the same."""
    s = strength_of(strength)
    if case in QUIET or case in MIXED:
        m = quiet_run(seed, run, case, rate)
    else:
        m = turn_run(seed, run, case, s, rate, conditions, **kw)
    named = CASES[case][0] if case in CASES else None
    m.meta.update(strength=s, seed=seed, run=run, named=named, amount=amount(case, s) if named else None)
    return m
