"""Loaders for open data. Raw files stay outside git, in ~/ski-coach-data or wherever EDGEHOLD_DATA points (SPEC.md section 7)."""
import os
import pathlib

DATA = pathlib.Path(os.environ.get("EDGEHOLD_DATA") or pathlib.Path.home() / "ski-coach-data").resolve()
