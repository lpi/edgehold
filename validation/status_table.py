"""The ladder as a Markdown table for STATUS.md, from validation/results. Runs nothing.

    python validation/status_table.py fe751ca > out/ladder.md

The argument is an older commit. Rows that differ from what was recorded there by more than 2 % of the value, or in the verdict, show the old number."""
import json
import math
import subprocess
import sys

from edgehold.validate import api

KIND = dict(verification="verification", seen="seen data", summary="published summary", path="path only", held_out="**held out**", no_data="no data", diagnostic="diagnostic")


def before(ref, name):
    r = subprocess.run(["git", "-C", str(api.ROOT), "show", f"{ref}:validation/results/{name}"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else None


def main(ref):
    rows = {p.name: json.loads(p.read_text()) for p in sorted(api.RECORD.glob("*.json"))}
    order = list(api.CRITERIA)
    f = lambda v: "–" if v is None or not math.isfinite(v) else f"{v:.3g}"
    print("| Row | Core, data | Result | Threshold | Verdict | Kind | Recorded before joining |\n|---|---|---|---|---|---|---|")
    for k, r in sorted(rows.items(), key=lambda q: (order.index(q[1]["id"]), q[0])):
        o, note = before(ref, k), ""
        if o is not None:
            a, b = o["value"], r["value"]
            if o["verdict"] != r["verdict"] or (a is None) != (b is None) or (a is not None and math.isfinite(a) and math.isfinite(b) and abs(a - b) > 0.02 * max(abs(a), abs(b)) and max(abs(a), abs(b)) > 1e-6):
                note = f"{f(a)} {o['verdict']} at {o['commit'][:7]}"
        elif o is None:
            note = "none"
        who = " ".join(x for x in (r["core"].upper(), {"dev": "development", "locked": "LOCKED SET"}.get(r["split"], "")) if x)
        print(f"| `{r['id']}` | {who} | {f(r['value'])} | {r['op']} {r['limit']:g} | {r['verdict']} | {KIND[r['kind']]} | {note} |")
    results = [api.Result(**{k: r[k] for k in api.Result.__dataclass_fields__}) for r in rows.values()]
    for g in api.group_verdicts(results):
        print(f"| group `{g['id']}` | {' '.join(x for x in (g['core'].upper(), g['split'] if g['split'] != 'none' else '') if x)} |  | all rows | {g['verdict']} | {g['note']} |  |")
    seen = {r["id"] for r in rows.values()}
    print("\nNot in the table: " + (", ".join(f"`{i}`" for i in order if i not in seen) or "nothing") + ".")
    n = {}
    for r in rows.values():
        n[r["verdict"]] = n.get(r["verdict"], 0) + 1
    print("Count: " + ", ".join(f"{v} {k}" for k, v in sorted(n.items(), key=lambda q: -q[1])) + ".")


if __name__ == "__main__":
    main(sys.argv[1])
