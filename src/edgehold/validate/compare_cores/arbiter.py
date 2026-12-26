"""The frozen cases on the reference program, with the law of SPEC 2.3 and with that of 2.2, so that a difference between the cores can be judged and the effect of the law change
is known. Slow: use `cloud run`. python -m edgehold.validate.compare_cores.arbiter OUT.json [--jobs 5] [--laws 2.3]. Answers are kept, so it can be stopped and started again."""
import argparse
import json
import multiprocessing
import pathlib
import time

from . import ab, reference as ref

LAWS = {"2.3": ref.Law(), "2.2": ref.Law(wall_by_depth=False, path=False)}


def one(job):
    tag, c = job
    t = time.time()
    try:
        r = ab.answer(ab.Reference(LAWS[tag], patience=3000.0, **ab.FINE), c, 41 if c["kind"] == "carve" else None)
    except RuntimeError as e:
        r = dict(failed=str(e))
    return f"{tag} {ab.name(c)}", dict(r, seconds=time.time() - t)


if __name__ == "__main__":
    q = argparse.ArgumentParser()
    q.add_argument("out", type=pathlib.Path)
    q.add_argument("--jobs", type=int, default=5)
    q.add_argument("--laws", nargs="+", default=list(LAWS), choices=list(LAWS))
    a = q.parse_args()
    got = json.loads(a.out.read_text()) if a.out.exists() else {}
    jobs = [(t, c) for t in a.laws for c in ab.cases() if f"{t} {ab.name(c)}" not in got]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with multiprocessing.Pool(a.jobs) as p:
        for k, v in p.imap_unordered(one, jobs):
            got[k] = v
            a.out.write_text(json.dumps(got, indent=1))
            print(k, v, flush=True)
