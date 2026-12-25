import numpy as np
import pytest

from edgehold.frames import G, X, Y, Z, qaxis, qmul, qrot
from edgehold.motion import Motion
from edgehold.sim.api import SNOWS, Ski, Terrain, make_core
from edgehold.sim.fullbody import body, edgelaw, reduced
from edgehold.sim.fullbody.inputs import Targets


def still(seconds=1.5, slope=0.0, speed=0.0, height=0.85):
    """A pose that never changes: feet 0.3 m apart, body above them."""
    n = int(seconds * 240) + 3
    one = lambda x: np.broadcast_to(np.asarray(x, float), (n,) + np.shape(x)).copy()
    ter = Terrain(slope=slope)
    return Targets("test", 75.0, 1.8, np.arange(n) / 240, one([0.0, 0.0]), one([0.03, -0.03]), one([[0, -0.15, height], [0, 0.15, height]]), one([1.0, 0, 0, 0]), one([0.15, 0.15]), one(0.0),
                   ter, np.zeros(3), np.zeros(3), speed * qrot(ter.q_ws, X), dict(t0=0.0, t1=seconds, run="test"))


@pytest.mark.parametrize("core", ["own", "a"])
def test_standing_still(core):
    R, rep = reduced.simulate(still(), core)
    assert rep["finished"], rep["why"]
    s = R["t"] > 0.8
    assert abs(R["snow"][s, :, 2].sum(1).mean() / (75 * G) - 1) < 0.01
    assert np.abs(R["v"][s, :3]).max() < 0.05
    assert np.ptp(R["com"][s], 0).max() < 0.03


@pytest.mark.parametrize("core", ["own", "a"])
def test_straight_glide_loses_friction_and_air_only(core):
    T = still(3.0, slope=0.2, speed=8.0)
    p = reduced.Params()
    R, rep = reduced.simulate(T, core, p)
    assert rep["finished"], rep["why"]
    v = np.linalg.norm(R["v"][:, :3], axis=1)
    i, j = 400, len(v) - 1
    gain = (v[j] - v[i]) / (R["t"][j] - R["t"][i])
    air = 0.5 * p.rho_air * p.CdA / 75 * np.mean(v[i:j] ** 2)
    want = G * (np.sin(0.2) - SNOWS["race"].mu * np.cos(0.2)) - air
    assert abs(gain - want) < 0.03 * G


def _parts():
    T = still()
    par = np.array([60.0, 9, 8, 1.3, 4, .02, .03, .03, 2e4, 2e3, 260, .4, 1, 6e3, 300, 4e3, 300, 300, 6e3, 60, 6e3, 100, 190, 300, 60, 12, 0.0, 600, 0.25, 150, 20, 100, 80, 15, 25, 1600, 30])
    assert len(par) == len(body.P)
    q = np.tile([1.0, 0, 0, 0], (3, 1))
    cmd = np.zeros((3, 13))
    for i, y in enumerate((-0.15, 0.15)):
        cmd[i, 0], cmd[i, 3:6] = 0.5, [0, y, 0.85]
    cmd[2, 7:10] = 0.15, 0.15, 1.0
    x = np.zeros(18)
    x[:3], x[6:9], x[12:15] = [0, 0, 10.99], [0, 0.15, 10.0], [0, -0.15, 10.0]
    return T, par, q, cmd, x


def test_free_fall_keeps_momentum():
    """Ten metres above the snow, limbs moving: the mass centre falls with g and the angular momentum about it stays."""
    T, par, q, cmd, x = _parts()
    cores = [edgelaw.make(Ski(), SNOWS["race"], T.terrain) for _ in range(2)]
    st = body.Stepper(cores, np.eye(3), par, tol=1e-9)
    cmd[0, 3:6] += [0.1, 0.02, -0.05]
    cmd[2, 0] = 200.0
    v, a = np.zeros(18), np.zeros(18)
    foot, ski = par[4], cores[0].m
    m = np.array([par[0], foot, ski, foot, ski])

    def book(x, v, q):
        p, u, L = [x[:3]], [v[:3]], [np.zeros(3)]
        for i in range(2):
            o = 6 + 6 * i
            c = 0.10 * qrot(q[1 + i], Z)
            p += [x[o:o + 3] + c, x[o:o + 3]]
            u += [v[o:o + 3] + np.cross(v[o + 3:o + 6], c), v[o:o + 3]]
        p, u = np.array(p), np.array(u)
        com, vc = m @ p / m.sum(), m @ u / m.sum()
        H = sum(mi * np.cross(pi - com, ui - vc) for mi, pi, ui in zip(m, p, u))
        for k, I in ((0, par[1:4]), (1, par[5:8]), (2, par[5:8])):
            M = np.stack([qrot(q[k], e) for e in np.eye(3)], -1)
            H = H + M @ (I * (M.T @ v[6 * k + 3:6 * k + 6]))
        return com, vc, H + sum(cores[0].I * v[9 + 6 * i:12 + 6 * i] for i in range(2))

    dt, big = 1 / 416, 0.0
    for k in range(200):
        x, v, a, q, _, _ = st.step(x, v, a, q, cmd, dt, first=k == 0)
        big = max(big, np.abs(v[9:12]).max())
        com, vc, H = book(x, v, q)
        assert np.allclose(vc, [0, 0, -G * (k + 1) * dt], atol=1e-5)
        assert np.abs(H).max() < 0.02
    assert big > 0.3  # the legs did move


def test_joints_stay_inside_their_limits_and_push_both_ways():
    T, par, q, cmd, x = _parts()
    Rs = np.tile(np.eye(3), (3, 1, 1))
    rng = np.random.default_rng(0)
    for _ in range(50):
        c, y = cmd.copy(), x + rng.normal(0, 0.05, 18)
        c[:2, 3:6] += rng.normal(0, 0.5, (2, 3))
        c[:2, 9:11] += rng.normal(0, 1, (2, 2))
        c[2, 0] = 5000
        F, tau, d = body.legs(y, rng.normal(0, 1, 18), Rs, np.eye(3), c, par)
        assert np.abs(d[:, 0]).max() <= par[body.P["Tankle"]] + 1e-9 and np.abs(d[:, 6]).max() <= par[body.P["Tankle"]] + 1e-9
        assert np.abs(d[:, 1]).max() <= par[body.P["Thip"]] + 1e-9
        assert d[:, 5].max() <= par[body.P["Fmax_knee"]] + 1e-9
        r, _ = body.residual(y, np.zeros(18), np.zeros(18), q, np.eye(3), c, par)
        weight = np.array([0, 0, (par[0] + 2 * par[4]) * G])
        assert np.allclose(r[:3] + r[6:9] + r[12:15], weight, atol=1e-6)  # legs add nothing to the whole


def test_no_hidden_force_while_skiing():
    T = still(1.0, slope=0.2, speed=8.0)
    R, rep = reduced.simulate(T, "own")
    assert reduced.helper_power(R, rep, reduced.Params())[20:].max() < 0.5  # W, out of about 6000 W of load times speed


def weave(seconds=8.0, slope=0.27):
    """Made-up boots of a skier linking turns: heading and edge swing, the body starts upright."""
    T = still(seconds, slope=slope, speed=11.0)
    k = 2 * np.pi / 3.6
    s = np.minimum(1, T.t / 2)
    head = np.radians(23) * np.cos(k * T.t)
    edge = np.radians(35) * np.sin(k * T.t) * s
    T.heading[:], T.edge[:] = head[:, None], edge[:, None]
    for i, y in enumerate((-0.15, 0.15)):  # stance stays square to the skis, hips turn with them and roll with half the edge
        T.d[:, i, 0], T.d[:, i, 1] = -np.sin(head) * y, np.cos(head) * y
    T.q_trunk = qmul(qaxis(Z, head), qaxis(X, edge / 2))
    T.d[..., 2] = 0.9 * np.cos(edge)[:, None]  # legs keep their length while the body leans
    T.lift[:] = np.gradient(np.gradient(T.d[:, 0, 2], T.t), T.t)
    T.v0 = 11.0 * qrot(T.terrain.q_ws, np.array([np.cos(head[0]), np.sin(head[0]), 0]))
    T.derive()
    return T


def test_plan_settles_and_mirrors():
    from edgehold.sim.fullbody import plan
    T = weave()
    a = plan.make(T.t, T.heading, T.edge, T.d, T.lift, T.v0[:2] * [1 / np.cos(0.27), 1], 0.27, 0.002)
    assert a["residual"] < 0.005
    lean = np.degrees(np.arctan2(np.abs((a["share"][:, None, None] * 0 + a["d"]).mean(1)[:, 1]), a["d"][:, 0, 2]))
    assert 25 < np.percentile(lean, 95) < 50
    v = T.v0[:2] * [1 / np.cos(0.27), 1]
    b = plan.make(T.t, -T.heading[:, ::-1], -T.edge[:, ::-1], T.d[:, ::-1] * [1, -1, 1], T.lift, v * [1, -1], 0.27, 0.002)
    assert np.allclose(a["v"], b["v"] * [1, -1], atol=1e-6)


def test_turning_body_books_close():
    """Boots drawn by hand, not a real skier: the body turns, then falls after 2 to 3 s (its gains were found on real boots). Whatever it does, nothing pushes from outside."""
    from edgehold.sim.fullbody import plan
    T = weave(5.0)
    p = reduced.Params()
    R, rep = reduced.simulate(T, "own", p, skier=plan.Skier(T, p))
    assert rep["seconds"] > 2
    m = reduced.to_motion(R, rep, T, p, "own")
    course = np.degrees(np.arctan2(R["v"][:, 1], R["v"][:, 0]))
    assert course[0] - course[800] > 15  # it did turn
    k = slice(20, 830)
    assert max(m.meta["helper_W"][k]) < 50 and np.mean(m.meta["helper_W"][k]) < 1


@pytest.mark.data
def test_pieces_of_a_real_run_carry_what_the_rung_needs(tmp_path):
    from edgehold.validate.rungs import r4b_skiing as rung
    m, rep = reduced.track("B1", window=reduced.cut("B1")[1])
    assert rep["finished"], rep["why"]
    m.save(tmp_path / "piece.motion.npz")
    assert Motion.load(tmp_path / "piece.motion.npz").meta["finished"] is True
    c = rung.compare([rung.score("B1", [m])])["B"]
    assert c["sim"]["turns"] >= 4 and c["sim"]["gap"] < 0.05 and c["sim"]["helper"] < 0.001
