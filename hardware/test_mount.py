"""uv run pytest hardware/test_mount.py      The mount script as the guide calls it. Needs uv; the first run fetches CadQuery.

The fault of review r-app 2: `--set` with your boot, then `--watch` for a sensor, and the measured bases were the default ones again.
"""
import json
import os
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
LEFT = "--side left --set strap_w=45 strap_t=3 strap_drop=12 cuff_wall=5 cuff_r=60"
RIGHT = "--side right --set strap_w=45 strap_t=3 strap_drop=14 cuff_wall=5 cuff_r=62"
WATCH = "--watch 45 38 12 --name mywatch"


def mount(out, args, ok=True):
    r = subprocess.run(["uv", "run", "-q", os.path.join(HERE, "mount.py"), *args.split(), "--out", str(out)], capture_output=True, text=True)
    assert (r.returncode == 0) == ok, r.stdout + r.stderr
    return r.stdout + r.stderr


def files(out):
    return {f: open(os.path.join(out, f), "rb").read() for f in sorted(os.listdir(out))}


def three(name):
    return {f"{name}.{e}" for e in ("json", "step", "stl")}


@pytest.fixture(scope="module")
def alone(tmp_path_factory):
    """Each command by itself in an empty folder: {command: (files, text)}."""
    r = {}
    for c in (LEFT, RIGHT, WATCH):
        d = tmp_path_factory.mktemp("alone")
        text = mount(d, c)
        r[c] = files(d), text
    return r


def test_each_command_writes_only_what_it_names(alone):
    assert set(alone[LEFT][0]) == three("base-left") and set(alone[RIGHT][0]) == three("base-right")
    assert set(alone[WATCH][0]) == three("insert-mywatch")
    assert "Only the insert was written" in alone[WATCH][1]


@pytest.mark.parametrize("order", [(LEFT, RIGHT, WATCH), (WATCH, RIGHT, LEFT)])
def test_no_order_undoes_an_earlier_command(tmp_path, alone, order):
    for c in order:
        before = files(tmp_path)
        mount(tmp_path, c)
        after = files(tmp_path)
        assert all(after[f] == b for f, b in before.items()), c
    got = files(tmp_path)
    for c in order:
        for f, b in alone[c][0].items():
            assert f.endswith(".step") or got[f] == b, f      # STEP files carry the time of writing


def test_says_which_sizes_were_measured(alone):
    t = {line.split()[0]: line for line in alone[RIGHT][1].splitlines() if line.startswith("  ")}
    assert "62" in t["cuff_r"] and "given by you" in t["cuff_r"] and "DEFAULT" in t["lip"]
    j = json.loads(alone[RIGHT][0]["base-right.json"])
    assert j["side"] == "right" and j["boot"]["strap_drop"] == 14 and "lip" not in j["measured"]


def test_warns_when_the_lip_would_hang_above_the_edge(tmp_path):
    assert "3.5 mm lower" in mount(tmp_path, LEFT.replace("strap_drop=12", "strap_drop=1"))


def test_a_measured_base_does_not_go_back_to_default(tmp_path):
    mount(tmp_path, LEFT)
    before = files(tmp_path)
    assert "measured boot (left)" in mount(tmp_path, "", ok=False)                              # all standard parts into the same folder
    assert "strap_w=45" in mount(tmp_path, "--side left --set lip=no", ok=False)                # one size changed, the others forgotten
    assert "strap_w=45" in mount(tmp_path, "--side both --set cuff_r=62", ok=False)
    assert files(tmp_path) == before
    assert "strap_t 3, now 4" in mount(tmp_path, LEFT.replace("strap_t=3", "strap_t=4"))         # said, not silent
    assert set(files(tmp_path)) == three("base-left")


@pytest.mark.parametrize("args, says", [
    ("--set strap_w=45", "--side"), ("--side left --set strapw=45", "strapw"), ("--side left --set strap_w=wide", "wide"),
    ("--watch 45 38 12 --name band10", "standard"), ("--watch 45 38 12 --name ../base-left", "letters")])
def test_mistakes_are_refused_and_write_nothing(tmp_path, args, says):
    assert says in mount(tmp_path, args, ok=False)
    assert not os.listdir(tmp_path)


def test_the_guides_own_commands(tmp_path):
    """Every mount command of docs/build-guide.md, as printed and in that order."""
    text = open(os.path.join(HERE, "..", "docs", "build-guide.md")).read()
    lines = [x.split("mount.py ")[1] for x in text.splitlines() if x.startswith("uv run hardware/mount.py")]
    assert [x.split()[:2] for x in lines] == [["--side", "left"], ["--side", "right"], ["--watch", "46.57"]]
    for x in lines:
        before = files(tmp_path)
        said = mount(tmp_path, x)
        assert said.count("DEFAULT") == ("--set" in x), said          # only the lip
        assert before.items() <= files(tmp_path).items()
    assert set(files(tmp_path)) == three("base-left") | three("base-right") | three("insert-myband")
