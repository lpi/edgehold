"""Is 50 samples a second enough? Asked of a ski that really shook: Beuken et al. 2024, the sensor under the foot, 714 a second, runs 4 to 10, one skier (Apache 2.0).

    python -m edgehold.validate.grades.fifty OUT.json [--jobs 5]     about 10 minutes on 5 cores; then
    python -m edgehold.validate.grades.fifty OUT.json --page validation/grades

Every run is thinned to 102, 51 and 25 a second, with a low pass first ("filtered") or by taking every k-th sample as it is ("raw"), and then analysed like a recording from the
phone. The answer at 714 is the reference. That is not the truth: it says what thinning alone changes. One ski only, so nothing here speaks about boot lag or inside ski.

The logger wrote 34 to 50 holes into every run, most of them shorter than 0.06 s, the longest 0.46 s. They have nothing to do with the rate, but they disturb the comparison: the analysis
carries a hole of up to 0.32 s and stops at a longer one, and on a slow clock a hole looks up to one step longer. So all holes are closed with straight lines at 714 a second BEFORE thinning,
in the reference too ("closed"). The same table with the holes left in is beside it ("holes"). Until the evening of 26 December only holes up to 0.1 s were closed; with a filter, tilt then
moved by 0.2 to 0.4 deg in the four runs without a long hole and by 1.0 to 1.4 deg in the three with holes near the limit. All seven runs are seen data.

    same rate, later start   the full recording again, begun 1 to 5 s later. Nothing about the sensor changes, so this is what our own analysis wobbles by
    share                    only that share of everything above 10 Hz is left, as a guess at a boot shaft that shakes less than the ski
"""
import argparse
import concurrent.futures
import json
import pathlib
from dataclasses import replace

import numpy as np

from ...analysis import pipeline
from ...analysis.filters import lowpass
from ...data import beuken
from ...data.manifest import load
from ...recording import Recording
from .estimators import bridge
from .real import worse
from .score import COUNT, COVER, LIMIT

RUNS = tuple(f"run{k}" for k in beuken.DEV + beuken.LOCKED)
CLOSED_S = 0.5
V = {  # label: thinning factor, filter, how many different first samples, other
    "102, filtered": (7, True, 3, {}), "102, raw": (7, False, 5, {}),
    "51, filtered": (14, True, 3, {}), "51, plain mean": (14, "mean", 3, {}), "51, raw": (14, False, 5, {}),
    "25, filtered": (29, True, 3, {}), "25, raw": (29, False, 5, {}),
    "102, raw, share 0.5": (7, False, 5, dict(share=.5)), "51, raw, share 0.5": (14, False, 5, dict(share=.5)), "51, raw, share 0.25": (14, False, 5, dict(share=.25)), "25, raw, share 0.5": (29, False, 5, dict(share=.5)),
    "51, filtered, 8 g": (14, True, 1, dict(acc_g=8)), "51, raw, 8 g": (14, False, 5, dict(acc_g=8)),
    "102, filtered, no gyro": (7, True, 3, dict(gyro=False)), "51, filtered, no gyro": (14, True, 3, dict(gyro=False)), "51, raw, no gyro": (14, False, 5, dict(gyro=False)),
}
LATER = (1.0, 2.0, 3.0, 4.0, 5.0)  # s


def underfoot(item):
    """The sensor under the foot alone, in ski axes, with a clock the pipeline accepts: the file has no host clock, so its own time is used."""
    s = next(x for x in item.recording.streams if beuken.sensor_of(x) == 6)
    B = beuken.to_ski(6).T
    b = np.arange(s.t[0], s.t[-1], 1.0)
    return replace(s, acc=s.acc @ B, gyro=s.gyro @ B, host_pairs=np.c_[np.full(len(b), s.epoch[0]), b, b])


def one_stream(item, s):
    return Recording(item.recording.head, [s], item.recording.gnss, item.recording.baro, item.recording.events)


def softer(s, share):
    """s with only this share of everything above 10 Hz."""
    acc, gyro, fs = s.acc.copy(), s.gyro.copy(), 1 / float(np.median(np.diff(s.t)))
    for q in s.segments():
        for x in (acc, gyro):
            slow = lowpass(x[q], fs, 10.0)
            x[q] = slow + share * (x[q] - slow)
    return replace(s, acc=acc, gyro=gyro)


def begun_later(s, wait):
    m = s.t >= s.t[0] + wait
    return replace(s, **{k: getattr(s, k)[m] for k in ("t", "t_raw", "acc", "gyro", "index", "epoch", "segment", "clipped", "temp_c")})


def answer(rec):
    """The pipeline's longest run: its numbers, its turns on the recording's clock, and the tilt curve."""
    kept, solve = [], pipeline.attitude.attitude

    def spy(*a, **k):
        kept.append(solve(*a, **k))
        return kept[-1]
    starts, one = [], pipeline._one

    def spy_one(rec, boots, host, clocks, err, att, segs, t0, t1, number):
        starts.append(t0)
        return one(rec, boots, host, clocks, err, att, segs, t0, t1, number)
    pipeline.attitude.attitude, pipeline._one = spy, spy_one
    try:
        reports = pipeline.analyse(rec)
    finally:
        pipeline.attitude.attitude, pipeline._one = solve, one
    if not reports:
        return None
    k = max(range(len(reports)), key=lambda i: len(reports[i].turns))
    r, t0 = reports[k], starts[k]
    tilt = next(iter(kept[0].values())) if kept and kept[0] else None
    return dict(value={n: float(m.value) for n, m in r.metrics.items() if m.valid and n in LIMIT}, turns=[(t.t0 + t0, t.t1 + t0, t.excluded) for t in r.turns if t.excluded != "low_confidence"],
                tilt=None if tilt is None else (tilt.t, np.degrees(tilt.tilt)))


def mates(a, b):
    """For every turn of a the turn of b that shares more than half of what both cover, or None."""
    out = []
    for x in a:
        y = max(b, key=lambda y: min(x[1], y[1]) - max(x[0], y[0]), default=None)
        out.append(y if y is not None and min(x[1], y[1]) - max(x[0], y[0]) > 0.5 * (max(x[1], y[1]) - min(x[0], y[0])) else None)
    return out


cv = lambda d: float(np.std(d, ddof=1) / np.mean(d))


def compare(full, now):
    """What changed. rhythm_same_turns: the change of rhythm if only turns that both answers use are counted, so only their timing can move it."""
    if now is None:
        return dict(found=False)
    m = mates(full["turns"], now["turns"])
    use = [(x, y) for x, y in zip(full["turns"], m) if not x[2]]
    both = [(x, y) for x, y in use if y is not None and not y[2]]
    out = dict(found=True, recall=float(np.mean([y is not None for y in m])), precision=float(np.mean([y is not None for y in mates(now["turns"], full["turns"])])),
               clean=len([y for y in now["turns"] if not y[2]]) / max(len(use), 1), kept=len(both) / max(len(use), 1),
               switch_s=float(np.median([abs(x[0] - y[0]) for x, y in both])) if both else None,
               diff={n: now["value"][n] - v for n, v in full["value"].items() if n in now["value"]}, asked=sorted(full["value"]))
    if len(both) >= 8:
        out["rhythm_same_turns"] = cv([y[1] - y[0] for _, y in both]) - cv([x[1] - x[0] for x, _ in both])
    if now["tilt"] is not None:
        t, x = full["tilt"]
        a, b = full["turns"][0][0], full["turns"][-1][1]
        g = np.arange(a, b, 0.04)
        near = lambda t, x: np.where(np.diff(t)[np.clip(np.searchsorted(t, g) - 1, 0, len(t) - 2)] < 0.1, np.interp(g, t, x), np.nan)
        d = near(*now["tilt"]) - near(t, x)
        d = d[np.isfinite(d)]
        out["tilt_rms_deg"] = float(np.sqrt(np.mean(d**2)))
    return out


def job(name):
    k = int(name[3:])
    item = load("beuken", only=name, seen=k in beuken.LOCKED)[0]
    raw, out = underfoot(item), {}
    for mode in ("closed", "holes"):
        s0 = bridge(one_stream(item, raw), CLOSED_S).streams[0] if mode == "closed" else raw
        full = answer(one_stream(item, s0))
        rows = {"714, as recorded": dict(value=full["value"], clean=sum(not t[2] for t in full["turns"]), turns=[(round(a, 2), round(b, 2), w) for a, b, w in full["turns"]], pieces=len(s0.segments()))}
        rows["same rate, later start"] = [compare(full, answer(one_stream(item, begun_later(s0, w)))) for w in LATER]
        for label, (n, filt, starts, kw) in V.items():
            kw = dict(kw)
            share = kw.pop("share", None)
            s = s0 if share is None else softer(s0, share)
            rows[label] = [compare(full, answer(one_stream(item, worse(s, n, filt, start=int(q * n / starts), **kw)))) for q in range(starts)]
        out[mode] = rows
    return name, out


# ---------------------------------------------------------------- many runs into one table

def cell(done, mode, label):
    """dict of numbers for one row of the table. 90 % of runs and first samples lie below each error."""
    r = [x for d in done.values() for x in d[mode][label]]
    got = [x for x in r if x["found"]]
    out = dict(n=len(r), found=len(got))
    if not got:
        return out
    q = lambda v, p=90: float(np.percentile(np.abs(v), p)) if len(v) else None
    out |= dict(recall=float(np.mean([x["recall"] if x["found"] else 0 for x in r])), precision=float(np.mean([x["precision"] for x in got])), clean=float(np.mean([x.get("clean", 0) for x in r])),
                kept=float(np.mean([x.get("kept", 0) for x in r])))
    for n in ("turn_duration_s", "rhythm_cv", "edge_travel_deg"):
        v = [x["diff"][n] for x in got if n in x["diff"]]
        out[n], out[n + "_worst"], out[n + "_given"] = q(v), q(v, 100), len(v) / sum(n in d[mode]["714, as recorded"]["value"] for d in done.values()) * len(done) / len(r)
    for n in ("tilt_rms_deg", "rhythm_same_turns"):
        v = [x[n] for x in got if n in x]
        out[n] = q(v) if v else None
    return out


def survives(c, name):
    """By the limits of CRITERIA section 6, against the full-rate answer. None: never given."""
    if name == "turn_count":
        return bool(c.get("recall", 0) >= COUNT and c.get("precision", 0) >= COUNT)
    if c.get(name) is None:
        return None
    return bool(c[name] <= LIMIT[name] and c["kept"] >= COVER and c[name + "_given"] >= COVER)


def page(done):
    out = ["# 50 a second on a ski that really shook: all numbers", "", "Made by `python -m edgehold.validate.grades.fifty`. What each row means is in the head of that file. Beuken et al. 2024 (Kaggle, Apache 2.0), sensor under the foot, "
           f"{len(done)} runs, one skier, one day. Seen data. Each number is the change against the answer at 714 a second; 90 % of runs and first samples lie below it, the worst is in brackets.", ""]
    f = lambda v, p=2: "none" if v is None else f"{v:.{p}f}"
    for mode, title in (("closed", "Logger's holes closed first (the rate alone)"), ("holes", "Holes left in, as the logger wrote them")):
        out += [f"## {title}", "", "| samples a second | turns found / right | clean turns kept | turn time, s | rhythm | rhythm, same turns only | edge travel, deg | tilt, rms deg |", "|---|---|---|---|---|---|---|---|"]
        for label in ("same rate, later start", *V):
            c = cell(done, mode, label)
            pair = lambda n, p=2: f"{f(c.get(n), p)} ({f(c.get(n + '_worst'), p)})" + ("" if c.get(n) is None or c[n + "_given"] > .99 else f", given in {100 * c[n + '_given']:.0f} %")
            out.append(f"| {label} | {f(c.get('recall'))} / {f(c.get('precision'))} | {100 * c.get('kept', 0):.0f} % | {pair('turn_duration_s')} | {pair('rhythm_cv')} | {f(c.get('rhythm_same_turns'))} | {pair('edge_travel_deg', 1)} | {f(c.get('tilt_rms_deg'), 1)} |")
        out += ["", "| run at 714 | turns | clean | turn time, s | rhythm | edge travel, deg |", "|---|---|---|---|---|---|"]
        for name, d in done.items():
            r = d[mode]["714, as recorded"]
            v = r["value"]
            out.append(f"| {name} | {len(r['turns'])} | {r['clean']} | {f(v.get('turn_duration_s'))} | {f(v.get('rhythm_cv'))} | {f(v.get('edge_travel_deg'), 1)} |")
        out.append("")
    return "\n".join(out)


def plot(done, path):
    """Change against 714 a second, smoothed first or not. Bars: 90 % of cases; ticks: the worst case; dashed: the limit."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from .report import BLUE, GREY, ORANGE, _axes
    want = (("edge_travel_deg", "Edge travel, deg", 1), ("turn_duration_s", "Turn time, s", 2), ("rhythm_cv", "Rhythm", 2), ("tilt_rms_deg", "Tilt at every moment, deg rms", 1))
    fig, axs = plt.subplots(1, 4, figsize=(14, 3.6), sharey=True)
    y = np.arange(3)[::-1]
    for ax, (n, title, p) in zip(axs, want):
        top = 0
        for d, how, col, lab in ((0.2, "filtered", BLUE, "smoothed first"), (-0.2, "raw", ORANGE, "not smoothed")):
            c = [cell(done, "closed", f"{r}, {how}") for r in (102, 51, 25)]
            v = [q[n] for q in c]
            ax.barh(y + d, v, height=0.36, color=col, label=lab)
            w = [q.get(n + "_worst") for q in c]
            if None not in w:
                ax.plot(w, y + d, "|", color=GREY, ms=9, mew=1.5, label="worst case, also in brackets" if how == "raw" else None)
            for yy, x, z in zip(y + d, v, w):
                ax.annotate(f"{x:.{p}f}" + (f" ({z:.{p}f})" if z is not None else ""), (max(x, z or 0), yy), xytext=(5, 0), textcoords="offset points", va="center", fontsize=8, color=GREY)
            top = max(top, *v, *(z or 0 for z in w))
        if n in LIMIT:
            ax.axvline(LIMIT[n], color=GREY, lw=1, ls=(0, (4, 3)))
            top = max(top, LIMIT[n])
        ax.set_xlim(0, 1.2 * top)
        ax.set_title(title + (f" (limit {LIMIT[n]:g})" if n in LIMIT else " (no limit set)"), fontsize=9.5, loc="left")
        _axes(ax)
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", color="#e4e4e4", lw=0.7)
    axs[0].set_yticks(y, ["102 a second", "51", "25"])
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper right", ncol=3, frameon=False, fontsize=9)
    fig.suptitle("A real ski, 714 readings a second made fewer: how far each number moves (90 % of cases)", x=0.01, ha="left", fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--jobs", type=int, default=5)
    p.add_argument("--runs", nargs="*", default=RUNS)
    p.add_argument("--page", type=pathlib.Path)
    a = p.parse_args(argv)
    done = json.loads(a.out.read_text()) if a.out.exists() else {}
    todo = [r for r in a.runs if r not in done]
    if todo:
        with concurrent.futures.ProcessPoolExecutor(a.jobs) as pool:
            for f in concurrent.futures.as_completed([pool.submit(job, r) for r in todo]):
                name, d = f.result()
                done[name] = d
                a.out.write_text(json.dumps(done, indent=1))
                print(name, flush=True)
    done = dict(sorted(done.items(), key=lambda q: int(q[0][3:])))
    print(page(done))
    if a.page:
        (a.page / "fifty.md").write_text(page(done))
        plot(done, a.page / "fifty.png")


if __name__ == "__main__":
    main()
