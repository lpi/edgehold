"""Published test values, for both programs: bandtool (library ciphers) and fakeband (built by hand). Then values from freeband and from our iPhone app."""
import json
import pathlib
import sys

import pytest
from bandtool import wire as w
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESCCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fakeband import band as f

H = bytes.fromhex
HERE = pathlib.Path(__file__).resolve().parents[1]


def test_crc_check_value():
    for crc in (w.crc16, w._crc, f.checksum):
        assert crc(b"123456789") == 0xBB3D and crc(b"") == 0


def test_hkdf_rfc5869_case_1():
    ikm, salt, info = b"\x0b" * 22, H("000102030405060708090a0b0c"), H("f0f1f2f3f4f5f6f7f8f9")
    want = H("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865")
    assert f.stretch(ikm, salt, info, 42) == want == HKDF(hashes.SHA256(), 42, salt, info).derive(ikm)


def test_hmac_rfc4231_case_2():
    want = H("5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843")
    assert w.mac(b"Jefe", b"what do ya want for nothing?") == f.sha_mac(b"Jefe", b"what do ya want for nothing?") == want


def test_aes_and_ctr_sp800_38a():
    key, start = H("2b7e151628aed2a6abf7158809cf4f3c"), H("f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff")
    plain = H("6bc1bee22e409f96e93d7e117393172aae2d8a571e03ac9c9eb76fac45af8e51")
    want = H("874d6191b620e3261bef6864990db6ce9806f66b7970fdff8617187bb9fffdff")
    e = Cipher(algorithms.AES(key), modes.CTR(start)).encryptor()
    assert e.update(plain) == want  # F.5.1, blocks 1 and 2, through the library mode bandtool uses
    n = int.from_bytes(start, "big")
    assert bytes(a ^ b for a, b in zip(plain, f.aes(key, start) + f.aes(key, (n + 1).to_bytes(16, "big")))) == want  # and by hand


def test_ctr_with_key_as_counter_agrees_also_when_the_counter_overflows():
    for key in (bytes(range(16)), b"\xff" * 16, b"\xff" * 15 + b"\xfe"):
        for n in (0, 1, 15, 16, 17, 540, 5000):
            d = bytes(i * 7 & 255 for i in range(n))
            assert w.ctr(key, d) == f.stream_cipher(key, d)


def test_ccm_sp800_38c_example_1_and_agreement():
    key = H("404142434445464748494a4b4c4d4e4f")
    assert AESCCM(key, tag_length=4).encrypt(H("10111213141516"), H("20212223"), H("0001020304050607")) == H("7162015b4dac255d")
    for n in (0, 1, 16, 33, 100):  # the shape the login uses: 12-byte nonce, 4-byte tag, nothing attached
        d = bytes(range(n))
        sealed = AESCCM(key, tag_length=4).encrypt(bytes(range(12)), d, None)
        assert f.ccm_open(key, bytes(range(12)), sealed) == d
        assert f.ccm_open(key, bytes(range(12)), sealed[:-1] + bytes([sealed[-1] ^ 1])) is None


def test_freeband_values(monkeypatch):
    v = json.loads((HERE / "vectors/freeband.json").read_text())
    key, phone, band = bytes(range(16)), bytes(range(16, 32)), bytes(range(32, 48))
    k = w.session_keys(key, phone, band)
    assert f.stretch(key, phone + band, b"miwear-auth", 64).hex() == v["okm"]
    assert (k.from_band + k.to_band + k.from_nonce + k.to_nonce).hex() == v["okm"][:80]
    monkeypatch.setattr(w, "COMPANION", "BandProbe")
    assert w.msg_hello(phone).hex() == v["nonce_cmd"] and w.msg_confirm(k, phone, band).hex() == v["confirm_cmd"]
    assert w.frame(w.SESSION, 0, w.OPEN_SESSION).hex() == v["session_frame"] and w.msg_battery().hex() == v["battery_cmd"]
    assert w.ctr(key, bytes(i * 7 & 255 for i in range(40))).hex() == v["ctr"]
    assert f.ccm_open(key, bytes(range(48, 60)), H(v["ccm_long"])) == b"BandProbe companion device test vector!"


def test_our_vectors_are_current_and_the_phone_agrees():
    sys.path.insert(0, str(HERE / "vectors"))
    import make
    mine = make.build()
    assert json.loads((HERE / "vectors/band-desk.json").read_text()) == mine
    p = HERE.parent / "ios/vectors/band.json"
    if not p.exists():
        pytest.skip("the iPhone app is not in this checkout")
    theirs = json.loads(p.read_text())
    both = theirs.keys() & mine.keys()
    assert len(both) >= 15 and not [n for n in both if theirs[n] != mine[n]]


def test_whole_conversations():
    import session
    mine = json.loads((HERE / "vectors/band-desk-session.json").read_text())
    assert mine == session.build()
    assert session.check(mine)["samples"] == len(mine["acc"]) == int(dict(mine["info"])["samples"])
    p = HERE.parent / "ios/vectors/band_session.json"
    if p.exists():
        got = session.check(json.loads(p.read_text()))
        assert got["samples"] == got["samples_in_chunks"] > 300 and got["chunks_equal_byte_for_byte"]
        assert "8/30" in session.play_to_pretend_band(json.loads(p.read_text()))


def test_the_other_published_field_numbers():
    row = lambda i: f.entry(1, 5 + i) + f.entry(2, 1.5) + f.entry(4, -2.0)  # y is zero and left out
    b = w.read_batch(f.nest(f.entry(1, row(0)) + f.entry(2, row(1)), 10, 15))
    assert b.acc == [(5, 1.5, 0.0, -2.0)] and b.gyro == [(6, 1.5, 0.0, -2.0)]
    assert w.read_batch(f.nest(b"", 10, 15)) is None and w.read_batch(w.msg_battery()) is None
