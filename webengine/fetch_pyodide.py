#!/usr/bin/env python3
"""Fetch the Python that runs inside the web view: Pyodide's core and its numpy. Version and SHA-256 are pinned; nothing is unpacked unless they match.

    python3 webengine/fetch_pyodide.py        writes webengine/vendor/pyodide/ (about 15 MB, not in git)

Licences: Pyodide MPL-2.0, CPython PSF-2.0, numpy BSD-3-Clause. Needs only the standard library.
Pyodide 0.27.8 carries Python 3.12, the same version as on the desk (pyproject.toml).
"""
import hashlib
import io
import json
import pathlib
import sys
import tarfile
import urllib.request

VERSION = "0.27.8"
CORE = (f"https://github.com/pyodide/pyodide/releases/download/{VERSION}/pyodide-core-{VERSION}.tar.bz2",
        "b7ed9d0eb44499578403d9c67935510f76c4534de3cac2fef03da4ac274ac294")
NUMPY = "numpy-2.0.2-cp312-cp312-pyodide_2024_0_wasm32.whl"
WHEEL = (f"https://cdn.jsdelivr.net/pyodide/v{VERSION}/full/{NUMPY}",
         "ebb61241d962b98b21597d7ce43b67668a6d5bab3acec4fbe958657320d7cd08")
KEEP = ("pyodide.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip")
OUT = pathlib.Path(__file__).resolve().parent / "vendor" / "pyodide"


def get(url, sha):
    with urllib.request.urlopen(url, timeout=120) as r:
        b = r.read()
    if hashlib.sha256(b).hexdigest() != sha:
        sys.exit(f"checksum mismatch, nothing written: {url}")
    return b


def main():
    stamp = OUT / "PINNED"
    want = f"{VERSION} {CORE[1]} {WHEEL[1]}\n"
    if stamp.exists() and stamp.read_text() == want:
        return print("already there:", OUT)
    core, wheel = get(*CORE), get(*WHEEL)
    OUT.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(core)) as t:
        for n in KEEP:
            (OUT / n).write_bytes(t.extractfile(f"pyodide/{n}").read())
        lock = json.load(t.extractfile("pyodide/pyodide-lock.json"))
    # Only numpy stays in the package list, so nothing else can ever be asked for.
    lock["packages"] = {"numpy": lock["packages"]["numpy"]}
    assert lock["packages"]["numpy"]["file_name"] == NUMPY and lock["packages"]["numpy"]["sha256"] == WHEEL[1]
    (OUT / "pyodide-lock.json").write_text(json.dumps(lock))
    (OUT / NUMPY).write_bytes(wheel)
    stamp.write_text(want)
    print(f"wrote {OUT}, {sum(p.stat().st_size for p in OUT.iterdir()) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
