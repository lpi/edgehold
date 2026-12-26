"""Development bench for coaching faults: the days of b2-scoring's panel (same motions, seeds, grades, Red), rendered once and analysed as often as the code changes. Not a pytest file, not a score.
python tests/metrics/bench.py render N [WORDS]     N days per case and source; makes out/bench/*.pkl. WORDS keep only cases whose name holds one of them
python tests/metrics/bench.py analyse TAG [WORDS]  -> out/bench_TAG.jsonl, one line per day with every value, its truth and the card
python tests/metrics/bench.py table TAG [TAG2...]  recall and false cues by source and grade; errors against the truth"""
import collections
import json
import os
import pathlib
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor

for v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(v, "1")
import numpy as np  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).parent))
OUT = pathlib.Path(os.environ.get("BENCH", "out/bench"))
GRADES = ("g2", "g3", "g4", "g5", "band")
TRUE = ("turn_count", "turn_duration_s", "rhythm_cv", "edge_travel_deg", "boot_lag_s", "inside_ski_slope", "wedge_deg", "lr_edge_diff_deg")
FAULTS = ("stem", "flat_inside", "uneven_rhythm", "wedge")
QUIET = ("healthy", "speed_only", "strap", "brake_on_purpose", "safety_wedge")
RULE = dict(stem="boot_lag", flat_inside="inside_ski", uneven_rhythm="rhythm", wedge="wedge")


def days(n):
    """The days of b2-scoring's panel: n per case from edited real motion, half as many drawn."""
    from edgehold.validate.saboteurs.panel import jobs
    return jobs("edited", n, band=n // 4) + jobs("drawn", max(4, n // 2), band=n // 8)


def make(job):
    from truth import reference

    from edgehold.sim import scenarios
    from edgehold.sim.render import render
    from edgehold.validate.rungs.r6_coach import RED_SENSOR, _ensure_gs_path, flat_reference_motion
    from edgehold.validate.saboteurs.panel import specs
    _ensure_gs_path()
    p = OUT / f"{job['id']}-{job['grade']}.pkl"
    if p.exists():
        return
    red = dict(items=list(RED_SENSOR), **(dict(strap_roll_deg=job["strap"]) if "strap" in job else {}))
    runs, setup, seed = [], None, job["noise"]
    try:
        for i, (case, x, run, cond) in enumerate(specs(job)):
            m = scenarios.make(job["source"], case, x, job["seed"], run, rate=104.0, conditions=cond)
            r = render(m, grade=job["grade"], seed=seed + (10007 * (i + 1) if setup else 0), session="day", **(dict(setup=setup) if setup else dict(red=red)))
            setup = setup or r.truth["setup"]
            q = reference(r.motion)[1]
            runs.append((r.skr, {k: q[k].value if q[k].valid else None for k in TRUE}))
        flat = render(flat_reference_motion(), grade=job["grade"], seed=seed + 99991, setup=setup, session="day").skr if job["flat"] else None
    except Exception as e:
        print(job["id"], type(e).__name__, e, flush=True)
        return
    p.write_bytes(pickle.dumps(dict(name=job["id"], case=job["case"], source=job["source"], grade=job["grade"], runs=runs, flat=flat)))


def analyse(p):
    from edgehold.analysis import align, attitude, pipeline
    if os.environ.get("COACH"):  # another version of coach/rules.py, to try a change that belongs to somebody else
        import importlib.util
        import edgehold.coach
        spec = importlib.util.spec_from_file_location("edgehold.coach.rules", os.environ["COACH"])
        sys.modules["edgehold.coach.rules"] = edgehold.coach.rules = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(edgehold.coach.rules)
        os.environ["COACH"] = ""
    from edgehold.coach.cards import card
    from edgehold.recording import read_skr
    d = pickle.loads(p.read_bytes())
    mount, hist, out = None, [], []
    if d["flat"]:
        a, b = read_skr(d["runs"][0][0]), read_skr(d["flat"])
        m = attitude.learn_mount([a, b], [align.align(a), align.align(b)])
        mount = m if m and all(v.get("reference") == "flat" for v in m.values()) else None
    for i, (skr, true) in enumerate(d["runs"]):
        got = pipeline.analyse(read_skr(skr), hist, mount if i == 0 else None)
        if not got:
            out.append(dict(true=true, card="no report"))
            continue
        r = got[-1]
        c = card(r, hist)
        hist = hist + got
        out.append(dict(true=true, card=c.rule_id if c.state == "focus" else c.state, ref=r.reference, slope=r.slope_deg, checks=[k.code for k in getattr(r, "checks", [])], received=r.received, turns=len(r.turns),
                        val={k: q.value if q.valid else q.reason for k, q in r.metrics.items()}, n={k: q.n for k, q in r.metrics.items()}, sd={k: q.sd for k, q in r.metrics.items()},
                        levels={k: (v.state, v.value, v.limit) for k, v in r.levels.items()}, changes={k: (v.state, v.delta, v.limit) for k, v in r.changes.items()}))
    return dict(name=d["name"], case=d.get("case") or d["name"].split("-")[0].replace("null", "healthy"), source=d["source"], grade=d["grade"], runs=out)


def rows(tag):
    return [json.loads(x) for x in open(f"out/bench_{tag}.jsonl")]


def table(tag):
    cell = collections.defaultdict(list)
    for d in rows(tag):
        last = d["runs"][-1]["card"]
        hit = last == RULE[d["case"]] if d["case"] in FAULTS else last in RULE.values()
        for g in (d["grade"], "all"):
            cell[d["case"], d["source"], g].append((hit, last))
    print(f"\n{tag}: share of days, last card. faults: found (other cue); others: any cue")
    for case in (*FAULTS, *QUIET):
        for s in ("drawn", "edited"):
            if (case, s, "all") in cell:
                c = collections.Counter(x for _, x in cell[case, s, "all"])
                print(f"{case:17s} {s:7s} " + " ".join(f"{g} {100 * np.mean([h for h, _ in cell[case, s, g]]):4.0f}%" if cell.get((case, s, g)) else f"{g}    - " for g in (*GRADES, "all")),
                      f"n {len(cell[case, s, 'all'])}", dict(c))


def errors(tag):
    print(f"\n{tag}: value given in / median error / 90 % of absolute errors, all runs of all days")
    e, n = collections.defaultdict(list), collections.Counter()
    for d in rows(tag):
        for r in d["runs"]:
            for k in ("turn_duration_s", "rhythm_cv", "edge_travel_deg", "boot_lag_s", "inside_ski_slope"):
                if r["true"].get(k) is None:
                    continue
                for g in (d["grade"], "all"):
                    n[d["source"], k, g] += 1
                    v = r.get("val", {}).get(k)
                    if isinstance(v, float):
                        e[d["source"], k, g].append(v - r["true"][k])
    for (s, k, g), m in sorted(n.items()):
        x = np.array(e[s, k, g] or [np.nan])
        print(f"{s:7s} {k:17s} {g:4s} {100 * len(e[s, k, g]) / m:4.0f}%  {np.median(x):+.3f}  {np.percentile(abs(x), 90):.3f}")


if __name__ == "__main__":
    todo, a = sys.argv[1], sys.argv[2:]
    jobs = int(os.environ.get("JOBS", 5))
    if todo == "render":
        OUT.mkdir(parents=True, exist_ok=True)
        with ProcessPoolExecutor(jobs) as ex:
            list(ex.map(make, [d for d in days(int(a[0])) if not a[1:] or any(w in d["id"] for w in a[1:])]))
    elif todo == "analyse":
        ps = sorted(p for p in OUT.glob("*.pkl") if not a[1:] or any(w in p.name for w in a[1:]))
        with ProcessPoolExecutor(jobs) as ex, open(f"out/bench_{a[0]}.jsonl", "w") as f:
            for x in ex.map(analyse, ps):
                f.write(json.dumps(x, default=float) + "\n")
                f.flush()
    else:
        for t in a:
            table(t)
            errors(t)
