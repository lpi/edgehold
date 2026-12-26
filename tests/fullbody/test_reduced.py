import numpy as np
import pytest

from edgehold.frames import G, X, Y, Z, qaxis, qmul, qrot
from edgehold.motion import Motion
from edgehold.sim.api import SNOWS, Ski, Terrain, make_core
from edgehold.sim.fullbody import body, edgelaw, reduced, study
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
    par = np.r_[par, np.zeros(len(body.P) - len(par))]
    par[body.P["cap"]] = 9.0
    q = np.tile([1.0, 0, 0, 0], (3, 1))
    cmd = np.zeros((3, 14))
    for i, y in enumerate((-0.15, 0.15)):
        cmd[i, 0], cmd[i, 3:6] = 0.5, [0, y, 0.85]
    cmd[2, 7:10] = 0.15, 0.15, 1.0
    x = np.zeros(18)
    x[:3], x[6:9], x[12:15] = [0, 0, 10.99], [0, 0.15, 10.0], [0, -0.15, 10.0]
    return T, par, q, cmd, x


@pytest.mark.parametrize("upper", [0.0, 0.9])
def test_free_fall_keeps_momentum(upper):
    """Ten metres above the snow, limbs moving: the mass centre falls with g and the angular momentum about it stays. With an upper body that turns on the spine too."""
    T, par, q, cmd, x = _parts()
    if upper:
        for k, z in dict(Iup=upper, Tspine=70, sspine=40, kup=12, cup=5, rup=0.8, stop=0.7, kstop=500).items():
            par[body.P[k]] = z
        cmd[2, 3] = 0.6  # the skier wants to turn the hips to the left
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
        zT = qrot(q[0], Z)
        H = H + upper * (st.up[1] - zT @ v[3:6]) * zT  # par holds the trunk's whole inertia; the upper body turns at its own rate
        return com, vc, H + sum(cores[0].I * v[9 + 6 * i:12 + 6 * i] for i in range(2))

    dt, big = 1 / 416, 0.0
    for k in range(200):
        x, v, a, q, _, _ = st.step(x, v, a, q, cmd, dt, first=k == 0)
        big = max(big, np.abs(v[9:12]).max())
        com, vc, H = book(x, v, q)
        assert np.allclose(vc, [0, 0, -G * (k + 1) * dt], atol=1e-5)
        assert np.abs(H).max() < 0.02
    assert big > 0.3  # the legs did move
    if upper:
        assert abs(st.up[0]) > 0.2  # hips one way, upper body the other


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


@pytest.mark.parametrize("change", [{}, reduced.ROUND1])
def test_no_hidden_force_while_skiing(change):
    T = still(1.0, slope=0.2, speed=8.0)
    R, rep = reduced.simulate(T, "own", reduced.Params(**change))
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
    """Boots drawn by hand, not a real skier: the body turns, and may then fall (its gains were found on real boots). Whatever it does, nothing pushes from outside."""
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


def test_upper_body_and_hips_stay_in_range_while_the_hips_are_told_to_turn():
    """The hips are told to swing 20 deg to and fro on a straight glide. The upper body has to give way, and neither it nor the hips pass their range by much."""
    T = still(4.0, slope=0.2, speed=8.0)
    yaw = 0.35 * np.sin(2 * np.pi * T.t / 2.0)
    T.q_trunk = qaxis(Z, yaw)
    T.derive()
    p = reduced.Params()
    R, rep = reduced.simulate(T, "own", p)
    assert rep["finished"], rep["why"]
    k = slice(400, None)
    assert np.ptp(R["upper"][k, 0]) > 0.1
    assert np.abs(R["upper"][k, 0]).max() < p.upper_range + 0.15
    assert np.abs(study.follow(T, R)["hip"][k]).max() < np.degrees(p.hip_range) + 10


def test_round_1_is_kept_for_comparison():
    p = reduced.Params(**reduced.ROUND1)
    assert p.upper == 0 and p.hip_range == 0 and p.kh == 24000 and p.slack_twist == 24
    assert {k: getattr(reduced.Params(), k) for k in reduced.ROUND1} != reduced.ROUND1


def test_first_cause_of_a_fall():
    """The trunk turns away first, then the body leans too far in: the trunk is the cause, whatever comes later."""
    N = 1200
    t = np.arange(1, N + 1) / 416
    late = lambda a, b: np.clip((np.arange(N) - a) / b, 0, 1)
    q = np.zeros((N, 3, 4))
    q[..., 0] = 1
    x = np.zeros((N, 18))
    x[:, 1], x[:, 2] = 0.5, 0.8  # body to the left of the feet
    d = dict(R=dict(t=t, q=q, x=x, ctl=np.zeros((N, 2, 3)), joint=np.full((N, 2, 10), 300.0), pack=np.zeros((N, 2))),
             follow=dict(share=np.full((N, 2), 0.5), hip=90 * late(500, 100), edge=np.zeros((N, 2)), heading=np.zeros((N, 2)), tilt=np.zeros(N)), mass=75.0)
    d["R"]["ctl"][:, :, 2] = 0.4 * late(900, 100)[:, None]
    first, before, order, _ = study.causes(d)
    assert first == "trunk" and [k for k, _ in order] == ["trunk", "inside"]
    d["follow"]["hip"] = np.zeros(N)
    assert study.causes(d)[0] == "inside"
    d["R"]["ctl"][:, :, 2] *= -1
    assert study.causes(d)[0] == "outside"


def test_inputs_say_that_the_track_reaches_the_skier():
    from edgehold.sim.fullbody import inputs
    assert "nothing after it" not in inputs.__doc__ and "fits the suit's clock" in " ".join(inputs.__doc__.split())


@pytest.mark.data
@pytest.mark.parametrize("run,piece", [("A3", 1), ("B2", 0)])
def test_trunk_stays_with_the_suit_as_far_as_hips_allow(run, piece):
    """Two pieces on which the trunk of round 1 turned more than 60 deg against the boots. Simple edge law, skiers A and B."""
    w = reduced.cut(run)[piece]
    m, rep = reduced.track(run, window=w)
    assert rep["seconds"] > 5  # it may still fall: small changes decide that, so a test cannot ask for a whole piece
    assert rep["misfit"]["trunk_twist"] < 20
    old, was = reduced.track(run, params=reduced.Params(**reduced.ROUND1), window=w)
    assert was["misfit"]["trunk_twist95"] > 50 and was["misfit"]["trunk_twist"] > 1.3 * rep["misfit"]["trunk_twist"]


@pytest.mark.data
def test_pieces_of_a_real_run_carry_what_the_rung_needs(tmp_path):
    from edgehold.validate.rungs import r4b_skiing as rung
    m, rep = reduced.track("B1", window=reduced.cut("B1")[1])
    assert rep["seconds"] > 5
    m.save(tmp_path / "piece.motion.npz")
    assert Motion.load(tmp_path / "piece.motion.npz").meta["finished"] is rep["finished"]
    c = rung.compare([rung.score("B1", [m])])["B"]
    assert c["sim"]["turns"] >= 2 and c["sim"]["gap"] < 0.05 and c["sim"]["helper"] < 0.001


def test_the_plans_filter_is_the_filter_of_the_data():
    from edgehold.data.gs import lowpass
    from edgehold.sim.fullbody import plan
    x = np.random.default_rng(1).normal(size=(500, 2)).cumsum(0)
    for part in (x, x[:100]):
        assert np.allclose(plan._low(part, *plan._sos(3.5), 240), lowpass(part, 3.5), atol=1e-9)
