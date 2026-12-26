"""A pretend band, written from the protocol notes and not from bandtool, so that the same slip is less likely in both.

It does its own framing, its own protobuf, and builds CTR, CCM and HKDF by hand from single AES blocks and HMAC, where bandtool uses library modes.
It still rests on the same published notes: if those are wrong, both are wrong. ONLY A REAL BAND CAN SETTLE THAT.

Time and bytes come in, (time, bytes) pairs go out. `trouble` switches faults on.
"""
from __future__ import annotations

import functools
import hashlib
import hmac
import math
import random
from dataclasses import dataclass, field

import numpy as np
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


# own small tools ------------------------------------------------------------------------------------------------------------------------

def aes(key, block):
    return Cipher(algorithms.AES(key), modes.ECB()).encryptor().update(block)


@functools.lru_cache(8)
def _pad(key, blocks):
    n = int.from_bytes(key, "big")
    return b"".join(aes(key, ((n + i) % (1 << 128)).to_bytes(16, "big")) for i in range(blocks))


def stream_cipher(key, data):
    """Counter mode; the counter starts at the key read as one big number, for every message anew. So the pad is always the same."""
    pad = _pad(bytes(key), 128 if len(data) <= 2048 else len(data) // 16 + 1)
    return (int.from_bytes(data, "big") ^ int.from_bytes(pad[:len(data)], "big")).to_bytes(len(data), "big")


def ccm_open(key, nonce12, sealed, tag_size=4):
    body, tag = sealed[:-tag_size], sealed[-tag_size:]
    block = lambda i: aes(key, b"\x02" + nonce12 + i.to_bytes(3, "big"))
    plain = bytes(c ^ k for i in range(0, len(body), 16) for c, k in zip(body[i:i + 16], block(i // 16 + 1)))
    x = aes(key, bytes([(tag_size - 2) // 2 << 3 | 2]) + nonce12 + len(plain).to_bytes(3, "big"))
    for i in range(0, len(plain), 16):
        x = aes(key, bytes(a ^ b for a, b in zip(x, plain[i:i + 16].ljust(16, b"\0"))))
    good = bytes(a ^ b for a, b in zip(x, block(0)))[:tag_size]
    return plain if good == tag else None


def sha_mac(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


def stretch(secret, salt, label, size):
    root, out, last, i = sha_mac(salt, secret), b"", b"", 0
    while len(out) < size:
        i += 1
        last = sha_mac(root, last + label + bytes([i]))
        out += last
    return out[:size]


def _shift8(top):
    reg = top << 8
    for _ in range(8):
        reg = (reg << 1 ^ 0x8005) & 0xFFFF if reg & 0x8000 else reg << 1 & 0xFFFF
    return reg


_FLIP = [int(f"{i:08b}"[::-1], 2) for i in range(256)]
_STEP = [_shift8(i) for i in range(256)]


def checksum(data):
    """CRC-16/ARC the other way round: bit-reversed input through the plain polynomial 0x8005."""
    reg = 0
    for byte in data:
        reg = (reg << 8 & 0xFF00) ^ _STEP[reg >> 8 ^ _FLIP[byte]]
    return _FLIP[reg & 255] << 8 | _FLIP[reg >> 8]



def packet(kind, number, content=b""):
    return bytes([0xA5, 0xA5, kind, number]) + len(content).to_bytes(2, "little") + checksum(content).to_bytes(2, "little") + content


def number(v):
    s = b""
    while True:
        v, low = v >> 7, v & 0x7F
        s += bytes([low | (0x80 if v else 0)])
        if not v:
            return s


def entry(field_no, value):
    if isinstance(value, float):
        return number(field_no * 8 + 5) + np.float32(value).tobytes()
    if isinstance(value, (bytes, bytearray)):
        return number(field_no * 8 + 2) + number(len(value)) + bytes(value)
    return number(field_no * 8) + number(value)


def nest(value, *path):
    for n in reversed(path):
        value = entry(n, value)
    return value


def tree(raw):
    """{field: [values]}; malformed input raises."""
    out, pos = {}, 0

    def num(pos):
        v = shift = 0
        while True:
            v |= (raw[pos] & 0x7F) << shift
            shift += 7
            pos += 1
            if raw[pos - 1] < 0x80:
                return v, pos

    while pos < len(raw):
        tag, pos = num(pos)
        if tag & 7 == 0:
            v, pos = num(pos)
        elif tag & 7 == 2:
            size, pos = num(pos)
            v, pos = raw[pos:pos + size], pos + size
            assert len(v) == size
        else:
            raise ValueError("the phone never sends other kinds")
        out.setdefault(tag >> 3, []).append(v)
    return out


def dig(raw, *path):
    for n in path:
        raw = tree(raw)[n][0]
    return raw


# what the sensor feels ------------------------------------------------------------------------------------------------------------------

G = 9.80665


@dataclass
class Sensor:
    """Made-up properties. The real band's are unknown; the bench must find these again."""
    rate: float = 100.0  # samples per true second
    clock_ppm: float = 0.0  # the band's clock against true time
    acc_range: float = 16.0  # g
    gyro_range: float = 2000.0  # deg/s
    filtered: bool = False  # low-pass before the samples are thinned out
    acc_noise: float = 0.02  # m/s2 per axis
    gyro_noise: float = 0.002  # rad/s
    gyro_scale: float = 1.0
    gyro_bias: tuple = (0.004, -0.002, 0.003)
    seed: int = 1
    tilt: tuple = (0.02, -0.03, 1.0)
    stamp_jitter_ms: float = 0.0  # every stamp off by itself, 1 sigma
    landing: float = 0.008  # s, how long a dropped band takes to stop: newspaper 5 to 12 ms, towel 12 to 25
    message_jitter_ms: float = 0.0  # all stamps of one message off together, 1 sigma
    motion: object = None  # instead of the scenes: a function of the true times giving (acc, gyro)

    def __post_init__(self):
        self.rng = np.random.default_rng(self.seed)
        self.acc_lsb, self.gyro_lsb = self.acc_range * G / 32768, math.radians(self.gyro_range) / 32768
        self.tail = {}
        self.clockwork = np.random.default_rng(self.seed + 1000)  # its own dice, so that jitter does not change the noise

    def stamps(self, true, boot_ns, unit_ns):
        """The band's own stamps, in whole units."""
        late = self.clockwork.normal(0, self.stamp_jitter_ms * 1e6, len(true)) + self.clockwork.normal(0, self.message_jitter_ms * 1e6)
        return ((boot_ns + true * 1e9 * (1 + self.clock_ppm * 1e-6) + late) / unit_ns).astype(np.int64)

    def _noise(self, what, n, sd):
        e = self.rng.normal(0, sd, (n + 4, 3))
        if not self.filtered:
            return e[4:]
        k = np.array([0.1, 0.25, 0.3, 0.25, 0.1])  # a gentle roll-off towards half the rate
        old = self.tail.get(what, e[:4])
        e[:4] = old
        self.tail[what] = e[-4:].copy()
        return np.stack([np.convolve(e[:, i], k, "valid") for i in range(3)], 1)

    def _drops(self, s):
        """Dropped 3 mm onto newspaper every 3 s, 25 times: falls, lands within about 8 ms, bounces once, rests. filtered: the mean since the last sample; otherwise the value at
        that instant. Speed is zero before and after, so the mean adds up and the snapshots do not."""
        if not hasattr(self, "_speed"):
            dice, fine = np.random.default_rng(self.seed + 2000), 1e-4
            a = np.zeros(int(80 / fine))
            for n in range(25):
                k = int((2 + 3 * n + dice.uniform(0, 0.5)) / fine)
                v, land, back = math.sqrt(2 * G * dice.uniform(0.002, 0.0035)), int(self.landing * dice.uniform(0.7, 1.4) / fine), dice.uniform(0.05, 0.4)
                fall, up = int(v / G / fine), int(back * v / G / fine)
                a[k:k + fall] = -G
                k += fall
                p = np.sin(np.pi * (np.arange(land) + 0.5) / land)
                a[k:k + land] = p / p.sum() * G * (fall + up)
                k += land
                a[k:k + 2 * up] = -G
                k += 2 * up
                p = np.sin(np.pi * (np.arange(land) + 0.5) / land)
                a[k:k + land] = p / p.sum() * G * up
            self._fine, self._pull, self._speed = np.arange(len(a)) * fine, a, np.r_[0, np.cumsum(a)[:-1]] * fine
        if self.filtered:
            v = lambda x: np.interp(x, self._fine, self._speed, right=0.0)
            return (v(s) - v(s - 1 / self.rate)) * self.rate
        return np.interp(s, self._fine, self._pull, right=0.0)

    def feel(self, t, scene, t0):
        """scene: still, turns, knock, drops, buzz. t: true times; t0: when the scene began."""
        up = np.array(self.tilt) / np.linalg.norm(self.tilt)
        a, w = np.tile(up * G, (len(t), 1)), np.zeros((len(t), 3))
        s = t - t0
        if scene == "turns":  # five turns from second 5 to 20, smooth start and end
            x = np.clip((s - 5) / 15, 0, 1)
            w += (2 * math.pi * 5 / 15 * 2 * np.sin(math.pi * x) ** 2)[:, None] * up
        elif scene == "knock":  # one a second, 3 ms long, 60 g, along a slanted axis
            to = (s + 0.5) % 1.0 - 0.5
            on = s > 2
            if self.filtered:
                p = 60 * G * 0.003 * 0.64 * np.exp(-0.5 * (to / 0.012) ** 2) / (0.012 * 2.507)
            else:
                p = 60 * G * np.cos(np.clip(to / 0.003, -0.5, 0.5) * math.pi)
            ring = 3 * G * np.exp(-np.clip(to, 0, None) / 0.03) * np.sin(2 * math.pi * 180 * to) * (to > 0) * (0.02 if self.filtered else 1)
            a += ((p + ring) * on)[:, None] * np.array([0.2, 0.35, 0.91])
        elif scene == "drops":
            a = up * (G + self._drops(s))[:, None]
        elif scene == "buzz":
            a += (3.0 * (0.01 if self.filtered else 1) * np.sin(2 * math.pi * 131.0 * s))[:, None] * np.array([0.6, 0.8, 0])
        a += self._noise("a", len(t), self.acc_noise)
        w = w * self.gyro_scale + np.array(self.gyro_bias) + self._noise("w", len(t), self.gyro_noise)
        cut = lambda v, lsb: np.clip(np.round(v / lsb), -32768, 32767) * lsb
        return cut(a, self.acc_lsb).astype(np.float32), cut(w, self.gyro_lsb).astype(np.float32)


# the band -------------------------------------------------------------------------------------------------------------------------------

@dataclass
class Trouble:
    lose_piece: float = 0.0  # chance that one radio piece is lost
    lose_frame: float = 0.0
    lose_sample: float = 0.0  # chance that a sample is missing inside a message
    lose_quietly: float = 0.0  # chance that a whole motion message is never sent, so that the running numbers show nothing
    late_message: float = 0.0  # chance that a message arrives up to 0.4 s late, and all behind it with it
    repeat_frame: float = 0.0
    spoil_byte: float = 0.0  # chance that a piece has one wrong byte
    drop_link_at: tuple = ()  # seconds after switch-on
    silent_sports: tuple = ()  # these workouts open but send nothing
    refuse_login: int = 0  # error code instead of the login answer
    ask_owner: float = -1.0  # seconds until the owner accepts on the band; -1: it does not ask
    never_answers: bool = False
    wrong_proofs: int = 0  # answer so many times to an older question
    session_again_at: float = 0.0  # the band starts the session anew
    pause_at: tuple = ()  # (from, to): motion data stop
    left_open: bool = False  # a workout is still open from an earlier connection


@dataclass
class FakeBand:
    key: bytes
    sensor: Sensor = field(default_factory=Sensor)
    trouble: Trouble = field(default_factory=Trouble)
    stamp_unit_ns: int = 1000  # disputed in the notes: ns or us
    stamp_per_batch: bool = False
    piece: int = 244
    battery: float = 80.0
    battery_per_hour: float = 2.7
    boot_ns: int = 987_654_321_000_000
    seed: int = 3

    def __post_init__(self):
        self.dice, self.scene, self.scene_t0, self.t = random.Random(self.seed), "still", 0.0, 0.0
        self.heard, self.errors = [], []  # what the phone sent: (type, subtype, inner bytes)
        self.open_sport = 810 if self.trouble.left_open else None
        self.finish_ok_after = 0.0
        self.expires = 1e9
        self.made = 0
        self.gone = 0  # samples lost on purpose inside messages or with quiet ones
        self.links = 0
        self.connected = False
        self.drops = sorted(self.trouble.drop_link_at)
        self.wrong_left = self.trouble.wrong_proofs
        self.accepted = self.trouble.ask_owner < 0
        self.first_asked = None
        self.restarted = False
        self._reset()

    def _reset(self):
        self.silence = 0  # packets sent since the phone last confirmed one
        self.box, self.number, self.rx_key, self.trial, self.outbox = b"", self.dice.randrange(256), None, None, []

    def play(self, scene, t):
        self.scene, self.scene_t0 = scene, t

    def connect(self, t):
        self._reset()
        self.connected, self.t = True, t
        self.links += 1

    def leave(self):
        self.connected = False  # an open workout stays open, as reported

    # phone to band
    def hear(self, data, t):
        assert self.connected
        self.box += data
        while len(self.box) >= 8:
            if self.box[:2] != b"\xa5\xa5":
                self.errors.append("no start mark")
                self.box = self.box[1:]
                continue
            size = int.from_bytes(self.box[4:6], "little")
            if len(self.box) < 8 + size:
                return
            head, content, self.box = self.box[:8], self.box[8:8 + size], self.box[8 + size:]
            if checksum(content) != int.from_bytes(head[6:8], "little"):
                self.errors.append("bad checksum")
            else:
                self._packet(head[2], head[3], content, t)

    def _packet(self, kind, num, content, t):
        if self.trouble.never_answers:
            return
        if kind == 2:
            self.heard.append(("session", content))
            self._say(packet(2, 0, bytes.fromhex("02010300020109") + b"\x02\x02\x00\x00\xfc"), t)
        elif kind == 3:
            self._say(packet(1, num), t)
            channel, how, body = content[0], content[1], content[2:]
            if channel != 1:
                self.errors.append(f"channel {channel}")
                return
            if how == 2:
                body = stream_cipher(self.keys[16:32], body)
            top = tree(body)
            self.heard.append((top[1][0], top[2][0], body))
            if (how == 1) != (top[1][0] == 1):
                self.errors.append("wrong protection")
            self._command(top[1][0], top[2][0], body, t)
        elif kind == 1:
            self.silence = 0
        elif kind != 0:
            self.errors.append(f"packet kind {kind}")

    def _command(self, a, b, body, t):
        tr = self.trouble
        if (a, b) == (1, 26):
            if tr.refuse_login:
                return self._tell(entry(1, 1) + entry(2, 26) + nest(tr.refuse_login, 3, 3), t, plain=True)
            if self.first_asked is None:
                self.first_asked = t
            if not self.accepted and t - self.first_asked < tr.ask_owner:
                return self._tell(entry(1, 1) + entry(2, 16), t, plain=True)
            theirs = dig(body, 3, 30, 1)
            mine = self.dice.randbytes(16)
            if self.wrong_left:
                self.wrong_left -= 1
                theirs = bytes(16)
            self.keys = stretch(self.key, theirs + mine, b"miwear-auth", 64)
            self.trial = (theirs, mine)
            self._tell(entry(1, 1) + entry(2, 26) + nest(entry(1, mine) + entry(2, sha_mac(self.keys[:16], mine + theirs)), 3, 31), t, plain=True)
        elif (a, b) == (1, 27):
            theirs, mine = self.trial
            who = ccm_open(self.keys[16:32], self.keys[36:40] + bytes(8), dig(body, 3, 32, 2))
            if dig(body, 3, 32, 1) != sha_mac(self.keys[16:32], theirs + mine) or who is None:
                return self._tell(entry(1, 1) + entry(2, 27) + nest(7, 3, 3), t, plain=True)
            self.companion = tree(who)
            self._tell(entry(1, 1) + entry(2, 27), t, plain=True)
            self.rx_key = self.keys[:16]
        elif (a, b) == (2, 1):
            self._tell(entry(1, 2) + entry(2, 1) + nest(entry(1, int(self.battery)) + entry(2, 2), 4, 2, 1), t)
        elif (a, b) == (2, 2):
            self._tell(entry(1, 2) + entry(2, 2) + nest(entry(1, b"SERIAL-SECRET") + entry(2, b"9.9.9") + entry(4, b"FAKE10"), 4, 3), t)
        elif (a, b) == (8, 26):
            w = tree(dig(body, 10, 20))
            sport, status = w[3][0], w[4][0]
            if status == 0:
                if self.open_sport is None:
                    self.open_sport, self.opened = sport, t
                    self._tell(entry(1, 8) + entry(2, 30) + nest(entry(1, sport) + entry(2, 3), 10, 25), t)
                    self.agreed = False
                    self.made = math.ceil(t * self.sensor.rate)
                if sport == self.open_sport:
                    self.expires = t + 30
            elif status in (1, 3):
                if status == 3 and t >= self.finish_ok_after:
                    self.open_sport = None
            else:
                self.errors.append(f"status {status}")
            self.finish_ok_after = t + 0.4
            self._tell(entry(1, 8) + entry(2, 26) + nest(entry(4, status), 10, 20), t)
        elif (a, b) == (8, 30):
            self.agreed = dig(body, 10, 26, 1) == 0
        elif (a, b) == (8, 49):
            pass
        else:
            self.errors.append(f"command {a}/{b}")

    # band to phone
    def _tell(self, body, t, plain=False):
        body = b"\x01\x01" + body if plain else b"\x01\x02" + stream_cipher(self.rx_key, body)
        p = packet(3, self.number, body)
        self.number = (self.number + 1) % 256
        self.silence += 1
        if self.dice.random() < self.trouble.lose_frame:
            return
        self._say(p, t)
        if self.dice.random() < self.trouble.repeat_frame:
            self._say(p, t + 0.02)

    def _say(self, data, t):
        at = t + 0.012 + self.dice.expovariate(1 / 0.006)
        if self.trouble.late_message and self.dice.random() < self.trouble.late_message:
            at += self.dice.random() * 0.4
        for i in range(0, len(data), self.piece):
            part = data[i:i + self.piece]
            if self.dice.random() < self.trouble.lose_piece:
                continue
            if self.dice.random() < self.trouble.spoil_byte:
                j = self.dice.randrange(len(part))
                part = part[:j] + bytes([part[j] ^ 1 << self.dice.randrange(8)]) + part[j + 1:]
            self.outbox.append((max(at, self.outbox[-1][0] if self.outbox else 0), part))

    def live(self, t):
        """Moves time on. Returns what arrives at the phone until now: [(time, bytes)], or None when the link broke."""
        self.battery -= self.battery_per_hour * (t - self.t) / 3600
        self.t = t
        if self.drops and self.connected and t >= self.drops[0]:
            self.drops.pop(0)
            self.leave()
            return None
        if self.trouble.session_again_at and t > self.trouble.session_again_at and not self.restarted and self.rx_key:
            self.restarted, self.rx_key = True, None
            self._say(packet(2, 0, bytes.fromhex("02010300020109")), t)
        if self.open_sport is not None and t > self.expires:
            self.open_sport = None
        self._motion(t)
        due = [x for x in self.outbox if x[0] <= t]
        self.outbox = self.outbox[len(due):]
        return due

    def _motion(self, t):
        quiet = (self.open_sport is None or self.open_sport in self.trouble.silent_sports or not getattr(self, "agreed", False) or not self.rx_key or not self.connected
                 or any(a <= t < b for a, b in zip(self.trouble.pause_at[::2], self.trouble.pause_at[1::2])))
        s = self.sensor
        if quiet:
            self.made = max(self.made, int(t * s.rate) - 10)
        while (self.made + 9) / s.rate <= t:
            n = np.arange(self.made, self.made + 10)
            self.made += 10
            if quiet or self.silence > 32:  # the window both sides agreed on: an unconfirmed band stops talking
                continue
            true = n / s.rate
            acc, gyr = s.motion(true) if s.motion else s.feel(true, self.scene, self.scene_t0)
            own = s.stamps(true, self.boot_ns, self.stamp_unit_ns)
            if self.stamp_per_batch:
                own[:] = own[-1]
            row = lambda k, v: entry(1, int(own[k])) + b"".join(entry(i + 2, float(v[k, i])) for i in range(3))
            here = [k for k in range(10) if not self.trouble.lose_sample or self.dice.random() >= self.trouble.lose_sample]
            if not here or self.trouble.lose_quietly and self.dice.random() < self.trouble.lose_quietly:
                self.gone += 10
                continue
            self.gone += 10 - len(here)
            batch = b"".join(entry(5, row(k, acc)) for k in here) + b"".join(entry(6, row(k, gyr)) for k in here)
            self._tell(entry(1, 8) + entry(2, 53) + nest(batch, 10, 15), true[-1])
