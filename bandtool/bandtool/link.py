"""One connection to one band: login, opening the motion workout, keeping it open, closing it. No radio and no waiting in here: bytes and the time come in, bytes go out.

Every outgoing byte passes the gate in allow.py. Times are seconds on any steady clock.
"""
from __future__ import annotations

import collections
import hashlib
import os
import time

from . import wire as w
from .allow import Gate

SCREEN_FAST, SCREEN_SLOW = 1.0, 5.0  # how often the band's screen gets its seconds; Gadgetbridge does the same
KEEP_OPEN = 24.0  # the band ends the workout by itself unless "started" is repeated
FINISH_GAP = 0.5  # a "finished" that follows too closely is ignored, and the workout stays open
NO_DATA = 12.0
CONFIRM_WINDOW = 180.0
ERRORS = {1: "already bound", 2: "information missing", 3: "bad value", 4: "not bound to anything", 5: "server error", 6: "cancelled on the band", 7: "proof wrong",
          8: "steps out of order", 9: "another user", 10: "too many phones connected", 100: "unknown"}


class Session:
    """stage: off, session, login, confirm, proving, ready, closing, opening, streaming, pausing, finishing, done, failed"""

    def __init__(self, key: bytes, send, now, say=lambda s: None, on_batch=lambda b, t: None, sports=(810, 812), screen=True, nonce=lambda: os.urandom(16),
                 unix=lambda: int(time.time()), utc_quarters=0):
        self._key, self._send_raw, self.now, self.say, self.on_batch = key, send, now, say, on_batch
        self.sports, self.screen, self._nonce, self._unix, self._quarters = tuple(sports), screen, nonce, unix, utc_quarters
        self.gate = Gate()
        self.stage, self.why, self.since = "off", "", now()
        self.parts, self.seq = w.Assembler(), 0
        self.sent = collections.OrderedDict()  # frames the band has not confirmed
        self.recent = collections.deque(maxlen=32)
        self.last_seq = None
        self.want_stream = self.want_stop = False
        self.sport = self.sports[0]
        self.sport_tried, self.restarts, self.mismatches, self.sessions = 1, 0, 0, 0
        self.heard = self.kept = self.shown = self.opened = self.deadline = 0.0
        self.battery = self.charging = self.firmware = self.model = None
        self.count = collections.Counter()
        self.unknown = collections.Counter()  # (type, subtype) of messages nobody here understands

    def __repr__(self):
        return f"<Session {self.stage}>"

    # going out --------------------------------------------------------------------------------------------------------------------------
    def _out(self, data):
        self._send_raw(self.gate.check(data))

    def _command(self, c, sealed=True):
        body = bytes([w.CH_COMMAND, w.SEALED]) + w.ctr(self.gate.keys.to_band, c) if sealed else bytes([w.CH_COMMAND, w.PLAIN]) + c
        f = w.frame(w.DATA, self.seq, body)
        self.sent[self.seq] = f
        while len(self.sent) > 32:
            self.sent.popitem(last=False)
        self.seq = self.seq + 1 & 255
        self._out(f)

    def _workout(self, status):
        self._command(w.msg_workout(status, self.sport, self._unix(), self._quarters))

    def _go(self, stage):
        self.stage, self.since = stage, self.now()

    def _fail(self, why):
        self.why = why
        self._go("failed")
        self.say(why)

    # what the caller asks for -----------------------------------------------------------------------------------------------------------
    def connected(self):
        """Notifications are on: begin."""
        self._go("session")
        self._out(w.frame(w.SESSION, 0, w.OPEN_SESSION))

    def ask_battery(self):
        if self.gate.keys and self.stage not in ("done", "failed"):
            self._command(w.msg_battery())

    def start(self):
        self.want_stream, self.want_stop = True, False
        if self.stage == "ready":
            self._close_then_open()

    def stop(self):
        """Pause, half a second, finished. Then stage is done."""
        self.want_stream, self.want_stop = False, True
        if self.gate.keys and self.stage in ("ready", "closing", "opening", "streaming"):
            self._workout(w.PAUSED)
            self._go("pausing")
        elif self.stage not in ("pausing", "finishing", "failed"):
            self._go("done")

    def _close_then_open(self):
        self._workout(w.FINISHED)  # one left open by an earlier connection would block the new one
        self._go("closing")

    def tick(self):
        """Call about twenty times a second."""
        t = self.now()
        waited = t - self.since
        s = self.stage
        if s == "session" and waited > 8:
            self._fail("The band does not answer. Is Bluetooth off on the iPhone?")
        elif s in ("login", "proving") and waited > 10:
            self._fail("The band stopped answering during the login.")
        elif s == "confirm":
            if t > self.deadline:
                self._fail("Nobody confirmed the connection on the band.")
            elif waited > 6:
                self._hello("confirm")
        elif s == "closing" and waited >= FINISH_GAP:
            self._go("opening")
            self.opened = self.kept = t
            self.shown = 0.0
            self._workout(w.STARTED)
        elif s in ("opening", "streaming"):
            self._while_open(t, waited)
        elif s == "pausing" and waited >= FINISH_GAP:
            self._workout(w.FINISHED)
            self._go("finishing")
        elif s == "finishing" and (waited > 2 or not self.sent and waited > 0.2):
            self._go("done")

    def _while_open(self, t, waited):
        if t - self.kept >= KEEP_OPEN:
            self.kept = t
            self._workout(w.STARTED)
        if self.screen and t - self.shown >= (SCREEN_FAST if t - self.opened < 10 else SCREEN_SLOW):
            self.shown = t
            self._command(w.msg_screen(int(t - self.opened)))
        if t - max(self.heard, self.since) > NO_DATA:
            if self.stage == "opening" and self.sport_tried < len(self.sports):
                self._workout(w.FINISHED)
                self.sport = self.sports[self.sport_tried]
                self.sport_tried += 1
                self.say(f"No motion data. Trying workout {self.sport} ({w.SPORTS[self.sport]}).")
                self._close_then_open()
            elif self.restarts < 3 and self.count["batches"]:
                self.restarts += 1
                self.say("Motion data stopped. Opening the workout again.")
                self._close_then_open()
            else:
                self._workout(w.FINISHED)
                self._fail("The band is logged in but sends no motion data. Take it off the charger, put it on your wrist, wake its screen, and try again.")

    # coming in --------------------------------------------------------------------------------------------------------------------------
    def received(self, data: bytes, t_host_ns: int):
        for f in self.parts.feed(data):
            if f.kind == w.ACK:
                self.sent.pop(f.seq, None)
            elif f.kind == w.NACK:
                self.count["nack"] += 1
                if 0 < (self.seq - f.seq & 255) <= 32:
                    for i in range(self.seq - f.seq & 255):
                        if (g := self.sent.get(f.seq + i & 255)) is not None:
                            self._out(g)
            elif f.kind == w.SESSION:
                self._session_reply(f.payload)
            else:
                self._out(w.frame(w.ACK, f.seq))
                self._data(f, t_host_ns)
        self.count["bad_crc"] = self.parts.bad_crc

    def _session_reply(self, p):
        if p[:1] != b"\x02" or self.stage in ("login", "confirm", "proving", "done", "failed"):
            return  # the same answer can come twice
        self.sessions += 1
        if self.sessions > 4:
            return self._fail("The band keeps starting the connection anew.")
        self.gate.keys = self.gate.pending = None  # the band forgot the old keys, whatever we were doing
        self.sent.clear()
        self.seq, self.last_seq = 0, None
        self.recent.clear()
        self._hello("login")

    def _hello(self, stage):
        self._phone_nonce = self._nonce()
        self._go(stage)
        self._command(w.msg_hello(self._phone_nonce), sealed=False)

    def _data(self, f, t):
        mark = (f.seq, hashlib.blake2s(f.payload, digest_size=8).digest())
        if mark in self.recent:
            self.count["frames_twice"] += 1
            return
        if self.last_seq is not None:
            self.count["frames_missing"] += min(f.seq - self.last_seq - 1 & 255, 255) if (f.seq - self.last_seq & 255) < 128 else 0
        self.recent.append(mark)
        self.last_seq = f.seq
        if len(f.payload) < 3 or f.payload[0] & 15 != w.CH_COMMAND:
            self.count["other_channel"] += 1  # health files, if any: never asked for, never confirmed as read
            return
        body = f.payload[2:]
        if f.payload[1] == w.SEALED:
            if not self.gate.keys:
                self.count["sealed_early"] += 1  # still under the keys of an earlier connection
                return
            body = w.ctr(self.gate.keys.from_band, body)
        try:
            self._command_in(body, t)
        except (ValueError, TypeError):
            self.count["unreadable"] += 1

    def _command_in(self, c, t):
        what = (w.get(c, 1), w.get(c, 2))
        if what in ((1, 26), (1, 16)) and self.stage in ("login", "confirm"):
            self._band_nonce(c, what[1])
        elif what == (1, 27) and self.stage == "proving":
            if e := w.get(c, 3, 3, default=0):
                return self._fail(f"The band refused the login: {ERRORS.get(e, e)}.")
            self.gate.keys = self.gate.pending
            self._go("ready")
            self.say("Logged in.")
            self._command(w.msg_battery())
            self._command(w.msg_device_info())
            if self.want_stream:
                self._close_then_open()
        elif what == (2, 1):
            v = w.get(c, 4, 2, 1, 1)
            if isinstance(v, int) and v <= 100:
                self.battery, self.charging = v, w.get(c, 4, 2, 1, 2) == 1
        elif what == (2, 2):
            text = lambda n: (w.get(c, 4, 3, n) or b"").decode("utf-8", "replace")
            self.firmware, self.model = text(2), text(4)  # field 1 is the serial number: not kept
        elif what == (8, 30):
            if self.stage in ("opening", "streaming"):
                self._command(w.msg_agree())
        elif what == (8, 53):
            b = w.read_batch(c)
            if b and self.stage in ("opening", "streaming"):
                self.count["batches"] += 1
                self.heard = self.now()
                if self.stage == "opening":
                    self._go("streaming")
                    self.say(f"Receiving motion data (workout {self.sport}).")
                self.on_batch(b, t)
        elif what == (8, 26):
            if w.get(c, 10, 20, 4) == w.FINISHED and self.stage == "streaming":
                self.count["closed_by_band"] += 1
        else:
            self.unknown[what] += 1

    def _band_nonce(self, c, sub):
        n, proof = w.get(c, 3, 31, 1), w.get(c, 3, 31, 2)
        if not n or not proof:
            if sub == 16:
                self._wait_for_owner()
            else:
                e = w.get(c, 3, 3) or w.get(c, 3, 8)
                self._fail(f"The band refused the login: {ERRORS.get(e, e)}.")
            return
        k = w.session_keys(self._key, self._phone_nonce, n)
        if w.band_proof(k, self._phone_nonce, n) != proof:
            if sub == 16:
                return self._wait_for_owner()
            if self.stage == "confirm":
                return  # it cannot prove anything before the owner has agreed; tick asks again
            self.mismatches += 1
            if self.mismatches >= 3:
                return self._fail("The key does not fit this band. Pairing the band again changes the key: read it again.")
            return self._hello("login")  # the answer may have been to an older question
        self.gate.pending, self.gate.nonces = k, (self._phone_nonce, n)
        self._go("proving")
        self._command(w.msg_confirm(k, self._phone_nonce, n), sealed=False)

    def _wait_for_owner(self):
        if self.stage != "confirm":
            self.say("LOOK AT THE BAND: it asks whether this computer may connect. Accept it there.")
            self._go("confirm")
        self.deadline = self.now() + CONFIRM_WINDOW
