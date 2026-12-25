"""Joins the pretend band to bandtool in place of Bluetooth."""
import asyncio


class FakeRadio:
    """Same four things as bandtool.radio.BleRadio: connect, write, close, and the two callbacks."""

    def __init__(self, band, fail_first=0):
        self.band, self.fail = band, fail_first
        self.on_data = self.on_lost = lambda *a: None
        self.task = None
        self.name = "Xiaomi Smart Band 10 FA4E"

    def now(self):
        return asyncio.get_running_loop().time()

    async def connect(self):
        await asyncio.sleep(0.3)
        if self.fail:
            self.fail -= 1
            raise ConnectionError("the pretend band did not accept the connection")
        self.band.connect(self.now())
        self.task = asyncio.ensure_future(self._live())

    async def _live(self):
        while True:
            await asyncio.sleep(0.01)
            due = self.band.live(self.now())
            if due is None:
                return self.on_lost()
            for _, part in due:
                self.on_data(part, int(self.now() * 1e9))

    async def write(self, frame):
        if self.band.connected:
            self.band.hear(frame, self.now())

    async def close(self):
        if self.task:
            self.task.cancel()
        self.band.leave()
