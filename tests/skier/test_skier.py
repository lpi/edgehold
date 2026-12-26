"""Reduced skier. Fast tests run on the compiled sketch ski (`fast`) and on the free-flying body; the slow ones on the real cores."""
from dataclasses import replace

import numpy as np
import pytest

from edgehold.frames import G, X, Z, qaxis, qrot
from edgehold.sim.api import SNOWS, Ski, SoleReaction
from edgehold.motion import linked_turns
from edgehold.sim.skier import BASES, BODY, CASES, GAINS, ahead, plan, simulate, to_motion
from edgehold.sim.skier.body import HINGE, Body, Cmd, cross, params, rot
from edgehold.sim.skier.run import run
from edgehold.sim.skier.shape import LIMITS, shapes, spread, verdicts


class Air:
    """No ski and no snow at all: what is left is the skier's own mechanics."""

    def trial(self, p, q, v, w, a, dw, dt):
        z = np.zeros((6, 6))
        return SoleReaction(np.zeros(3), np.zeros(3), z, z, z, np.zeros(3), dict(cut_J=0.0, pack_J=0.0, glide_J=0.0))

    def commit(self):
        pass


def flying(P, seed=0):
    r = np.random.default_rng(seed)
    p = np.array([[0, 0, 5.0], [0.05, 0.16, 4.1], [-0.05, -0.14, 4.1]])
    q = np.array([qaxis(X, a) for a in (0.1, -0.2, 0.15)])
    return Body([Air(), Air()], P, p, q, r.normal(0, 1, (3, 3)), r.normal(0, 1.0, (3, 3)))


def command():
    return Cmd(n=Z.copy(), fwd=X.copy(), F=500.0, share=0.4, M=np.array([20.0, -10.0, 0.0]), yaw_m=5.0, length=0.92, edge=np.array([0.2, 0.1]), yaw=np.array([0.05, -0.05]), cop=np.array([0.02, 0.05]),
               apart=0.3, ahead=0.05, spin=0.3, rel=np.array([0.05, 0.1, 0.0]), relv=np.zeros(3))


def momentum(b, P):
    """Linear momentum and angular momentum about the world origin."""
    L, H = np.zeros(3), np.zeros(3)
    for i in range(3):
        R = rot(b.q[i])
        m, I = (P.m_trunk, np.diag([P.Ix, P.Iy, P.Iz])) if i == 0 else (P.m_boot, np.diag([P.Ib, 2 * P.Ib, P.Ib]))
        c = np.zeros(3) if i == 0 else R[:, 2] * P.z_boot
        v = b.v[i] + cross(b.w[i], c)
        L += m * v
        H += np.cross(b.p[i] + c, m * v) + R @ I @ R.T @ b.w[i]
    return L, H


def drift(rate, P, T=0.4):
    """How far linear and angular momentum end from what gravity alone gives."""
    b = flying(P)
    M, n = P.m_trunk + 2 * P.m_boot, round(T * rate)
    for _ in range(rate // 100):  # the very first step starts from an acceleration of zero, which is wrong by one step's worth of gravity
        b.step(1 / rate, command())
    L0, H0 = momentum(b, P)
    c0 = (P.m_trunk * b.p[0] + sum(P.m_boot * (b.p[i] + rot(b.q[i])[:, 2] * P.z_boot) for i in (1, 2))) / M
    f = 0.0
    for _ in range(n):
        b.step(1 / rate, command())
        f = max(f, np.abs(b.f).max())
    assert f > 100  # the legs did work hard
    T, g = n / rate, np.array([0, 0, -M * G])
    L, H = momentum(b, P)
    return np.linalg.norm(L - L0 - g * T), np.linalg.norm(H - H0 - np.cross(c0 * T + L0 / M * T**2 / 2, g))


def test_legs_are_internal():
    """In the air without drag the legs may pull and twist as they like: momentum changes only by gravity. What is left shrinks with the square of the step."""
    P = params(CdA=0.0)
    (l1, h1), (l2, h2) = drift(400, P), drift(1600, P)
    assert l1 < 0.01 * 320 and l2 < l1 / 8 and h2 < h1 / 8, (l1, l2, h1, h2)


def test_free_fall_with_loose_legs():
    P = params(CdA=0.0)
    b = flying(P)
    v0 = b.v[0].copy()
    u = command()._replace(F=-1e9, share=0.5, M=np.zeros(3), rel=b.p[0] - (b.p[1] + b.p[2]) / 2)
    b.step(1 / 416, u)
    assert np.all(np.isfinite(b.p)) and b.worst < 1e-3 and abs(b.v[0][2] - v0[2]) < 5


@pytest.mark.parametrize("style", ["carve", "skid", "hold", "wedge"])
def test_mirror(style):
    I, slope, speed = BASES[style]
    from dataclasses import replace
    J = replace(I, first=-I.first, heading=-I.heading)
    a, _, _ = run(I, "fast", speed, slope, 1.5)
    b, _, _ = run(J, "fast", speed, slope, 1.5)
    flip = np.array([1, -1, 1])
    assert np.allclose(a["p"][:, 0], b["p"][:, 0] * flip, atol=1e-3)
    assert np.allclose(a["p"][:, 1], b["p"][:, 2] * flip, atol=1e-3)


def test_motion_is_consistent():
    """Exported accelerations are the solver's own; positions and velocities must agree with them."""
    m = simulate("skid", 0.5, 1, "fast", duration=2.0)
    dt = m.t[1]
    for x, dx in ((m.p, m.v), (m.v, m.a), (m.w, m.dw)):
        num = (x[2:] - x[:-2]) / (2 * dt)
        assert np.median(np.abs(num - dx[1:-1])) < 0.02 * (1 + np.abs(dx).max())
    assert m.meta["mass_kg"] > 80 and m.meta["fall"] is None and m.boot_moment.shape == (len(m.t), 2, 3)
    F = m.snow_force.sum(1)
    acc = np.gradient(np.gradient(m.com, dt, axis=0), dt, axis=0)
    v = np.gradient(m.com, dt, axis=0)
    drag = -0.5 * 1.13 * 0.31 * np.linalg.norm(v, axis=1)[:, None] * v
    ext = F + drag + m.meta["mass_kg"] * np.array([0, 0, -G])
    k = 40  # averages, because contact forces flicker
    s = lambda x: np.stack([np.convolve(x[:, i], np.ones(k) / k, "valid") for i in range(3)], 1)[10:-10]
    assert np.sqrt(np.mean((s(ext) - m.meta["mass_kg"] * s(acc)) ** 2)) < 0.02 * m.meta["mass_kg"] * G  # nothing else pushes from outside


def test_same_seed_same_run():
    a, b = (simulate("skid", 0.5, 4, "fast", duration=0.8) for _ in range(2))
    assert np.array_equal(a.p, b.p)
    assert not np.array_equal(a.p, simulate("skid", 0.5, 5, "fast", duration=0.8).p)


def test_a_fault_changes_one_thing():
    from dataclasses import asdict
    for case in CASES:
        intent, slope, speed, fault, notes = plan(case, 0.7)
        if fault:
            base = BASES[notes["base"]]
            diff = {k for k, v in asdict(intent).items() if v != asdict(base[0])[k]} - {"late_side"}
            assert len(diff) == 1 and (slope, speed) == base[1:], (case, diff)


def test_boot_mass_and_rough_steps():
    """Coupled solve: light and heavy boots, both at 416 steps/s, all stages solved."""
    I, slope, speed = BASES["skid"]
    for m in (0.5, 3.0):
        o, c, b = run(I, "fast", speed, slope, 1.2, P=params(m_boot=m))
        assert o["fall"] is None and b.worst < 1e-3 and b.fails == 0, m


# ---- shape of the turn ----
def test_shape_of_a_drawn_turn():
    """The measure itself: a drawn turn with a cosine edge is known in closed form, and it is not good enough to pass."""
    m = linked_turns(20.0)
    k = spread(shapes(m))
    assert abs(k["peak_at"]["p50"] - 0.5) < 0.03 and abs(k["held"]["p50"] - 2 / np.pi * np.arccos(0.8)) < 0.02 and abs(k["switch_share"]["p50"] - 1 / 3) < 0.02
    assert abs(k["boot_lag_s"]["p50"]) < 0.002
    v = verdicts(shapes(m))
    assert not v["held"][1] and not v["switch_share"][1]


def test_boot_lag_has_the_right_sign():
    m = linked_turns(20.0)
    late = 10  # samples: the left boot does everything later
    m.q[late:, 0] = m.q[:-late, 0].copy()
    r = shapes(m)
    want = late * m.t[1]
    assert all(abs(k["boot_lag_s"] - (want if k["dir"] == "left" else -want)) < 0.004 for k in r) and len(r) > 4  # in a left turn the left boot is the inside one


def test_lean_starts_before_the_push_changes_side():
    """The plan solves the broom equation, and it leans out of a turn while the push of that turn still lasts."""
    f, g = ahead.curve(np.radians(-10), -1, 1.0, 1.0, 0.7, 9.0, np.radians(45), 0.38, np.radians(45), 1.36, 9.7, 0.0, 14.25, 0.05, 0.87)
    phi = ahead.lean(-0.7, f, g, 9.7, 0.92, 0.8 * np.arctan((f - g) / 9.7))
    h = ahead.STEP
    left = 0.92 * (phi[2:] - 2 * phi[1:-1] + phi[:-2]) / h**2 - 9.7 * np.sin(phi[1:-1]) + (f - g)[1:-1] * np.cos(phi[1:-1])
    assert np.abs(left).max() < 1e-3
    over = np.flatnonzero(f > 0)[0]
    start = np.flatnonzero(np.abs(f[1:]) < np.abs(f[:-1]) - 0.05)[0]  # the push begins to drop
    assert phi[start] > phi[0] + 0.03 and abs(phi[over]) < 0.25


@pytest.mark.parametrize("style,slope,speed", [("carve", 8.0, 8.0), ("steep", 12.0, 11.0), ("skid", 12.0, 11.0)])
def test_turns_have_the_shape_of_real_ones(style, slope, speed):
    """On the sketch ski, at conditions used for tuning. The old skier misses peak, turn time and load share here (docs/streams/b2-skier-sim.md)."""
    o, c, b = run(replace(BASES[style][0], noise=0.05), "fast", speed, slope, 16.0, dt=1 / 208, seed=1, rough=0.35)
    assert o["fall"] is None and np.degrees(np.abs(o["log"]["yawerr"])).max() < 100
    v = verdicts(shapes(to_motion(o, c, Ski(), dict(kind="simulated", params=dict(body=BODY)))), style if style == "carve" else "skid")
    for k in ("peak_at", "turn_s"):
        lo, hi = LIMITS[k]
        assert lo - 0.05 <= v[k][0] <= hi + 0.05, (k, v[k])
    assert v["outside_share"][0] > 0.55 and v["held"][0] > 0.40


def test_rides_out_a_slide_of_the_tails():
    """For 0.3 s the rear third of both skis has a fifth less grip in the second half of a turn. Without its recovery (ride_out = 0) the skier ends on the snow, with it it skis on."""
    I, slope, _ = BASES["steep"]
    end = [run(I, "fast", 9.0, slope, 8.0, dt=1 / 208, patch=(4.8, 0.3, 0.8), gains=dict(ride_out=x))[0]["fall"] for x in (0.0, GAINS["ride_out"])]
    assert end[0] is not None and end[1] is None


# ---- on the real cores ----
def energy_book(o, P, ski=Ski()):
    """Energy of skier and skis against work of legs, air and snow, J, from step to step."""
    dt, T = o["dt"], len(o["t"])
    E, legs, air = np.zeros(T), np.zeros(T), np.zeros(T)
    for i in range(T):
        for b in range(3):
            R, v, w = rot(o["q"][i, b]), o["v"][i, b], o["w"][i, b]
            m, I, c = (P.m_trunk, np.diag([P.Ix, P.Iy, P.Iz]), 0.0) if b == 0 else (P.m_boot, np.diag([P.Ib, 2 * P.Ib, P.Ib]), P.z_boot)
            r = R[:, 2] * c
            vc = v + cross(w, r)
            E[i] += 0.5 * m * vc @ vc + 0.5 * w @ R @ I @ R.T @ w + m * G * (o["p"][i, b] + r)[2]
            if b:
                E[i] += o["stored"][i, b - 1] + ski.mass * G * (o["p"][i, b] + R[:, 0] * (ski.tip + ski.tail) / 2)[2]
                z = R[:, 2] * HINGE
                f, mo = o["legf"][i, b - 1], o["legm"][i, b - 1]
                h, vh = o["p"][i, b] + z, v + cross(w, z)
                legs[i] += f @ o["v"][i, 0] + (cross(h - o["p"][i, 0], f) - mo) @ o["w"][i, 0] - f @ vh + mo @ w
        v = o["v"][i, 0]
        air[i] = 0.5 * 1.13 * P.CdA * np.linalg.norm(v) ** 3
    mid = lambda x: np.r_[0, np.cumsum((x[1:] + x[:-1]) / 2 * dt)]
    lost = np.cumsum(o["loss"].sum((1, 2)) * dt)
    return E - E[0], mid(legs), mid(air), lost - lost[0]


@pytest.mark.slow
@pytest.mark.parametrize("style", ["wedge", "skid"])
def test_energy_book_core_a(style):
    """What the skier and skis gain is what the legs do minus what air and snow take."""
    I, slope, speed = BASES[style]
    P = params()
    o, c, b = run(I, "a", speed, slope, 2.0, P=P)
    assert o["fall"] is None and b.fails == 0
    s = round(0.6 / o["dt"])  # after the skis have sunk in
    cut = {k: (v[s:] if isinstance(v, np.ndarray) and len(v) == len(o["t"]) else v) for k, v in o.items()}
    dE, legs, air, snow = energy_book(cut, P)
    assert snow[-1] > 50
    assert abs(dE[-1] - (legs[-1] - air[-1] - snow[-1])) < 0.03 * (snow[-1] + abs(legs[-1]) + air[-1])


@pytest.mark.slow
def test_halving_the_step_core_a():
    I, slope, speed = BASES["wedge"]
    a, _, _ = run(I, "a", speed, slope, 1.0, dt=1 / 416)
    b, _, _ = run(I, "a", speed, slope, 1.0, dt=1 / 832)
    # the controller also acts twice as often, so this is the skier as a whole, not the integrator alone (that one is tested in the air, second order)
    assert np.linalg.norm(a["p"][-1, 0] - b["p"][-1, 0]) < 0.01 * a["p"][-1, 0, 0] and np.linalg.norm(a["v"][-1, 0] - b["v"][-1, 0]) < 0.02 * speed


@pytest.mark.slow
def test_boot_mass_core_a():
    """SPEC 4.5: the coupled solve must stand boots of 0.5 to 3 kg at 416 steps/s."""
    I, slope, speed = BASES["wedge"]
    for m in (0.5, 1.5, 3.0):
        o, c, b = run(I, "a", speed, slope, 0.6, P=params(m_boot=m))
        assert o["fall"] is None and b.fails == 0 and b.worst < 0.05, m


@pytest.mark.slow
def test_core_b_wiring():
    I, slope, speed = BASES["wedge"]
    n = {}
    for core in "ab":
        # Core B costs hundreds of CPU seconds per simulated second under the skier, so only a landing is compared. At 416 steps/s the cores end 8 mm apart, because core A has not
        # converged there (trunk at 874.6 mm, at 1664 steps/s 865.1; core B 866.7 and 864.7). That is what board #551 saw. At 1664 they are 2 mm apart.
        o, c, b = run(I, core, speed, slope, 0.1, dt=1 / 1664)
        assert o["fall"] is None and b.fails == 0
        n[core] = o["p"][-1]
    assert np.allclose(n["a"], n["b"], atol=5e-3)


def test_wedge_turns_away_from_the_loaded_ski():
    from dataclasses import replace
    I, slope, speed = BASES["wedge"]
    turned = []
    for bias in (0.1, -0.1):
        o, _, _ = run(replace(I, load_bias=bias), "fast", speed, slope, 3.0)
        assert o["fall"] is None and np.linalg.norm(o["v"][-1, 0]) < speed  # and it brakes
        turned.append(o["log"]["chi"][-1])
    assert turned[0] < -0.1 and turned[1] > 0.1  # more load on the left ski: to the right
