"""Keeps one band connected and writes the raw log. Whatever ends the run, the workout on the band is closed first if the band can still be reached."""
from __future__ import annotations

import asyncio
import time
from collections import Counter

from .link import Session
from .rawlog import RawLog

TRIES = 6


def utc_quarters():
    return time.localtime().tm_gmtoff // 900


class BandRun:
    def __init__(self, radio, key, side="none", log: RawLog | None = None, say=print, **session):
        self.radio, self.key, self.side, self.log = radio, key, side, log
        self._say, self._options = say, session
        self.session = None
        self.levels = []  # (host s, battery %)
        self.total = Counter()
        self.samples = 0
        self.last_batch = None
        self.firmware = self.model = self.sport = None
        self.stopped = asyncio.Event()
        self.error = None
        self._out = asyncio.Queue()
        self._lost = asyncio.Event()
        self._want = False
        self.task = None

    def now(self):
        return asyncio.get_running_loop().time()

    def say(self, text):
        self._say(f"[{self.side}] {text}" if self.side != "none" else text)

    def mark(self, **what):
        if self.log:
            self.log.mark(int(self.now() * 1e9), **what)

    def _record(self, kind, data=b"", t=None):
        if self.log:
            self.log.add(kind, t if t is not None else int(self.now() * 1e9), data)

    # radio callbacks
    def _data(self, data, t):
        self._record("R", data, t)
        if self.session:
            self.session.received(data, t)

    def _send(self, frame):
        self._record("T", frame)
        self._out.put_nowait(frame)

    def _batch(self, b, t):
        self.samples += len(b.acc)
        self.last_batch = b

    async def _writer(self):
        while True:
            f = await self._out.get()
            try:
                await self.radio.write(f)
            except Exception as e:  # the link broke while writing
                self.say(f"Sending failed ({type(e).__name__}).")
                self._lost.set()
            self._out.task_done()

    # life
    def begin(self, stream=True):
        self._want = stream
        self.task = asyncio.ensure_future(self._live())

    async def _live(self):
        writer = asyncio.ensure_future(self._writer())
        self.radio.on_data, self.radio.on_lost = self._data, self._lost.set
        failures = 0
        try:
            while not self.stopped.is_set():
                self._lost.clear()
                try:
                    await self.radio.connect()
                except Exception as e:
                    failures += 1
                    if self._ending:
                        return
                    if self.total["connected"] == 0 or failures >= TRIES:  # the first time, say at once what is wrong
                        self.error = str(e) or type(e).__name__
                        return
                    self.say("Not found yet, trying again.")
                    await asyncio.sleep(min(2 * failures, 10))
                    continue
                self.total["connected"] += 1
                self._record("C")
                s = self.session = Session(self.key.reveal(), self._send, self.now, self.say, self._batch, utc_quarters=utc_quarters(), **self._options)
                s.want_stream = self._want
                s.connected()
                ok = await self._talk(s)
                self.total.update({k: v for k, v in s.count.items() if v})
                await self.radio.close()
                self._record("D")
                if s.stage == "failed":
                    self.error = s.why
                    return
                if ok or self._ending:
                    return
                failures = 0 if s.count["batches"] else failures + 1
                if failures >= TRIES:
                    self.error = "The connection keeps breaking."
                    return
                self.say("Connection lost, looking for the band again.")
                await asyncio.sleep(1)
        finally:
            writer.cancel()
            await self.radio.close()
            self.stopped.set()

    async def _talk(self, s):
        """True: ended on purpose or for good. False: the link broke."""
        asked = self.now()
        while s.stage not in ("done", "failed"):
            if self._lost.is_set():
                return False
            s.tick()
            if self.now() - asked > 60:
                asked = self.now()
                s.ask_battery()
            if s.battery is not None and (not self.levels or s.battery != self.levels[-1][1]):
                self.levels.append((self.now(), s.battery))
                self.mark(battery=s.battery, charging=s.charging)
            if s.firmware and not self.firmware:
                self.firmware, self.model = s.firmware, s.model
                self.mark(firmware=s.firmware, model=s.model)
            if s.stage == "streaming" and self.sport != s.sport:
                self.sport = s.sport
                self.mark(sport=s.sport)
            if self._ending and s.stage not in ("pausing", "finishing"):
                s.stop()
            await asyncio.sleep(0.05)
        await self._out.join()
        return True

    _ending = False

    async def until(self, test, seconds):
        """Waits until test(session) holds. False when time is up or the run ended."""
        end = self.now() + seconds
        while self.now() < end and not self.stopped.is_set():
            if self.session and test(self.session):
                return True
            await asyncio.sleep(0.05)
        return False

    async def end(self):
        """Closes the workout, stops listening and disconnects. Safe to call at any time and more than once."""
        self._ending = True
        if self.task and not self.task.done():
            try:
                await asyncio.wait_for(asyncio.shield(self.task), 15)
            except TimeoutError:
                self.task.cancel()
                await asyncio.gather(self.task, return_exceptions=True)
        if self.log:
            self.log.close()

    @property
    def left_open(self):
        """The workout may still be running on the band, because the link broke before it could be closed."""
        return bool(self.session and self.session.opened and self.session.stage not in ("done", "failed"))
