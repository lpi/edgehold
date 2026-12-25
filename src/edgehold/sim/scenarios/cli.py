"""python -m edgehold simulate ..."""
import argparse
import json
import pathlib

from . import library
from .cases import CASES, MIXED, QUIET, STRENGTHS, amount, strength_of


def show(m):
    k = m.meta["truth"]
    f = lambda x, s: "-" if x is None else format(x, s)
    return (f"{k['turns']} turns, {k['duration_s']:.0f} s, {k['speed_mps']:.1f} m/s, turn {f(k['turn_duration_s'], '.2f')} s, rhythm {f(k['rhythm_cv'], '.2f')}, "
            f"toe-in {f(k['toe_in_deg'], '.0f')} deg, styles " + " ".join(f"{a} {b}" for a, b in k["styles"].items() if b))


def main(argv=()):
    ap = argparse.ArgumentParser(prog="python -m edgehold simulate", description="Labelled runs: drawn, edited real motion, simulated.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("one", help="make one run and save its motion file")
    a.add_argument("case", choices=[*CASES, *QUIET, *MIXED])
    a.add_argument("--source", default="drawn", choices=list(library.ROLES))
    a.add_argument("--strength", default="strong", help="weak, medium, strong or 0 to 1")
    a.add_argument("--seed", type=int, default=0, help="the skier")
    a.add_argument("--run", type=int, default=0, help="the repeat")
    a.add_argument("--rate", type=float, default=library.RATE)
    a.add_argument("--out", default="out/runs")
    a = sub.add_parser("library", help="build the library of one source and refresh manifest.json")
    a.add_argument("source", choices=list(library.ROLES))
    a.add_argument("--jobs", type=int, default=4)
    a.add_argument("--only", nargs="*", help="cases to make again; the rest of the library stays")
    a.add_argument("--skiers", type=int, default=library.SKIERS)
    a.add_argument("--root", default=str(library.ROOT))
    a = sub.add_parser("demo", help="a small demo day: 6 runs, motion and sensor recordings")
    a.add_argument("--source", default="drawn", choices=list(library.ROLES))
    a.add_argument("--grade", default="band")
    a.add_argument("--seed", type=int, default=7)
    a.add_argument("--out", default="out/demo-day")
    a = sub.add_parser("check", help="hashes, partners and speeds of the library, with one line of numbers per case")
    a.add_argument("--root", default=str(library.ROOT))
    a.add_argument("--no-hashes", action="store_true")
    a = sub.add_parser("repair", help="make again the files that manifest.json names and the disk lacks; their hashes must match")
    a.add_argument("--jobs", type=int, default=4)
    a.add_argument("--root", default=str(library.ROOT))
    a = sub.add_parser("list", help="cases, what each changes, and what is in the library")
    a.add_argument("--root", default=str(library.ROOT))
    o = ap.parse_args(list(argv))
    if o.cmd == "one":
        s = strength_of(o.strength)
        m = library.make(o.source, o.case, s, o.seed, o.run, rate=o.rate)
        p = pathlib.Path(o.out) / f"{library.run_id(o.source, o.case, s, o.seed, o.run, m.meta.get('conditions', ''))}.motion.npz"
        p.parent.mkdir(parents=True, exist_ok=True)
        m.save(p)
        print(f"{p}\n  {show(m)}")
    elif o.cmd == "library":
        man = library.build(o.source, o.root, o.jobs, skiers=o.skiers, only=o.only)
        print(f"{o.root}/manifest.json: {len(man['runs'])} runs, {len(man['failed'])} failed")
    elif o.cmd == "demo":
        from .demo import demo
        return demo(o.out, o.source, o.grade, o.seed)
    elif o.cmd == "repair":
        n, bad = library.repair(o.root, o.jobs)
        print(f"{n} files made, {len(bad)} differ from the manifest" + "".join(f"\n  {b}" for b in bad[:20]))
        return int(bool(bad))
    elif o.cmd == "check":
        bad, lines = library.check(o.root, not o.no_hashes)
        print("\n".join(lines + [f"PROBLEM {b}" for b in bad[:40]] + [f"{len(bad)} problems"]))
        return int(bool(bad))
    else:
        try:
            n = library.manifest(o.root)["counts"]
        except FileNotFoundError:
            n = {}
        for c in (*CASES, *QUIET, *MIXED):
            name, lo, hi, unit, fault, cond = CASES.get(c, (None, 0, 0, "", False, ""))
            k = 57.29578 if unit == "rad" else 1
            what = f"{name} {lo * k:.3g} to {hi * k:.3g} {'deg' if unit == 'rad' else unit}" if name else ""
            print(f"{c:18s} {'fault' if fault else 'no fault':9s} {cond:14s} {what:32s} " + " ".join(f"{s} {x}" for s, x in n.get(c, {}).items()))
    return 0
