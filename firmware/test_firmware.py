"""Host tests: the recorder's real C code against a fake sensor, a fake slow flash and a fake phone. Nothing here ran on a device.
Run: ./test.sh, or: uv run pytest firmware"""
import ctypes as C
import os
import resource
import struct
import subprocess
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "src")]
import import_frames as imp  # noqa: E402
import phone  # noqa: E402
from edgehold.recording import SkrWriter, read_skr  # noqa: E402

CC = ["gcc", "-std=gnu99", "-O2", "-Wall", "-Wextra", "-Werror", "-I" + HERE + "/core"]
CORE = [f"{HERE}/core/{f}.c" for f in ("frame", "sclock", "recorder", "chip")]
HZ = 32768
CFG = {104: 0xD4, 208: 0xD5, 416: 0xD6, 52: 0xD3}


class Frame(C.Structure):
    _fields_ = [("cfg", C.c_uint8), ("flags", C.c_uint8), ("n", C.c_uint8), ("clip", C.c_uint8), ("boot_id", C.c_uint32), ("index", C.c_uint32),
                ("tick", C.c_uint32), ("lost", C.c_uint32), ("period", C.c_uint16), ("temp", C.c_int8), ("s", C.c_int16 * 6 * 13)]


@pytest.fixture(scope="session")
def lib(tmp_path_factory):
    so = str(tmp_path_factory.mktemp("fw") / "sim.so")
    subprocess.check_call([*CC, "-shared", "-fPIC", "-o", so, HERE + "/host/sim.c", *CORE])
    x = C.CDLL(so)
    P, D, U = C.c_void_p, C.c_double, C.c_uint32
    for n, res, args in (("sim_new", P, [U, D, D, U]), ("sim_rec", P, [P]), ("sim_mem", P, [P]), ("sim_now", D, [P]), ("sim_get", D, [P, C.c_int]),
                         ("sim_free", None, [P]), ("sim_flash", None, [P, D, D, C.c_int]), ("sim_reader_off", None, [P, D]), ("sim_i2c", None, [P, C.c_int]), ("sim_lag", None, [P, D]),
                         ("sim_index", None, [P, U]), ("sim_boot", C.c_int, [P, U, C.c_uint8]), ("sim_run", None, [P, D]),
                         ("sim_link_next", C.c_int, [P, U, C.c_int, C.c_char_p, C.POINTER(C.c_int)]), ("rc_link_sent", None, [P, U]),
                         ("rc_link_reset", None, [P, U]), ("rc_live", None, [P, C.c_int]), ("rc_mtu", None, [P, C.c_int]), ("rc_cmd", None, [P, C.c_char_p, C.c_int]),
                         ("rc_cmd_ready", C.c_int, [P]), ("rc_power", None, [P, C.c_uint16, C.c_int]), ("rc_flags", C.c_uint8, [P]), ("rc_info", None, [P, C.c_char_p, C.c_char_p, C.c_uint16]),
                         ("fr_pack", None, [C.c_char_p, C.POINTER(Frame)])):
        getattr(x, n).restype, getattr(x, n).argtypes = res, args
    return x


class Sim:
    def __init__(self, lib, hz=104, true=None, sectors=504, t0=5000.0, seed=1, boot=77):
        self.l, self.sectors, self.cfg = lib, sectors, CFG[hz]
        self.s = lib.sim_new(sectors, true or hz, t0, seed)
        self.r = lib.sim_rec(self.s)
        assert lib.sim_boot(self.s, boot, self.cfg) == 0

    now = property(lambda s: s.l.sim_now(s.s))

    def run(self, seconds):
        self.l.sim_run(self.s, self.now + seconds * HZ)

    def flash(self):
        return C.string_at(self.l.sim_mem(self.s), self.sectors * 4096)

    def truth(self, k):
        """True time in ticks of sample number k."""
        return self.l.sim_get(self.s, 1) - (self.l.sim_get(self.s, 0) - np.asarray(k, float)) * self.period

    @property
    def period(self):
        return self._p

    def __del__(self):
        self.l.sim_free(self.s)


def sim(lib, hz=104, true=None, **k):
    s = Sim(lib, hz, true, **k)
    s._p = HZ / (true or hz)
    return s


def number(counts):
    """The sample number that the fake sensor wrote into gyro x and y."""
    return (counts[:, 0].astype(np.int64) & 0xFFFF) | (counts[:, 1].astype(np.int64) & 0xFFFF) << 16


def pack(lib, s, **k):
    f = Frame(n=len(s), **k)
    np.ctypeslib.as_array(f.s)[:len(s)] = s
    b = C.create_string_buffer(180)
    lib.fr_pack(b, C.byref(f))
    return b.raw


def import_flash(tmp_path, data, name="f"):
    (tmp_path / f"{name}.bin").write_bytes(data)
    src, bad = imp.from_files({"left": str(tmp_path / f"{name}.bin")})
    (path, rep), *_ = imp.convert(src, str(tmp_path / f"{name}.skr"))
    return src["left"], rep, read_skr(path), bad


def raw(st):
    """Counts back from a decoded stream, gyro first."""
    return np.c_[np.rint(st.gyro / st.head["gyro"]["scale"]), np.rint(st.acc / st.head["acc"]["scale"])].astype(int)


# GCC's memory and race checkers reserve terabytes of addresses, which `ulimit -v` forbids: they stop before our code starts.
checker = pytest.mark.skipif(resource.getrlimit(resource.RLIMIT_AS)[0] != resource.RLIM_INFINITY, reason="`ulimit -v` is set here, so the compiler's memory and race checkers cannot start")


@checker
def test_power_cut(tmp_path):
    """A cut in every 151st programmed byte, with the memory checker on. test.sh cuts at every byte."""
    exe = str(tmp_path / "ring")
    subprocess.check_call([*CC, "-g", "-fsanitize=address,undefined", "-o", exe, HERE + "/host/ring_test.c", CORE[0]])
    out = subprocess.run([exe, "151"], capture_output=True, text=True)
    assert out.returncode == 0 and " 0 lost, 0 corrupt" in out.stdout, out.stdout + out.stderr


def test_frame_bytes(lib):
    s = np.random.default_rng(0).integers(-32768, 32768, (13, 6))
    b = pack(lib, s, cfg=0xD4, flags=1, boot_id=0xDEADBEEF, index=0xABCDEF, tick=0xFEDCBA98, lost=70000, period=20164, temp=-39)
    f = imp.parse_frame(b)
    assert (f["s"] == s).all() and (f["boot"], f["index"], f["tick"], f["lost"], f["period"], f["temp"], f["flags"], f["cfg"]) == \
        (0xDEADBEEF, 0xABCDEF, 0xFEDCBA98, 70000, 20164, -39, 1, 0xD4)
    for bit in range(1440):
        h = bytearray(b)
        h[bit >> 3] ^= 1 << (bit & 7)
        assert imp.parse_frame(bytes(h)) is None
    s = np.zeros((13, 6), int)
    s[3, 0], s[5, 0], s[7, 5], s[9, 5] = 28571, 28000, 32600, 32000  # 2000 dps, 1960 dps, near 16 g, 15.6 g
    assert imp.parse_frame(pack(lib, s, cfg=0xD4, period=1, boot_id=1))["clip"] == 2


def test_same_as_skrwriter(lib, tmp_path):
    """Frames through the importer against the same samples written directly: same file content, chunk by chunk."""
    rng = np.random.default_rng(3)
    g, a = rng.integers(-32768, 32768, (13 * 400, 3)), rng.integers(-32768, 32768, (13 * 400, 3))
    p64, t0 = 20011, 123456
    keep = [i for i in range(400) if not 100 <= i < 117 and i != 250]  # 17 never stored, one that just did not arrive
    data, head = b"", dict(format="SKR1", session="x", created_utc="2026-12-25T00:00:00Z", source="boot recorder frames", app="firmware/import_frames.py",
                           notes="", streams=[imp.stream(0, "left", 0xD4)])
    with SkrWriter(tmp_path / "direct.skr", head) as w:
        for i in keep:
            tick, lost = t0 + round(i * 13 * p64 / 64), 17 if i == 117 else 0
            data += pack(lib, np.c_[g, a][13 * i:13 * i + 13], cfg=0xD4, boot_id=9, index=i, tick=tick, period=p64, temp=-50, lost=lost)
            w.imu(0, int(tick * 1e9 / 32768 + 0.5), p64 / 64 / 32768 * 1e9, np.c_[a, g][13 * i:13 * i + 13], 13 * i, epoch=9, lost=13 * lost, temp_c=0.0)
    (tmp_path / "f.bin").write_bytes(b"\xff" * 180 + data[:1800] + b"junk" + data[1800:])
    src, bad = imp.from_files({"left": str(tmp_path / "f.bin")})
    (path, rep), = imp.convert(src, str(tmp_path / "f.skr"), session="x", created="2026-12-25T00:00:00Z")
    assert bad == 4 and (rep["gaps"], rep["lost"], rep["missing"]) == (2, 17 * 13, 13)
    assert open(path, "rb").read() == (tmp_path / "direct.skr").read_bytes()
    st = read_skr(path).streams[0]
    assert len(st.segments()) == 3 and np.array_equal(st.index, np.concatenate([np.arange(13 * i, 13 * i + 13) for i in keep]))


def test_scales(lib, tmp_path):
    """1 g and 100 dps come out right, and not mixed up."""
    s = np.zeros((13, 6), int)
    s[:, 2], s[:, 3] = round(100 / 0.070), round(1000 / 0.488)
    _, _, rec, _ = import_flash(tmp_path, pack(lib, s, cfg=0xD4, boot_id=1, period=20164))
    st = rec.streams[0]
    assert np.allclose(st.acc[0], [9.80665, 0, 0], atol=0.01) and np.allclose(np.degrees(st.gyro[0]), [0, 0, 100], atol=0.05)


@pytest.mark.parametrize("hz,true,stall", [(52, 50, 800), (104, 98.9, 800), (104, 109, 800), (208, 215, 800), (416, 396, 500), (416, 436, 500)])
def test_clean_recording(lib, tmp_path, hz, true, stall):
    """Off-label sensor rate, jittery interrupts and a flash that stalls: every sample arrives once, at the right time."""
    s = sim(lib, hz, true)
    lib.sim_flash(s.s, 0.02, stall, 0)
    lib.sim_lag(s.s, 1.1 * s.period)  # late enough for a new sample to arrive while the buffer is being read
    s.run(100)
    lib.sim_flash(s.s, 0, 0, 0)
    s.run(3)
    _, rep, rec, bad = import_flash(tmp_path, s.flash())
    st, k = rec.streams[0], None
    k = number(raw(st))
    assert bad == 0 and rep["lost"] == rep["missing"] == rep["gaps"] == 0 and len(st.segments()) == 1
    assert (np.diff(k) == 1).all() and len(k) >= 100 * true
    err = st.t * HZ - s.truth(k)
    settled = np.arange(len(k)) > 200
    assert np.abs(err[settled]).max() < 10 and np.abs(err).max() < 40, (np.abs(err[settled]).max(), np.abs(err).max())  # 0.3 ms and 1.2 ms
    assert abs((st.t[-1] - st.t[300]) / (len(k) - 301) * true - 1) < 2e-5
    assert lib.sim_get(s.s, 2) < 60


def test_flash_dead_then_back(lib, tmp_path):
    """Frames that could not be stored are counted exactly."""
    s = sim(lib, 104, 101)
    s.run(20)
    lib.sim_flash(s.s, 0, 0, 1)
    s.run(20)
    assert lib.rc_flags(s.r) & 2
    lib.sim_flash(s.s, 0, 0, 0)
    s.run(20)
    assert not lib.rc_flags(s.r) & 2
    _, rep, rec, _ = import_flash(tmp_path, s.flash())
    st = rec.streams[0]
    k = number(raw(st))
    jump = np.diff(k)
    assert rep["gaps"] == 1 and rep["missing"] == 0 and rep["lost"] == jump.max() - 1 and abs(rep["lost"] - 2020) < 40
    assert (np.diff(st.index) == jump).all() and len(st.segments()) == 2


@pytest.mark.parametrize("hz,fault", [(104, "reader"), (416, "reader"), (104, "i2c")])
def test_sensor_buffer_overrun(lib, tmp_path, hz, fault):
    """Reader held up for longer than the sensor can buffer, or no answer from it: one gap of the right length, and right times after it."""
    s = sim(lib, hz, hz * 0.96)
    s.run(30)
    if fault == "reader":
        lib.sim_reader_off(s.s, s.now + 6 * HZ)
    else:
        lib.sim_i2c(s.s, 1)
    s.run(6)
    lib.sim_i2c(s.s, 0)
    s.run(30)
    _, rep, rec, _ = import_flash(tmp_path, s.flash())
    st = rec.streams[0]
    k = number(raw(st))
    d = np.diff(k)
    assert rep["gaps"] == 1 and (np.sort(d)[:-1] == 1).all() and d.max() > 5 * hz * 0.96
    assert abs(rep["lost"] - (d.max() - 1)) <= 13  # the count is in whole frames
    err = st.t * HZ - s.truth(k)
    assert np.abs(err[300:]).max() < 12


def test_wraps(lib, tmp_path):
    """Frame index past 2^24 and clock past 2^32 in the same recording."""
    s = sim(lib, 416, 410, t0=2.0**32 - 20 * HZ)
    lib.sim_index(s.s, 2**24 - 400)
    s.run(40)
    _, rep, rec, _ = import_flash(tmp_path, s.flash())
    st = rec.streams[0]
    k = number(raw(st))
    assert len(st.segments()) == 1 and rep["gaps"] == 0 and (np.diff(st.index) == 1).all() and st.index[0] == 13 * (2**24 - 400) and (np.diff(k) == 1).all()
    assert st.index[-1] > 13 * 2**24 and st.t[-1] > 2**32 / HZ and np.abs(st.t * HZ - s.truth(k))[200:].max() < 10


def test_index_wrap_seen_backwards(lib):
    """The newest frame comes first, then older ones from before the wrap."""
    b = imp.Boot()
    for i in (5, 6, -3, -2):
        b.add(dict(index=i % 2**24, tick=round(i * 13 * 315) % 2**32, period=315 * 64, n=13, cfg=0xD4, lost=0, temp=0, s=None), None)
    fr, _ = b.done()
    assert [f[0] for f in fr] == [2**24 - 3, 2**24 - 2, 2**24 + 5, 2**24 + 6] and fr[3][2] - fr[0][2] == 9 * 13 * 315


def test_restart(lib, tmp_path):
    """Restarts become epochs in the right order, and old frames survive."""
    s = sim(lib, 104, 104)
    for boot in (0xF0000001, 5):
        s.run(25)
        assert lib.sim_boot(s.s, boot, s.cfg) == 0
    s.run(25)
    boots, rep, rec, bad = import_flash(tmp_path, s.flash())
    st = rec.streams[0]
    assert list(boots) == [77, 0xF0000001, 5] and rep["restarts"] == 2 and bad == 0
    assert list(dict.fromkeys(st.epoch)) == [77, 0xF0000001, 5] and len(st.segments()) == 3
    assert (np.abs(st.temp_c - 5.5) < 0.01).all()


class Phone:
    """phone.py on a fake radio: `rate` notifications a second, delivered 10 to 60 ms after they leave; what is in the air at a disconnect is lost."""

    def __init__(self, lib, s, path, rate=20, seed=0):
        self.l, self.s, self.rate, self.rng, self.path = lib, s, rate, np.random.default_rng(seed), path
        self.link, self.up, self.pend = phone.Link(phone.new_log(path), 1), False, []

    def connect(self, up):
        self.up, self.pend = up, []
        self.l.rc_link_reset(self.s.r, int(self.s.now) & 0xFFFFFFFF)
        self.l.rc_mtu(self.s.r, 185)
        self.l.rc_live(self.s.r, int(up))
        self.link.connected()

    def run(self, seconds):
        end, buf, kind, n = self.s.now + seconds * HZ, C.create_string_buffer(180), C.c_int(), 0
        while self.s.now < end:
            self.s.run(1 / self.rate)
            if not self.up:
                continue
            n += 1
            if n % (5 * self.rate) == 0:
                self.link.acknowledge()
                assert self.path.stat().st_size == self.link.log.tell()  # nothing is acknowledged that is not in the file
            c = self.link.command() if self.l.rc_cmd_ready(self.s.r) else None
            if c:
                self.l.rc_cmd(self.s.r, c, len(c))
            now = int(self.s.now)
            for q in [q for q in self.pend if q[0] <= now]:
                self.pend.remove(q)
                self.link.notify(q[1], q[2], round(q[0] * 1e9 / HZ) + 10**15)
            m = self.l.sim_link_next(self.s.s, now & 0xFFFFFFFF, 0, buf, C.byref(kind))
            if kind.value:
                self.l.rc_link_sent(self.s.r, now & 0xFFFFFFFF)
                self.pend.append((now + self.rng.uniform(.01, .06) * HZ, {1: 4, 2: 3, 3: 1, 4: 2}[kind.value], buf.raw[:m]))

    def close(self):
        self.link.log.close()
        return self.path.read_bytes()


def test_phone_outages(lib, tmp_path):
    """Radio away for 5 minutes, then cut again in the middle of catching up, plus a restart: the phone ends up with every stored sample."""
    s = sim(lib, 104, 101.5)
    p = Phone(lib, s, tmp_path / "log.rlog", rate=40)
    for up, sec in ((0, 20), (1, 60), (0, 300), (1, 20), (0, 5), (1, 90)):
        p.connect(bool(up))
        p.run(sec)
    p.connect(False)
    p.run(10)
    made1 = lib.sim_get(s.s, 0)
    assert lib.sim_boot(s.s, 4, s.cfg) == 0
    p.run(10)
    p.connect(True)
    p.run(40)
    data = p.close()
    imp.main(["-o", str(tmp_path / "log.skr"), "--log", str(tmp_path / "log.rlog")])
    st = read_skr(tmp_path / "log.skr").stream("left")
    k = number(raw(st))
    a = st.epoch == 77
    assert list(dict.fromkeys(st.epoch)) == [77, 4] and len(st.segments()) == 2
    assert (np.diff(k[a]) == 1).all() and (np.diff(k[~a]) == 1).all() and k[a][-1] > made1 - 40
    hp = st.host_pairs[st.host_pairs[:, 0] == 77]
    delay = hp[:, 2] - 1e6 - hp[:, 1]
    assert len(hp) > 300 and delay.min() > 0.005 and np.percentile(delay, 90) < 0.6  # stored frames carry no arrival time
    beats = [t for kd, _, t, b in imp.log_in(data) if kd == 3]
    gaps = np.diff(beats)
    gaps = gaps[gaps < 2e9] / 1e9
    assert 0.2 < gaps.mean() < 0.35 and gaps.std() > 0.03


def test_ring_fills_and_drains(lib, tmp_path):
    """Phone away until the flash is full: old frames stay, new ones are counted. After it comes back, space is freed and nothing is unaccounted for."""
    s = sim(lib, 104, 104, sectors=40)
    p = Phone(lib, s, tmp_path / "l.rlog", rate=60)
    p.connect(False)
    p.run(150)
    assert lib.rc_flags(s.r) & 1
    p.connect(True)
    p.run(120)
    assert not lib.rc_flags(s.r) & 1
    src, order, bad = imp.from_log(p.close())
    (path, rep), = imp.convert(src, str(tmp_path / "l.skr"), order)
    st = read_skr(path).streams[0]
    k = number(raw(st))
    assert bad == 0 and rep["missing"] == 0 and rep["lost"] > 300 and rep["lost"] == (np.diff(k) - 1).sum() and k[0] < 200
    assert 40 * 22 * 13 < len(k) < lib.sim_get(s.s, 0)


def test_phone_across_the_index_wrap(lib, tmp_path):
    """Requests and acknowledgements on both sides of frame 2^24."""
    s = sim(lib, 416, 410, sectors=60)
    lib.sim_index(s.s, 2**24 - 1500)
    p = Phone(lib, s, tmp_path / "w.rlog", rate=120)
    for up, sec in ((0, 10), (1, 30), (0, 20), (1, 40)):
        p.connect(bool(up))
        p.run(sec)
    src, order, bad = imp.from_log(p.close())
    (path, rep), = imp.convert(src, str(tmp_path / "w.skr"), order)
    st = read_skr(path).streams[0]
    k = number(raw(st))
    assert rep["gaps"] == rep["lost"] == bad == 0 and (np.diff(k) == 1).all() and st.index[0] == 13 * (2**24 - 1500) and st.index[-1] > 13 * (2**24 + 900)
    assert k[0] < 200 and not lib.rc_flags(s.r) & 1  # 100 s would not have fitted into 41 s of flash without acknowledgements


def test_many_restarts(lib, tmp_path):
    """More recordings in flash than one LIST can hold."""
    s = sim(lib, 104, 104)
    for boot in range(100, 130):
        s.run(6)
        assert lib.sim_boot(s.s, boot, s.cfg) == 0
    p = Phone(lib, s, tmp_path / "m.rlog", rate=60)
    p.connect(True)
    p.run(60)
    src, order, _ = imp.from_log(p.close())
    assert sorted(src["left"]) == [77, *range(100, 130)] and order["left"][:17] == [77, *range(100, 116)]
    assert all(sorted(b.frames)[0] == 0 and len(b.frames) >= 2 for b in src["left"].values())


def test_request_across_holes_and_bad_commands(lib):
    s = sim(lib, 104, 104)
    s.run(10)
    lib.sim_flash(s.s, 0, 0, 1)
    s.run(300)
    lib.sim_flash(s.s, 0, 0, 0)
    s.run(10)
    lib.rc_link_reset(s.r, 0)
    lib.rc_mtu(s.r, 185)
    buf, kind, out = C.create_string_buffer(180), C.c_int(), []

    def drain(now):
        for _ in range(4000):
            m = lib.sim_link_next(s.s, now, 0, buf, C.byref(kind))
            if not kind.value:
                return
            out.append((kind.value, buf.raw[:m]))
            lib.rc_link_sent(s.r, now)

    lib.rc_cmd(s.r, b"\x02" + struct.pack("<I", 77) + bytes(3) + (3000).to_bytes(3, "little"), 11)
    drain(3 * HZ)
    st = [imp.parse_frame(b) for k, b in out if k == 4]
    done = [b for k, b in out if k == 1]
    ix = [f["index"] for f in st]
    assert ix == sorted(set(ix)) and 150 < len(ix) < 170 and max(np.diff(ix)) > 2300 and max(f["lost"] for f in st) == max(np.diff(ix)) - 1
    assert done[0][0] == 0x82 and int.from_bytes(done[0][11:14], "little") == len(ix)
    for c, want in ((b"\x09", b"\xff\x09\x01"), (b"\x02\x01", b"\xff\x02\x02"), (b"\x05\x17\x01", b"\xff\x05\x03"), (b"\x05\xd6\x02", b"\x85")):
        out.clear()
        lib.rc_cmd(s.r, c, len(c))
        drain(3 * HZ)
        assert [b for k, b in out if k == 1] == [want]
    lib.rc_mtu(s.r, 100)
    out.clear()
    lib.rc_cmd(s.r, b"\x02" + bytes(10), 11)
    drain(3 * HZ)
    assert out[-1][1] == b"\xff\x02\x05"


def test_battery_words(lib):
    """Cold or unknown temperature must block charging advice."""
    s = sim(lib)
    lib.rc_power(s.r, 3400, 0)
    s.run(2)  # the fake sensor reads 5.5 C, which can be -9.5 C in truth
    assert lib.rc_flags(s.r) & 12 == 12
    lib.rc_power(s.r, 3550, 0)
    assert lib.rc_flags(s.r) & 4
    lib.rc_power(s.r, 3700, 1)
    assert not lib.rc_flags(s.r) & 4 and lib.rc_flags(s.r) & 32


@checker
def test_threads(tmp_path):
    """Reader, storer and link as real threads under the race detector; the storer sleeps in its flash."""
    exe = str(tmp_path / "thr")
    subprocess.check_call([*CC, "-g", "-fsanitize=thread", "-pthread", "-o", exe, HERE + "/host/threads_test.c", *CORE[:3]])
    out = subprocess.run([exe], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr[-3000:]
