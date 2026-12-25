"""The raw log: every piece of data exactly as it crossed the radio, still encrypted, with its time. Append only, so a crash costs the last record at most.

File: b"SBRL1\\n", then records: type (1 letter), time i64 ns (steady clock of this computer), length u32, content, CRC-32 of all that. Little endian.
Types: H header (JSON), C connected, D disconnected, R from the band, T to the band, M a mark (JSON).
The key is not in it, and with the key file the log can be decoded again at any time. Keep logs private all the same: the band's encryption is weak
(the same key stream for every message), so an expert could read parts without the key.
"""
from __future__ import annotations

import json
import os
import struct
import zlib

MAGIC = b"SBRL1\n"
HEAD = struct.Struct("<cqI")


class RawLog:
    def __init__(self, path, **header):
        self.path = path
        self.f = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")
        self.f.write(MAGIC)
        self.add("H", 0, json.dumps(header, sort_keys=True).encode())

    def add(self, kind: str, t_ns: int, data: bytes = b""):
        r = HEAD.pack(kind.encode(), t_ns, len(data)) + data
        self.f.write(r + struct.pack("<I", zlib.crc32(r)))
        if kind != "R":
            self.f.flush()

    def mark(self, t_ns, **what):
        self.add("M", t_ns, json.dumps(what, sort_keys=True).encode())

    def close(self):
        self.f.close()


def read(path):
    """[(type, time ns, content)]. Stops quietly at a torn end."""
    b = open(path, "rb").read()
    if not b.startswith(MAGIC):
        raise ValueError("not a raw band log")
    out, i = [], len(MAGIC)
    while i + HEAD.size + 4 <= len(b):
        kind, t, n = HEAD.unpack_from(b, i)
        e = i + HEAD.size + n
        if e + 4 > len(b) or struct.unpack_from("<I", b, e)[0] != zlib.crc32(b[i:e]):
            break
        out.append((kind.decode("ascii", "replace"), t, b[i + HEAD.size:e]))
        i = e + 4
    return out
