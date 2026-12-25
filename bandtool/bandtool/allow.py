"""The only door to the band. Every byte the tool writes passes Gate.check, which knows a short list of messages and refuses all others.

A message is not judged by its type number alone. The gate takes the few free values out of it (a time, a sport from a list of two, a nonce),
builds the message again itself, and lets it through only if both are the same byte for byte. An extra field, another order or another value is refused.
So firmware, factory reset, unbinding, settings, notifications, and the message that makes the band delete health files cannot be sent, whatever calls the gate.
"""
from __future__ import annotations

import struct

from . import wire as w


class Refused(Exception):
    pass


class Cleared(bytes):
    """Bytes that passed the gate. The radio takes nothing else, and only Gate.check makes them."""


ALLOWED = {
    (1, 26): "login, first step",
    (1, 27): "login, second step",
    (2, 1): "ask for the battery level",
    (2, 2): "ask for model and firmware version",
    (8, 26): "open, keep open, pause and finish the motion workout (810 or 812 only)",
    (8, 30): "answer the band's question whether the workout may start",
    (8, 49): "seconds shown on the band during the workout",
}


class Gate:
    """One per connection."""

    def __init__(self):
        self.keys: w.Keys | None = None  # set when the login is through; from then on only sealed messages may go out
        self.pending: w.Keys | None = None
        self.nonces: tuple[bytes, bytes] | None = None
        self.sent: list[tuple[int, int]] = []

    def check(self, data: bytes) -> Cleared:
        """Returns the same bytes, or raises Refused."""
        self._judge(data)
        return Cleared(data)

    def _judge(self, data):
        if len(data) < 8 or data[:2] != w.MAGIC:
            raise Refused("not a frame")
        kind, seq, n, _ = struct.unpack_from("<BBHH", data, 2)
        body = data[8:]
        if n != len(body) or data != w.frame(kind, seq, body):
            raise Refused("damaged frame")
        if kind == w.ACK and not body or kind == w.SESSION and seq == 0 and body == w.OPEN_SESSION:
            return
        if kind != w.DATA or len(body) < 3:
            raise Refused(f"frame kind {kind}")
        if body[0] != w.CH_COMMAND:
            raise Refused(f"channel {body[0]}: only commands may go out, never uploads")
        if body[1] == w.PLAIN:
            what = self._command(body[2:])
            if what[0] != 1:
                raise Refused("only the login goes out unencrypted")
        elif body[1] == w.SEALED and self.keys:
            what = self._command(w.ctr(self.keys.to_band, body[2:]))
            if what[0] == 1:
                raise Refused("a login message must not be encrypted")
        else:
            raise Refused("encrypted message before the login")
        self.sent.append(what)

    def _command(self, c: bytes) -> tuple[int, int]:
        try:
            what = (w.get(c, 1), w.get(c, 2))
            rebuilt = self._rebuild(what, c)
        except (ValueError, TypeError) as e:
            raise Refused(f"unreadable command: {e}") from None
        if rebuilt is None:
            raise Refused(f"command {what} is not on the list")
        if rebuilt != c:
            raise Refused(f"command {what} is not exactly as allowed")
        return what

    def _rebuild(self, what, c):
        if what == (1, 26):
            n = w.get(c, 3, 30, 1)
            return w.msg_hello(n) if len(n) == 16 else None
        if what == (1, 27):
            return w.msg_confirm(self.pending, *self.nonces) if self.pending and self.nonces else None
        if what == (2, 1):
            return w.msg_battery()
        if what == (2, 2):
            return w.msg_device_info()
        if what == (8, 26):
            s = w.get(c, 10, 20)
            t, sport, status, z = w.get(s, 1), w.get(s, 3), w.get(s, 4), w.get(s, 2, 1)
            quarters = z >> 1 if not z & 1 else -(z + 1 >> 1)
            if sport not in w.SPORTS or status not in (w.STARTED, w.PAUSED, w.FINISHED) or not 0 < t < 1 << 32 or abs(quarters) > 56:
                return None
            return w.msg_workout(status, sport, t, quarters)
        if what == (8, 30):
            return w.msg_agree()
        if what == (8, 49):
            t = w.get(c, 10, 41, 1)
            return w.msg_screen(t) if t < 1 << 20 else None
        return None
