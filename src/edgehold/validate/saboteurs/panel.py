"""One command that says which faults the whole chain finds and how often it speaks up for nothing.

    python -m edgehold.validate.saboteurs.panel                          drawn and edited runs, about 9 minutes on 5 cores (cloud run)
    python -m edgehold.validate.saboteurs.panel --source edited --days 20 --workers 2 --only stem flat_inside      a quick look
    python -m edgehold.validate.saboteurs.panel --from out/panel.jsonl   print the table again

Four faults and five cases that must stay quiet. A day is three runs with one mounting (rhythm: three healthy runs, then an uneven one) through sensor model, analysis and
coach; only the card after the last run is judged: right cue, wrong cue (any other technique cue), or silent. Beside it stands how far the fault got: `given` = the analysis
gave the number, `found` = it called the fault present, `cue` = the coach said it. A fault that is given but not found is lost in the metric, one that is found but not said is lost in the coach.

Edited runs come from skiers A, B and C and are development data: metrics, attitude and coach were tuned on them. The same days made from skiers D and E are the rows r6.fresh_*
(rungs/r6_coach.py), opened once by `validate --locked faults`; CRITERIA.md section 8 fixes them. That one run may be computed in parts on the cloud machine, after the lock log is
committed: --fresh K/M writes out/fresh/locked_K.jsonl, stamped with the commit named in the log, and `validate --locked faults` takes only days with that stamp."""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import pathlib
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor

for _env in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_env, "1")

import numpy as np

FAULTS = {"stem": "boot_lag_s", "flat_inside": "inside_ski_slope", "wedge": "wedge_deg", "uneven_rhythm": "rhythm_cv"}  # fault -> the number that must show it
QUIET = {"healthy": 0.05, "speed_only": 0.05, "strap": 0.05, "brake_on_purpose": 0.02, "safety_wedge": 0.02}  # case -> largest share of days with a cue (criteria.json, r6.*)
GRADES = ("g2", "g3", "g4", "g5")
STRAPS = (-10.0, -5.0, 5.0, 10.0, 20.0)
BAND = "band"  # shown beside the others, never counted
FRESH_SEED, FRESH_DAYS, FRESH_BAND = 1000, 100, 25


def jobs(source="edited", days=100, people="ABC", seed0=0, band=0, only=(), grades=GRADES):
    """One dict per day. Each grade gets an equal block of seeds, so skier and mirror image do not go with the grade. band: extra days per fault with the Band 10 grade."""
    out = []
    for c, case in enumerate((*FAULTS, *QUIET)):
        if only and case not in only:
            continue
        for i in range(days + (band if case in FAULTS else 0)):
            seed = seed0 + i
            d = dict(id=f"{source}-{people}-{case}-{i}", source=source, people=people, case=case, seed=seed, noise=2_000_000 + 10_000 * c + seed, grade=grades[i * len(grades) // days] if i < days else BAND,
                     flat=case in ("wedge", "safety_wedge") and source == "edited")
            if case == "strap":
                d["strap"] = STRAPS[i % len(STRAPS)]
            if case == "uneven_rhythm" and people == "DE" and seed % 2 == 0 and seed // 4 % 2:  # skier D, every other time: runs D2 and D3, left boot only
                d["one_leg"] = True
            out.append(d)
    return out


def specs(job):
    """[(case, strength, run, conditions)] of the day."""
    case = job["case"]
    if case == "uneven_rhythm":
        return [("healthy", 0.0, r, "normal") for r in range(3)] + [(case, 1.0, 0, None)]
    if case in ("healthy", "strap"):
        return [("healthy", 0.0, r, "normal") for r in range(3)]
    if case == "speed_only":
        return [("healthy", 0.0, 0, "normal"), ("healthy", 0.0, 1, "normal"), (case, 1.0, 2, None)]
    return [(case, 1.0, r, None) for r in range(3)]


def one_day(job):
    from ...sim import scenarios
    from ..rungs import r6_coach as R
    more = {k: v for k, v in (("people", job["people"]), ("one_leg", job.get("one_leg", False))) if job["source"] == "edited"}
    ms = [scenarios.make(job["source"], case, x, job["seed"], run, rate=104.0, conditions=cond, **more) for case, x, run, cond in specs(job)]
    red = dict(items=list(R.RED_SENSOR), **({"strap_roll_deg": job["strap"]} if "strap" in job else {}))
    boots = ms[0].meta["usable_boots"] if job.get("one_leg") else None
    reports, errors = R._analyse_day(ms, job["grade"], job["noise"], red, job["flat"], boots=boots)
    rep, hist = reports[-1], [r for r in reports[:-1] if r is not None]
    row = {k: job[k] for k in ("id", "source", "people", "case", "seed", "grade", "commit") if k in job} | dict(skier=ms[0].meta.get("skier", job["seed"]), errors=errors, right=0, wrong=0, never=[0, 0], always=[0, 0], rule="no report")
    if rep is None:
        return row | (dict(always=[1, 0]) if job["case"] in FAULTS else dict(always=[0, 1]))
    coach, label = R.load_coach()
    for name, card in (("", coach(rep, hist)), ("never", R.never_advise(rep, hist)), ("always", R.always_advise(rep, hist))):
        spoke = R.is_technique_cue(card)
        right = job["case"] in FAULTS and R.matches_fault(card, job["case"])
        if name:
            row[name] = [int(right), int(spoke and not right)]
        else:
            row.update(right=int(right), wrong=int(spoke and not right), rule=card.rule_id, coach=label)
    row.update(reference=rep.reference, slope_deg=rep.slope_deg, alarm=int(any(R.is_sensor_alarm(coach(r, [x for x in reports[:i] if x is not None]), r) for i, r in enumerate(reports) if r is not None)))
    if job["case"] in FAULTS:
        name = FAULTS[job["case"]]
        m = rep.metrics.get(name)
        given = m is not None and m.valid
        state = (rep.changes if name == "rhythm_cv" else rep.levels).get(name)
        row.update(given=int(given), value=float(m.value) if given else None, why="" if given else m.reason if m else "not built", state=state.state if state else "none", found=int(bool(state) and state.state in ("present", "up")))
    return row


def _open(sets):
    """Worker processes start empty: tell them which sets the parent has opened."""
    from .. import api
    api.UNLOCKED.update(sets)


def run(todo, workers=5, out=None, say=lambda x: print(x, file=sys.stderr, flush=True)):
    """Rows of all days. With out (a .jsonl file) finished days are kept and not done again."""
    from .. import api
    done, t = {}, time.time()
    if out:
        out = pathlib.Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            done = {r["id"]: r for r in map(json.loads, out.read_text().splitlines())}
    left = [j for j in todo if j["id"] not in done]
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn"), initializer=_open, initargs=(tuple(api.UNLOCKED),)) as ex:
        for i, r in enumerate(ex.map(one_day, left)):
            done[r["id"]] = r
            if out:
                with open(out, "a") as f:
                    f.write(json.dumps(r) + "\n")
            if i % 100 == 99:
                say(f"  {i + 1} of {len(left)} days, {time.time() - t:.0f} s")
    return [done[j["id"]] for j in todo]


def lock_commit():
    """The commit that validation/locklog/faults.md names, 12 digits."""
    from .. import api
    p = api.LOCKLOG / "faults.md"
    m = re.search(r"^commit: ([0-9a-f]{12,40})$", p.read_text(), re.M) if p.exists() else None
    if not m:
        raise api.LockedError("validation/locklog/faults.md with a 'commit:' line comes first (CRITERIA.md section 8)")
    return m[1][:12]


def fresh_jobs():
    return jobs("edited", FRESH_DAYS, people="DE", seed0=FRESH_SEED, band=FRESH_BAND)


def fresh_part(part, workers):
    """One part of the one scoring of D and E."""
    from .. import api
    k, m = map(int, part.split("/"))
    head = lock_commit()
    if api.git_state() != head:
        raise api.LockedError(f"this copy is {api.git_state()}, the lock log names {head}")
    api.UNLOCKED.add("faults")
    return run([j | dict(commit=head) for j in fresh_jobs()[k::m]], workers, f"out/fresh/locked_{k}.jsonl")


def fresh_rows(workers):
    """All days of D and E: the parts that are there, checked, and whatever is missing."""
    head, rows = lock_commit(), {}
    for f in sorted(pathlib.Path("out/fresh").glob("locked_*.jsonl")):
        for r in map(json.loads, f.read_text().splitlines()):
            if r["commit"] != head:
                raise ValueError(f"{f} holds days of commit {r['commit']}, the lock log names {head}")
            rows[r["id"]] = r
    todo = [j | dict(commit=head) for j in fresh_jobs()]
    left = [j for j in todo if j["id"] not in rows]
    rows |= {r["id"]: r for r in (run(left, workers, "out/fresh/locked_rest.jsonl") if left else [])}
    return [rows[j["id"]] for j in todo]


def share(rows, key):
    return float(np.mean([r[key] for r in rows])) if rows else float("nan")


def score(rows, who=""):
    """The three numbers of r6.fresh_*, counted grades only. who: "" for the coach, "never" or "always" for the dumb ones."""
    q = [r for r in rows if r["grade"] != BAND]
    pick = lambda r: (r["right"], r["wrong"]) if not who else r[who]
    mean = lambda case, i: float(np.mean([pick(r)[i] for r in q if r["case"] == case])) if any(r["case"] == case for r in q) else float("nan")
    return dict(recall=min(mean(f, 0) for f in FAULTS), false=max(mean(c, 1) for c in ("healthy", "speed_only", "strap")), blame=max(mean(c, 1) for c in ("brake_on_purpose", "safety_wedge")))


def table(rows):
    """Markdown: per source, faults then quiet cases, by grade."""
    pc = lambda v: "–" if not np.isfinite(v) else f"{100 * v:.0f}"
    L = []
    for src in dict.fromkeys((r["source"], r["people"]) for r in rows):
        q = [r for r in rows if (r["source"], r["people"]) == src]
        grades = [g for g in (*GRADES, BAND) if any(r["grade"] == g for r in q)]
        name = src[0] + (f", skiers {', '.join(src[1])}" if src[0] == "edited" else "")
        faults, quiet = ([c for c in d if any(r["case"] == c for r in q)] for d in (FAULTS, QUIET))
        if faults:
            L += [f"### Faults, {name}: % of days (needed: 80 % right for every fault)", "", "| Fault | days | number given | fault found | **right cue** | wrong cue | silent | " + " | ".join(f"right, {g}" for g in grades) + " |", "|---" * (7 + len(grades)) + "|"]
            for f in faults:
                x = [r for r in q if r["case"] == f and r["grade"] != BAND]
                a, b = share(x, "right"), share(x, "wrong")
                g = [share([r for r in q if r["case"] == f and r["grade"] == k], "right") for k in grades]
                num = lambda key: pc(float(np.mean([r.get(key, 0) for r in x])) if x else float("nan"))
                L.append(f"| {f} | {len(x)} | {num('given')} | {num('found')} | **{pc(a)}** | {pc(b)} | {pc(1 - a - b)} | " + " | ".join(map(pc, g)) + " |")
        if quiet:
            L += ["", f"### No fault, {name}: % of days with a technique cue", "", "| Case | days | limit | **false cue** | " + " | ".join(grades) + " | which rules |", "|---" * (5 + len(grades)) + "|"]
            for c in quiet:
                x = [r for r in q if r["case"] == c]
                rules = {}
                for r in x:
                    if r["wrong"]:
                        rules[r["rule"]] = rules.get(r["rule"], 0) + 1
                L.append(f"| {c} | {len(x)} | {100 * QUIET[c]:.0f} | **{pc(share(x, 'wrong'))}** | " + " | ".join(pc(share([r for r in x if r["grade"] == g], "wrong")) for g in grades) + f" | {', '.join(f'{k} {v}' for k, v in rules.items())} |")
        bad = sum(bool(r["errors"]) for r in q)
        alarm = {c: sum(r.get("alarm", 0) for r in q if r["case"] == c) for c in (*FAULTS, *QUIET)}
        L += ["", f"False sensor alarms (slipped, moved, left and right; nothing of the kind ever happens here), days: {', '.join(f'{c} {n}' for c, n in alarm.items() if n) or 'none'}."]
        L += ["", f"Days without a report: {sum(r['rule'] == 'no report' for r in q)}. Days in which the analysis crashed: {bad}.", ""]
        lost = {}
        for r in q:
            if r.get("given") == 0:
                lost[(r["case"], r["why"])] = lost.get((r["case"], r["why"]), 0) + 1
        if lost:
            L += ["Why numbers were withheld: " + "; ".join(f"{c}: {w} ({n})" for (c, w), n in sorted(lost.items(), key=lambda z: -z[1])[:8]) + ".", ""]
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description="Recall per fault and false cues per case, by motion source and sensor grade.")
    p.add_argument("--source", choices=("edited", "drawn", "both"), default="both")
    p.add_argument("--days", type=int, default=36, help="days per case for edited runs; drawn runs, which are slower, get half")
    p.add_argument("--band", type=int, default=8, help="extra days per fault with the grade 'band'")
    p.add_argument("--only", nargs="*", default=(), help=f"cases: {', '.join((*FAULTS, *QUIET))}")
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--out", default="out/panel.jsonl", help="finished days; delete it after changing code")
    p.add_argument("--fresh", metavar="K/M", help="part K of M of the one scoring of skiers D and E; needs the committed lock log")
    p.add_argument("--from", dest="read", help="only print the table of this file")
    a = p.parse_args(argv)
    if a.fresh:
        print(len(fresh_part(a.fresh, a.workers)), "days done")  # no table: the numbers come out once, together
        return 0
    if a.read:
        rows = [json.loads(x) for x in pathlib.Path(a.read).read_text().splitlines()]
    else:
        if pathlib.Path(a.out).exists():
            print(f"{a.out} exists: days in it are not done again. Delete it if the code changed.", file=sys.stderr)
        todo = []
        if a.source != "drawn":
            todo += jobs("edited", a.days, band=a.band, only=a.only)
        if a.source != "edited":
            todo += jobs("drawn", max(4, a.days // 2), band=a.band // 2, only=a.only)
        rows = run(todo, a.workers, a.out)
    print(table(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
