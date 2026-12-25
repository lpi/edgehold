#!/usr/bin/env python3
"""Runs on a Mac. Takes the login key of the band out of the one Mi Fitness folder that holds it. UNTESTED with a real export.

    python3 get_band_key.py ~/Downloads/VirtualDevice_registerList.zip --to NAME@SERVER --side left

--to sends the key straight to the server over ssh, into ~/.config/bandtool/left.key, readable by that account only; the Mac keeps no copy.
Without --to it writes left.key next to you, readable by you only. The key itself is never shown on the screen.
From a zip only the files of VirtualDevice_registerList are opened, whatever else is in it. Only Python's standard library is used.
"""
import argparse
import json
import os
import pathlib
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

FOLDER = "VirtualDevice_registerList"


def gather(source, work):
    """Copies the database (with its -wal and -shm helpers) and its data files into `work`. Returns the folders that have a manifest.sqlite."""
    found = []
    if source.is_dir():
        for m in [source / "manifest.sqlite"] if (source / "manifest.sqlite").exists() else sorted(source.rglob(FOLDER + "/manifest.sqlite")):
            to = work / str(len(found))
            shutil.copytree(m.parent, to)
            found.append(to)
    else:
        with zipfile.ZipFile(source) as z:
            names = [n for n in z.namelist() if not n.startswith("__MACOSX") and not n.endswith("/")]
            tops = sorted({n[:-len("manifest.sqlite")] for n in names if n.endswith("manifest.sqlite") and (FOLDER in n or n.count("/") < 2)})
            for top in tops:
                to = work / str(len(found))
                for n in names:
                    rest = n[len(top):]
                    if n.startswith(top) and (rest.startswith("manifest.sqlite") or rest.startswith("data/")) and ".." not in rest:
                        (to / rest).parent.mkdir(parents=True, exist_ok=True)
                        (to / rest).write_bytes(z.read(n))
                found.append(to)
    return found


def entries(folder):
    """The stored values whose name begins with registerList. The rest of the name is Xiaomi's server region."""
    db = sqlite3.connect(folder / "manifest.sqlite")
    try:
        for value, file in db.execute("select inline_data, filename from manifest where key like 'registerList%'"):
            if not value and file:
                p = folder / "data" / pathlib.Path(file).name
                value = p.read_bytes() if p.exists() else None
            if value:
                yield bytes(value)
    finally:
        db.close()


def devices(value):
    """Every dictionary with an encryptKey in a keyed archive, a plain property list or JSON: [(name, address, key)]."""
    try:
        root = plistlib.loads(value)
    except Exception:
        try:
            root = json.loads(value)
        except ValueError:
            return []
    objects = root.get("$objects") if isinstance(root, dict) else None

    def follow(v):
        return objects[v.data] if isinstance(v, plistlib.UID) and objects and v.data < len(objects) else v

    def text(v):
        v = follow(v)
        if isinstance(v, dict):
            v = follow(v.get("NS.string", v.get("NS.bytes", v.get("NS.data"))))
        return v.hex() if isinstance(v, bytes) else v if isinstance(v, str) and v != "$null" else ""

    dicts = []

    def walk(v):
        if isinstance(v, dict):
            if isinstance(v.get("NS.keys"), list) and isinstance(v.get("NS.objects"), list):
                dicts.append({text(k): x for k, x in zip(v["NS.keys"], v["NS.objects"])})
            else:
                dicts.append(v)
            v = list(v.values())
        if isinstance(v, list):
            for x in v:
                walk(x)

    walk(root)
    out = []
    for d in dicts:
        d = {str(k).lower().replace("_", ""): v for k, v in d.items()}
        key = text(d.get("encryptkey")).lower()
        key = key[2:] if key.startswith("0x") else key
        if re.fullmatch(r"[0-9a-f]{32}", key):
            address = re.sub(r"[^0-9A-F]", "", (text(d.get("mac")) or text(d.get("blemac"))).upper())
            out.append((text(d.get("name")) or text(d.get("devicename")) or "band", address[-4:], key))
    return out


def label(d):
    name = re.sub(r"[^\w .()-]", "", d[0]).strip()[:60]
    return name if not d[1] or name.upper().endswith(d[1]) else f"{name} {d[1]}"


def main(argv=None):
    p = argparse.ArgumentParser(description="Take the band's key out of a Mi Fitness export without showing it.")
    p.add_argument("source", type=pathlib.Path, help=f"the zip or folder {FOLDER}")
    p.add_argument("--to", metavar="NAME@SERVER", help="send it there over ssh and keep no copy here")
    p.add_argument("--side", choices=["left", "right"], default="left")
    p.add_argument("--band", type=int, help="which one, if several are listed")
    a = p.parse_args(argv)
    if not a.source.exists():
        return f"There is no {a.source}."
    if a.to and not re.fullmatch(r"[\w.][\w.@-]*", a.to):
        return "--to wants NAME@SERVER."
    work = pathlib.Path(tempfile.mkdtemp())  # private to this user
    try:
        got = []
        for folder in gather(a.source, work):
            for value in entries(folder):
                for d in devices(value):
                    if d not in got:
                        got.append(d)
    except (sqlite3.Error, zipfile.BadZipFile, OSError) as e:
        return f"The export cannot be read ({type(e).__name__}). Export the folder again."
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if not got:
        return f"No key in there. Is it the folder {FOLDER}, and is the band paired in Mi Fitness?"
    if len(got) > 1 and not a.band:
        print("Several entries. Run it again with --band and the number (the same band twice: the later pairing is usually the last one):")
        for i, d in enumerate(got, 1):
            print(f"  {i}  {label(d)}")
        return 2
    if a.band and not 1 <= a.band <= len(got):
        return f"--band must be 1 to {len(got)}."
    d = got[(a.band or 1) - 1]
    content = f"key = {d[2]}\nname = {label(d)}\n".encode()
    if a.to:
        f = f"~/.config/bandtool/{a.side}.key"
        run = subprocess.run(["ssh", a.to, f"umask 077 && mkdir -p ~/.config/bandtool && chmod 700 ~/.config/bandtool && rm -f {f} && cat > {f}"], input=content)
        if run.returncode:
            return "ssh failed; nothing was kept."
        print(f"Done: the key of {label(d)} is on the server as {a.side}.key. Now delete the export on the Mac and on the iPhone.")
    else:
        try:
            fd = os.open(f"{a.side}.key", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return f"{a.side}.key exists already. Move it away first."
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        print(f"Done: wrote {a.side}.key for {label(d)}. Now delete the export on the Mac and on the iPhone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
