"""python -m bandtool scan | check | bench | record | close | convert | report"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
import time
from pathlib import Path

from . import bench, decode, keyfile, rawlog
from .run import BandRun

HOME = Path(os.environ.get("BANDTOOL_OUT", "~/band-recordings")).expanduser()


def bands_from(args):
    """--band left=FILE, or --band FILE for one band."""
    out = {}
    for b in args.band or ["left"]:
        side, _, f = b.rpartition("=")
        side = side or (b if b in ("left", "right") else "none")
        if side not in ("left", "right", "none") or side in out:
            raise SystemExit("--band wants left=KEYFILE or right=KEYFILE, each once")
        out[side] = f
    return out


def make_runs(args, folder, sides, stream_options=None):
    runs, pretend = {}, {}
    for i, (side, f) in enumerate(sides.items()):
        if args.fake:
            from fakeband.band import FakeBand, Sensor
            from fakeband.radio import FakeRadio
            key = keyfile.BandKey(bytes(range(i, i + 16)))
            pretend[side] = FakeBand(key.reveal(), Sensor(rate=99.6 + i, clock_ppm=30 - 50 * i, seed=i + 1), seed=i + 3, boot_ns=10 ** 14 * (i + 1))
            radio = FakeRadio(pretend[side])
        else:
            from .radio import BleRadio
            key = keyfile.load(f)
            radio = BleRadio(key.suffix, pair=args.pair)
        log = None
        if folder:
            log = rawlog.RawLog(folder / f"{side}.sbrl", side=side, tool="bandtool", fake=bool(args.fake), session=folder.name, created_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        runs[side] = BandRun(radio, key, side, log, **(stream_options or {}))
    return runs, pretend


def new_folder(args):
    p = Path(args.out).expanduser() if args.out else HOME / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    p.mkdir(parents=True, exist_ok=False, mode=0o700)
    return p


async def ask_owner(text):
    print("\n" + text + "\nEnter to start, s to skip: ", end="", flush=True)
    loop, line = asyncio.get_running_loop(), asyncio.get_running_loop().create_future()
    loop.add_reader(sys.stdin, lambda: line.done() or line.set_result(sys.stdin.readline()))  # not input() in a thread: that could not be interrupted
    try:
        return (await line).strip().lower()
    finally:
        loop.remove_reader(sys.stdin)


async def end_all(runs):
    await asyncio.gather(*(r.end() for r in runs.values()))
    for r in runs.values():
        if r.left_open:
            r.say("The connection broke before the workout was closed. Run `bandtool close`, or end the workout on the band's screen.")


async def start_all(runs):
    """One after the other: BlueZ runs one search at a time."""
    for r in runs.values():
        r.begin()
        if not await r.until(lambda s: s.stage == "streaming", 260):
            raise SystemExit(f"[{r.side}] {r.error or 'no motion data arrived'}")


def finish(folder, runs, fake):
    takes = {s: decode.decode(rawlog.read(r.log.path), r.key.reveal()) for s, r in runs.items()}
    for s, t in takes.items():
        t.save(folder / f"{s}.npz")
    r, text = bench.report(takes, folder, fake)
    try:
        decode.write_skr(folder / "bench.skr", takes, notes="PRETEND BAND" if fake else "desk test; range is a guess unless the report says otherwise")
    except ValueError as e:
        text += f"\nNo .skr written: {e}\n"
    return r, text


async def do_check(args):
    runs, _ = make_runs(args, None, bands_from(args))
    try:
        for r in runs.values():
            r.begin(stream=False)
            ok = await r.until(lambda s: s.battery is not None and s.firmware, 240)
            print(f"[{r.side}] " + (f"OK: logged in to {r.radio.name}, battery {r.session.battery} %{' (charging)' if r.session.charging else ''}, firmware {r.session.firmware}, model {r.session.model}" if ok else
                                    f"NOT OK: {r.error or 'the band did not answer the questions'}"))
            await r.end()
    finally:
        await end_all(runs)
    return 0 if all(r.session and r.session.firmware for r in runs.values()) else 1


async def do_bench(args, ask=ask_owner, folder=None):
    folder = folder or new_folder(args)
    runs, pretend = make_runs(args, folder, bands_from(args), dict(screen=not args.no_screen))
    loop = asyncio.get_running_loop()
    try:
        await start_all(runs)
        rate = 100.0
        for name, seconds, what in bench.STEPS:
            what = what.replace("{surface}", "a FOLDED TOWEL" if rate < 75 else "a FOLDED NEWSPAPER, not the bare table")
            if name == "long":
                seconds = args.long * 60
            if args.steps and name not in args.steps.split(",") or not seconds:
                continue
            if not (args.fake and args.fast) and await ask(what + (" Hold both bands together." if len(runs) == 2 and name in ("turns", "knock") else "")) == "s":
                continue
            for b in pretend.values():
                b.play(name if name != "long" else "still", loop.time())
            for r in runs.values():
                r.mark(phase=name, edge="start")
            print(f"{name}: {seconds:.0f} s ...", flush=True)
            end, had = loop.time() + seconds, min(r.samples for r in runs.values())
            while loop.time() < end:
                await asyncio.sleep(min(5, max(0.01, end - loop.time())))
                if dead := [r for r in runs.values() if r.stopped.is_set()]:
                    raise SystemExit(f"[{dead[0].side}] {dead[0].error}")
            for r in runs.values():
                r.mark(phase=name, edge="end")
            rate = (min(r.samples for r in runs.values()) - had) / seconds
            for b in pretend.values():
                b.play("still", loop.time())
            print("  received so far: " + ", ".join(f"{r.side} {r.samples}" for r in runs.values()), flush=True)
    except BaseException:
        print(f"\nEnded early. What was received is in {folder}: bandtool report FILE.sbrl")
        raise
    finally:
        await end_all(runs)
    r, text = finish(folder, runs, args.fake)
    print("\n" + text + f"\nFiles: {folder}")
    return r


async def do_record(args):
    folder = new_folder(args)
    runs, _ = make_runs(args, folder, bands_from(args), dict(screen=not args.no_screen))
    loop = asyncio.get_running_loop()
    try:
        await start_all(runs)
        end = loop.time() + args.minutes * 60
        while loop.time() < end and not any(r.stopped.is_set() for r in runs.values()):
            await asyncio.sleep(min(10, max(0.01, end - loop.time())))
            print(", ".join(f"{r.side} {r.samples} samples, battery {r.levels[-1][1] if r.levels else '?'} %" for r in runs.values()), flush=True)
    except asyncio.CancelledError:
        print("Stopping.")
    finally:
        await end_all(runs)
    print("\n" + finish(folder, runs, args.fake)[1] + f"\nFiles: {folder}")


async def do_close(args):
    """Logs in and sends pause and finished, for a workout that a crash left open."""
    runs, _ = make_runs(args, None, bands_from(args))
    for r in runs.values():
        r.begin(stream=False)
        ok = await r.until(lambda s: s.stage == "ready", 240)
        await r.end()
        print(f"[{r.side}] " + ("closed" if ok and r.session.stage == "done" else f"NOT closed: {r.error}"))


async def do_scan(args):
    from .radio import scan
    rows = await scan(args.seconds, args.all)
    for d, a in rows:
        print(f"{a.rssi:>5} dBm  {a.local_name or d.name or '(no name)'}")
    if not rows:
        print("No Xiaomi band in sight. While a band is connected to a phone it is invisible: turn Bluetooth off on the iPhone, in Settings.")


def pass_on(path, records):
    """The conversation in the layout of the iPhone app's band_session.json, without the key. It is private: do not commit it."""
    text = dict(info=[["note", "real or pretend band, key left out"]], to_phone=[[str(t), d.hex()] for k, t, d in records if k == "R"], to_band=[[str(t), d.hex()] for k, t, d in records if k == "T"])
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(text, f)
    print("wrote", path)


def do_report(args):
    takes = {}
    for f in args.files:
        side = Path(f).stem
        if f.endswith(".npz"):
            takes[side] = decode.Take.load(f)
        elif f.endswith(".csv"):
            phases = [(n, *map(float, span.split("-"))) for n, _, span in (x.partition("=") for x in args.phase or [])]
            takes[side] = decode.from_phone(f, phases)
        else:
            if args.session:
                pass_on(args.session, rawlog.read(f))
            takes[side] = decode.decode(rawlog.read(f), keyfile.load(bands_from(args).get(side, side)).reveal())
    print(bench.report(takes, fake=any(t.head.get("fake") for t in takes.values()))[1])
    if args.skr:
        print("wrote", decode.write_skr(args.skr, takes))


def parser():
    p = argparse.ArgumentParser(prog="bandtool", description="Desk test for the Xiaomi Smart Band 10. Untested on hardware.")
    sub = p.add_subparsers(dest="what", required=True)

    def add(name, text, live=True):
        s = sub.add_parser(name, help=text)
        if live:
            s.add_argument("--band", action="append", metavar="SIDE=KEYFILE", help="left=FILE or right=FILE; a bare name means that .key file in the key folder. Default: left")
            s.add_argument("--fake", action="store_true", help="use the pretend band, no Bluetooth")
            s.add_argument("--fast", action="store_true", help="with --fake: do not wait in real time")
            s.add_argument("--pair", action="store_true", help="ask Bluetooth to pair, if the band wants that")
        return s

    s = add("scan", "which bands are in sight", live=False)
    s.add_argument("--seconds", type=float, default=10)
    s.add_argument("--all", action="store_true")
    add("check", "log in, read battery and firmware, leave")
    for name, text in (("bench", "the whole desk test, with a report"), ("record", "just record")):
        s = add(name, text)
        s.add_argument("--out", help="new folder for the files")
        s.add_argument("--no-screen", action="store_true", help="do not send the seconds shown on the band")
        if name == "bench":
            s.add_argument("--steps", help="only these, for example still,turns")
            s.add_argument("--long", type=float, default=1, help="minutes of the last, untouched part")
        else:
            s.add_argument("--minutes", type=float, default=10)
    add("close", "end a workout that a crash left open")
    s = sub.add_parser("report", help="the report again, from .npz files, .sbrl files with the key, or the iPhone app's raw .csv")
    s.add_argument("files", nargs="+")
    s.add_argument("--band", action="append", metavar="SIDE=KEYFILE")
    s.add_argument("--phase", action="append", metavar="still=5-60", help="for a .csv: what happened between which seconds (still, turns, knock, buzz, long)")
    s.add_argument("--skr", help="also write this .skr file")
    s.add_argument("--session", metavar="FILE.json", help="also write the raw conversation of one .sbrl file for the iPhone app's tests; the key is left out")
    return p


def main(argv=None):
    os.umask(0o077)
    args = parser().parse_args(argv)
    if args.what == "report":
        return do_report(args)
    job = dict(scan=do_scan, check=do_check, bench=do_bench, record=do_record, close=do_close)[args.what](args)

    async def careful():
        task = asyncio.ensure_future(job)
        for s in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(s, task.cancel)
        return await task

    try:
        if getattr(args, "fast", False):
            from fakeband.clock import run
            out = run(job)
        else:
            out = asyncio.run(careful())
        return out if isinstance(out, int) else 0
    except asyncio.CancelledError:
        print("Stopped. The workout on the band was closed if the band could still be reached.")
        return 130
    except Exception as e:
        from .radio import RadioProblem
        if isinstance(e, (keyfile.KeyProblem, RadioProblem)):
            print(e)
            return 1
        raise


if __name__ == "__main__":
    sys.exit(main())
