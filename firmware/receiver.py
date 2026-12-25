#!/usr/bin/env python3
"""Fetch recordings from the boot recorders with a laptop. UNTESTED ON A RADIO: no recorder exists yet. The logic (phone.py) is tested against a fake recorder.

  uv run --with bleak firmware/receiver.py --log day.rlog           until Ctrl-C; or --minutes 5
  uv run python firmware/import_frames.py -o day.skr --log day.rlog
  uv run --with bleak firmware/receiver.py --set left 104           set side and sample rate of the only recorder in range (it restarts)

It asks for everything stored, saves it, and only then lets the boot reuse the space. SPDX-License-Identifier: Apache-2.0
"""
import argparse
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from phone import BEAT, CONTROL, LIVE, STORED, Link, new_log  # noqa: E402

UUID = "36931c{}-b708-41a2-ae12-4bc92a294cd3"
SERVICE, INFO, WRITE = (UUID.format(x) for x in ("8d", "8e", "92"))
NOTIFY = {UUID.format("8f"): LIVE, UUID.format("90"): STORED, UUID.format("91"): BEAT, WRITE: CONTROL}


async def one(device, log, links, stop):
    from bleak import BleakClient
    while not stop.is_set():
        try:
            async with BleakClient(device) as c:
                info = await c.read_gatt_char(INFO)
                if info[0] != 1 or info[1] not in (1, 2):
                    print(f"{device.name}: side not set. Run --set left RATE or --set right RATE first")
                    return
                link = links.setdefault(info[1], Link(log, info[1]))
                link.connected()
                for u, kind in NOTIFY.items():
                    await c.start_notify(u, lambda _, d, kind=kind: link.notify(kind, bytes(d), time.time_ns()))
                print(f"{device.name}: connected")
                t = time.monotonic()
                while c.is_connected and not stop.is_set():
                    while (cmd := link.command()) is not None:
                        await c.write_gatt_char(WRITE, cmd, response=True)
                    if time.monotonic() - t > 5:
                        t = time.monotonic()
                        link.acknowledge()
                        print(f"{device.name}: {sum(len(h) for h in link.have.values())} frames wait for a missing one, {link.bad} bad")
                    await asyncio.sleep(0.05)
        except Exception as e:  # out of range, busy adapter: keep trying
            print(f"{device.name}: {e}")
            await asyncio.sleep(2)


async def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--log")
    a.add_argument("--minutes", type=float, default=1e6)
    a.add_argument("--set", nargs=2, metavar=("SIDE", "RATE"))
    o = a.parse_args()
    from bleak import BleakClient, BleakScanner
    found = await BleakScanner.discover(timeout=8, service_uuids=[SERVICE])
    print("found:", ", ".join(str(d.name) for d in found) or "nothing")
    if o.set:
        side, cfg = {"left": 1, "right": 2}[o.set[0]], 0xD0 | {"52": 3, "104": 4, "208": 5, "416": 6}[o.set[1]]
        if len(found) != 1:
            raise SystemExit("switch on exactly one recorder")
        async with BleakClient(found[0]) as c:
            await c.write_gatt_char(WRITE, bytes([5, cfg, side]), response=True)
        return
    if not o.log or not found:
        raise SystemExit("nothing to do")
    stop, links = asyncio.Event(), {}
    with new_log(o.log) as log:
        jobs = [asyncio.create_task(one(d, log, links, stop)) for d in found]
        try:
            await asyncio.wait(jobs, timeout=o.minutes * 60)
        finally:
            stop.set()
            await asyncio.gather(*jobs, return_exceptions=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
