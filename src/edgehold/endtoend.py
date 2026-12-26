"""python -m edgehold endtoend: simulate runs, record them with made-up sensors, analyse and coach the recordings, and score every number against the truth.

One chain, the same code as on the phone from the .skr file on:
    motion -> sensor model -> .skr -> analysis -> RunReport -> coach -> ReviewCard,   and beside it   motion -> truth -> comparison.

Ten seeds, not one: until 26 December 2026 the report showed seed 7 alone, the only one of ten in which every edge travel and every boot lag was within its limit
(CRITERIA.md section 8). Each seed has four days, each one skier with one mounting:
    drawn     smooth curves with exact derivatives, six runs with a known fault in some
    skidding  the same six runs by a skier who skids: the first ten drawn skiers of that kind from number 100 up
    physics   b1-skier-sim's skier on two skis in snow, core A: carving, skidding, braking. Several minutes of CPU each, so the motions are kept and used again
    real      the measured giant slalom of instructor A through the same made-up sensor. Only where the open data are (EDGEHOLD_DATA)

Everything here is verification of our own chain. It says nothing about real snow, and nothing about a real band."""
from __future__ import annotations

import argparse
import json
import pathlib
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .motion import Motion
from .report import METRICS, to_json

SHOWN = {"turn_duration_s": ("turn time", "s", 2), "rhythm_cv": ("rhythm spread", "", 2), "edge_travel_deg": ("edge travel", "deg", 1), "speed_mps": ("speed", "m/s", 1),
         "boot_lag_s": ("boot lag", "s", 3), "inside_ski_slope": ("inside ski", "", 2), "wedge_deg": ("wedge", "deg", 1), "lr_edge_diff_deg": ("left/right edge", "deg", 1)}
BINS = ((0, 25), (25, 35), (35, 90))  # deg of true edge travel
SEEDS, SKIDDERS_FROM = tuple(range(1, 11)), 100
PHYSICS = (("carve", "healthy", 0.0, dict(conditions="carve")), ("skid", "healthy", 0.0, dict(conditions="skid")), ("brake", "brake_on_purpose", 0.5, {}))
INK, SOFT, TRUTH, EST = "#1f1f1e", "#6b6a66", "#b9b7b0", "#2a6fdb"


def _simulate(job):
    """One physics run, kept on disk under a name that holds everything it depends on except the code."""
    folder, name, case, strength, more, seconds, seed = job
    from .sim import scenarios
    f = pathlib.Path(folder) / f"{name}-{seconds:g}s-{seed}.motion.npz"
    if not f.exists():
        t = time.time()
        m = scenarios.make("simulated", case, strength, seed=seed, run=0, duration=seconds, **more)
        m.meta["cpu_s"] = round(time.time() - t)
        f.parent.mkdir(parents=True, exist_ok=True)
        m.save(f)
    return str(f)


def skidder(k):
    """Number of the k-th drawn skier (k = 0, 1, ...) who skids, from SKIDDERS_FROM up."""
    from .sim.scenarios.draw_cases import skier
    n = SKIDDERS_FROM
    while True:
        if skier(n, "normal")["kind"] == "skid":
            if k == 0:
                return n
            k -= 1
        n += 1


def days(physics=True, real=True, seconds=40.0, seed=7, jobs=3, keep="out/endtoend-motions"):
    """name -> list of (what was put in, Motion)."""
    from .sim import scenarios
    from .sim.scenarios.demo import DAY
    six = lambda who: [(f"{c}" + (f", strength {s:g}" if s else ""), scenarios.make("drawn", c, s, seed=who, run=i)) for i, (c, s) in enumerate(DAY)]
    out = {"drawn": six(seed), "skidding": six(skidder(seed - 1))}
    if physics:
        todo = [(keep, *p, seconds, seed) for p in PHYSICS]
        with ProcessPoolExecutor(jobs) as ex:
            out["physics"] = [(p[0], Motion.load(f)) for p, f in zip(PHYSICS, ex.map(_simulate, todo))]
    if real:
        from .data import DATA
        files = [DATA / f"derived/gs/{n}.motion.npz" for n in ("A1", "A2", "A3")]
        if all(f.exists() for f in files):
            out["real"] = [(f"giant slalom {f.name[:2]}", Motion.load(f)) for f in files]
    return out


def run_day(day, name, out, grade="band", seed=7, red=None):
    """Render, analyse, coach and score one day. Writes the files, returns one row per run."""
    from .coach.cards import card
    from .sim.render import render
    from .validate.grades.estimators import real
    from .validate.grades.score import score
    rows, answers, setup, scored = [], [], None, []
    for i, (what, m) in enumerate(day):
        stem = f"{name}{i + 1}"  # one folder per seed
        r = render(m, grade, seed=1000 * seed + i, setup=setup, session=f"{name}-{seed}", created_utc=f"2026-12-25T{9 + i // 3:02d}:{20 * (i % 3):02d}:00Z", **({} if setup else dict(red=red)))
        setup = setup or r.truth["setup"]
        r.save(out / stem)  # .skr for the analysis; .motion.npz and .truth.json for scorers only
        a = real(r.recording, answers)  # sees the recording and its own earlier answers, nothing else
        before = [q for x in answers for q in x.reports]
        answers.append(a)
        s = score(r.motion, dict(real=a), scored, m)
        scored.append(s)
        best = max(a.reports, key=lambda q: len(q.turns)) if a.reports else None
        c = card(best, before) if best else None
        for obj, kind in ((best, "report"), (c, "card")):
            if obj is not None:
                (out / f"{stem}.{kind}.json").write_text(to_json(obj, indent=1))
        e = s["est"]["real"]
        rows.append(dict(seed=seed, day=name, run=stem, put_in=what, style=s["style"], seconds=float(m.t[-1] - m.t[0]), fall=m.meta.get("fall"), turns=s["inner"], found=e["hit"], false=e["false"],
                         switch_ms=1e3 * float(np.median(e["switch_s"])) if e["switch_s"] else None, true=s["true"], est=e["value"], crash=a.crash, reports=len(a.reports),
                         withheld={n: best.metrics[n].reason for n in SHOWN if n in best.metrics and not best.metrics[n].valid} if best else {},
                         card=c and dict(state=c.state, rule=c.rule_id, headline=c.headline, win=c.win), motion=m, report=best, start=e["turns"][0][0] - best.turns[0].t0 if best and e.get("turns") else None))
    return rows


def errors(rows, n):
    return np.array([r["est"][n] - r["true"][n] for r in rows if n in r["true"] and n in r["est"]])


def summary(rows):
    """Per metric: how many runs had a truth, how many got a number, the size of the errors (median, 90 %, worst), and how many stay within the smallest change that means anything."""
    out = {}
    for n in SHOWN:
        x, lim = np.abs(errors(rows, n)), METRICS[n][1]
        q = lambda f: float(f(x)) if len(x) else None
        out[n] = dict(eligible=sum(n in r["true"] for r in rows), given=len(x), median=q(np.median), p90=q(lambda v: np.percentile(v, 90)), worst=q(np.max), limit=lim, within=int((x <= lim).sum()))
    return out


def by_travel(rows, n="edge_travel_deg"):
    """The same for one metric, by the edge travel that the skis really had."""
    return {f"{a} to {b}": summary([r for r in rows if a <= r["true"].get("edge_travel_deg", -1) < b])[n] for a, b in BINS}


def figure(rows, path):
    """True and estimated tilt of the left boot, first run of every day. The estimate has its own zero (middle of the range), so a constant shift is no error."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    first = [r for k, r in enumerate(rows) if r["report"] is not None and r["start"] is not None and not any(q["day"] == r["day"] and q["report"] is not None for q in rows[:k])]
    if not first:
        return False
    fig, axes = plt.subplots(len(first), 1, figsize=(9, 2.3 * len(first)), layout="constrained", squeeze=False)
    for ax, r in zip(axes[:, 0], first):
        m, tr = r["motion"], next((q for q in r["report"].traces if q.side == "left"), None)
        lo = r["start"] + next((t.t0 for t in r["report"].turns if not t.excluded), 0.0) - 1
        hi = lo + 30
        k = (m.t >= lo) & (m.t <= hi)
        ax.plot(m.t[k], np.degrees(m.edge[k, 0]), color=TRUTH, lw=4, solid_capstyle="round", label="true tilt of the left ski")
        if tr:
            t, d = np.array(tr.t, float) + r["start"], np.array([np.nan if v is None else v for v in tr.deg], float)
            k = (t >= lo) & (t <= hi)
            ax.plot(t[k], d[k], color=EST, lw=1.6, label="what the analysis made of the recording")
        ax.set_title(f"{r['run']}: {r['put_in']}", loc="left", fontsize=10, color=INK)
        ax.set_ylabel("tilt, deg", color=SOFT, fontsize=9)
        ax.grid(axis="y", color="#e8e6e0", lw=.7)
        ax.tick_params(colors=SOFT, labelsize=8)
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["left", "bottom"]].set_color("#cfcdc6")
    axes[-1, 0].set_xlabel("time, s", color=SOFT, fontsize=9)
    h, l = axes[0, 0].get_legend_handles_labels()
    fig.legend(h, l, loc="outside upper left", ncols=2, frameon=False, fontsize=9, labelcolor=INK)
    fig.savefig(path, dpi=130, facecolor="white")
    plt.close(fig)
    return True


def _num(x, d):
    return "–" if x is None else f"{x:.{d}f}"


def _row(name, s, d):
    share = f"{s['within']} of {s['given']}" + (f" ({100 * s['within'] / s['given']:.0f} %)" if s["given"] else "")
    return f"| {name} | {s['eligible']} | {s['given']} | {_num(s['median'], d)} | {_num(s['p90'], d)} | {_num(s['worst'], d)} | {s['limit']:g} | {share} |"


HEAD = "| {} | runs with a truth | runs given a number | median error | 90 % of errors below | worst | smallest change that means anything | within it |\n|---|---|---|---|---|---|---|---|"


def markdown(rows, head, has_figure):
    seeds = sorted({r["seed"] for r in rows})
    sources = list(dict.fromkeys(r["day"] for r in rows))
    L = ["# End to end: simulated runs through the whole chain", "", "Our own motions and our own sensor model, scored against their exact truth. This is **verification**, not validation: no real band and no real snow is involved.",
         "", f"Sensor grade `{head['grade']}`{', Red perturbation on' if head['red'] else ''}, {'seed' if len(seeds) == 1 else 'seeds'} {', '.join(map(str, seeds))}, commit {head['commit']}. Command: `{head['command']}`"]
    if len(seeds) == 1:
        L += ["", "**One seed says little.** Seed 7 used to be shown alone and was the kindest of ten."]
    L += ["", "## Errors by number and by source", ""]
    for n, (name, unit, d) in SHOWN.items():
        if not summary(rows)[n]["eligible"]:
            continue
        L += [f"### {name[0].upper() + name[1:]}{', ' + unit if unit else ''}", "", HEAD.format("Source")]
        L += [_row(day, summary([r for r in rows if r["day"] == day])[n], d) for day in sources] + [_row("**all**", summary(rows)[n], d), ""]
    L += ["All sources together is a mixture that we chose, so read the rows by source first. The measured runs are three runs of one instructor: more seeds there vary the sensor, not the skier.",
          "", "## Edge travel and boot lag by the edge travel the skis really had", "", "Gentle and skidded turns have little travel.", "", HEAD.format("True edge travel")]
    L += [_row(f"{k}°: edge travel, deg", s, 1) for k, s in by_travel(rows).items()] + [_row(f"{k}°: boot lag, s", s, 3) for k, s in by_travel(rows, "boot_lag_s").items()]
    L += ["", "## Turns", "", "| Source | turns | found | false |", "|---|---|---|---|"]
    L += [f"| {day} | " + " | ".join(str(sum(r[k] for r in rows if r["day"] == day)) for k in ("turns", "found", "false")) + " |" for day in sources]
    L += ["", "A truth is missing where the motion itself cannot give one: too few turns, or no flat reference that day (wedge, left/right)."]
    falls, crashes = sum(bool(r["fall"]) for r in rows), sum(bool(r["crash"]) for r in rows)
    L += [f"Physics runs that ended in a fall: {falls}. Runs in which the analysis crashed: {crashes}. Runs without a report: {sum(not r['reports'] for r in rows)}."]
    if len(seeds) > 1:
        L += ["", "## Seed by seed", "", "Runs within the limit, all sources.", "", "| Seed | edge travel | worst, deg | boot lag | worst, s |", "|---|---|---|---|---|"]
        for k in seeds:
            q = summary([r for r in rows if r["seed"] == k])
            e, g = q["edge_travel_deg"], q["boot_lag_s"]
            L.append(f"| {k} | {e['within']} of {e['given']} | {_num(e['worst'], 1)} | {g['within']} of {g['given']} | {_num(g['worst'], 3)} |")
        L += ["", "Shown before 26 December 2026: seed 7 alone, without the skidding skiers. Edge travel 11 of 11, worst 1.6°; boot lag 10 of 10, worst 0.047 s. The same code with ten seeds: 102 of 113, worst 10.8°, and 69 of 88, worst 0.67 s."]
    if has_figure:
        L += ["", "![True and estimated tilt](traces.png)", "", f"Seed {seeds[0]}, the first run of each day."]
    show = [r for r in rows if r["seed"] == seeds[0]]
    L += ["", f"# Every run of seed {seeds[0]}", "", "All others are in `result.json`."] if len(seeds) > 1 else []
    for day in dict.fromkeys(r["day"] for r in show):
        mine = [r for r in show if r["day"] == day]
        L += ["", f"## Day: {day}", "", "Each cell: truth / estimate. `–` = no truth or withheld.", "", "| Run | put in | turns true / found / false | switch error, ms | " + " | ".join(SHOWN[n][0] + (f", {SHOWN[n][1]}" if SHOWN[n][1] else "") for n in SHOWN) + " |",
              "|---" * (4 + len(SHOWN)) + "|"]
        for r in mine:
            L.append(f"| {r['run']} | {r['put_in']}{' (fell: ' + str(r['fall']['reason']) + ')' if r['fall'] else ''} | {r['turns']} / {r['found']} / {r['false']} | {_num(r['switch_ms'], 0)} | "
                     + " | ".join(f"{_num(r['true'].get(n), SHOWN[n][2])} / {_num(r['est'].get(n), SHOWN[n][2])}" for n in SHOWN) + " |")
        L += ["", "What the coach said:", ""] + [f"- {r['run']} ({r['put_in']}): " + (f"**{r['card']['headline']}** ({r['card']['state']}, {r['card']['rule']})" + (f" Progress: {r['card']['win']}" if r["card"]["win"] else "") if r["card"]
                                                                                       else "no report. " + (f"CRASHED: {r['crash']}" if r["crash"] else "The analysis found no run of four or more turns.")) for r in mine]
    return "\n".join(L) + "\n"


def one_seed(job):
    """All days of one seed. Motions and reports are heavy, so they are dropped after the picture is drawn."""
    seed, out, physics, real, a = job
    folder = pathlib.Path(out) / f"seed{seed}"
    folder.mkdir(parents=True, exist_ok=True)
    rows = [r for name, day in days(physics, real, a["seconds"], seed, 1).items() for r in run_day(day, name, folder, a["grade"], seed, a["red"] or None)]
    drawn = a["picture"] == seed and figure(rows, pathlib.Path(out) / "traces.png")
    return [{k: v for k, v in r.items() if k not in ("motion", "report")} for r in rows], drawn


def main(argv=()):
    p = argparse.ArgumentParser(prog="python -m edgehold endtoend", description="Simulate runs, record them with made-up sensors, analyse and coach, score against the truth, write a report.")
    p.add_argument("--quick", action="store_true", help="drawn runs of one seed only: no physics, no open data, about a minute")
    p.add_argument("--no-physics", action="store_true", help="leave out the snow simulator, which takes several minutes of CPU per run")
    p.add_argument("--no-real", action="store_true", help="leave out the measured giant slalom even if the data are there")
    p.add_argument("--grade", default="band", help="sensor grade, see grades.py (default band: Smart Band 10, guessed properties)")
    p.add_argument("--red", action="store_true", help="add the frozen Red perturbation")
    p.add_argument("--seeds", type=int, nargs="+", default=None, help="default: 1 to 10; with --quick: 1")
    p.add_argument("--seconds", type=float, default=40.0, help="length of a physics run")
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--out", default="out/endtoend")
    a = p.parse_args(list(argv))
    from .validate.api import git_state
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    seeds = sorted(set(a.seeds or ((1,) if a.quick else SEEDS)))
    if seeds[0] < 1:
        p.error("seeds start at 1")
    physics, real = not (a.quick or a.no_physics), not (a.quick or a.no_real)
    if physics:  # first and all together, because they are slow and are kept
        with ProcessPoolExecutor(a.jobs) as ex:
            list(ex.map(_simulate, [("out/endtoend-motions", *q, a.seconds, s) for s in seeds for q in PHYSICS]))
    todo = [(s, str(out), physics, real, dict(seconds=a.seconds, grade=a.grade, red=a.red, picture=seeds[0])) for s in seeds]
    with ProcessPoolExecutor(min(a.jobs, len(seeds))) as ex:
        got = list(ex.map(one_seed, todo))
    rows = [r for q, _ in got for r in q]
    head = dict(grade=a.grade, red=a.red, seeds=seeds, commit=git_state(), command=" ".join(["python -m edgehold endtoend", *argv]).strip())
    md = markdown(rows, head, any(f for _, f in got))
    (out / "report.md").write_text(md)
    of = lambda q: dict(all=summary(q), by_true_edge_travel={n: by_travel(q, n) for n in ("edge_travel_deg", "boot_lag_s")})
    (out / "result.json").write_text(json.dumps(dict(head, summary=of(rows) | {day: summary([r for r in rows if r["day"] == day]) for day in dict.fromkeys(r["day"] for r in rows)}, runs=rows), indent=1))
    print(md)
    print(f"written: {out}/report.md, traces.png, result.json, and per seed and run .skr, .report.json, .card.json, .truth.json, .motion.npz")
    return int(any(r["crash"] for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
