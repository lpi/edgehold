"""Validation runner. Limits live only in validation/criteria.json, frozen with validation/CRITERIA.md. A rung returns numbers; it never sets a limit.

A rung is a module in validate/rungs with IDS (the ids it owns) and run(ids) -> list of Result.
Rows with a "lock" are held out. Without --locked SET the rung scores them on development data and says split="dev"; opening locked files must go through
require_unlocked(SET). Rows with the same "group" pass or fail together, and a dumb model only counts against us if it passes the whole group; a row of a group that a
dumb model passes says so. --seen SET scores a set again after its one opening: split "seen", never held out (CRITERIA.md section 8)."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
import json
import math
import operator
import os
import pathlib
import pkgutil
import re
import subprocess
import time
from dataclasses import asdict, dataclass, field

from ..data import DATA

ROOT = pathlib.Path(__file__).resolve().parents[3]
CRITERIA = json.loads((ROOT / "validation/criteria.json").read_text())
SCRATCH = ROOT / "out/validation"  # default, not in git
RECORD = ROOT / "validation/results"  # --record: only the stream that owns the rung writes here
LOCKLOG = ROOT / "validation/locklog"
OPS = {"<=": operator.le, ">=": operator.ge, ">": operator.gt}
BAD = ("MISS", "CRASHED")


class LockedError(PermissionError):
    pass


class NotInThisCopy(FileNotFoundError):
    """The measurements a row needs are not in this copy, for example because their licence does not let us pass them on. The row then reads NOT SCORED and says so."""


@dataclass
class Result:
    """value None means the rung could not be scored; say why in note. baselines: dumb models scored the same way."""
    id: str
    value: float | None
    data: str = ""  # file names and SHA-256 prefixes, or "none"
    fitted: list = field(default_factory=list)  # every fitted parameter and the data it was fitted on
    baselines: dict = field(default_factory=dict)  # name -> value; in a group use the same names in every row
    spread: str = ""  # seeds, or the real-to-real spread
    blind_to: str = ""
    note: str = ""
    core: str = ""  # "a", "b" or "" if no core is involved
    split: str = "none"  # rows with a lock: "dev" or "locked". All others: "none"
    crashed: bool = False


def passes(id, value):
    c = CRITERIA[id]
    return value is not None and math.isfinite(value) and OPS[c["op"]](value, c["limit"])


def verdict(r):
    """PASS, MISS, WEAK (a dumb model passes too), CRASHED (counts as a miss), LOCKED, NO DATA (nothing to compare with exists), NOT SCORED (see note), INFO (diagnostic)."""
    c = CRITERIA[r.id]
    if r.crashed:
        return "CRASHED"
    if r.value is None:
        return r.note if r.note == "LOCKED" else "NO DATA" if c["kind"] == "no_data" else "NOT SCORED"
    if c["kind"] == "diagnostic":
        return "INFO"
    if not passes(r.id, r.value):
        return "MISS"
    return "WEAK" if "group" not in c and any(passes(r.id, v) for v in r.baselines.values()) else "PASS"


def passed_too(r):
    """Dumb models that pass this row as well. In a group they do not change the row's verdict (CRITERIA.md rule 1), but they must be named."""
    c = CRITERIA[r.id]
    return [] if c["kind"] == "diagnostic" or not passes(r.id, r.value) else [n for n, v in r.baselines.items() if passes(r.id, v)]


def group_verdicts(results):
    """One row per group, core and split. Missing members keep a group from passing."""
    out = []
    for g in dict.fromkeys(c["group"] for c in CRITERIA.values() if "group" in c):
        ids = [i for i, c in CRITERIA.items() if c.get("group") == g]
        for key in dict.fromkeys((r.core, r.split) for r in results if r.id in ids):
            rs = {r.id: r for r in results if r.id in ids and (r.core, r.split) == key}
            v = [verdict(r) for r in rs.values()]
            missing = [i for i in ids if i not in rs or rs[i].value is None and not rs[i].crashed]
            names = set().union(*(r.baselines for r in rs.values()))
            fooled = [n for n in names if not missing and all(passes(i, rs[i].baselines.get(n)) for i in ids)]
            verd = "MISS" if any(x in BAD for x in v) else "NOT SCORED" if missing else "WEAK" if fooled else "PASS"
            out.append(dict(id=g, value=None, verdict=verd, kind="group", op="", limit=float("nan"), core=key[0], split=key[1],
                            note="missing: " + ", ".join(missing) if missing else "also passed by: " + ", ".join(fooled) if fooled else ""))
    return out


def _git(*a):
    return subprocess.run(("git", "-C", str(ROOT), *a), capture_output=True, text=True)


def git_state():
    if os.environ.get("EDGEHOLD_COMMIT"):  # a cloud job gets the files without .git; whoever starts it says which commit they are
        return os.environ["EDGEHOLD_COMMIT"]
    dirty = _git("status", "--porcelain", "--", "src", "validation/criteria.json").stdout.strip()
    return _git("rev-parse", "--short=12", "HEAD").stdout.strip() + ("+dirty" if dirty else "")


def check_lock(name):
    """A locked set may be scored once. validation/locklog/NAME.md must be committed first and hold these lines:
    commit: HASH        the code that is scored; src/ and criteria.json must not have changed since
    fitted: ...         every fitted value, or "nothing"
    file: PATH SHA256   any number of parameter files"""
    if name not in {c.get("lock") for c in CRITERIA.values()} - {None}:
        raise LockedError(f"there is no locked set called {name}")
    p = LOCKLOG / f"{name}.md"
    text = p.read_text() if p.exists() else ""
    m = re.search(r"^commit: ([0-9a-f]{7,40})$", text, re.M)
    if not m or not re.search(r"^fitted: \S", text, re.M):
        raise LockedError(f"{p} needs a 'commit:' and a 'fitted:' line before the set is opened")
    if _git("status", "--porcelain", "--", "src", "validation").stdout.strip():
        raise LockedError("commit everything in src/ and validation/ first, the lock file included")
    if _git("diff", "--quiet", m[1], "HEAD", "--", "src", "validation/criteria.json").returncode:
        raise LockedError(f"the code changed since commit {m[1]}")
    for f, h in re.findall(r"^file: (\S+) ([0-9a-f]{64})$", text, re.M):
        if hashlib.sha256((ROOT / f).read_bytes()).hexdigest() != h:
            raise LockedError(f"{f} is not the file named in the lock log")
    if old := [f.name for i, c in CRITERIA.items() if c.get("lock") == name for f in RECORD.glob(f"{i}.*locked.json")]:
        raise LockedError(f"{name} has been scored already: {old}. A second scoring would make it development data")


UNLOCKED, REOPENED = set(), set()


def unlocked(name):
    """True during the one locked run of this set, and while it is reopened as seen data. Rungs use it to choose their data and to set split; the runner writes "seen" for a reopened set."""
    return name in UNLOCKED or name in REOPENED


@contextlib.contextmanager
def reopened(name):
    """Work on a locked set that has had its one scoring. Everything computed inside is SEEN data (CRITERIA.md section 8). A set without a recorded locked score stays shut."""
    if not any(f for i, c in CRITERIA.items() if c.get("lock") == name for f in RECORD.glob(f"{i}.*locked.json")):
        raise LockedError(f"{name} has not had its one locked scoring, so it cannot be opened as seen data")
    REOPENED.add(name)
    try:
        yield
    finally:
        REOPENED.discard(name)


def require_unlocked(name):
    """Call before opening a locked data set."""
    if not unlocked(name):
        raise LockedError(f"{name} is locked. Tune on development data; score it once with --locked {name} (validation/CRITERIA.md section 3)")


def rungs():
    from . import rungs as pkg
    return [importlib.import_module(f"{pkg.__name__}.{m.name}") for m in pkgutil.iter_modules(pkg.__path__)]


def _score(m, ids):
    try:
        return m.run(ids)
    except LockedError:
        return [Result(i, None, note="LOCKED") for i in ids]
    except FileNotFoundError as e:
        if isinstance(e, NotInThisCopy):
            return [Result(i, None, note=str(e)) for i in ids]
        if str(DATA) in (where := str(e.filename or e)):  # nobody has to download every open data set
            return [Result(i, None, note="needs an open data set that is not on this computer (data/SOURCES.md): " + where.replace(f"{DATA}/", "")) for i in ids]
        return [Result(i, None, note=f"{type(e).__name__}: {e}", crashed=True) for i in ids]
    except Exception as e:  # a crash is a miss that must be seen, not a reason to stop
        return [Result(i, None, note=f"{type(e).__name__}: {e}", crashed=True) for i in ids]


def with_history(path, row):
    """The numbers a recorded row had before, oldest first, so that a change of scoring never hides the old result."""
    if not path.exists():
        return row
    old = json.loads(path.read_text())
    was = {k: old.get(k) for k in ("value", "verdict", "commit", "spread")}
    same = old.get("verdict") == row["verdict"] and (old.get("value") == row["value"] or None not in (old.get("value"), row["value"]) and math.isclose(old["value"], row["value"], rel_tol=1e-6))
    return row | dict(history=old.get("history", []) + ([] if same else [was]))


def add_rivals(name, rivals, why):
    """Score more simple models beside a recorded row, NAME.json in validation/results. The value stays; the verdict can only become worse. The old verdict goes to the history."""
    p = RECORD / f"{name}.json"
    old = json.loads(p.read_text())
    r = Result(**{k: old[k] for k in Result.__dataclass_fields__})
    r.baselines = r.baselines | rivals
    if why not in r.note:
        r.note += f". {why}"
    row = with_history(p, old | asdict(r) | dict(verdict=verdict(r), passed_too=passed_too(r)))
    p.write_text(json.dumps(row, indent=1))
    return row


def run(ids=None, out=None, command="python -m edgehold validate"):
    """Score the given ids (or prefixes such as r2), write one JSON file each, return the rows."""
    out = out or SCRATCH
    want = [i for i in CRITERIA if not ids or any(i == x or i.startswith(x) for x in ids)]
    rows, results, done, state = [], [], set(), git_state()
    out.mkdir(parents=True, exist_ok=True)
    for m in rungs():
        mine = [i for i in m.IDS if i in want]
        for lock in dict.fromkeys(CRITERIA[i].get("lock") for i in mine):  # one set at a time, so a closed lock blanks only its own rows
            t, part = time.time(), [i for i in mine if CRITERIA[i].get("lock") == lock]
            for r in _score(m, part):
                if r.id not in part:
                    raise ValueError(f"{m.__name__} returned {r.id}, which was not asked for")
                if lock in REOPENED and r.split == "locked":
                    r.split = "seen"
                if r.value is not None and r.split != ("none" if lock is None else "seen" if lock in REOPENED else "locked" if lock in UNLOCKED else "dev"):
                    raise ValueError(f"{r.id}: split is {r.split!r}, which is not what was run")
                c = CRITERIA[r.id]
                row = asdict(r) | dict(verdict=verdict(r), passed_too=passed_too(r), limit=c["limit"], op=c["op"], kind="seen" if r.split in ("dev", "seen") and c["kind"] == "held_out" else c["kind"],
                                       commit=state, command=f"{command} {r.id}", seconds=round(time.time() - t, 1))
                name = ".".join(x for x in (r.id, r.core, r.split if lock else "") if x)
                if out == RECORD:
                    row = with_history(out / f"{name}.json", row)
                (out / f"{name}.json").write_text(json.dumps(row, indent=1))
                rows.append(row)
                results.append(r)
                done.add(r.id)
    rows += [dict(id=i, value=None, verdict="NOT BUILT", kind=CRITERIA[i]["kind"], op=CRITERIA[i]["op"], limit=CRITERIA[i]["limit"], note="", core="", split="") for i in want if i not in done]
    return sorted(rows, key=lambda r: list(CRITERIA).index(r["id"])) + group_verdicts(results)


def report():
    """The table from recorded results, without running anything. This is how locked numbers are quoted after their one run."""
    rows = [json.loads(p.read_text()) for p in sorted(RECORD.glob("*.json"))]
    results = [Result(**{k: r[k] for k in Result.__dataclass_fields__}) for r in rows]
    rows = [r | dict(passed_too=passed_too(q)) for r, q in zip(rows, results)]
    rows += [dict(id=i, value=None, verdict="NOT BUILT", kind=c["kind"], op=c["op"], limit=c["limit"], note="", core="", split="") for i, c in CRITERIA.items() if i not in {r["id"] for r in rows}]
    return sorted(rows, key=lambda r: list(CRITERIA).index(r["id"])) + group_verdicts(results)


def main(argv):
    p = argparse.ArgumentParser(prog="edgehold validate", description="Score rungs of the validation ladder.")
    p.add_argument("ids", nargs="*", help="rung ids or prefixes, e.g. r1 r4b.loss_total")
    p.add_argument("--record", action="store_true", help="write to validation/results; only for the stream that owns the rung")
    p.add_argument("--report", action="store_true", help="print the recorded results without running anything")
    p.add_argument("--locked", metavar="SET", help="the one scoring of a locked set (gs, beuken, phone, hrasko, faults); needs validation/locklog/SET.md; implies --record")
    p.add_argument("--seen", metavar="SET", help="score a set again that has had its one locked scoring, as seen data; ids choose among its rows, none = all of them")
    a = p.parse_args(argv)
    if a.report:
        rows = report()
    elif a.locked:
        if a.ids:
            p.error("--locked scores all rows of its set together; give no ids")
        check_lock(a.locked)
        UNLOCKED.add(a.locked)
        try:
            rows = run([i for i, c in CRITERIA.items() if c.get("lock") == a.locked], RECORD, f"python -m edgehold validate --locked {a.locked} #")
        finally:
            UNLOCKED.discard(a.locked)
    elif a.seen:
        mine = [i for i, c in CRITERIA.items() if c.get("lock") == a.seen]
        with reopened(a.seen):
            rows = run([i for i in mine if not a.ids or i in a.ids], RECORD if a.record else SCRATCH, f"python -m edgehold validate --seen {a.seen}")
    else:
        rows = run(a.ids, RECORD if a.record else SCRATCH)
    for r in rows:
        v = "-" if r["value"] is None else f"{r['value']:.4g}"
        lim = "" if r["kind"] == "group" else f"{r['op']} {r['limit']:g}"
        too = f"[a simple model passes this row too: {', '.join(r['passed_too'])}] " if r.get("passed_too") else ""
        print(f"{r['verdict']:10s} {r['id']:22s} {r['core']:2s} {r['split']:6s} {v:>10s} {lim:10s} {r['kind']:12s} {too}{r['note']}")
    return int(any(r["verdict"] in BAD for r in rows))
