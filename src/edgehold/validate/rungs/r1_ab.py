"""Rung r1.ab: core A against core B on the frozen cases of validation/ab_cases.json. Verification: two programs, one law. The worst case counts.
While one core is missing these rows are NOT BUILT. How a difference is explained: docs/streams/b1-core-compare.md."""
from __future__ import annotations

import hashlib
import multiprocessing
import os

from ..api import ROOT, Result
from ..compare_cores import ab

IDS = tuple(ab.SCORED)


def _one(job):
    letter, c = job
    return ab.answer(ab.core(letter), c)


def run(ids):
    a, b = ab.core("a"), ab.core("b")
    if a is None or b is None:
        return []
    cs = ab.cases()
    if (os.cpu_count() or 1) > 4 and not multiprocessing.current_process().daemon:
        ab.answer(a, cs[-1]), ab.answer(b, cs[-1])  # compile once
        with multiprocessing.Pool(4) as p:
            r = p.map(_one, [(x, c) for x in "ab" for c in cs], chunksize=1)
        A, B = r[:len(cs)], r[len(cs):]
    else:
        A, B = [ab.answer(a, c) for c in cs], [ab.answer(b, c) for c in cs]
    D = [ab.dumb(c) for c in cs]
    got = ab.compare(A, B, cs)
    base = {k: ab.compare(X, D, cs) for k, X in (("no-physics model against A", A), ("no-physics model against B", B))}
    sha = hashlib.sha256((ROOT / "validation/ab_cases.json").read_bytes()).hexdigest()[:12]
    out = []
    for i in ids:
        worst, where, d = got[i]
        d = sorted(x for x, _ in d)
        out.append(Result(i, worst, data=f"validation/ab_cases.json {sha}", baselines={k: v[i][0] for k, v in base.items()}, spread=f"{len(d)} cases, median {d[len(d) // 2]:.2g}",
                          blind_to="a mistake both authors made, or one in SPEC 4 itself; real snow", note=f"worst: {where}"))
    return out
