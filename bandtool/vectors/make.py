"""Writes band-desk.json: what bandtool sends and what a band would answer, for fixed inputs. Names shared with the iPhone app's band.json mean the same bytes.
Inputs: key 00..0f, phone nonce 10..1f, band nonce 20..2f, time 1790000000, UTC offset -14 quarter hours, name in the login message "Edgehold".
The answers of the band come from fakeband, so both programs are in here."""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from bandtool import wire as w  # noqa: E402
from fakeband import band as f  # noqa: E402


def build():
    key, phone, band = bytes(range(16)), bytes(range(16, 32)), bytes(range(32, 48))
    k = w.session_keys(key, phone, band)
    o = dict(key=key, phone_nonce=phone, band_nonce=band, band_proof=w.band_proof(k, phone, band), rx=k.from_band, tx=k.to_band)
    o["hello"], o["confirm"] = w.msg_hello(phone), w.msg_confirm(k, phone, band)
    for n, s in (("started", w.STARTED), ("paused", w.PAUSED), ("finished", w.FINISHED)):
        o[n] = w.msg_workout(s, 810, 1_790_000_000, -14)
    o["started_812"] = w.msg_workout(w.STARTED, 812, 1_790_000_000, 0)
    o["agree"], o["battery"], o["device_info"], o["screen_7s"] = w.msg_agree(), w.msg_battery(), w.msg_device_info(), w.msg_screen(7)
    o["open_frame"] = w.frame(w.SESSION, 0, w.OPEN_SESSION)
    o["hello_frame_seq0"] = w.frame(w.DATA, 0, b"\1\1" + o["hello"])
    o["confirm_frame_seq1"] = w.frame(w.DATA, 1, b"\1\1" + o["confirm"])
    o["battery_frame_seq2"] = w.frame(w.DATA, 2, b"\1\2" + w.ctr(k.to_band, o["battery"]))
    o["started_frame_seq255"] = w.frame(w.DATA, 255, b"\1\2" + w.ctr(k.to_band, o["started"]))
    o["ack_frame_seq200"] = w.frame(w.ACK, 200)
    # from the band, built by the pretend band
    o["band_hello"] = f.entry(1, 1) + f.entry(2, 26) + f.nest(f.entry(1, band) + f.entry(2, f.sha_mac(k.from_band, band + phone)), 3, 31)
    o["battery_reply"] = f.entry(1, 2) + f.entry(2, 1) + f.nest(87, 4, 2, 1, 1)
    row = lambda i, *v: f.entry(1, 123_456_789_000 + 10_000 * i) + b"".join(f.entry(n + 2, float(x)) for n, x in enumerate(v))
    o["batch"] = f.entry(1, 8) + f.entry(2, 53) + f.nest(b"".join(f.entry(5, row(i, 0.5 * i, -9.75, 1.25)) for i in range(10))
                                                        + b"".join(f.entry(6, row(i, -0.25, 0.125 * i, 2.0)) for i in range(10)), 10, 15)
    o["batch_frame"] = f.packet(3, 200, b"\1\2" + f.stream_cipher(k.from_band, o["batch"]))
    return {a: b.hex() for a, b in o.items()}


if __name__ == "__main__":
    p = pathlib.Path(__file__).with_name("band-desk.json")
    p.write_text(json.dumps(build(), indent=1) + "\n")
    print("wrote", p)
    if len(sys.argv) > 1:  # compare with the iPhone side's band.json
        theirs, mine = json.loads(pathlib.Path(sys.argv[1]).read_text()), build()
        both = sorted(theirs.keys() & mine.keys())
        bad = [n for n in both if theirs[n] != mine[n]]
        print(f"{len(both)} names in common, {len(bad)} differ: {bad}; only there: {sorted(theirs.keys() - mine.keys())}")
        sys.exit(bool(bad))
