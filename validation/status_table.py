"""The ladder as a Markdown table for STATUS.md, from validation/results. Runs nothing.

    python validation/status_table.py > out/ladder.md            old numbers from the history kept in each result file
    python validation/status_table.py fe751ca > out/ladder.md    also what was recorded at that older commit, where it differs by more than 2 % or in the verdict

The count goes by kind, held out first, and never adds the kinds up: a pass of mathematics against mathematics says nothing about snow (CRITERIA.md section 8)."""
import json
import math
import subprocess
import sys

from edgehold.validate import api

KIND = dict(verification="verification", seen="seen data", summary="published summary", path="path only", held_out="**held out**", no_data="no data", diagnostic="diagnostic")
DATA = dict(dev="development", locked="LOCKED SET, scored once", seen="locked set, opened again")
ORDER = ("held_out", "seen", "path", "summary", "verification", "no_data", "diagnostic")
VERDICTS = ("PASS", "WEAK", "MISS", "CRASHED", "NOT SCORED", "NO DATA", "INFO", "LOCKED")


def before(ref, name):
    r = subprocess.run(["git", "-C", str(api.ROOT), "show", f"{ref}:validation/results/{name}"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else None


def differs(o, r):
    a, b = o["value"], r["value"]
    return o["verdict"] != r["verdict"] or (a is None) != (b is None) or (a is not None and math.isfinite(a) and math.isfinite(b) and abs(a - b) > 0.02 * max(abs(a), abs(b)) and max(abs(a), abs(b)) > 1e-6)


def num(v):
    return "–" if v is None or not math.isfinite(v) else f"{v:.3g}"


def too(r):
    return api.passed_too(api.Result(**{k: r[k] for k in api.Result.__dataclass_fields__}))


def counts(rows):
    """Lines of a table kind x verdict, and how many passes a simple model gets as well."""
    seen = [v for v in VERDICTS if any(r["verdict"] == v for r in rows)]
    out = ["| Kind | " + " | ".join(seen) + " | passes that a simple model gets too |", "|---" * (len(seen) + 2) + "|"]
    for k in ORDER:
        mine = [r for r in rows if r["kind"] == k]
        if mine:
            out.append(f"| {KIND[k]} | " + " | ".join(str(sum(r["verdict"] == v for r in mine) or "") for v in seen) + f" | {sum(r['verdict'] == 'PASS' and bool(too(r)) for r in mine) or ''} |")
    return out


def main(ref=None):
    rows = {p.name: json.loads(p.read_text()) for p in sorted(api.RECORD.glob("*.json"))}
    order = list(api.CRITERIA)
    print("| Row | Core, data | Result | Threshold | Verdict | Kind | Recorded before |\n|---|---|---|---|---|---|---|")
    for k, r in sorted(rows.items(), key=lambda q: (order.index(q[1]["id"]), q[0])):
        old = [f"{num(h['value'])} {h['verdict']} at {str(h['commit'])[:7]}" for h in r.get("history", [])]
        o = before(ref, k) if ref else None
        if o is not None and differs(o, r) and not old:
            old = [f"{num(o['value'])} {o['verdict']} at {o['commit'][:7]}"]
        who = " ".join(x for x in (r["core"].upper(), DATA.get(r["split"], "")) if x)
        also = f" (so does: {', '.join(too(r))})" if too(r) else ""
        print(f"| `{r['id']}` | {who} | {num(r['value'])} | {r['op']} {r['limit']:g} | {r['verdict']}{also} | {KIND[r['kind']]} | {'; '.join(old)} |")
    results = [api.Result(**{k: r[k] for k in api.Result.__dataclass_fields__}) for r in rows.values()]
    for g in api.group_verdicts(results):
        print(f"| group `{g['id']}` | {' '.join(x for x in (g['core'].upper(), g['split'] if g['split'] != 'none' else '') if x)} |  | all rows | {g['verdict']} | {g['note']} |  |")
    ids = {r["id"] for r in rows.values()}
    print("\nNot in the table: " + (", ".join(f"`{i}`" for i in order if i not in ids) or "nothing") + ".\n")
    print("\n".join(counts(list(rows.values()))))


if __name__ == "__main__":
    main(*sys.argv[1:2])
