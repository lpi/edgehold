"""One recording against its truth, and many rows into the numbers of CRITERIA.md section 6."""
import numpy as np

from ...report import METRICS
from .motions import NOT_IN_WEDGE, SCORED, inner, judged_span, retimed, style, truth

LIMIT = {n: METRICS[n][1] for n in SCORED} | dict(rhythm_cv=0.05)  # CRITERIA section 6: rhythm needs 0.05, everything else its smallest meaningful change
COVER, NULL, COUNT = 0.8, 0.95, 0.9


def pair(true, found):
    """found index for every true turn, or None. A pair overlaps by more than half of what both cover together, so it is one to one by itself."""
    out = []
    for t in true:
        best = None
        for k, f in enumerate(found):
            both = min(t["t1"], f.t1) - max(t["t0"], f.t0)
            if both > 0.5 * (max(t["t1"], f.t1) - min(t["t0"], f.t0)) and f.dir in ("", t["dir"]):
                best = k
        out.append(best)
    return out


BETWEEN_BOOTS = ("boot_lag_s", "inside_ski_slope", "wedge_deg")


def score(m, answers, before=(), clean=None):
    """m: the motion as rendered (r.motion). answers: name -> Answer. before: rows of the same day so far.
    clean: the motion before Red touched it. Red tips the ground and gives both skis more edge in one direction. That changes no boot's lateness and no wedge, but it does move
    what the fit reads from a perfect signal (up to 0.15 s of lag in slow skidded turns). So what the two boots do differently is taken from the clean motion."""
    m = retimed(m)
    turns, run = truth(m)
    if clean is not None:
        t0, r0 = truth(retimed(clean))
        for a, b in [(run, r0), *((x.metrics, y.metrics) for x, y in zip(turns, t0))]:
            a.update({n: b[n] for n in BETWEEN_BOOTS})
    st, inn = style(m), inner(m)
    lo, hi = judged_span(m)
    by_t0 = {t["t0"]: q for t, q in zip(m.turns, turns)}
    elig = {n: [t for t in inn if by_t0[t["t0"]].metrics[n].valid] if run[n].valid and not (n in NOT_IN_WEDGE and st == "wedge") else [] for n in SCORED if n != "rhythm_cv"}
    elig["rhythm_cv"] = inn if run["rhythm_cv"].valid else []
    row = dict(style=st, inner=len(inn), true={n: float(run[n].value) for n in SCORED if run[n].valid}, eligible={n: len(v) for n, v in elig.items()}, est={},
               turns=[[round(t["t0"], 3), round(t["t1"], 3), t["dir"][0]] for t in inn])
    for name, a in answers.items():
        at = {t["t0"]: k for t, k in zip(m.turns, pair(m.turns, a.turns))}
        used = {k for k in at.values() if k is not None}
        mid = [(f.t0 + f.t1) / 2 for f in a.turns]
        sw = [abs(a.turns[at[t["t0"]]].t0 - t["t0"]) for t in inn if at[t["t0"]] is not None]
        got = {}
        for n, ts in elig.items():
            if n in a.run and ts:
                fs = [a.turns[at[t["t0"]]] for t in ts if at[t["t0"]] is not None]
                got[n] = sum(f.clean and (n == "rhythm_cv" or n in f.metrics) for f in fs)
        e = dict(hit=sum(at[t["t0"]] is not None for t in inn), false=sum(lo <= x <= hi and k not in used for k, x in enumerate(mid)), found=sum(lo <= x <= hi for x in mid),
                 switch_s=[round(float(x), 4) for x in sw], got=got, value={n: round(a.run[n], 5) for n in SCORED if n in a.run})
        # null test: a change is false if the truth moved by no more than the smallest change that means anything
        old = [b["true"] for b in before]
        e["null"] = {}
        for n, state in a.changes.items():
            base = [b[n] for b in old if n in b]
            if n in row["true"] and base and abs(row["true"][n] - np.mean(base)) <= METRICS[n][1]:
                e["null"][n] = state == "same"
        e["level"] = dict(a.levels)
        if a.crash:
            e["crash"] = a.crash
        if name == "real":  # kept so that other ways to count or to time turns can be tried without a new run
            e["turns"] = [[round(f.t0, 3), round(f.t1, 3), f.dir[:1], int(f.clean)] for f in a.turns]
        row["est"][name] = e
    return row


# ---------------------------------------------------------------- many rows

def _wq(x, w, q):
    o = np.argsort(x)
    c = np.cumsum(np.asarray(w)[o])
    return float(np.asarray(x)[o][min(np.searchsorted(c, q * c[-1]), len(x) - 1)])


def weights(rows):
    """Every source counts the same, whatever the number of its runs."""
    n = {}
    for r in rows:
        n[r["source"]] = n.get(r["source"], 0) + 1
    return np.array([1 / n[r["source"]] for r in rows])


def cell(rows, name, est="real"):
    """dict(err90, med, bias, cover, null, n, ok, why) for one metric over some rows. turn_count: recall and precision instead of an error."""
    rows = [r for r in rows if r.get("est") and est in r["est"]]
    if name == "turn_count":
        rows = [r for r in rows if r["inner"]]
        if not rows:
            return dict(n=0, ok=None)
        w = weights(rows)
        hit, inn = (sum(q * f(r) for q, r in zip(w, rows)) for f in (lambda r: r["est"][est]["hit"], lambda r: r["inner"]))
        false, found = (sum(q * r["est"][est][k] for q, r in zip(w, rows)) for k in ("false", "found"))
        rec, pre = hit / inn, 1 - false / found if found else 0.0
        return dict(recall=rec, precision=pre, n=len(rows), ok=rec >= COUNT and pre >= COUNT)
    can = [r for r in rows if r["eligible"][name]]
    if not can:
        return dict(n=0, ok=None)
    w = weights(can)
    cover = sum(q * r["est"][est]["got"].get(name, 0) for q, r in zip(w, can)) / sum(q * r["eligible"][name] for q, r in zip(w, can))
    has = [r for r in rows if name in r["est"][est]["value"] and name in r["true"]]
    null = [r["est"][est]["null"][name] for r in rows if name in r["est"][est]["null"]]
    d = dict(cover=cover, n=len(can), runs=len(has), null=float(np.mean(null)) if null else None, nulls=len(null))
    if has:
        x = np.array([r["est"][est]["value"][name] - r["true"][name] for r in has])
        w = weights(has)
        d |= dict(err90=_wq(np.abs(x), w, 0.9), med=_wq(np.abs(x), w, 0.5), bias=float((w * x).sum() / w.sum()))
    why = [] if has else ["never given"]
    if has and d["err90"] > LIMIT[name]:
        why.append("error")
    if cover < COVER:
        why.append("coverage")
    if d["null"] is not None and d["null"] < NULL:
        why.append("null")
    return d | dict(ok=not why, why=", ".join(why))
