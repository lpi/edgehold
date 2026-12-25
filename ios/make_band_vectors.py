#!/usr/bin/env python3
"""An outside check for the Band 10 code: the same messages from independent libraries, written to ios/vectors/band.json.

    python ios/make_band_vectors.py FOLDER_WITH_xiaomi_pb2

Encryption comes from the `cryptography` package. Messages are built with Gadgetbridge's published message definitions, compiled by protoc into a folder outside
git; that project is AGPL, so nothing of it is copied here. What this proves: our bytes fit those definitions. What it does not: that a real band agrees.
"""
import hashlib
import hmac
import json
import pathlib
import struct
import sys

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESCCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

sys.path.insert(0, sys.argv[1])
import xiaomi_pb2 as X  # noqa: E402


def ctr(k, d):
    e = Cipher(algorithms.AES(k), modes.CTR(k)).encryptor()
    return e.update(d) + e.finalize()


def crc16(d):
    c = 0
    for b in d:
        c ^= b
        for _ in range(8):
            c = c >> 1 ^ 0xA001 if c & 1 else c >> 1
    return c


def frame(kind, seq, p):
    return struct.pack("<HBBHH", 0xA5A5, kind, seq, len(p), crc16(p)) + p


mac = lambda k, d: hmac.new(k, d, hashlib.sha256).digest()
key, phone, band = bytes(range(16)), bytes(range(16, 32)), bytes(range(32, 48))
k = HKDF(hashes.SHA256(), 64, phone + band, b"miwear-auth").derive(key)
rx, tx, tx_nonce = k[:16], k[16:32], k[36:40]
out = dict(key=key, phone_nonce=phone, band_nonce=band, band_proof=mac(rx, band + phone), rx=rx, tx=tx)

long = bytes(i * 7 & 255 for i in range(1000))
out |= dict(sha_empty=hashlib.sha256(b"").digest(), sha_long=hashlib.sha256(long).digest(), hmac_long_key=mac(long, b"x"), ctr_ff=ctr(b"\xff" * 16, long), ctr=ctr(key, long), ccm=AESCCM(key, 4).encrypt(bytes(12), long, None))

c = X.Command(type=1, subtype=26)
c.auth.appVerify.nonce = phone
out["hello"] = c.SerializeToString()
c = X.Command(type=1, subtype=26)
c.auth.deviceVerify.nonce, c.auth.deviceVerify.hmac = band, out["band_proof"]
out["band_hello"] = c.SerializeToString()
info = b"\x08\x01" + b"\x1a\x08Edgehold" + b"\x20\xff\xff\xff\xff\x0f"  # kind 1 (iPhone), name, abilities: this message has another shape in those definitions
c = X.Command(type=1, subtype=27)
c.auth.appConfirm.encryptedNonces, c.auth.appConfirm.encryptedDeviceInfo = mac(tx, phone + band), AESCCM(tx, 4).encrypt(tx_nonce + bytes(8), info, None)
out["confirm"] = c.SerializeToString()
for name, status in (("started", 0), ("paused", 1), ("finished", 3)):
    c = X.Command(type=8, subtype=26)
    w = c.health.workoutStatusWatch
    w.timestamp, w.sportInfo.tzOffsetQuarterHours, w.sport, w.status, w.supportedVersions = 1_790_000_000, -14, 810, status, 3
    out[name] = c.SerializeToString()
c = X.Command(type=8, subtype=30)
r = c.health.workoutOpenReply
r.code, r.selectedVersion, r.gpsAccuracy = 0, 2, 2
out["agree"] = c.SerializeToString()
out["battery"] = X.Command(type=2, subtype=1).SerializeToString()
c = X.Command(type=2, subtype=1)
c.system.power.battery.level = 87
out["battery_reply"] = c.SerializeToString()
c = X.Command(type=8, subtype=53)
for i in range(10):
    c.health.rawSensorBatch.accel.add(timestamp=123_456_789_000 + 10_000 * i, x=0.5 * i, y=-9.75, z=1.25)
    c.health.rawSensorBatch.gyro.add(timestamp=123_456_789_000 + 10_000 * i, x=-0.25, y=0.125 * i, z=2.0)
out["batch"] = c.SerializeToString()
out["batch_frame"] = frame(3, 200, b"\x01\x02" + ctr(rx, out["batch"]))
out["open_frame"] = frame(2, 0, bytes.fromhex("01" "0103000100 00".replace(" ", "") + "02020000fc" + "0302002000" + "0402001027"))
p = pathlib.Path(__file__).parent / "vectors" / "band.json"
p.write_text(json.dumps({a: b.hex() for a, b in out.items()}, indent=1) + "\n")
print("wrote", p)
