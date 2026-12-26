"""The library of runs on disk: build, list, load. Files are Motion .npz; manifest.json says what each one is. Nothing large goes into git."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
from concurrent.futures import ProcessPoolExecutor
from dataclasses import fields

import numpy as np

from ...data import DATA
from ...motion import Motion
from .cases import CASES, CONDITIONS, MIXED, QUIET, STRENGTHS, WASHOUT

ROOT = DATA / "derived/runs"
RATE = 104.0
# The split is by SOURCE. "edited" was meant as a test source, but by the end of round 1 metrics and attitude had constants chosen on it: treat it as development data.
# The only faults that no estimator and no coach has met are those made from skiers D and E (CRITERIA.md section 8), and they are not in this library.
ROLES = {"drawn": "tune", "edited": "test", "simulated": "test"}
ABOUT = {
    "drawn": "Drawn curves with exact derivatives. No physics. Good for tuning code, no evidence about skiing.",
    "edited": "Real giant slalom of 3 instructors (A, B, C) with one thing changed. Real timing and wobble; the change itself is ours. Used for tuning since round 1, so not unseen.",
    "simulated": "b1-skier-sim: skier and skis on snow, faults made by one number in its controller.",
}
SKIERS, RUNS = 80, 3


def partner_conditions(source, case):
    """Conditions of the healthy run that belongs to a case."""
    if source == "simulated":
        from .simulated import PARTNER
        return PARTNER.get(case)
    return CASES[case][5]


def make(source, case, strength=0.5, seed=0, run=0, **kw):
    """One run from any source as a Motion with labels."""
    if source == "drawn":
        from . import draw_cases as mod
    elif source == "edited":
        from . import edited as mod
    elif source == "simulated":
        from . import simulated as mod
    else:
        raise ValueError(f"unknown source {source!r}: drawn, edited or simulated")
    return mod.make(case, strength, seed, run, **kw)


def run_id(source, case, strength, seed, run, conditions):
    name = {v: k for k, v in STRENGTHS.items()}.get(strength, f"{strength:.2f}")
    mid = conditions if case == "healthy" else name if case in CASES else ""
    return "-".join(x for x in (source, case, mid, f"{seed:03d}", str(run)) if x)


def tasks(source, skiers=SKIERS, runs=RUNS):
    """(case, strength, seed, run, conditions) of a full library. A skier keeps one strength for a case, so three runs in a row show the same fault."""
    if source == "simulated":
        from .simulated import HEALTHY, PARTNER
        out = [("healthy", 0.0, s, r, c) for c in HEALTHY for s in range(skiers) for r in range(runs)]
        return out + [(case, (0.0, 0.5, 1.0, 1.0)[s % 4], s, r, c) for case, c in PARTNER.items() for s in range(skiers) for r in range(runs)]
    out = [("healthy", 0.0, s, r, c) for c in CONDITIONS for s in range(skiers) for r in range(runs)]
    for case, spec in CASES.items():
        if case != "healthy":
            out += [(case, (0.0, 0.5, 1.0, 1.0)[s % 4], s, r, spec[5]) for s in range(skiers) for r in range(runs)]
    if source == "drawn":
        out += [(case, 0.0, s, 0, "") for case in (*QUIET, *MIXED) for s in range(max(1, skiers // 2))]
    return out


def write(m, path):
    """Single precision except time and position: 1e-7 relative, far below any sensor. The same motion always gives the same bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for f in fields(m):
        x = getattr(m, f.name)
        if isinstance(x, np.ndarray) and f.name not in ("t", "p", "com"):
            setattr(m, f.name, x.astype(np.float32))
    m.save(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def commit():
    if os.environ.get("EDGEHOLD_COMMIT"):  # on a machine without the git folder
        return os.environ["EDGEHOLD_COMMIT"]
    g = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True, cwd=pathlib.Path(__file__).parent).stdout.strip()
    return g("rev-parse", "HEAD") + ("-dirty" if g("status", "--porcelain", "-uno") else "")


def _one(a):
    source, root, rate, head, (case, strength, seed, run, conditions), *attempt = a
    name = run_id(source, case, strength, seed, run, conditions)
    more = dict(conditions=conditions) if case == "healthy" else {}
    if attempt:
        name, more = f"{name}-draw{attempt[0]}", more | dict(first_attempt=attempt[0])
    try:
        m = make(source, case, strength, seed, run, rate=rate, **more)
    except (RuntimeError, ValueError, FileNotFoundError) as e:
        return dict(id=name, failed=f"{type(e).__name__}: {e}")
    m.meta["commit"] = head
    path = root / source / case / f"{name}.motion.npz"
    k = m.meta
    e = dict(id=name, source=source, role=ROLES[source], case=case, is_fault=k["is_fault"], strength=strength if case in CASES else None, named=k.get("named"), amount=k.get("amount"),
             conditions=conditions or None, skier=k.get("skier", seed), seed=seed, run=run, flat_reference=k.get("flat_reference", False), attempt=k.get("attempt", 0),
             healthy=run_id(source, "healthy", 0.0, seed, run, partner_conditions(source, case)) if case in CASES and case != "healthy" else None, base=k.get("base"),
             path=str(path.relative_to(root)), truth=k["truth"], commit=head)
    e["sha256"] = write(m, path)
    e["bytes"] = path.stat().st_size
    return e


def build(source, root=ROOT, jobs=4, rate=RATE, skiers=SKIERS, runs=RUNS, say=print, only=None):
    """only: cases to make again; everything else in the library stays."""
    root = pathlib.Path(root)
    (root / source).mkdir(parents=True, exist_ok=True)
    todo = [(source, root, rate, commit(), t) for t in tasks(source, skiers, runs) if not only or t[0] in only]
    old = json.loads((root / source / "index.json").read_text()) if only else dict(runs=[], failed=[])
    names = {run_id(source, *t[4]) for t in todo}
    out, bad = [], [f for f in old["failed"] if f["id"] not in names]
    with ProcessPoolExecutor(jobs) as ex:
        for i, e in enumerate(ex.map(_one, todo, chunksize=4)):
            (bad if "failed" in e else out).append(e)
            if i % 200 == 199:
                say(f"  {source}: {i + 1} of {len(todo)}, {len(bad)} failed", flush=True)
    out = [e for e in old["runs"] if e["id"] not in names] + out
    out += pair_up(out, source, root, rate)
    (root / source / "index.json").write_text(json.dumps(dict(runs=out, failed=bad), indent=0))
    return merge(root)


def pair_up(runs, source, root, rate):
    """A partner must share every random draw. Where a run needed another draw than the healthy run of that skier, make a healthy run with that same draw."""
    ids, extra = {e["id"]: e for e in runs}, []
    for e in runs:
        if e["case"] not in CASES or e["case"] == "healthy":
            continue
        cond = partner_conditions(source, e["case"])
        want = run_id(source, "healthy", 0.0, e["seed"], e["run"], cond)
        if ids.get(want, dict(attempt=-1))["attempt"] != e["attempt"]:
            want = f"{want}-draw{e['attempt']}"
            if want not in ids:
                h = _one((source, root, rate, commit(), ("healthy", 0.0, e["seed"], e["run"], cond), e["attempt"]))
                if "failed" not in h and h["attempt"] == e["attempt"]:
                    ids[want] = h
                    extra.append(h)
        e["healthy"] = want if want in ids else None
    return extra


def _again(a):
    root, rate, e = a
    task = (e["case"], e["strength"] or 0.0, e["seed"], e["run"], e["conditions"] or "")
    r = _one((e["source"], root, rate, e["commit"], task, *([e["attempt"]] if "-draw" in e["id"] else [])))
    return e["id"], r.get("sha256") == e["sha256"]


def repair(root=ROOT, jobs=4, rate=RATE):
    """Make every file that the manifest names and the disk lacks. Returns (number made, ids whose bytes are not those of the manifest)."""
    root = pathlib.Path(root)
    lost = [e for e in manifest(root)["runs"] if not (root / e["path"]).exists()]
    with ProcessPoolExecutor(jobs) as ex:
        res = list(ex.map(_again, [(root, rate, e) for e in lost], chunksize=4))
    return len(res), [i for i, same in res if not same]


def merge(root=ROOT):
    root = pathlib.Path(root)
    runs, failed = [], []
    for s in ROLES:
        p = root / s / "index.json"
        if p.exists():
            d = json.loads(p.read_text())
            runs += d["runs"]
            failed += d["failed"]
    man = dict(format="edgehold-runs-1", sources={s: dict(role=ROLES[s], about=ABOUT[s], runs=sum(e["source"] == s for e in runs)) for s in ROLES},
               rule="Split by source. Tune on role 'tune', quote results on role 'test'. healthy = id of the partner run: same skier, same draws, without the change.",
               counts={c: {s: sum(e["case"] == c and e["source"] == s for e in runs) for s in ROLES} for c in (*CASES, *QUIET, *MIXED)}, failed=failed, runs=runs)
    tmp = root / "manifest.json.tmp"
    tmp.write_text(json.dumps(man, indent=0))
    tmp.replace(root / "manifest.json")
    return man


def manifest(root=ROOT):
    return json.loads((pathlib.Path(root) / "manifest.json").read_text())


def select(root=ROOT, **want):
    """Manifest entries, for example select(source='drawn', case='stem', strength=1.0)."""
    return [e for e in manifest(root)["runs"] if all(e.get(k) == v for k, v in want.items())]


def load(entry, root=ROOT):
    """Motion of a manifest entry or id."""
    if isinstance(entry, str):
        entry = next(e for e in manifest(root)["runs"] if e["id"] == entry)
    return Motion.load(pathlib.Path(root) / entry["path"])


def check(root=ROOT, hashes=True):
    """Problems found in a library, and one line of numbers per case and source: the run's own truth against its healthy partner."""
    root, man = pathlib.Path(root), manifest(root)
    by = {e["id"]: e for e in man["runs"]}
    bad, lines = [f"{f['id']}: {f['failed']}" for f in man["failed"]], []
    gone = [e["id"] for e in man["runs"] if not (root / e["path"]).exists()]
    bad += [f"{i}: file is missing" for i in gone]
    if hashes:
        gone = set(gone)
        bad += [f"{e['id']}: file does not match its hash" for e in man["runs"] if e["id"] not in gone and hashlib.sha256((root / e["path"]).read_bytes()).hexdigest() != e["sha256"]]
    key = dict(stem="lag_flat_s", stem_push="opening_deg", stem_one_side="lag_flat_s", wedge="toe_in_deg", safety_wedge="toe_in_deg", flat_inside="inside_ratio", uneven_rhythm="rhythm_cv", brake_on_purpose="attack_deg",
               speed_only="speed_mps", asymmetry="lr_edge_diff_deg", **{k: "late_swing_deg" for k in WASHOUT})
    for src in ROLES:
        for case in (*CASES, *QUIET, *MIXED):
            es = [e for e in man["runs"] if e["source"] == src and e["case"] == case]
            if not es:
                continue
            pairs = [(e, by[e["healthy"]]) for e in es if e["healthy"]]
            if case in CASES and case != "healthy":
                bad += [f"{e['id']}: no healthy partner" for e in es if not e["healthy"]]
                if case != "speed_only":
                    bad += [f"{a['id']}: speed {a['truth']['speed_mps']:.1f} against {b['truth']['speed_mps']:.1f} m/s" for a, b in pairs if abs(a["truth"]["speed_mps"] / b["truth"]["speed_mps"] - 1) > .08]
            k = key.get(case, "speed_mps")
            v = lambda q: np.median([x["truth"][k] for x in q if x["truth"][k] is not None] or [np.nan])
            row = f"{src:9s} {case:16s} {len(es):4d} runs  {sum(e['truth']['turns'] for e in es):5d} turns"
            if pairs and case in key:
                row += f"  {k}: " + ", ".join(f"{n} {v([a for a, _ in pairs if a['strength'] == x]):.2f} (healthy {v([b for a, b in pairs if a['strength'] == x]):.2f})" for n, x in STRENGTHS.items() if any(a["strength"] == x for a, _ in pairs))
            lines.append(row)
    return bad, lines
