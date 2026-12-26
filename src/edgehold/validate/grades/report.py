"""Rows of run.py and real.py into tables and plots: python -m edgehold.validate.grades.report ROWS.jsonl... [--real out/real.json] [--out validation/grades]"""
import argparse
import csv
import json
import pathlib

import numpy as np

from ...grades import BAND10, GRADES
from .run import SWEEPS, read
from .score import COUNT, LIMIT, cell

ORDER = ["g0", "g1", "g2", "g3", "band", "g4", "band50", "g5", "g6", "band50a", "g7"]
METRICS = ["turn_count", *LIMIT]
SAY = dict(turn_count="turn count", turn_duration_s="turn time, s", rhythm_cv="rhythm", edge_travel_deg="edge travel, deg", speed_mps="speed, m/s", boot_lag_s="boot lag, s", inside_ski_slope="inside ski",
           wedge_deg="wedge, deg", lr_edge_diff_deg="left/right edge, deg", edge_build_frac="where edge builds")
SHORT = {k: v.split(",")[0] for k, v in SAY.items()}
REAL_SOURCES, INK, GREY, GRID = ("gs", "edited"), "#191919", "#666666", "#e4e4e4"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"  # first three slots of the validated palette
# What a poor but believable cheap watch would have, one property at a time, against the good end of the same sweep. "rate_err, nominal stamps": rate wrong and nobody told us.
BAD = {"rate": 25, "rate, filtered": 25, "acc_range_g": 4, "gyro_range_dps": 500, "acc_noise_ug": 1000, "gyro_noise_mdps": 50, "acc_bias_mg": 100, "gyro_bias_dps": 3, "gyro_skiing_dps": 3,
       "gyro_scale_err": .05, "rate_err": .05, "rate_err, nominal stamps": .02, "clock_ppm": 200, "jitter_ms": 40, "loss": .05, "loss, hidden, nominal stamps": .03, "outage_s": 10,
       "vibration": 1, "strap_roll_deg": 20}


def rows_of(done, id_):
    out = []
    for (s, day), d in done.items():
        if s == id_:
            who = day[1] if day[0] == "gs" else "ABC"[day[2] % 3] if day[0] == "edited" else None  # the person whose motion it is
            out += [r | dict(day="/".join(map(str, day)), case=day[1], person=who) for r in d["rows"]]
    return out


def spread(rows, name, est="real", n=200, what="err90"):
    """95 % range of the error when whole days are drawn again with replacement: runs of one day share a strap and a skier."""
    days = {}
    for r in rows:
        days.setdefault((r["source"], r["day"]), []).append(r)
    by = {}
    for (s, _), v in days.items():
        by.setdefault(s, []).append(v)
    g, x = np.random.default_rng(1), []
    for _ in range(n):
        v = cell([r for q in by.values() for i in g.integers(len(q), size=len(q)) for r in q[i]], name, est).get(what)
        if v is not None:
            x.append(v)
    return (float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))) if len(x) > n // 2 else (None, None)


FAULT = dict(boot_lag_s=(0.06, 1, ("stem",)), inside_ski_slope=(0.70, -1, ("flat_inside",)))  # SPEC section 8: a level is called when three runs in a row show it


def alarms(done, id_):
    """Fault called after three runs: {metric: (share of days without that fault, their number, share of days with it, their number)}. A day without a decision counts as not called."""
    out = {}
    last = [r for r in rows_of(done, id_) if r["run"] == 2]
    for m, (lim, side, cases) in FAULT.items():
        bad = [r for r in last if r["case"] in cases]
        good = [r for r in last if r["case"] not in cases and r["style"] != "wedge" and m in r["true"] and side * (r["true"][m] - lim) < 0]
        f = lambda q: float(np.mean([r["est"]["real"]["level"].get(m) == "present" for r in q])) if q else None
        out[m] = (f(good), len(good), f(bad), len(bad))
    return out


def num(x, name=""):
    return "–" if x is None else f"{x:.2f}" if name in ("rhythm_cv", "boot_lag_s", "inside_ski_slope", "edge_build_frac", "turn_duration_s") else f"{x:.1f}"


def show(c, name):
    if not c["n"]:
        return "not asked"
    if name == "turn_count":
        return f"{'**yes**' if c['ok'] else 'no'} {c['recall']:.2f} / {c['precision']:.2f}"
    return f"{'**yes**' if c['ok'] else 'no'} {num(c.get('err90'), name)}, {100 * c['cover']:.0f} %, {'–' if c['null'] is None else format(c['null'], '.2f')}"


def table(done, grades, tail, est="real", keep=lambda r: True, names=METRICS):
    out = ["| | limit | " + " | ".join(grades) + " |", "|---|---|" + "---|" * len(grades)]
    for n in names:
        cs = [cell([r for r in rows_of(done, f"{g}|{tail}") if keep(r)], n, est) for g in grades]
        out.append(f"| {SAY[n]} | {COUNT if n == 'turn_count' else LIMIT[n]} | " + " | ".join(show(c, n) for c in cs) + " |")
    return "\n".join(out)


def cells_csv(done, path):
    """Every number, in one flat file: all sets, by source, by style and by worst skier."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow("set estimator group metric survives why err90 err90_lo err90_hi median bias coverage null pairs runs recall precision".split())
        for s in sorted({k[0] for k in done}):
            rows = rows_of(done, s)
            groups = {"all": rows, "people only": [r for r in rows if r["source"] in REAL_SOURCES]}
            groups |= {f"source {x}": [r for r in rows if r["source"] == x] for x in sorted({r["source"] for r in rows})}
            groups |= {f"skier {x}": [r for r in rows if r["person"] == x] for x in "ABC"}
            groups |= {f"style {x}": [r for r in rows if r["style"] == x] for x in sorted({r["style"] for r in rows})}
            if "|" not in s:
                groups = {k: v for k, v in groups.items() if k in ("all", "people only")}
            for est in ("real", "plain"):
                for g, rs in groups.items():
                    if est == "plain" and g != "all":
                        continue
                    for n in METRICS:
                        c = cell(rs, n, est)
                        if not c["n"]:
                            continue
                        lo, hi = spread(rs, n, est, 100) if g == "all" and est == "real" and n != "turn_count" and c.get("err90") is not None else (None, None)
                        r4 = lambda x: "" if x is None else round(x, 4)
                        w.writerow([s, est, g, n, int(bool(c["ok"])), c.get("why", ""), r4(c.get("err90")), r4(lo), r4(hi), r4(c.get("med")), r4(c.get("bias")), r4(c.get("cover")), r4(c.get("null")),
                                    c.get("nulls", ""), c["n"], r4(c.get("recall")), r4(c.get("precision"))])


# ---------------------------------------------------------------- sweeps

def curve(done, name, metric):
    """[(value, cell)] from good to bad."""
    out = [(v, cell(rows_of(done, f"{name}={v:g}"), metric)) for v in SWEEPS[name]]
    return [(v, c) for v, c in out if c["n"]]


def size(c, metric):
    """Error in units of its limit; turn count: missed plus false turns in units of the 10 % allowed."""
    if metric == "turn_count":
        return max(1 - c["recall"], 1 - c["precision"]) / (1 - COUNT)
    return c["err90"] / LIMIT[metric] if c.get("err90") is not None else None


def knee(done, name, metric):
    """(last value that costs little, last value that survives). Little: at most a quarter of the limit and a tenth of the turns more than the best end of the sweep up to there."""
    pts = curve(done, name, metric)
    if not pts or size(pts[0][1], metric) is None:
        return None, None
    s0, k0 = size(pts[0][1], metric), pts[0][1].get("cover", 1)
    fine = ok = None
    for v, c in pts:
        s = size(c, metric)
        if s is None or s > s0 + 0.25 or c.get("cover", 1) < k0 - 0.1:
            break
        fine = v
    for v, c in pts:
        if not c["ok"]:
            break
        ok = v
    return fine, ok


def cost(done, name, metric):
    """What the believable bad value adds: (error in units of the limit, share of turns lost)."""
    p = dict(curve(done, name, metric))
    a, b = p.get(SWEEPS[name][0]), p.get(BAD[name])
    if not a or not b or size(a, metric) is None:
        return None
    s = size(b, metric)
    return (np.inf if s is None else s - size(a, metric)), a.get("cover", 1) - b.get("cover", 1)


def sweep_md(done):
    names = [n for n in SWEEPS if any(k[0].startswith(n + "=") for k in done)]
    ms = [m for m in METRICS if m not in ("speed_mps",)]
    out = ["Cells: 90 % error, share of turns with a value. Turn count: recall / precision. **Bold** = survives with Red off.", ""]
    for n in names:
        vs = [v for v in SWEEPS[n] if any(k[0] == f"{n}={v:g}" for k in done)]
        out += [f"### {n}", "", "| | " + " | ".join(f"{v:g}" for v in vs) + " | costs little up to | survives up to |", "|---|" + "---|" * (len(vs) + 2)]
        for m in ms:
            row = []
            for v in vs:
                c = cell(rows_of(done, f"{n}={v:g}"), m)
                t = "–" if not c["n"] else f"{c['recall']:.2f} / {c['precision']:.2f}" if m == "turn_count" else f"{num(c.get('err90'), m)}, {100 * c['cover']:.0f} %"
                row.append(f"**{t}**" if c["ok"] else t)
            k = knee(done, n, m)
            out.append(f"| {SAY[m]} | " + " | ".join(row) + " | " + " | ".join("never" if x is None else f"{x:g}" for x in k) + " |")
        out.append("")
    return "\n".join(out)


def ranking(done):
    out = ["| Metric | First | Second | Third |", "|---|---|---|---|"]
    for m in METRICS:
        q = []
        for n in BAD:
            c = cost(done, n, m)
            if c:
                q.append((max(c[0], 0) + max(c[1], 0) / 0.2, n, c))  # losing the 20 % of turns that may be missing weighs as much as one whole limit of error
        q.sort(key=lambda x: -x[0])
        out.append(f"| {SHORT[m]} | " + " | ".join(f"{n} = {BAD[n]:g}: " + ("no value" if not np.isfinite(c[0]) else f"{c[0]:+.2f} limits") + f", {-100 * c[1]:+.0f} % of turns" if w > 0.1 else "nothing else matters" for w, n, c in q[:3]) + " |")
    return "\n".join(out)


# ---------------------------------------------------------------- plots

def _axes(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#b8b8b8")
    ax.tick_params(colors=GREY, labelsize=8, length=3)
    ax.grid(axis="y", color=GRID, lw=0.7)
    ax.set_axisbelow(True)


def plots(done, real, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": GREY, "axes.titlesize": 10, "axes.titlelocation": "left", "figure.facecolor": "white"})
    show_ = [m for m in ("turn_count", "turn_duration_s", "rhythm_cv", "edge_travel_deg", "boot_lag_s", "inside_ski_slope")]
    if any(k[0].startswith("rate=") for k in done):
        fig, axs = plt.subplots(2, 6, figsize=(15, 5.6), sharex=True)
        for j, m in enumerate(show_):
            for n, col, lab, mk in (("rate, filtered", BLUE, "filtered in the sensor", "o"), ("rate", ORANGE, "not filtered", "s"), ("rate, no gyro", AQUA, "no gyro, not filtered", "^")):
                p = [(v, size(c, m), c.get("cover", c.get("recall"))) for v, c in curve(done, n, m)]
                e = [(v, s) for v, s, _ in p if s is not None]
                if e:
                    axs[0, j].plot(*zip(*e), color=col, marker=mk, ms=5, lw=2, label=lab)
                axs[1, j].plot([v for v, *_ in p], [100 * k for *_, k in p], color=col, marker=mk, ms=5, lw=2, label=lab)
            axs[0, j].axhline(1, color=GREY, lw=1, ls=(0, (4, 3)))
            axs[0, j].set_title(SHORT[m])
            axs[0, j].set_ylim(0, 4)
            axs[1, j].axhline(90 if m == "turn_count" else 80, color=GREY, lw=1, ls=(0, (4, 3)))
            axs[1, j].set_ylim(0, 103)
            for ax in axs[:, j]:
                ax.set_xscale("log")
                ax.set_xticks([10, 25, 50, 100, 200, 400], ["10", "25", "50", "100", "200", "400"])
                ax.minorticks_off()
                _axes(ax)
        axs[0, 0].set_ylabel("90 % error / limit")
        axs[1, 0].set_ylabel("turns with a value, %")
        fig.supxlabel("samples a second", color=GREY, fontsize=9)
        h, l = axs[1, 0].get_legend_handles_labels()
        fig.legend(h, l, loc="upper left", bbox_to_anchor=(0.005, 0.96), ncol=3, frameon=False)
        fig.suptitle("Rate alone: Band 10 otherwise, nothing lost, clean time stamps, Red off. Survives: under the dashed line on top AND over it below. Points above 4 are off the chart", x=0.01, ha="left", fontsize=11)
        fig.tight_layout(rect=(0, 0, 1, 0.93))
        fig.savefig(out / "rate.png", dpi=130)
        plt.close(fig)
    want = [("loss", "blocks lost, share"), ("hole_s", "5 % lost, in holes of ... s"), ("gyro_range_dps", "gyro range, deg/s"), ("gyro_scale_err", "gyro gain error (1 SD)"), ("gyro_skiing_dps", "gyro offset only while skiing, deg/s"),
            ("rate_err, nominal stamps", "true rate differs, not told"), ("jitter_ms", "jitter of time stamps, ms"), ("loss, short holes filled", "blocks lost, short holes filled")]

    if any(k[0].startswith("loss=") for k in done):
        fig, axs = plt.subplots(3, 8, figsize=(18, 7), sharey="row")
        for j, (n, lab) in enumerate(want):
            for i, m in enumerate(("edge_travel_deg", "rhythm_cv", "boot_lag_s")):
                p = curve(done, n, m)
                x = np.arange(len(p))
                e = [(k, size(c, m)) for k, (_, c) in enumerate(p) if size(c, m) is not None]
                if e:
                    axs[i, j].plot(*zip(*e), color=BLUE, marker="o", ms=5, lw=2, label="90 % error / limit")
                axs[i, j].plot(x, [1 - c["cover"] for _, c in p], color=ORANGE, marker="s", ms=5, lw=2, label="share of turns without a value")
                axs[i, j].axhline(1, color=GREY, lw=1, ls=(0, (4, 3)))
                axs[i, j].set_xticks(x, [f"{v:g}" for v, _ in p])
                axs[i, j].set_ylim(0, 3)
                _axes(axs[i, j])
                if i == 0:
                    axs[i, j].set_title(lab, fontsize=8.5)
                if j == 0:
                    axs[i, j].set_ylabel(SHORT[m])
        h, l = axs[0, 0].get_legend_handles_labels()
        fig.legend(h, l, loc="upper right", ncol=2, frameon=False)
        fig.suptitle("One property made worse at a time, Band 10 otherwise, Red off. Values run from good to bad; steps are not even", x=0.01, ha="left", fontsize=11)
        fig.tight_layout(rect=(0, 0, 1, 0.97))
        fig.savefig(out / "sweeps.png", dpi=120)
        plt.close(fig)
    if real:
        names = ["as recorded", "1/2, filtered", "1/2, raw", "1/4, filtered", "1/4, raw", "1/8, filtered", "1/8, raw", "4 g", "2 g", "3 % lost", "10 % lost", "20 % lost"]
        label = [n.replace("1/2", "50 Hz").replace("1/4", "25 Hz").replace("1/8", "12 Hz").replace("raw", "not filtered") for n in names]
        fig, axs = plt.subplots(1, 3, figsize=(15, 4.6), sharey=True, gridspec_kw=dict(wspace=0.32))
        y = np.arange(len(names))[::-1]
        for r, col, mk, lab in (("leg run1", BLUE, "o", "run 1, with gyro"), ("leg run2", ORANGE, "s", "run 2, no gyro"), ("leg run3", AQUA, "^", "run 3, no gyro")):
            d = real.get(r, {})
            axs[0].plot([d[n]["f1"] if n in d else np.nan for n in names], y, mk, color=col, ms=7, label=lab, mec="white", mew=1)
        axs[0].set_title("Leg sensors: turns found, F1 at 250 ms")
        axs[0].set_xlim(0.3, 1)
        axs[0].legend(frameon=False, loc="upper left", fontsize=8, bbox_to_anchor=(0, 0.98))
        d = real.get("hrasko bez-izolacie", {})
        for ax, m, t in ((axs[1], "edge_travel_deg", "Ski sensors: change of edge travel, deg (90 %)"), (axs[2], "turn_duration_s", "Ski sensors: change of turn time, s (90 %)")):
            v = [np.percentile(np.abs(d[n]["diff"][m]), 90) if n in d and d[n]["diff"][m] else np.nan for n in names]
            ax.barh(y, v, height=0.55, color=BLUE)
            for q, x, n in zip(y, v, names):
                got = f"{len(d[n]['diff'][m])} of {d[n]['full'][m]} runs" if n in d else ""
                ax.text(1.02, q, f"{'no value' if np.isnan(x) else num(x, m)}, {got}", va="center", fontsize=8, color=GREY, transform=ax.get_yaxis_transform())
            ax.axvline(LIMIT[m], color=GREY, lw=1, ls=(0, (4, 3)))
            ax.set_title(t)
            ax.set_xlim(0, 5 if m == "edge_travel_deg" else 1.0)
        axs[0].set_yticks(y, label)
        for ax in axs:
            _axes(ax)
            ax.grid(axis="y", visible=False)
            ax.grid(axis="x", color=GRID, lw=0.7)
        fig.suptitle("Real recordings of 100 a second, which hold nothing above 50 Hz, made worse on purpose. Dashed: smallest change that means something", x=0.01, ha="left", fontsize=11)
        fig.subplots_adjust(left=0.1, right=0.92, top=0.86, bottom=0.07)
        fig.savefig(out / "real.png", dpi=120)
        plt.close(fig)


def real_md(real):
    out = []
    legs = [k for k in real if k.startswith("leg")]
    if legs:
        out += ["### Leg sensors, turns against video (F1 at 250 ms, at 500 ms; error of turn time, s; error of rhythm)", "", "| | " + " | ".join(legs) + " |", "|---|" + "---|" * len(legs)]
        for n in dict.fromkeys(n for k in legs for n in real[k]):
            f = lambda d: "–" if d is None else f"{d['f1']:.2f}, {d['f1_500']:.2f}; " + ("–" if d["turn_duration_s"] is None else f"{d['turn_duration_s'] - d['true_duration']:+.2f}") + "; " + ("–" if d["rhythm_cv"] is None else f"{d['rhythm_cv'] - d['true_rhythm']:+.2f}")
            out.append(f"| {n} | " + " | ".join(f(real[k].get(n)) for k in legs) + " |")
        out.append("")
    for k in real:
        if k in legs:
            continue
        ms = [m for m in ("turn_duration_s", "rhythm_cv", "edge_travel_deg", "boot_lag_s", "inside_ski_slope") if all(m in d["diff"] for d in real[k].values())]
        if "boot_lag_s" not in ms:
            out += ["No boot lag here: the clocks of the two units are not tied (data/SOURCES.md), so a lag between them, and any change of it, is no evidence.", ""]
        out += [f"### {k}: difference from its own answer as recorded (90 % of runs below; runs with a value)", "", "| | clean turns kept | " + " | ".join(SAY[m] for m in ms) + " |", "|---|---|" + "---|" * len(ms)]
        for n, d in real[k].items():
            f = lambda m: f"{np.percentile(np.abs(d['diff'][m]), 90):.3g} ({len(d['diff'][m])}/{d['full'][m]})" if d["diff"][m] else f"none (0/{d['full'][m]})"
            out.append(f"| {n} | {100 * d['clean_turns']:.0f} % | " + " | ".join(f(m) for m in ms) + " |")
        out.append("")
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rows", nargs="+")
    p.add_argument("--real", default="out/real.json")
    p.add_argument("--out", type=pathlib.Path, default=pathlib.Path("validation/grades"))
    a = p.parse_args(argv)
    done = read(*a.rows)
    real = json.loads(pathlib.Path(a.real).read_text()) if pathlib.Path(a.real).exists() else {}
    a.out.mkdir(parents=True, exist_ok=True)
    commits = sorted({d["commit"] for d in done.values() if d.get("commit")})
    n = len({k[1] for k in done})
    head = f"Made by `python -m edgehold.validate.grades.report` from {len(done)} days ({n} different), pipeline at commit {', '.join(commits)}.\n"
    say = ("Each cell: survives or not, then 90 % error, share of eligible turns with a value, share of repeat runs without a false change. Turn count: recall / precision. "
           "Limits: smallest meaningful change, 0.05 for rhythm, 0.9 for turn count, 80 % of turns, 0.95 without a false change. Every source counts the same.")
    g = {x: ALL_NOTE(x) for x in ORDER}
    out = ["# Which metric survives on which sensor", "", head, say, "", "| | rate | range | gyro | loss |", "|---|---|---|---|---|", *(f"| {k} | {v}" for k, v in g.items()), ""]
    for tail, title in (("red|raw", "Red on, shaken, sensor does not filter (the answer)"), ("red|filtered", "Red on, shaken, sensor filters before it thins out"), ("plain|raw", "Red off, shaken, sensor does not filter"), ("plain|filtered", "Red off, shaken, sensor filters")):
        out += [f"## {title}", "", table(done, ORDER, tail), ""]
    who = [("perfect|plain|filtered", "perfect sensor, rigid boot"), ("boot|red|raw", "ideal chip, boot, strap and slope at their worst"), ("rigid|red|raw", "band with Red's chip faults, rigid boot"), ("band|red|raw", "band, all of Red")]
    if any(k[0] == who[0][0] for k in done):
        out += ["## Whose fault is it?", "", "| | limit | " + " | ".join(t for _, t in who) + " |", "|---|---|" + "---|" * len(who)]
        out += [f"| {SAY[m]} | {COUNT if m == 'turn_count' else LIMIT[m]} | " + " | ".join(show(cell(rows_of(done, i), m), m) for i, _ in who) + " |" for m in METRICS] + [""]
    if any("holes filled" in k[0] and "|" in k[0] for k in done):
        out += ["## If the analysis filled holes up to 0.3 s (an experiment; the phone does not do this)", "", "Red on, not filtered. Compare with the first table.", "",
                table(done, ["g3", "band", "g4", "band50", "g5"], "red|raw, short holes filled"), ""]
    for tail, title in (("red|raw", "Red on"), ("plain|raw", "Red off")):
        out += [f"## Faults called after three runs, {title}, not filtered", "", "Share of days: called although the true value is on the healthy side / called when the fault was put in.", "",
                "| | " + " | ".join(ORDER) + " |", "|---|" + "---|" * len(ORDER)]
        q = {g: alarms(done, f"{g}|{tail}") for g in ORDER}
        f = lambda x: "–" if x is None else f"{x:.2f}"
        out += [f"| {SHORT[m]}, false ({q['g1'][m][1]} days) / found ({q['g1'][m][3]} days) | " + " | ".join(f"{f(q[g][m][0])} / {f(q[g][m][2])}" for g in ORDER) + " |" for m in FAULT] + [""]
    crash = [(k[0], k[1]) for k, d in done.items() for r in d["rows"] if r["est"]["real"].get("crash")]
    runs = sum(len(d["rows"]) for d in done.values())
    out += [f"The pipeline crashed on {len(crash)} of {runs} recordings: {sorted(set(crash))[:6]}. Such a run counts as one without any number.", ""]
    out += ["## The plain baseline, Red on, not filtered", "", "It gives no boot lag, inside ski, wedge or left/right number at all.", "",
            table(done, ORDER, "red|raw", "plain", names=["turn_count", "turn_duration_s", "rhythm_cv", "edge_travel_deg", "speed_mps"]), ""]
    for key, title in (("style", "By turn style"), ("source", "By source of the motion")):
        for x in sorted({r[key] for d in done.values() for r in d["rows"]}):
            out += [f"## {title}: {x} (Red on, not filtered)", "", table(done, ORDER, "red|raw", keep=lambda r: r[key] == x), ""]
    for x in "ABC":
        out += [f"## By person: motion of skier {x} (Red on, not filtered)", "", table(done, ORDER, "red|raw", keep=lambda r: r["person"] == x), ""]
    (a.out / "table.md").write_text("\n".join(out))
    if any("=" in k[0] for k in done):
        (a.out / "sweeps.md").write_text("\n".join(["# One property at a time", "", head, "Base: Band 10 as assumed (100 Hz, 8 g, 2000 deg/s, 1 % lost), half of the ski's vibration, no filter in the sensor, Red off.", "",
                                                    "## What matters most", "", "Cost of one believable bad value against the good end of its sweep, in units of the metric's limit.", "", ranking(done), "", "## Curves", "", sweep_md(done)]))
    if real:
        (a.out / "real.md").write_text("# Real recordings, made worse on purpose\n\n" + real_md(real))
    cells_csv(done, a.out / "cells.csv")
    plots(done, real, a.out)


def ALL_NOTE(x):
    g = {**GRADES, **BAND10}[x]
    return f"{g.rate_hz:g} Hz | {g.acc_range_g:g} g | {'none' if g.gyro_range_dps is None else format(g.gyro_range_dps, 'g') + ' deg/s'} | {100 * g.loss:g} % + {g.outage_s:g} s per 3 min |"


if __name__ == "__main__":
    main()
