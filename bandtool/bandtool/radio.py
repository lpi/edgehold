"""Bluetooth LE through BlueZ. UNTESTED WITH A REAL BAND. This is the only file that writes to a characteristic, and it takes nothing but frames from the gate."""
from __future__ import annotations

import asyncio
import re

from .allow import Cleared

U = "0000{}-0000-1000-8000-00805f9b34fb".format
SERVICE, FROM_BAND, TO_BAND = U("fe95"), U("005e"), U("005f")
OLD_FORMAT = U("0051")
NAME = re.compile(r"Smart Band|Mi Band|Redmi", re.I)


class RadioProblem(Exception):
    pass


ADVICE = """The band did not accept the connection. In this order:
 1. iPhone: Settings > Bluetooth > off (the switch in Control Centre is not enough). Wait 20 s, touch the band's screen, try again.
 2. Look at the band: does it ask whether to connect? Accept, and run the same command with --pair.
 3. Restart the band from its own menu (restart, NOT factory reset) and try again.
 4. Still refused: it probably answers only to the phone it was paired with. That is a result, not a fault. See "If the band refuses this server" in
    docs/streams/band-desk.md. Do not reset the band: a reset changes the key."""


async def scan(seconds=10.0, everything=False):
    """[(device, advertisement)], strongest first."""
    from bleak import BleakScanner
    found = await BleakScanner.discover(timeout=seconds, return_adv=True)
    rows = [(d, a) for d, a in found.values() if everything or NAME.search(a.local_name or d.name or "") or SERVICE in a.service_uuids or SERVICE in a.service_data]
    return sorted(rows, key=lambda r: -r[1].rssi)


def pick(rows, suffix=None):
    named = [r for r in rows if re.search(r"Smart Band 10(?! ?Pro)", r[1].local_name or r[0].name or "")]
    if suffix:
        named = [r for r in named if (r[1].local_name or r[0].name or "").upper().endswith(suffix)]
    if not named:
        raise RadioProblem("No Smart Band 10" + (f" ending in {suffix}" if suffix else "") + " is in sight. While it is connected to the iPhone it is invisible: turn "
                           "Bluetooth off on the iPhone in Settings.")
    if len(named) > 1:
        raise RadioProblem("Several Smart Band 10 are in sight. Put the line `name = Xiaomi Smart Band 10 XXXX` into the key file, with the last four characters of the right one.")
    return named[0][0]


class BleRadio:
    def __init__(self, suffix=None, pair=False, seconds=12.0):
        self.suffix, self.pair, self.seconds = suffix, pair, seconds
        self.on_data = self.on_lost = lambda *a: None
        self.client = self.device = None
        self.name = "?"
        self._line = asyncio.Lock()

    async def connect(self):
        from bleak import BleakClient
        from bleak.exc import BleakError
        self.device = pick(await scan(self.seconds), self.suffix)
        self.name = self.device.name
        client = BleakClient(self.device, disconnected_callback=lambda c: self.on_lost() if c is self.client else None, timeout=30)
        try:
            await client.connect()
            if self.pair:
                await client.pair()
        except (BleakError, TimeoutError, OSError) as e:
            await _quietly(client.disconnect())
            raise RadioProblem(f"{ADVICE}\n(Bluetooth says: {type(e).__name__} {e})") from None
        s = client.services.get_service(SERVICE)
        if not s or not s.get_characteristic(FROM_BAND) or not s.get_characteristic(TO_BAND):
            old = bool(s and s.get_characteristic(OLD_FORMAT))
            await _quietly(client.disconnect())
            raise RadioProblem("This band " + ("speaks the older format (0051/0052), which this tool does not." if old else "does not offer the channel FE95/005E/005F."))
        self.client, self.tx = client, s.get_characteristic(TO_BAND)
        loop = asyncio.get_running_loop()
        try:
            await client.start_notify(FROM_BAND, lambda _, d: self.on_data(bytes(d), int(loop.time() * 1e9)))  # only 005E: listening on 005F as well upset one project's login
        except (BleakError, TimeoutError, OSError) as e:
            await self.close()
            raise RadioProblem(f"{ADVICE}\n(Turning on the data channel failed: {type(e).__name__} {e})") from None

    async def write(self, frame: Cleared):
        """Pieces keep their order."""
        if type(frame) is not Cleared:
            raise RadioProblem("refused: these bytes did not pass the gate")
        async with self._line:
            if not self.client:
                return
            n = max(20, self.tx.max_write_without_response_size)
            for i in range(0, len(frame), n):
                await self.client.write_gatt_char(self.tx, frame[i:i + n], response=False)

    async def close(self):
        c, self.client = self.client, None
        if c:
            await _quietly(c.stop_notify(FROM_BAND))
            await _quietly(c.disconnect())


async def _quietly(job):
    try:
        await asyncio.wait_for(job, 10)
    except Exception:  # the link may be gone already
        pass
