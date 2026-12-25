"""A small demo day: one skier, six runs, the same sensors strapped on once. Motion, recordings and truth, ready for `python -m edgehold analyse`."""
import json
import pathlib

from . import library
from .cases import CASES

# what the skier does on each run, and how strongly; the first run holds the flat reference where the source has one
DAY = [("healthy", 0.0), ("healthy", 0.0), ("uneven_rhythm", 1.0), ("stem", 1.0), ("stem", 1.0), ("stem", 1.0)]


def demo(out, source="drawn", grade="band", seed=7, day=DAY, red=None):
    from ..render import render
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    setup, rows = None, []
    for i, (case, strength) in enumerate(day):
        m = library.make(source, case, strength, seed, i)
        when = f"2026-12-25T{9 + i // 3:02d}:{20 * (i % 3):02d}:00Z"
        r = render(m, grade, seed=1000 * seed + i, setup=setup, session=f"demo-{seed}", created_utc=when, **({} if setup else dict(red=red)))
        setup = setup or r.truth["setup"]
        stem = out / f"run{i + 1}"
        r.save(stem)
        k = m.meta["truth"]
        rows.append(dict(run=i + 1, file=f"run{i + 1}.skr", utc=when, case=case, is_fault=CASES[case][4], strength=strength, truth=k))
        print(f"{stem}.skr  {len(r.skr) / 1024:.0f} KiB  {case:14s} {k['turns']} turns, {k['duration_s']:.0f} s, {k['speed_mps']:.1f} m/s")
    (out / "day.json").write_text(json.dumps(dict(source=source, grade=grade, seed=seed, note="Made-up skier, made-up sensors. day.json, *.truth.json and *.motion.npz hold the answers: never show them to an estimator.", runs=rows), indent=1))
    return 0
