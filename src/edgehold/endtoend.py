"""python -m edgehold endtoend: simulate runs, record them with made-up sensors, analyse and coach the recordings, and score every number against the truth.

One chain, the same code as on the phone from the .skr file on:
    motion -> sensor model -> .skr -> analysis -> RunReport -> coach -> ReviewCard,   and beside it   motion -> truth -> comparison.

Three days, each one skier with one mounting:
    drawn     smooth curves with exact derivatives, six runs with a known fault in some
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


def days(physics=True, real=True, seconds=40.0, seed=7, jobs=3, keep="out/endtoend-motions"):
    """name -> list of (what was put in, Motion)."""
    from .sim import scenarios
    from .sim.scenarios.demo import DAY
    out = {"drawn": [(f"{c}" + (f", strength {s:g}" if s else ""), scenarios.make("drawn", c, s, seed=seed, run=i)) for i, (c, s) in enumerate(DAY)]}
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
        stem = f"{name}{i + 1}"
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
        rows.append(dict(day=name, run=stem, put_in=what, style=s["style"], seconds=float(m.t[-1] - m.t[0]), fall=m.meta.get("fall"), turns=s["inner"], found=e["hit"], false=e["false"],
                         switch_ms=1e3 * float(np.median(e["switch_s"])) if e["switch_s"] else None, true=s["true"], est=e["value"], crash=a.crash, reports=len(a.reports),
                         withheld={n: best.metrics[n].reason for n in SHOWN if n in best.metrics and not best.metrics[n].valid} if best else {},
                         card=c and dict(state=c.state, rule=c.rule_id, headline=c.headline, win=c.win), motion=m, report=best, start=e["turns"][0][0] - best.turns[0].t0 if best and e.get("turns") else None))
    return rows


def summary(rows):
    """Per metric: how many runs had a truth, how many got a number, the errors, and how many errors stay within the smallest change that means anything."""
    out = {}
    for n in SHOWN:
        x = [r["est"][n] - r["true"][n] for r in rows if n in r["true"] and n in r["est"]]
        out[n] = dict(eligible=sum(n in r["true"] for r in rows), given=len(x), median=float(np.median(np.abs(x))) if x else None, worst=float(np.max(np.abs(x))) if x else None,
                      limit=METRICS[n][1], within=sum(abs(q) <= METRICS[n][1] for q in x))
    return out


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


def markdown(rows, head, has_figure):
    num = lambda x, d: "-" if x is None else f"{x:.{d}f}"
    L = ["# End to end: simulated runs through the whole chain", "", "Our own motions and our own sensor model, scored against their exact truth. This is **verification**, not validation: no real band and no real snow is involved.",
         "", f"Sensor grade `{head['grade']}`{', Red perturbation on' if head['red'] else ''}, seed {head['seed']}, commit {head['commit']}. Command: `{head['command']}`", "", "## Errors over all runs", "",
         "| Number | runs with a truth | runs given a number | median error | worst error | smallest change that means anything | within it |", "|---|---|---|---|---|---|---|"]
    for n, s in summary(rows).items():
        name, unit, d = SHOWN[n]
        L.append(f"| {name}{', ' + unit if unit else ''} | {s['eligible']} | {s['given']} | {num(s['median'], d)} | {num(s['worst'], d)} | {s['limit']:g} | {s['within']} of {s['given']} |")
    t, f, x = (sum(r[k] for r in rows) for k in ("turns", "found", "false"))
    L += ["", f"Turns: {f} of {t} found, {x} false. A truth is missing where the motion itself cannot give one: too few turns, or no flat reference that day (wedge, left/right)."]
    if has_figure:
        L += ["", "![True and estimated tilt](traces.png)"]
    for day in dict.fromkeys(r["day"] for r in rows):
        mine = [r for r in rows if r["day"] == day]
        L += ["", f"## Day: {day}", "", "Each cell: truth / estimate. `-` = no truth or withheld.", "", "| Run | put in | turns true / found / false | switch error, ms | " + " | ".join(SHOWN[n][0] + (f", {SHOWN[n][1]}" if SHOWN[n][1] else "") for n in SHOWN) + " |",
              "|---" * (4 + len(SHOWN)) + "|"]
        for r in mine:
            L.append(f"| {r['run']} | {r['put_in']}{' (fell: ' + str(r['fall']['reason']) + ')' if r['fall'] else ''} | {r['turns']} / {r['found']} / {r['false']} | {num(r['switch_ms'], 0)} | "
                     + " | ".join(f"{num(r['true'].get(n), SHOWN[n][2])} / {num(r['est'].get(n), SHOWN[n][2])}" for n in SHOWN) + " |")
        L += ["", "What the coach said:", ""] + [f"- {r['run']} ({r['put_in']}): " + (f"**{r['card']['headline']}** ({r['card']['state']}, {r['card']['rule']})" + (f" Progress: {r['card']['win']}" if r["card"]["win"] else "") if r["card"]
                                                                                       else "no report. " + (f"CRASHED: {r['crash']}" if r["crash"] else "The analysis found no run of four or more turns.")) for r in mine]
    return "\n".join(L) + "\n"


def main(argv=()):
    p = argparse.ArgumentParser(prog="python -m edgehold endtoend", description="Simulate runs, record them with made-up sensors, analyse and coach, score against the truth, write a report.")
    p.add_argument("--quick", action="store_true", help="drawn runs only: no physics, no open data, under a minute")
    p.add_argument("--no-real", action="store_true", help="leave out the measured giant slalom even if the data are there")
    p.add_argument("--grade", default="band", help="sensor grade, see grades.py (default band: Smart Band 10, guessed properties)")
    p.add_argument("--red", action="store_true", help="add the frozen Red perturbation")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--seconds", type=float, default=40.0, help="length of a physics run")
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--out", default="out/endtoend")
    a = p.parse_args(list(argv))
    from .validate.api import git_state
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = [r for name, day in days(not a.quick, not (a.quick or a.no_real), a.seconds, a.seed, a.jobs).items() for r in run_day(day, name, out, a.grade, a.seed, a.red or None)]
    head = dict(grade=a.grade, red=a.red, seed=a.seed, commit=git_state(), command="python -m edgehold endtoend " + " ".join(argv))
    md = markdown(rows, head, figure(rows, out / "traces.png"))
    (out / "report.md").write_text(md)
    (out / "result.json").write_text(json.dumps(dict(head, summary=summary(rows), runs=[{k: v for k, v in r.items() if k not in ("motion", "report")} for r in rows]), indent=1))
    print(md)
    print(f"written: {out}/report.md, traces.png, result.json, and per run .skr, .report.json, .card.json, .truth.json, .motion.npz")
    return int(any(r["crash"] for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
