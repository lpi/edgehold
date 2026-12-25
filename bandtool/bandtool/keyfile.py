"""Reads the band's key from a private file. The key is never printed: not by repr, not in an error, not in a log.

    key = 00112233445566778899aabbccddeeff      32 hex digits
    name = Xiaomi Smart Band 10 AB12            optional, helps to pick the right band
"""
from __future__ import annotations

import os
import re
import stat
from pathlib import Path

FOLDER = Path(os.environ.get("BANDTOOL_KEYS", "~/.config/bandtool")).expanduser()


class KeyProblem(Exception):
    pass


class BandKey:
    __slots__ = ("_k", "name")

    def __init__(self, k: bytes, name=""):
        if len(k) != 16:
            raise KeyProblem("a key has 16 bytes")
        self._k, self.name = k, name

    def reveal(self) -> bytes:
        return self._k

    @property
    def suffix(self):
        m = re.search(r"([0-9A-Fa-f]{4})\s*$", self.name)
        return m[1].upper() if m else None

    def __repr__(self):
        return "BandKey(hidden)"

    __str__ = __repr__

    def __reduce__(self):
        raise TypeError("a key is not to be saved")


def load(path) -> BandKey:
    p = Path(path).expanduser()
    if not p.exists() and re.fullmatch(r"[\w-]+", str(path)):
        p = FOLDER / f"{path}.key"
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        raise KeyProblem(f"No key file at {p}. How to make one: docs/streams/band-desk.md") from None
    except OSError:
        raise KeyProblem(f"{p} cannot be opened (a link is not accepted).") from None
    with os.fdopen(fd, "r", errors="replace") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
            raise KeyProblem(f"{p} must be a plain file that belongs to you.")
        if st.st_mode & 0o077:
            raise KeyProblem(f"Other people can read {p}. Run: chmod 600 {p}")
        if any((d / ".git").exists() for d in p.resolve().parents):
            raise KeyProblem(f"{p} is inside a git repository. Move it to {FOLDER}.")
        text = f.read(4096)
    found = dict(re.findall(r"^\s*(\w+)\s*=\s*(.*?)\s*$", text, re.M))
    k = found.get("key", text.strip())
    k = k[2:] if k[:2].lower() == "0x" else k
    if not re.fullmatch(r"[0-9A-Fa-f]{32}", k):
        raise KeyProblem(f"{p} holds no key: expected 32 hex digits.")
    return BandKey(bytes.fromhex(k), found.get("name", ""))
