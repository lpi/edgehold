"""Bytes of the Xiaomi "V2" channel: frames, protobuf fields, login keys, and the few messages this tool can build. No radio, no clock.

The layout follows freeband (MIT, Copyright notice in NOTICE) and facts listed in NOTICE. The code is our own.
"""
from __future__ import annotations

import hashlib
import hmac
import struct
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESCCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

NACK, ACK, SESSION, DATA = range(4)
MAGIC = b"\xa5\xa5"
PLAIN, SEALED = 1, 2  # second byte of a DATA payload
CH_COMMAND, CH_ACTIVITY = 1, 5  # first byte of a DATA payload
OPEN_SESSION = bytes.fromhex("01" "010300010000" "02020000fc" "0302002000" "0402001027")  # version 1.0.0, frames to 0xFC00, window 32, timeout 10 s

STARTED, PAUSED, FINISHED = 0, 1, 3
SPORTS = {810: "motion-sensing game", 812: "Just Dance"}


# frames ---------------------------------------------------------------------------------------------------------------------------------

def crc16(data: bytes) -> int:
    """CRC-16/ARC."""
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
    return c


_CRC = [crc16(bytes([i])) for i in range(256)]


def _crc(data):
    c = 0
    for b in data:
        c = (c >> 8) ^ _CRC[(c ^ b) & 255]
    return c


def frame(kind: int, seq: int, payload: bytes = b"") -> bytes:
    return MAGIC + struct.pack("<BBHH", kind, seq & 255, len(payload), _crc(payload)) + payload


@dataclass(frozen=True)
class Frame:
    kind: int
    seq: int
    payload: bytes


class Assembler:
    """Puts frames together from pieces of any size. Damage costs the damaged frame, not the ones behind it."""

    def __init__(self):
        self.buf = bytearray()
        self.bad_crc = 0
        self.skipped = 0

    def _skip(self, n):
        del self.buf[:n]
        self.skipped += n

    def feed(self, piece: bytes) -> list[Frame]:
        self.buf += piece
        out = []
        while True:
            i = self.buf.find(MAGIC)
            if i < 0:
                self._skip(len(self.buf) - self.buf.endswith(MAGIC[:1]))
                return out
            if i:
                self._skip(i)
            if len(self.buf) < 8:
                return out
            kind, seq, n, crc = struct.unpack_from("<BBHH", self.buf, 2)
            if kind & 15 > DATA:
                self._skip(1)
                continue
            if len(self.buf) < 8 + n:
                # A damaged length would swallow everything after it. If a whole valid frame is already waiting further on, this one is broken.
                j = self._valid_later()
                if j is None:
                    return out
                self.bad_crc += 1
                self._skip(j)
                continue
            body = bytes(self.buf[8:8 + n])
            if _crc(body) != crc:
                self.bad_crc += 1
                self._skip(2)  # look for the next start inside the damaged frame as well
                continue
            del self.buf[:8 + n]
            out.append(Frame(kind & 15, seq, body))

    def _valid_later(self):
        i = self.buf.find(MAGIC, 2)
        while 0 <= i and i + 8 <= len(self.buf):
            kind, _, n, crc = struct.unpack_from("<BBHH", self.buf, i + 2)
            if kind <= DATA and n and i + 8 + n <= len(self.buf) and _crc(self.buf[i + 8:i + 8 + n]) == crc:
                return i
            i = self.buf.find(MAGIC, i + 1)
        return None


# protobuf -------------------------------------------------------------------------------------------------------------------------------

def varint(v: int) -> bytes:
    if not 0 <= v < 1 << 64:
        raise ValueError("varint out of range")
    out = bytearray()
    while v > 127:
        out.append(v & 127 | 128)
        v >>= 7
    return bytes(out + bytes([v]))


def pb(*fields) -> bytes:
    """pb((number, value), ...): int becomes a varint, bytes a length-delimited field. Order is kept."""
    out = b""
    for n, v in fields:
        out += varint(n << 3) + varint(v) if isinstance(v, int) else varint(n << 3 | 2) + varint(len(v)) + v
    return out


def zigzag(v: int) -> int:
    return v << 1 if v >= 0 else (-v << 1) - 1


def fields(data: bytes) -> list[tuple[int, int, object]]:
    """[(number, wire type, value)]. Raises ValueError on anything malformed."""
    out, i = [], 0

    def vi():
        nonlocal i
        v = s = 0
        while True:
            if i >= len(data) or s > 63:
                raise ValueError("bad varint")
            b = data[i]
            i += 1
            v |= (b & 127) << s
            s += 7
            if b < 128:
                return v

    while i < len(data):
        k = vi()
        n, w = k >> 3, k & 7
        if n == 0:
            raise ValueError("field number 0")
        if w == 0:
            v = vi()
        elif w in (1, 2, 5):
            m = vi() if w == 2 else 8 if w == 1 else 4
            if i + m > len(data):
                raise ValueError("field runs past the end")
            v = data[i:i + m]
            i += m
        else:
            raise ValueError("unknown wire type")
        out.append((n, w, v))
    return out


def get(data: bytes | None, *path, default=None):
    """Follow field numbers inwards; the last value of a repeated field wins, as protobuf says."""
    for n in path:
        if not isinstance(data, (bytes, bytearray)):
            return default
        hit = [v for k, _, v in fields(data) if k == n]
        if not hit:
            return default
        data = hit[-1]
    return data


# login ----------------------------------------------------------------------------------------------------------------------------------

def mac(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


def ctr(key: bytes, data: bytes) -> bytes:
    """AES-128-CTR whose first counter block is the key itself; it starts again for every message. That is how the band does it."""
    e = Cipher(algorithms.AES(key), modes.CTR(key)).encryptor()
    return e.update(data) + e.finalize()


@dataclass(frozen=True, repr=False)
class Keys:
    from_band: bytes
    to_band: bytes
    from_nonce: bytes
    to_nonce: bytes

    def __repr__(self):
        return "Keys(hidden)"


def session_keys(auth_key: bytes, phone_nonce: bytes, band_nonce: bytes) -> Keys:
    k = HKDF(hashes.SHA256(), 64, phone_nonce + band_nonce, b"miwear-auth").derive(auth_key)
    return Keys(k[:16], k[16:32], k[32:36], k[36:40])


def band_proof(k: Keys, phone_nonce, band_nonce):
    return mac(k.from_band, band_nonce + phone_nonce)


# messages this tool may send (allow.py lets nothing else out) ---------------------------------------------------------------------------

COMPANION = "Edgehold"


def msg_hello(phone_nonce: bytes) -> bytes:
    return pb((1, 1), (2, 26), (3, pb((30, pb((1, phone_nonce))))))


def msg_confirm(k: Keys, phone_nonce: bytes, band_nonce: bytes) -> bytes:
    who = pb((1, 1), (3, COMPANION.encode()), (4, 0xFFFFFFFF))  # 1 = iPhone: the only kind reported to work over Bluetooth LE
    sealed = AESCCM(k.to_band, tag_length=4).encrypt(k.to_nonce + bytes(8), who, None)
    return pb((1, 1), (2, 27), (3, pb((32, pb((1, mac(k.to_band, phone_nonce + band_nonce)), (2, sealed))))))


def msg_battery() -> bytes:
    return pb((1, 2), (2, 1))


def msg_device_info() -> bytes:
    return pb((1, 2), (2, 2))


def msg_workout(status: int, sport: int, unix: int, utc_quarters: int) -> bytes:
    w = pb((1, unix), (2, pb((1, zigzag(utc_quarters)))), (3, sport), (4, status), (6, 3))
    return pb((1, 8), (2, 26), (10, pb((20, w))))


def msg_agree() -> bytes:
    return pb((1, 8), (2, 30), (10, pb((26, pb((1, 0), (2, 2), (3, 2))))))


def msg_screen(seconds: int) -> bytes:
    """What the band shows during the workout: elapsed time, pulse unknown (255), no calories, no distance."""
    return pb((1, 8), (2, 49), (10, pb((41, pb((1, seconds), (2, 255), (3, 0), (4, 0))))))


# the motion message ---------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Batch:
    """Samples as sent: lists of (stamp, x, y, z). Unit of the stamp unknown until measured."""
    acc: list
    gyro: list


def read_batch(command: bytes) -> Batch | None:
    """Accelerometer in field 5 and gyro in field 6, as seen on the wire by others. One published definition says 1 and 2: used only if 5 and 6 are absent."""
    body = get(command, 10, 15)
    if not isinstance(body, bytes):
        return None
    got = {1: [], 2: [], 5: [], 6: []}
    for n, w, v in fields(body):
        if n in got and w == 2:
            f = {k: x for k, _, x in fields(v)}
            xyz = [struct.unpack("<f", f[k])[0] if isinstance(f.get(k), bytes) and len(f[k]) == 4 else 0.0 for k in (2, 3, 4)]  # a zero may be left out
            got[n].append((f.get(1, 0), *xyz))
    a, g = (got[5], got[6]) if got[5] or got[6] else (got[1], got[2])
    return Batch(a, g) if a or g else None
