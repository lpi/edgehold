#!/usr/bin/env python3
"""Pack the unchanged Python sources for the phone: webengine/dist/edgehold.zip. Same input gives the same bytes. Standard library only.

    python3 webengine/pack.py

Only what the phone may use goes in: recording, report, frames, analysis, coach. Simulator, truth and validation stay out.
"""
import pathlib
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE.parent / "src"
TOP = ("__init__.py", "recording.py", "report.py", "frames.py")


def files():
    pk = SRC / "edgehold"
    yield from (pk / n for n in TOP)
    for d in ("analysis", "coach"):
        yield from sorted(p for p in (pk / d).rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def main():
    out = HERE / "dist" / "edgehold.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in [*files(), HERE / "bridge.py"]:
            name = str(p.relative_to(SRC)) if SRC in p.parents else p.name
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), p.read_bytes(), zipfile.ZIP_DEFLATED)
    print("wrote", out, out.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
