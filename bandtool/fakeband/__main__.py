"""python -m fakeband: this computer plays a Smart Band 10 over real Bluetooth, so that the iPhone app can be tried before a band is here.

The key is the public test key 000102030405060708090a0b0c0d0e0f. Type still, turns, knock or buzz and Enter to change what the pretend sensor feels; Ctrl-C ends it.
Whether an iPhone connects to it is UNTESTED: only the registration with BlueZ was tried. Its radio behaviour is that of this computer, not of a band.
"""
import argparse
import asyncio
import sys

from dbus_fast import BusType, Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.constants import PropertyAccess
from dbus_fast.service import ServiceInterface, dbus_property, method

from .band import FakeBand, Sensor

KEY = bytes(range(16))
UUID = "0000{}-0000-1000-8000-00805f9b34fb".format
APP = "/pretend_band"


class Service(ServiceInterface):
    def __init__(self):
        super().__init__("org.bluez.GattService1")

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> "s":
        return UUID("fe95")

    @dbus_property(access=PropertyAccess.READ)
    def Primary(self) -> "b":
        return True


class Characteristic(ServiceInterface):
    def __init__(self, short, player):
        super().__init__("org.bluez.GattCharacteristic1")
        self.short, self.player, self.value = short, player, b""

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> "s":
        return UUID(self.short)

    @dbus_property(access=PropertyAccess.READ)
    def Service(self) -> "o":
        return APP + "/s"

    @dbus_property(access=PropertyAccess.READ)
    def Flags(self) -> "as":
        return ["write-without-response", "notify"]

    @dbus_property(access=PropertyAccess.READ)
    def Value(self) -> "ay":
        return self.value

    @method()
    def WriteValue(self, value: "ay", options: "a{sv}"):
        if self.short == "005f":
            self.player.hear(bytes(value), options.get("mtu"))

    @method()
    def StartNotify(self):
        if self.short == "005e":
            self.player.begin()

    @method()
    def StopNotify(self):
        if self.short == "005e":
            self.player.finish()

    def send(self, part):
        self.value = part
        self.emit_properties_changed({"Value": part})


class Advert(ServiceInterface):
    def __init__(self, name):
        super().__init__("org.bluez.LEAdvertisement1")
        self.name_ = name

    @dbus_property(access=PropertyAccess.READ)
    def Type(self) -> "s":
        return "peripheral"

    @dbus_property(access=PropertyAccess.READ)
    def ServiceUUIDs(self) -> "as":
        return [UUID("fe95")]

    @dbus_property(access=PropertyAccess.READ)
    def LocalName(self) -> "s":
        return self.name_

    @method()
    def Release(self):
        pass


class Player:
    def __init__(self):
        self.band, self.out, self.on = FakeBand(KEY, Sensor(rate=99.6)), None, False
        self.band.piece = 180  # what an iPhone usually takes at once

    def now(self):
        return asyncio.get_running_loop().time()

    def begin(self):
        print("A phone listens.", flush=True)
        self.band.connect(self.now())
        self.on = True

    def finish(self):
        print("The phone stopped listening.", flush=True)
        self.on = False
        self.band.leave()

    def hear(self, data, mtu):
        if mtu is not None:
            self.band.piece = max(20, min(509, mtu.value - 3))
        if self.on:
            n = len(self.band.heard)
            self.band.hear(data, self.now())
            for x in self.band.heard[n:]:
                if x[:2] != (8, 49):
                    print("  phone sent", x[0] if x[0] == "session" else f"{x[0]}/{x[1]}", flush=True)

    async def live(self):
        while True:
            await asyncio.sleep(0.02)
            if self.on:
                for _, part in self.band.live(self.now()) or ():
                    self.out.send(part)


async def main(args):
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    player = Player()
    rx = player.out = Characteristic("005e", player)
    objects = {APP + "/s": Service(), APP + "/s/rx": rx, APP + "/s/tx": Characteristic("005f", player)}
    for path, o in objects.items():
        bus.export(path, o)

    def managed(m):
        """BlueZ asks for the whole tree at once."""
        if m.message_type is MessageType.METHOD_CALL and m.path == APP and m.member == "GetManagedObjects":
            read = {APP + "/s": ("org.bluez.GattService1", dict(UUID=Variant("s", UUID("fe95")), Primary=Variant("b", True)))}
            for p, short in ((APP + "/s/rx", "005e"), (APP + "/s/tx", "005f")):
                read[p] = ("org.bluez.GattCharacteristic1", dict(UUID=Variant("s", UUID(short)), Service=Variant("o", APP + "/s"), Flags=Variant("as", ["write-without-response", "notify"])))
            return Message.new_method_return(m, "a{oa{sa{sv}}}", [{p: {i: v} for p, (i, v) in read.items()}])

    bus.add_message_handler(managed)
    bus.export(APP + "/ad", Advert(args.name))

    async def bluez(interface, member, path):
        r = await bus.call(Message(destination="org.bluez", path=f"/org/bluez/{args.adapter}", interface=interface, member=member, signature="oa{sv}", body=[path, {}]))
        if r.message_type is MessageType.ERROR:
            raise SystemExit(f"BlueZ refused {member}: {r.error_name} {r.body}")

    await bluez("org.bluez.GattManager1", "RegisterApplication", APP)
    await bluez("org.bluez.LEAdvertisingManager1", "RegisterAdvertisement", APP + "/ad")
    print(f"Playing {args.name!r}. Test key: {KEY.hex()}. This is NOT a band.", flush=True)

    def typed():
        word = sys.stdin.readline().strip()
        if word in ("still", "turns", "knock", "buzz"):
            player.band.play(word, player.now())
            print("now:", word, flush=True)

    if sys.stdin.isatty():
        asyncio.get_running_loop().add_reader(sys.stdin, typed)
    live = asyncio.ensure_future(player.live())
    try:
        await asyncio.wait([live], timeout=args.seconds)
        if live.done():
            live.result()
    finally:
        live.cancel()
        bus.disconnect()  # BlueZ then drops the advertisement and the service


if __name__ == "__main__":
    p = argparse.ArgumentParser(prog="fakeband", description=__doc__.split("\n")[0])
    p.add_argument("--name", default="Smart Band 10 PRETEND")
    p.add_argument("--adapter", default="hci0")
    p.add_argument("--seconds", type=float)
    try:
        asyncio.run(main(p.parse_args()))
    except KeyboardInterrupt:
        print("ended")
