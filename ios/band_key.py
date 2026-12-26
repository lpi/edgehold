#!/usr/bin/env python3
"""Find the login key of your own Xiaomi Smart Band in a copy of the Mi Fitness folder from your iPhone. Runs on your Mac, sends nothing anywhere.

    python3 ios/band_key.py VirtualDevice_registerList.zip        or the unpacked folder, or manifest.sqlite itself

On the iPhone: Files, Browse, On My iPhone, Mi Fitness, MHWCahe (spelled like that), the folder with a long number. Hold VirtualDevice_registerList, Compress, then AirDrop
the .zip to the Mac. The folders beside it hold health data: leave them. Delete the .zip on both devices afterwards. Whoever has the key can read your band, so treat it like a password.
Where the key is stored was published by freeband (MIT) and xiaomi-band-ios-export; not yet tried here on a real folder.
"""
import json
import pathlib
import plistlib
import sqlite3
import sys
import tempfile
import zipfile

LIST = "VirtualDevice_registerList"


def dictionaries(x, objects=None):
    """Every dictionary in a property list, NSKeyedArchiver references resolved."""
    if objects is None and isinstance(x, dict) and "$objects" in x:
        objects = x["$objects"]
        ref = lambda v: objects[v.data] if isinstance(v, plistlib.UID) and v.data < len(objects) else v
        for o in objects:
            if isinstance(o, dict):
                yield {ref(k): ref(v) for k, v in zip(o["NS.keys"], o["NS.objects"])} if "NS.keys" in o else {k: ref(v) for k, v in o.items()}
        return
    if isinstance(x, dict):
        yield x
    for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
        yield from dictionaries(v, objects)


def text(v):
    if isinstance(v, dict):
        v = v.get("NS.string", v.get("NS.bytes", v.get("NS.data")))
    return v.hex() if isinstance(v, bytes) else v if isinstance(v, str) else ""


def keys_in(blob):
    try:
        root = plistlib.loads(blob)
    except Exception:
        try:
            root = json.loads(blob)
        except ValueError:
            return
    for d in dictionaries(root):
        low = {k.lower().replace("_", ""): text(v) for k, v in d.items() if isinstance(k, str)}
        k = low.get("encryptkey", "").lower().removeprefix("0x")
        if len(k) == 32 and all(c in "0123456789abcdef" for c in k):
            yield low.get("name") or low.get("devicename") or "unnamed", low.get("mac", ""), k


def read_manifest(folder):
    db = sqlite3.connect(folder / "manifest.sqlite")
    try:
        for name, blob, file in db.execute("select key, inline_data, filename from manifest where key like 'registerList%'"):
            if not blob and file and (folder / "data" / pathlib.PurePath(file).name).exists():
                blob = (folder / "data" / pathlib.PurePath(file).name).read_bytes()
            yield from keys_in(blob or b"")
    finally:
        db.close()


def find(path):
    path = pathlib.Path(path)
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as z:
                for n in z.namelist():  # only what is needed leaves the archive
                    if LIST in pathlib.PurePosixPath(n).parts and not n.endswith("/"):
                        z.extract(n, t)
            root = t
        else:
            root = path.parent if path.is_file() else path
        found = {}
        for m in sorted(root.rglob("manifest.sqlite")):
            if m.parent.name == LIST or path.is_file() and path.suffix != ".zip":
                for name, mac, k in read_manifest(m.parent):
                    found[k] = (name, mac)
        return found


def main(argv):
    if len(argv) != 1:
        sys.exit(__doc__)
    found = find(argv[0])
    if not found:
        sys.exit("No key found. Open Mi Fitness once with the band connected, then copy the folder again.")
    for k, (name, mac) in found.items():
        print(f"{name}  {mac[-5:]}  {k}")
    print("Copy the 32 characters into the app: tab Band test, Add a band, Login key.")


if __name__ == "__main__":
    main(sys.argv[1:])
