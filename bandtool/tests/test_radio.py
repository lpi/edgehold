"""The Bluetooth layer against a pretend `bleak`. Shows that the calls fit together; it says nothing about BlueZ or a band."""
import asyncio
import sys
import types

import pytest
from bandtool import decode, radio, rawlog
from bandtool.keyfile import BandKey
from bandtool.run import BandRun
from fakeband.band import FakeBand
from fakeband.clock import run

KEY = bytes(range(16))


def adv(name, rssi=-50):
    return types.SimpleNamespace(local_name=name, rssi=rssi, service_uuids=[], service_data={})


@pytest.fixture
def air(monkeypatch):
    """A room with devices. air.names: what advertises; air.fault: what goes wrong."""
    a = types.SimpleNamespace(names=["Xiaomi Smart Band 10 AB12", "Fridge"], fault=None, band=FakeBand(KEY), sizes=[], listening=[], open=False)

    class BleakError(Exception):
        pass

    class Scanner:
        @staticmethod
        async def discover(timeout, return_adv):
            await asyncio.sleep(timeout)
            return {str(i): (types.SimpleNamespace(name=n, address=str(i)), adv(n)) for i, n in enumerate(a.names)}

    class Client:
        def __init__(self, device, disconnected_callback, timeout):
            self.lost = disconnected_callback

        async def connect(self):
            if a.fault == "refuse":
                await asyncio.sleep(30)
                raise TimeoutError()
            a.open = True
            chars = {} if a.fault == "old" else {radio.FROM_BAND, radio.TO_BAND}
            if a.fault == "old":
                chars = {radio.OLD_FORMAT}
            c = {u: types.SimpleNamespace(uuid=u, max_write_without_response_size=100) for u in chars}
            self.services = types.SimpleNamespace(get_service=lambda u: types.SimpleNamespace(get_characteristic=c.get) if u == radio.SERVICE else None)

        async def start_notify(self, u, cb):
            if a.fault == "notify":
                raise BleakError("insufficient authentication")
            a.listening.append(u)
            a.band.connect(asyncio.get_running_loop().time())

            async def live():
                while True:
                    await asyncio.sleep(0.01)
                    for _, part in a.band.live(asyncio.get_running_loop().time()) or ():
                        cb(None, bytearray(part))
            self.task = asyncio.ensure_future(live())

        async def stop_notify(self, u):
            self.task.cancel()
            a.listening.remove(u)

        async def write_gatt_char(self, c, data, response):
            assert c.uuid == radio.TO_BAND and response is False
            a.sizes.append(len(data))
            a.band.hear(bytes(data), asyncio.get_running_loop().time())

        async def disconnect(self):
            a.open = False

    m, e = types.ModuleType("bleak"), types.ModuleType("bleak.exc")
    m.BleakScanner, m.BleakClient, e.BleakError = Scanner, Client, BleakError
    monkeypatch.setitem(sys.modules, "bleak", m)
    monkeypatch.setitem(sys.modules, "bleak.exc", e)
    return a


def try_it(tmp_path, suffix=None, seconds=10):
    async def job():
        r = BandRun(radio.BleRadio(suffix), BandKey(KEY), "left", rawlog.RawLog(tmp_path / "x.sbrl"), lambda s: None)
        r.begin()
        ok = await r.until(lambda s: s.stage == "streaming", 60)
        if ok:
            await asyncio.sleep(seconds)
        await r.end()
        return r
    return run(job())


def test_whole_way(air, tmp_path):
    r = try_it(tmp_path, "AB12")
    assert r.error is None and not air.listening and not air.open and air.band.open_sport is None and not air.band.errors
    assert max(air.sizes) <= 100
    assert len(decode.decode(rawlog.read(tmp_path / "x.sbrl"), KEY).acc) > 900


@pytest.mark.parametrize("fault,words", [("refuse", "Bluetooth > off"), ("notify", "insufficient authentication"), ("old", "older format")])
def test_faults_are_explained(air, tmp_path, fault, words):
    air.fault = fault
    r = try_it(tmp_path)
    assert words in r.error and not air.open and not air.sizes


def test_which_band(air, tmp_path):
    air.names = ["Xiaomi Smart Band 10 Pro 1111", "Xiaomi Smart Band 9 2222"]
    assert "No Smart Band 10" in try_it(tmp_path).error
    air.names = ["Xiaomi Smart Band 10 AB12", "Xiaomi Smart Band 10 CD34"]
    (tmp_path / "x.sbrl").unlink()
    assert "Several" in try_it(tmp_path).error
    rows = [(types.SimpleNamespace(name=n), adv(n)) for n in air.names]
    assert radio.pick(rows, "CD34").name.endswith("CD34")
