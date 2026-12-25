"""The protocol, the sheets and the validation list must not drift apart."""
import json
import pathlib
import re

from edgehold.data.skiday import DAY_KEYS, LABELS, NEEDED, SHEETS, WASHOUT

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOC = (ROOT / "docs/first-ski-day.md").read_text()
CARD = (ROOT / "docs/first-ski-day-card.md").read_text()


def test_every_row_without_data_is_answered():
    table = DOC[DOC.index("## Every open row"):DOC.index("**Not measured")]
    rows = [r for r, c in json.loads((ROOT / "validation/criteria.json").read_text()).items() if c["kind"] == "no_data"]
    assert len(rows) >= 5
    for r in rows + ["S6", "S1"]:
        line = next(x for x in table.splitlines() if x.startswith("|") and r in x)
        assert len(line.split("|")[2].strip()) > 10, f"{r} has no measurement and no reason"


def test_sheets_match_the_checker():
    for name, columns in SHEETS.items():
        line = next(x for x in DOC.splitlines() if x.startswith(f"| `{name}`"))
        cells = [c.strip() for c in line.split("|")[1:-1]]
        assert cells[1] == ", ".join(columns.split(",")), name
        if name != "day.csv":
            assert len(cells[2].strip("`").split(",")) == len(columns.split(",")), f"the example for {name} has the wrong number of cells"
    assert set(NEEDED) <= set(DAY_KEYS) and all(w in DOC for w in LABELS + WASHOUT)


def test_safety_is_on_both():
    for text in (DOC, CARD):
        t = re.sub(r"[*\s]+", " ", text.lower())
        for w in ("nobody", "below a skier", "where skiers pass", "no screens while moving", "uphill", "edge"):
            assert w in t, w
