"""The frozen cases of validation/ab_cases.json on two cores, and the arbitration by the reference when they differ.

Relative difference = |a - b| / min(|a|, |b|), the strictest reading of "relative"; fixed before any core was run on these cases (25 December 2026)."""
from __future__ import annotations

import importlib
import json
import pathlib
import time

import numpy as np

from ...sim.api import CORES, SNOWS, Ski
from . import reference as ref

ROOT = pathlib.Path(__file__).resolve().parents[4]
CASES = json.loads((ROOT / "validation/ab_cases.json").read_text())


def cases():
    """Every frozen case once: dicts with kind carve or skid. Angles stay in degrees here."""
    c, s = CASES["carve"], CASES["skid"]
    out = [dict(kind="carve", snow=n, edge_deg=e, load=L, speed=v, cop=x) for n in c["snow"] for e in c["edge_deg"] for L in c["load"] for v in c["speed"] for x in c["cop"]]
    out += [dict(kind="carve", **x) for x in c["also"]]
    out += [dict(kind="skid", snow=n, edge_deg=e, attack_deg=b, load=L, speed=v) for n in s["snow"] for e in s["edge_deg"] for b in s["attack_deg"] for L in s["load"] for v in s["speed"]]
    return out + [dict(kind="skid", **x) for x in s["also"]]


def name(c):
    return f"{c['kind']} {c['snow']} {c['edge_deg']} deg " + (f"cop {c['cop']:+.2f} " if c["kind"] == "carve" else f"attack {c['attack_deg']} ") + f"{c['load']} N"


def answer(mod, c, nodes=None, ski=Ski(), snow=None):
    """One case on one core. Only numbers are kept."""
    snow, nodes, e = snow or SNOWS[c["snow"]], nodes or CASES["nodes"], np.radians(c["edge_deg"])
    if c["kind"] == "carve":
        r = mod.steady_carve(e, c["load"], c["speed"], c["cop"], ski, snow, nodes)
    else:
        r = mod.steady_skid(e, np.radians(c["attack_deg"]), c["load"], c["speed"], ski, snow, nodes)
    return {k: float(v) for k, v in r.items() if isinstance(v, (int, float, np.integer, np.floating))}


def rel(a, b):
    m = min(abs(a), abs(b))
    return abs(a - b) / m if m > 0 and np.isfinite(a) and np.isfinite(b) else float("inf")


SCORED = {"r1.ab_depth": ("depth", ("carve", "skid")), "r1.ab_radius": ("radius", ("carve",)), "r1.ab_brake": ("brake", ("skid",))}


def compare(A, B, cs=None):
    """A, B: answers per case. Returns id -> (worst difference, name of that case, all differences)."""
    cs = cs or cases()
    out = {}
    for i, (key, kinds) in SCORED.items():
        d = [(rel(a[key], b[key]), name(c)) for a, b, c in zip(A, B, cs) if c["kind"] in kinds]
        out[i] = (*max(d), d)
    return out


def core(letter, steady=True):
    """The core module, or None if it does not exist here, or if it has no steady cases yet and they are wanted."""
    try:
        m = importlib.import_module(CORES[letter])
    except ModuleNotFoundError as e:
        if e.name and CORES[letter].startswith(e.name):
            return None
        raise
    return m if not steady or hasattr(m, "steady_carve") and hasattr(m, "steady_skid") else None


class Reference:
    """The reference behind the same two calls as a core, so that the harness can compare anything with anything. law, ski_change: planted faults. sub: snow strips per beam element in a carve; lengths: ski lengths
    travelled. FINE is the converged setting (docs/streams/b1-core-compare.md)."""

    def __init__(self, law=ref.Law(), ski_change=None, sub=1, lengths=3.0, dy=2e-5, patience=600.0):
        self.law, self.change, self.sub, self.lengths, self.dy, self.patience = law, ski_change or (lambda s: s), sub, lengths, dy, patience

    def steady_carve(self, edge, load, speed, cop, ski, snow, nodes):
        m = ref.March(self.change(ski), snow, nodes, edge, load, speed, cop, law=self.law, sub=self.sub, dy=self.dy)
        bad, t = 0, time.time()
        for _ in range(max(1, round(self.lengths))):
            m.run(1.0)
            bad += m.bad
            if time.time() - t > self.patience:
                raise RuntimeError(f"reference: gave up after {self.patience:.0f} s")
        a = m.answer()
        if a["bad"] or bad > 0.05 * self.lengths * len(a["x"]):  # lost steps are forgotten within one ski length, but not if there are many or if they are the last
            raise RuntimeError(f"reference: {bad} steps not solved, {a['bad']} of them in the last ski length")
        return a

    def steady_skid(self, edge, attack, load, speed, ski, snow, nodes):
        a = ref.skid(edge, attack, load, speed, self.change(ski), snow, nodes, self.law)
        if a["res"] > 0.01 * load:
            raise RuntimeError(f"reference: residual {a['res']:.2g} N")
        return a


FINE = dict(sub=8, lengths=7.0, dy=4e-5)  # with 41 beam nodes


def dumb(c):
    """What a model without bending, trench or cutting says: one uniform strip under the contact length, sidecut x cos(edge), glide friction only."""
    ski, s, e = Ski(), SNOWS[c["snow"]], abs(np.radians(c["edge_deg"]))
    q = c["load"] / (ski.tip - ski.shovel - ski.tail) / (np.cos(e) if c["kind"] == "skid" else 1.0)
    z = s.S0 / s.H
    depth = np.sqrt(2 * q * np.sin(e) / s.H)
    if depth > z:
        depth = q * np.sin(e) / s.S0 + z / 2
    return dict(depth=depth, radius=ski.sidecut * np.cos(e), brake=s.mu * c["load"])
