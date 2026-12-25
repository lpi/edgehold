"""Source 3, simulated runs: b1-skier-sim's reduced skier on two skis in snow. This file translates names, thins 416 Hz to 104 Hz by taking every fourth sample (so
derivatives stay exact) and adds our truth numbers. The style of each turn is the simulator's own measurement, because it knows slip at the tail, which SPEC.md asks for."""
from __future__ import annotations

from dataclasses import fields

import numpy as np

from .cases import CASES, is_fault, strength_of
from .truth import label

SOURCE = "simulated"
THEIRS = dict(stem="stem", stem_one_side="stem_one", flat_inside="flat_inside", late_load="late_load", skidded_entry="skidded_entry", uneven_rhythm="uneven_rhythm", wedge="wedge",
              speed_only="speed_only", brake_on_purpose="brake_on_purpose", safety_wedge="safety_wedge")
# Which healthy run is the partner of a case. Named after the run, since the simulator has styles, not skiers.
PARTNER = dict(stem="skid", stem_one_side="skid", late_load="skid", uneven_rhythm="skid", speed_only="skid", flat_inside="carve", skidded_entry="carve", brake_on_purpose="skid_fast", wedge="glide", safety_wedge="glide_steep")
HEALTHY = dict(skid=("skid", {}), carve=("carve", {}), skid_fast=("brake_on_purpose", dict(pivot="skid")), glide=("wedge", dict(toe=0.0, wedge_edge=0.0)), glide_steep=("safety_wedge", dict(toe=0.0, wedge_edge=0.0)))


def make(case, strength=0.5, seed=0, run=0, rate=104.0, conditions=None, core="a", **options):
    try:
        from ..skier import BASES, simulate
    except ImportError as e:
        raise RuntimeError("the simulated source needs edgehold.sim.skier, which is not merged here") from e
    x = strength_of(strength)
    if case == "healthy":
        conditions = conditions if conditions in HEALTHY else "skid"
        name, change = HEALTHY[conditions]
        if change.get("pivot") == "skid":
            change = dict(pivot=BASES["skid"][0].pivot)
        m = simulate(name, 0.0, seed=1000 * seed + run, core=core, intent=change or None, **options)
        for t in m.turns:
            t["fault"] = None
            if conditions.startswith("glide"):
                t["style"] = "mixed"
    elif case in THEIRS:
        conditions = PARTNER[case]
        m = simulate(THEIRS[case], x, seed=1000 * seed + run, core=core, **options)
    else:
        raise ValueError(f"the simulator has no case {case!r}")
    every = round(1 / rate / (m.t[1] - m.t[0]))
    if abs(every * (m.t[1] - m.t[0]) * rate - 1) > 1e-6:
        raise ValueError(f"{rate} Hz is not a whole fraction of the simulator's rate")
    for f in fields(m):
        a = getattr(m, f.name)
        if isinstance(a, np.ndarray):
            setattr(m, f.name, a[::every].copy())
    straight = conditions.startswith("glide")
    keep = [(t["style"], t["fault"]) for t in m.turns]
    for t in m.turns:
        t["entry"], t["exit"] = bool(t.get("partial")) and t is m.turns[0], bool(t.get("partial")) and t is not m.turns[0]
    k = m.meta
    changed = k.get("changed") or {}
    named = next(iter(changed), None)
    k.update(simulator=k["source"], source=SOURCE, case=case, is_fault=is_fault(case), strength=x, seed=seed, run=run, conditions=conditions, named=named, amount=changed.get(named), flat_reference=False, attempt=0,
             sidecut_m=k["sidecut"])
    k["truth"] = label(m, k["sidecut"], case, is_fault(case))
    for t, (style, fault) in zip(m.turns, keep):
        t.update(style=style, fault=None if fault is None or t["entry"] or t["exit"] else case)
    k["truth"]["styles"] = {s: sum(t["style"] == s and not (t["entry"] or t["exit"]) for t in m.turns) for s in ("carve", "mixed", "skid", "wedge")}
    k["truth"]["fell"] = bool(k.get("fall"))
    k["segments"] = [dict(kind="straight" if straight else "turns", t0=0.0, t1=float(m.t[-1]))]
    if straight:  # a straight wedge or glide has no turns; the simulator lists it as one long one
        k["truth"]["turns"] = 0
    return m
