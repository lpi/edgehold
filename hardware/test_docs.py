"""uv run pytest hardware/test_docs.py      The guide, the buying list, parts.csv and the files on disk must agree."""
import csv
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench

ROOT = os.path.dirname(HERE)
PARTS = {p["id"]: p for p in csv.DictReader(open(os.path.join(HERE, "parts.csv")))}
BUY, GUIDE = (open(os.path.join(ROOT, "docs", f)).read() for f in ("buying.md", "build-guide.md"))
MAIN = GUIDE.partition("## Appendix")[0]        # the band route, and the recorder that nobody needs for it
BUY_MAIN = BUY.split("## Appendix")[0]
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
    assert f"${sum(float(PARTS[i]['price']) for i in ('R1', 'R2', 'R3', 'R4')):.2f}" in BUY


def test_the_main_route_is_the_band_without_soldering():
    """Reviews r-app 3 and r-coach 6: the guide built a recorder, and the list said to buy its parts today."""
    for t in (MAIN, BUY_MAIN):
        assert not {i for i in ids(t) if i[0] in "RS"} | (ids(t) & {"M5", "M6", "M8", "T1", "T6", "T7"})
        assert not re.search(r"(?i)solder(?!ed[.*;])", t.replace("The older recorder that you solder yourself is in the [appendix]", "")), "a soldering step"
    assert "**Nothing is soldered.**" in MAIN and "insert-band10" in MAIN
    order = [MAIN.index(x) for x in ("## 1. Buy one band", "## 2. Desk test", "band-desk.md", "## 3. Measure", "## 4. Make", "## 5. Put", "## 6. Check", "## 7. The second band")]
    assert order == sorted(order) and "ios/README.md" in MAIN


def test_dropped_and_wrong_statements_are_gone():
    for t in (BUY, GUIDE, open(os.path.join(HERE, "parts.csv")).read()):
        assert "Waveshare" not in t
        assert not re.search(r"app that does not exist|phone app has never been compiled|need a small converter", t)


def test_prices_not_read_again_say_so():
    newest = max(p["opened"] for p in PARTS.values())
    for i, p in PARTS.items():
        if p["url"] and p["opened"] < newest:
            assert re.search("(?i)not checked again", row(i)) and "NOT checked again" in p["result"], i


def test_band_limits_in_the_guide_are_those_of_the_script():
    b = bench.BAND
    assert f"at least {b['rate_hz']:g} samples a second, at most {b['lost_percent']:g} % lost, no hole longer than {b['hole_s']:g} seconds. Under {b['minutes']:g} minutes" in MAIN


def test_links_between_our_pages_work():
    for name, t in (("buying.md", BUY), ("build-guide.md", GUIDE)):
        for f, anchor in re.findall(r"\]\((?!https?:)([^)#]*)(?:#([^)]+))?\)", t):
            path = os.path.normpath(os.path.join(ROOT, "docs", f)) if f else os.path.join(ROOT, "docs", name)
            assert os.path.exists(path), (name, f)
            if anchor:
                heads = [re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"(?m)^#+ (.+)$", open(path).read())]
                assert anchor in heads, (name, anchor)


def test_files_named_in_the_guides_exist():
    for f in re.findall(r"\]\((\.\./hardware/[^)]+)\)", GUIDE):
        assert os.path.exists(os.path.join(ROOT, "docs", f)), f
    names = set(re.findall(r"`(?:hardware/parts/)?(insert-\w+|board-shim|ski-plate)(?:\.stl)?`", GUIDE)) - {"insert-myband"}
    assert names == {"insert-band10", "insert-recorder", "board-shim", "ski-plate"}
    for n in names:
        for e in ("stl", "step"):
            assert os.path.getsize(os.path.join(HERE, "parts", f"{n}.{e}")) > 1000


def test_says_what_is_untested():
    assert "Nothing in this guide has been built" in MAIN and "never been printed or worn" in BUY_MAIN
    for x in ("**The mount on a boot.**", "**The band in the cold.**", "**The band wet", "**A fall.**"):
        assert x in MAIN[:MAIN.index("## 1.")]
    for t in (GUIDE, BUY):
        assert t.index("## Open questions first") < 1200
