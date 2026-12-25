"""RunReport + history -> ReviewCard, plus `python -m edgehold coach`.

numpy and Python standard library only.
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from typing import Sequence

from ..report import ReviewCard, RunReport, run_report, to_json
from . import rules, words


def card(report: RunReport, history: Sequence[RunReport] = (), *, waiting: bool = False) -> ReviewCard:
    """Turn one RunReport and earlier runs (oldest first) into a single checked ReviewCard."""
    prior = [r for r in history if r is not report]
    decision = rules.pick(report, prior, waiting=waiting)
    out = words.render_card(report, decision, len(prior))
    violations = words.check_card(out)
    if violations:
        raise ValueError(f"Generated card failed coaching text check: {violations}")
    return out


def cards(reports: Sequence[RunReport], history: Sequence[RunReport] = ()) -> list[ReviewCard]:
    """Turn a chronological sequence of RunReports into ReviewCards."""
    hist = list(history)
    out: list[ReviewCard] = []
    for r in reports:
        out.append(card(r, hist))
        hist.append(r)
    return out


def format_card(c: ReviewCard) -> str:
    """Plain readable summary of a ReviewCard for the terminal."""
    lines = [f"[{c.run_id}] ({c.state} / {c.rule_id})", f"  {c.headline}"]
    if c.observation:
        lines.append(f"  {c.observation}")
    if c.win:
        lines.append(f"  Progress: {c.win}")
    if c.drill:
        lines.append(f"  Try: {c.drill}")
    if c.footer:
        lines.append(f"  -- {c.footer}")
    return "\n".join(lines)


def _load_reports(folder: str | None) -> list[RunReport]:
    if not folder:
        return []
    out: list[RunReport] = []
    for p in sorted(pathlib.Path(folder).glob("*.json")):
        try:
            out.append(run_report(p.read_text(encoding="utf-8")))
        except (ValueError, KeyError, TypeError, OSError):
            pass
    return sorted(out, key=lambda r: (r.t0_utc, r.run_id))


def main(argv: Sequence[str] = ()) -> int:
    parser = argparse.ArgumentParser(
        prog="edgehold coach",
        description="Turn RunReport JSON files into calm, single-focus ReviewCards.",
    )
    parser.add_argument("files", nargs="+", metavar="REPORT.json", help="run report JSON files, oldest first")
    parser.add_argument("--history", help="folder of earlier RunReport JSON files")
    parser.add_argument("--out", help="folder to write <run_id>.card.json files")
    parser.add_argument("--json", action="store_true", dest="as_json", help="print ReviewCard JSON to stdout")
    parser.add_argument("--waiting", action="store_true", help="mark the report as still syncing")
    args = parser.parse_args(list(argv))

    history = _load_reports(args.history)
    out_dir = pathlib.Path(args.out) if args.out else None
    bad = 0

    for raw_path in args.files:
        p = pathlib.Path(raw_path)
        try:
            rep = run_report(p.read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"{raw_path}: cannot read run report ({e})", file=sys.stderr)
            bad += 1
            continue
        c = card(rep, history, waiting=args.waiting)
        history.append(rep)
        if out_dir is not None:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{rep.run_id}.card.json").write_text(to_json(c, indent=1), encoding="utf-8")
        print(to_json(c, indent=1) if args.as_json else format_card(c))

    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
