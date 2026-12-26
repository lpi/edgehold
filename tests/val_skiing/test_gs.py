"""Loader of the giant slalom set. The physics of the loader is tested on a made-up run; the real files are tested under the mark `data`."""
import numpy as np
import pytest

from edgehold.data import gs
from edgehold.frames import G, X, Y, Z, qaxis, qconj, qmul, qrot
from edgehold.validate.api import LockedError

FS = gs.FS


def fake(lag=30, suit_yaw=np.radians(9), mount=(np.radians(8), np.radians(-5), np.radians(6)), T=16 * 240):
    """A skier on a 16 deg slope whose suit is late, turned about the vertical and crooked on the left foot. Returns raw tables as _raw gives them, and the truth."""
    t = np.arange(T) / FS
    ramp = np.clip(t / 2, 0, 1)
    k, sl = 2 * np.pi / 3.6, np.radians(16)
    psi, dpsi = np.radians(32) * np.sin(k * t), np.radians(32) * k * np.cos(k * t)
    qs = qaxis(Y, sl)
    rot = lambda x: qrot(np.broadcast_to(qs, (T, 4)), x)
    v = rot(11 * ramp[:, None] * np.stack([np.cos(psi), np.sin(psi), 0 * t], -1))
    maj = np.cumsum(v, 0) / FS
    n = rot(np.broadcast_to(Z, (T, 3)))
    acc = np.gradient(v, 1 / FS, axis=0) + G * Z
    up = gs.unit(gs.lowpass(acc, 2.5))
    com, head = maj + 0.75 * up, maj + 1.45 * up
    side = np.arctan2((up * np.cross(n, gs.unit(v + 1e-9 * X))).sum(1), (up * n).sum(1))
    qk = qmul(np.broadcast_to(qs, (T, 4)), qmul(qaxis(Z, psi + np.radians(8) * np.sign(dpsi) * np.minimum(1, abs(dpsi))), qaxis(X, -side)))
    lat = qrot(qk, np.broadcast_to(0.2 * Y, (T, 3)))
    late = lambda x: gs._shift(x, -lag)
    w = lambda x: qrot(np.broadcast_to(qaxis(Z, -suit_yaw), (T, 4)), late(x))
    arm = w(head - maj)
    ant = head + 0.0
    maj_f = ant - arm
    ident = np.broadcast_to([1.0, 0, 0, 0], (T, 4))
    qf = qmul(np.broadcast_to(qaxis(Z, -suit_yaw), (T, 4)), late(qk))
    crooked = qmul(qf, np.broadcast_to(qconj(gs._mount(mount)), (T, 4)))
    pos = {"Head": maj_f + arm, "LeftFoot": maj_f + w(lat), "RightFoot": maj_f - w(lat)}
    raw = dict(n=T, maj=maj_f, com=maj_f + w(com - maj), pos=pos, att={"Head": ident, "LeftFoot": crooked, "RightFoot": qf, "LeftLowerLeg": qf, "RightLowerLeg": qf})
    return raw, dict(maj=maj, com=com, q=qk, n=n, lag=lag, yaw=suit_yaw)


@pytest.fixture
def planted(monkeypatch):
    raw, truth = fake()
    monkeypatch.setattr(gs, "_raw", lambda run: raw)
    monkeypatch.setattr(gs, "ANTENNA", np.zeros(3))
    for f in (gs.alignment, gs._world):
        f.cache_clear()
    yield truth
    for f in (gs.alignment, gs._world):
        f.cache_clear()


def test_planted_time_shift_yaw_and_mount_are_found(planted):
    lag, yaw = gs.alignment("A1")
    assert abs(lag - planted["lag"]) < 5  # 20 ms
    assert abs(np.degrees(yaw - planted["yaw"])) < 1.5
    m = gs.build("A1")
    a, b = m.meta["skiing"]
    s = (m.t > a + 1) & (m.t < b - 1)
    i = np.flatnonzero(s) + round(m.meta["file_time_of_t0"] * FS)
    for boot in (0, 1):  # crooked and straight foot both come out as the ski
        err = 2 * np.arccos(np.clip(abs((qmul(np.broadcast_to(qaxis(Z, np.radians(m.meta["course_yaw_deg"])), (len(i), 4)), planted["q"][i]) * m.q[s, boot]).sum(1)), 0, 1))
        assert np.degrees(np.median(err)) < 3


def test_uncorrected_file_is_visibly_wrong(planted):
    good, bad = gs.build("A1"), gs.build("A1", lag=0.0, yaw=0.0, mount=False)
    assert np.degrees(np.abs(np.median(good.attack - bad.attack))) > 3
    assert np.linalg.norm(good.com - bad.com, axis=1).max() > 0.05


def test_derivatives_belong_together(planted):
    m = gs.build("A1")
    h = m.t[1] - m.t[0]
    c = slice(10, -10)
    assert np.abs((m.p[2:] - m.p[:-2]) / (2 * h) - m.v[1:-1])[c].max() < 1e-2
    assert np.abs((m.v[2:] - m.v[:-2]) / (2 * h) - m.a[1:-1])[c].max() < 0.15
    assert np.abs((m.w[2:] - m.w[:-2]) / (2 * h) - m.dw[1:-1])[c].max() < 0.5
    dq = 2 * qmul((m.q[2:] - m.q[:-2]) / (2 * h), qconj(m.q[1:-1]))[..., 1:]
    assert np.abs(dq - m.w[1:-1])[c].max() < 1e-2


def test_locked_skiers_stay_closed(monkeypatch):
    monkeypatch.setattr(gs, "_SEEN", set())
    gs.alignment.cache_clear(), gs._raw.cache_clear()
    for f in (gs.load_run, gs.build, gs.pose, gs.alignment):
        for r in gs.LOCKED:
            with pytest.raises(LockedError):
                f(r)
    with pytest.raises(ValueError):
        gs.load_run("F1")


@pytest.mark.data
def test_seen_runs_open_on_purpose_and_say_so(monkeypatch):
    monkeypatch.setattr(gs, "_SEEN", set())
    assert gs.load_run("E1", seen=True).meta["seen_data"] is True
    assert len(gs.pose("E1")["names"]) == 23  # once opened, the rest of the loader follows
    with pytest.raises(LockedError):
        gs.load_run("E2")
    assert "seen_data" not in gs.load_run("A1").meta


@pytest.mark.data
@pytest.mark.parametrize("run", gs.DEV)
def test_real_runs(run):
    m = gs.build(run)
    a, b = m.meta["skiing"]
    s = (m.t >= a) & (m.t <= b)
    pitch = np.degrees(np.arcsin((qrot(m.q, np.broadcast_to(X, m.p.shape)) * m.n).sum(-1)))[s]
    assert pitch.std(0).max() < 3  # the sole's long axis stays in the snow; without the yaw step it swings by 5 to 9 deg
    raw = gs.build(run, lag=0.0, yaw=0.0, mount=False)
    rp = np.degrees(np.arcsin((qrot(raw.q, np.broadcast_to(X, raw.p.shape)) * raw.n).sum(-1)))[(raw.t >= raw.meta["skiing"][0]) & (raw.t <= raw.meta["skiing"][1])]
    assert rp.std(0).max() > pitch.std(0).max()
    assert 13 <= len(m.turns) <= 18 and all(x["dir"] != y["dir"] for x, y in zip(m.turns, m.turns[1:]))
    q = np.degrees(m.edge)[s]
    assert (np.percentile(q, 98, 0) > 40).all() and (np.percentile(q, 2, 0) < -40).all()  # with the pose left 90 deg off, this fails


@pytest.mark.data
def test_pose_and_terrain_agree_with_motion():
    m, p = gs.build("B1"), gs.pose("B1")
    i = p["names"].index("LeftFoot")
    assert len(p["t"]) == len(m.t) and np.abs(p["pos"][:, i] - m.p[:, 0]).max() < 1e-6
    t = m.turns
    ter, o = gs.terrain(m, t[3]["t0"], t[8]["t0"])
    s = (m.t > t[3]["t0"]) & (m.t < t[8]["t0"])
    from edgehold.frames import qconj as qc
    x = qrot(np.broadcast_to(qc(ter.q_ws), (s.sum(), 4)), m.p[s].mean(1) - o)
    gap = x[:, 2] - ter.bump(x[:, 0], x[:, 1])
    assert abs(gap.mean() - 0.14) < 0.03 and gap.std() < 0.10  # height noise of the track and the unknown cross-fall stay in


@pytest.mark.data
@pytest.mark.slow
def test_files_are_the_published_ones():
    assert all(gs.check_files().values())
