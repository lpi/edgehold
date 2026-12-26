"""The door between page and analysis, on the desk with the real analysis: order of opening, the example flag, half a recording.

    uv run pytest webengine/test/test_bridge.py
"""
import json
import pathlib
import struct
import sys
import zlib

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import bridge  # noqa: E402

from edgehold.sim import scenarios  # noqa: E402
from edgehold.sim.render import render  # noqa: E402


def analyse(data, history=(), waiting=False):
    out = json.loads(bridge.analyse_bytes(data, "", json.dumps(list(history)), waiting))
    assert out["ok"], out
    return out


@pytest.fixture(scope="module")
def stems():
    """Three runs of one skier whose inside boot is late, an hour apart."""
    setup, out = None, []
    for i in range(3):
        r = render(scenarios.make("drawn", "stem", 0.4, seed=7, run=i), "band", seed=7000 + i, setup=setup, session="x", created_utc=f"2026-12-26T{9 + i:02d}:00:00Z")
        setup = setup or r.truth["setup"]
        out.append(r.skr)
    return out


def as_example(skr):
    """The same recording with source "example" in its header, as the iPhone app writes it (board #718)."""
    n = struct.unpack("<I", skr[12:16])[0]
    head = json.loads(skr[16:16 + n]) | {"source": "example"}
    body = json.dumps(head).encode()
    chunk = skr[8:12] + struct.pack("<I", len(body)) + body
    return skr[:8] + chunk + struct.pack("<I", zlib.crc32(chunk)) + skr[16 + n + 4:]


def test_same_cards_whatever_the_order_of_opening(stems):
    first = analyse(stems[0])
    second = analyse(stems[1], first["reports"])
    third = analyse(stems[2], first["reports"] + second["reports"])
    in_order = [x["cards"][0]["rule_id"] for x in (first, second, third)]
    assert in_order == ["warmup", "steady", "boot_lag"]

    c = analyse(stems[2])
    b = analyse(stems[1], c["reports"])
    a = analyse(stems[0], c["reports"] + b["reports"])
    assert [x["cards"][0]["rule_id"] for x in (a, b)] == ["warmup", "warmup"], "a later run is no history"
    reports, cards = [x["reports"][0] for x in (a, b, c)], [x["cards"][0] for x in (a, b, c)]
    for i in range(3):
        reports[i]["run_id"] = cards[i]["run_id"] = f"r{i}"
    again = json.loads(bridge.compare(json.dumps(reports), json.dumps(cards), "r1"))
    assert again["ok"], again
    assert [x["rule_id"] for x in again["cards"]] == in_order


def test_a_run_number_used_twice_does_not_join_two_descents(stems):
    """The first of two runs is deleted, so the third recording gets the number of the second. The engine renames the run; its descent must follow."""
    a, b = analyse(stems[0]), None
    b = analyse(stems[1], a["reports"])
    c = analyse(stems[2], b["reports"])  # a was deleted
    assert c["reports"][0]["run_id"] == b["reports"][0]["run_id"]
    c["reports"][0]["run_id"] = c["cards"][0]["run_id"] = "x-2b"
    again = json.loads(bridge.compare(json.dumps(b["reports"] + c["reports"]), json.dumps(b["cards"] + c["cards"]), "x-2b"))
    last = again["reports"][1]
    assert last["descent"] == "x-2b" and last["levels"]["boot_lag_s"]["runs"] == ["x-2", "x-2b"]


def test_example_is_marked_and_compared_with_nothing(stems):
    own = analyse(stems[0])
    ex = analyse(as_example(stems[1]), own["reports"])
    assert ex["example"] is True and own["example"] is False
    assert ex["cards"][0]["rule_id"] == "warmup" and all(c["state"] == "unknown" for c in ex["reports"][0]["changes"].values())


def test_half_a_recording_waits_and_goes_on_waiting(stems):
    first, second = analyse(stems[0]), None
    second = analyse(stems[1], first["reports"], waiting=True)
    assert second["cards"][0]["state"] == "waiting"
    r, c = first["reports"] + second["reports"], first["cards"] + second["cards"]
    again = json.loads(bridge.compare(json.dumps(r), json.dumps(c), r[1]["run_id"]))
    assert again["cards"][1]["state"] == "waiting"
