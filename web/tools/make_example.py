#!/usr/bin/env python3
"""Write web/js/example-day.js: a made-up day whose every number and word comes out of the real analysis and the real coach.

    uv run python web/tools/make_example.py            draw, record, analyse, coach, write. About a minute.
    uv run python web/tools/make_example.py --cards    keep the stored reports, ask the coach again: after a change in src/edgehold/coach
    uv run python web/tools/make_example.py --check    change nothing; say what is wrong with the stored day (exit code 1) or only out of date

One made-up skier whose inside boot changes edge late in every turn (a stem), then a run without it. The turns are drawn, not simulated and not skied.
"""
import json
import os
import pathlib
import sys
from dataclasses import replace

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src")]
import numpy as np  # noqa: E402

from edgehold.analysis import metrics as M  # noqa: E402
from edgehold.analysis import pipeline  # noqa: E402
from edgehold.coach import cards, words  # noqa: E402
from edgehold.report import run_report, to_json  # noqa: E402

OUT = ROOT / "web" / "js" / "example-day.js"
SEED = 7
# time (UTC), what is drawn, strength, what happens to the recording
DAY = [("09:05", "stem", 0.4, ""), ("09:30", "stem", 0.4, ""), ("09:55", "stem", 0.4, ""), ("10:25", "healthy", 0.0, "holes"), ("10:50", "healthy", 0.0, ""), ("11:20", "healthy", 0.0, "arriving")]
SHOWN_FIRST = 2  # the stem that is there in three runs


def draw():
    from edgehold.sim import scenarios
    from edgehold.sim.render import grade_of, render
    setup, reports = None, []
    for i, (clock, case, strength, what) in enumerate(DAY):
        m = scenarios.make("drawn", case, strength, seed=SEED, run=i)
        record = lambda grade, seed: render(m, grade, seed=seed, setup=setup, session="example", created_utc=f"2026-12-26T{clock}:00Z")
        if what == "holes":  # a bad radio link. The noise is drawn again until the coach has too little to go on: this run is here to show that card
            bad_link = replace(grade_of("band"), loss=0.13)
            for seed in range(60):
                found, message = pipeline.analyse_bytes(record(bad_link, seed).skr, reports)
                if len(found) == 1 and cards.card(found[0], reports).state == "not_enough":
                    break
        else:
            r = record("band", 1000 * SEED + i)
            setup = setup or r.truth["setup"]
            found, message = pipeline.analyse_bytes(r.skr[:int(len(r.skr) * 0.6)] if what == "arriving" else r.skr, reports)
        if len(found) != 1:
            raise SystemExit(f"run {i + 1} ({case}): {len(found)} runs found. {message}")
        rep = found[0]
        # rep.mount stays: later runs are analysed with the mounting that earlier ones learned, exactly as in the page. Only slim() leaves it out of the file
        reports.append(rep)
        print(f"run {i + 1} {case:8s} truth: {m.meta['truth']['turns']} turns, lag {1000 * m.meta['truth'].get('lag_s', 0):.0f} ms")
    return reports


def coach(reports):
    out = []
    for i, r in enumerate(reports):
        c = cards.card(r, reports[:i], waiting=DAY[i][3] == "arriving")
        if c.state == "waiting":
            c.observation = c.footer = ""  # as webengine/engine.js does
        out.append(c)
    return out


def slim(r):
    """What the page reads. Research numbers stay out of the page's files."""
    d = json.loads(to_json(r))
    hidden = {k for k, v in M.METRICS.items() if v[2] == "research"}
    d["metrics"] = {k: v for k, v in d["metrics"].items() if k not in hidden}
    for t in d["turns"]:
        t["metrics"] = {k: v for k, v in t["metrics"].items() if M.METRICS[k][3] == "technique" and k not in hidden}  # the coach picks the turn to look at from these
        t["t0"], t["t1"] = round(t["t0"], 2), round(t["t1"], 2)
    d["gaps"] = [[round(a, 2), round(b, 2), s] for a, b, s in d["gaps"]]
    d["steeper"], d["mount"] = {}, {}
    return d


def write(reports, cs):
    one = lambda x: json.dumps(x, separators=(",", ":"), ensure_ascii=False)
    body = ",\n".join(one(r) for r in reports), ",\n".join(one(json.loads(to_json(c))) for c in cs)
    OUT.write_text(f"""/**
 * The example day. Written by web/tools/make_example.py, not by hand: drawn turns through the sensor model, the analysis and the coach.
 * Labelled as an example wherever it is shown. Nobody skied it.
 */
const reports = [
{body[0]}
];
const cards = [
{body[1]}
];

export const createExampleDay = () => ({{ ...JSON.parse(JSON.stringify({{ reports, cards }})), defaultIndex: {SHOWN_FIRST} }});
""", encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT), OUT.stat().st_size // 1024, "KiB")


def write_day(reports):
    write(reports, coach([run_report(json.dumps(d)) for d in reports]))


def stored():
    text = OUT.read_text(encoding="utf-8")
    part = lambda name: json.loads(text.split(f"const {name} = ", 1)[1].split("\n];\n", 1)[0] + "\n]")
    return part("reports"), part("cards")


def wrong(reports, cs):
    """Everything in the stored day that contradicts itself."""
    from edgehold.report import review_card
    out = []
    for i, (d, c) in enumerate(zip(reports, cs), 1):
        r = run_report(json.dumps(d))
        out += [f"run {i}: card text: {v}" for v in words.check_card(review_card(json.dumps(c)))]
        if c["run_id"] != d["run_id"]:
            out.append(f"run {i}: the card belongs to {c['run_id']}")
        # the lag that the picture shows, worked out again from the picture alone
        said = r.metrics.get("boot_lag_s")
        if said and said.valid and len(r.traces) == 2:
            t = np.array(r.traces[0].t)
            tilt = {q.side: np.array([np.nan if x is None else x for x in q.deg], float) for q in r.traces}
            grid = np.arange(t[0], t[-1], M.DT)
            M._pair(r.turns, {b: np.interp(grid, t, x) for b, x in tilt.items()}, grid, 0.0)
            seen = [q.metrics["boot_lag_s"].value for q in r.turns if not q.excluded and q.metrics["boot_lag_s"].valid]
            seen = float(np.median(seen)) if seen else float("nan")
            print(f"run {i}: lag said {1000 * said.value:.0f} ms, in the picture {1000 * seen:.0f} ms; {r.metrics['turn_count'].value:.0f} turns; {c['state']} / {c['rule_id']}: {c['headline']} | {c['observation']}")
            if not abs(seen - said.value) < 0.03:
                out.append(f"run {i}: the card says a lag of {1000 * said.value:.0f} ms, the picture shows {1000 * seen:.0f} ms")
        else:
            print(f"run {i}: {c['state']} / {c['rule_id']}: {c['headline']} | {c['observation']}")
    states = [c["state"] for c in cs]
    if cs[SHOWN_FIRST]["rule_id"] != "boot_lag":
        out.append("the run shown first is not the stem: " + cs[SHOWN_FIRST]["rule_id"])
    out += [f"no card with state {s}" for s in ("warmup", "steady", "focus", "not_enough", "waiting") if s not in states]
    return out


def main(argv):
    if "--check" not in argv and "--cards" not in argv:
        write_day([slim(r) for r in draw()])
    elif "--cards" in argv:
        write_day(stored()[0])
    reports, cs = stored()
    bad = wrong(reports, cs)
    now = [json.loads(to_json(c)) for c in coach([run_report(json.dumps(d)) for d in reports])]
    if now != cs:
        print("note: the coach would word this day differently now. Run: uv run python web/tools/make_example.py --cards")
    print("\n".join(["WRONG:", *bad]) if bad else "example day: consistent")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
