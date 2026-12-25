"""Nothing but the few allowed messages can go out."""
import ast
import pathlib
import random

import pytest
from bandtool import allow, wire as w
from bandtool.allow import Cleared, Gate, Refused
from fakeband import band as f

SRC = pathlib.Path(allow.__file__).parent
K = w.session_keys(bytes(16), bytes(range(16)), bytes(range(16, 32)))


def gate(ready=True):
    g = Gate()
    g.pending, g.nonces = K, (bytes(range(16)), bytes(range(16, 32)))
    g.keys = K if ready else None
    return g


def sealed(c):
    return w.frame(w.DATA, 5, b"\1\2" + w.ctr(K.to_band, c))


GOOD = [w.msg_battery(), w.msg_device_info(), w.msg_agree(), w.msg_screen(0), w.msg_screen(4000)] + [
    w.msg_workout(s, p, 1_790_000_000, z) for s in (0, 1, 3) for p in (810, 812) for z in (-48, -14, -1, 0, 1, 22, 56)]


def test_the_list_itself():
    assert set(allow.ALLOWED) == {(1, 26), (1, 27), (2, 1), (2, 2), (8, 26), (8, 30), (8, 49)}


def test_allowed_messages_pass():
    g = gate()
    for c in GOOD:
        assert g.check(sealed(c)) == sealed(c)
    assert set(g.sent) == set(allow.ALLOWED) - {(1, 26), (1, 27)}
    g = gate(False)
    for c in (w.msg_hello(bytes(16)), w.msg_confirm(K, *g.nonces)):
        g.check(w.frame(w.DATA, 0, b"\1\1" + c))
    g.check(w.frame(w.SESSION, 0, w.OPEN_SESSION))
    g.check(w.frame(w.ACK, 77))


def test_every_other_type_and_subtype_is_refused():
    """0..255 x 0..255, empty and with content: among them 2/3 clock, 2/0 restart, reset and power off, 8/5 delete health files, 22/x uploads and firmware."""
    g = gate()
    bare = {(2, 1), (2, 2)}
    for a in range(256):
        for b in range(256):
            c = w.pb((1, a), (2, b))
            if (a, b) in bare:
                continue
            with pytest.raises(Refused):
                g.check(sealed(c))
    for a, b in [(a, b) for a in range(40) for b in range(130)]:
        with pytest.raises(Refused):
            g.check(sealed(w.pb((1, a), (2, b), (4, w.pb((1, 1))))))
    assert not g.sent


@pytest.mark.parametrize("c", [
    w.msg_workout(2, 810, 1_790_000_000, 0),  # resume: not needed
    w.msg_workout(0, 1, 1_790_000_000, 0),  # a real outdoor run, which would be stored
    w.msg_workout(0, 810, 0, 0),
    w.msg_workout(0, 810, 1_790_000_000, 0) + w.pb((4, w.pb((1, 1)))),  # something riding along
    w.pb((1, 8), (2, 26), (10, w.pb((20, w.pb((1, 9), (2, w.pb((1, 0))), (3, 810), (4, 0), (6, 2)))))),  # another version
    w.pb((2, 1), (1, 2)),  # another order
    w.pb((1, 2), (1, 2), (2, 1)),
    w.pb((1, 2), (2, 0), (2, 1)),  # last value wins, but it is not the plain form
    w.msg_hello(bytes(16)),  # login inside the encryption
    b"", b"\x08",
])
def test_near_misses_are_refused(c):
    with pytest.raises(Refused):
        gate().check(sealed(c))


def test_wrong_wrapping_is_refused():
    battery = w.msg_battery()
    for data, ready in [
        (w.frame(w.DATA, 0, b"\1\1" + battery), True), (w.frame(w.DATA, 0, b"\1\1" + battery), False), (sealed(battery), False),
        (w.frame(w.DATA, 0, b"\2\1" + bytes(200)), True), (w.frame(w.DATA, 0, b"\2\2" + bytes(200)), True), (w.frame(w.DATA, 0, b"\5\2" + bytes(20)), True),
        (w.frame(w.DATA, 0, b"\2\2" + w.ctr(K.to_band, battery)), True), (w.frame(w.DATA, 0, b"\5\2" + w.ctr(K.to_band, battery)), True),  # right message, wrong channel
        (w.frame(w.SESSION, 0, b"\3"), True), (w.frame(w.SESSION, 1, w.OPEN_SESSION), True), (w.frame(w.NACK, 0), True), (w.frame(w.ACK, 0, b"x"), True),
        (sealed(battery) + sealed(battery), True), (sealed(battery)[:-1], True), (b"", True), (b"\xa5\xa5", True), (b"\0" + sealed(battery), True)]:
        with pytest.raises(Refused):
            gate(ready).check(data)


def test_random_changes_never_get_through_as_something_else():
    """Change bytes of allowed messages. Whatever still passes must be an allowed message again, judged by the pretend band's own parser."""
    rng, g, passed = random.Random(1), gate(), 0
    for _ in range(30000):
        c = bytearray(rng.choice(GOOD))
        for _ in range(rng.choice((1, 1, 2, 3))):
            how = rng.randrange(3)
            i = rng.randrange(len(c)) if c else 0
            if how == 0 and c:
                c[i] = rng.randrange(256)
            elif how == 1:
                c.insert(i, rng.randrange(256))
            elif c:
                del c[i]
        try:
            g.check(sealed(bytes(c)))
        except Refused:
            continue
        passed += 1
        t = f.tree(bytes(c))
        what = (t[1][0], t[2][0])
        assert what in allow.ALLOWED
        if what == (8, 26):
            s = f.tree(f.dig(bytes(c), 10, 20))
            assert s[3][0] in (810, 812) and s[4][0] in (0, 1, 3) and set(s) == {1, 2, 3, 4, 6}
        elif what == (8, 49):
            assert set(f.tree(f.dig(bytes(c), 10, 41))) == {1, 2, 3, 4}
        elif what == (8, 30):
            assert bytes(c) == w.msg_agree()
    assert passed > 100  # times and seconds may change


def test_one_door_only():
    """In the whole program exactly one call writes to a characteristic, only the gate makes Cleared bytes, and the radio takes nothing else."""
    writes, makes = [], []
    for p in SRC.glob("*.py"):
        for n in ast.walk(ast.parse(p.read_text())):
            if isinstance(n, ast.Call):
                name = getattr(n.func, "attr", getattr(n.func, "id", ""))
                if name in ("write_gatt_char", "write_gatt_descriptor"):
                    writes.append(p.name)
                if name == "Cleared":
                    makes.append(p.name)
    assert writes == ["radio.py"] and makes == ["allow.py"]


def test_radio_refuses_uncleared_bytes():
    import asyncio
    from bandtool.radio import BleRadio, RadioProblem
    with pytest.raises(RadioProblem):
        asyncio.run(BleRadio().write(sealed(w.msg_battery())))
    asyncio.run(BleRadio().write(Cleared(b"")))  # not connected: nothing happens
