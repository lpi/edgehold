"""uv run pytest hardware/test_docs.py      The guide, the buying list, parts.csv and the files on disk must agree."""
import csv
import os
import re

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PARTS = {p["id"]: p for p in csv.DictReader(open(os.path.join(HERE, "parts.csv")))}
BUY, GUIDE = (open(os.path.join(ROOT, "docs", f)).read() for f in ("buying.md", "build-guide.md"))
SIGN = {"USD": "$", "EUR": "€", "GBP": "£"}


def ids(text):
    return set(re.findall(r"\b([ARSMT][1-9])\b", text))


def row(i):
    rows = [r for r in BUY.splitlines() if r.startswith(f"| {i} |")]
    assert len(rows) == 1, f"{i} needs exactly one row in buying.md"
    return rows[0]


def test_every_part_in_the_guide_is_on_the_list():
    assert ids(GUIDE) - set(PARTS) == set()


def test_every_mount_and_recorder_part_is_used_in_the_guide():
    assert {i for i in PARTS if i[0] in "RM"} - ids(GUIDE) == set()


@pytest.mark.parametrize("i", PARTS)
def test_list_matches_table(i):
    p, r = PARTS[i], row(i)
    if p["url"]:
        price = SIGN[p["currency"]] + p["price"]
        assert price in r or price.removesuffix(".00") in r
        assert p["url"] in r and p["opened"] in r


def test_totals():
    one = sum(float(PARTS[i]["price"]) for i in ("R1", "R2", "R3", "R4"))
    assert f"${one:.2f}" in BUY and f"${3 * one:.2f}" in BUY


def test_files_named_in_the_guides_exist():
    for f in re.findall(r"\]\((\.\./hardware/[^)]+)\)", GUIDE):
        assert os.path.exists(os.path.join(ROOT, "docs", f)), f
    names = set(re.findall(r"`(base-\w+|insert-\w+|board-shim|ski-plate)`", GUIDE))
    assert len(names) == 8
    for n in names:
        for e in ("stl", "step"):
            assert os.path.getsize(os.path.join(HERE, "parts", f"{n}.{e}")) > 1000


def test_says_what_is_untested():
    assert "Nothing in this guide has been built" in GUIDE and "never been printed or worn" in BUY
    for t in (GUIDE, BUY):
        assert t.index("## Open questions first") < 1200
