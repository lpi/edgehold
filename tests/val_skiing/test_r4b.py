"""The scorer of rung 4b on made-up runs whose losses are known, and its verdicts on broken ones."""
import numpy as np
import pytest

from edgehold.data import gs
from edgehold.frames import G, Y, Z, qaxis, qrot
from edgehold.motion import Motion, linked_turns
from edgehold.validate import api
from edgehold.validate.rungs import r4b_skiing as R

FS = 240.0
KG = 75.0


def slider(friction, seconds=26.0, slope=np.radians(16), v0=11.0, cda=R.CDA, fs=FS, side=6.0, period=3.8, helper=0.0):
    """Point mass on a drawn slalom line with friction(share of the turn) x |a - g|, plus air, in steps of 1/1000 s. The body rides 0.8 m above the feet."""
    k = 2 * np.pi / (period * v0)
    qs = qaxis(Y, slope)
    line = lambda x: np.stack([x, side / 2 * np.sin(k * x), 0 * x], -1)
    h, X_, V = 1e-3, [0.0], [v0]
    dl = lambda x: np.sqrt(1 + (side / 2 * k * np.cos(k * x)) ** 2)
    n = int(seconds / h)
    fr = []
    acc = 0.0
    for i in range(n):
        x, v = X_[-1], V[-1]
        kap = -side / 2 * k * k * np.sin(k * x) / dl(x) ** 3
        tz = -np.sin(slope) / dl(x)  # climb per metre of path
        ty = side / 2 * k * np.cos(k * x) / dl(x)
        # a - g in the snow frame: along the path, across it, along the normal
        along = acc + G * tz
        across = v * v * kap + G * np.sin(slope) * ty
        F = np.sqrt(along ** 2 + across ** 2 + (G * np.cos(slope)) ** 2)
        mu = friction((k * x / np.pi) % 1.0)
        fr.append(mu)
        acc = -G * tz - mu * F - 0.5 * R.RHO * cda / KG * v * v + helper * F
        V.append(v + h * acc), X_.append(x + h * v / dl(x))
    tt = np.arange(int((seconds - 0.1) * fs)) / fs
    x = np.interp(tt, np.arange(n + 1) * h, X_)
    w = lambda p: qrot(np.broadcast_to(qs, (len(p), 4)), p)
    feet = w(line(x))
    nrm = w(np.broadcast_to(Z, feet.shape))
    two = lambda p: np.stack([p, p], 1)
    z = np.zeros((len(tt), 2, 3))
    sw = np.interp(np.arange(1, int(k * x[-1] / np.pi)) * np.pi / k, x, tt)
    turns = [dict(t0=float(a), t1=float(b), dir="right" if j % 2 else "left", style="mixed", fault=None) for j, (a, b) in enumerate(zip(sw[:-1], sw[1:]))]
    m = Motion(tt, two(feet), two(np.broadcast_to([1.0, 0, 0, 0], (len(tt), 4))), z, z, z, z, two(nrm), com=feet + 0.8 * nrm, turns=turns,
               meta=dict(kind="simulated", source="test", mass_kg=KG, skiing=[0.5, float(tt[-1]) - 0.5], t_real0=0.0, helper_W="none"))
    return m


early_heavy = lambda p: 0.22 if p < 0.5 else 0.14 if p < 0.75 else 0.06


@pytest.fixture(scope="module")
def real():
    return slider(early_heavy)


def test_constant_loss_is_recovered():
    u = R.summary(R.score("A1", real=slider(lambda p: 0.12))["real"])
    assert u["turns"] >= 8 and abs(u["snow"] - 0.12) < 0.001 and np.abs(u["quarters"] - 0.12).max() < 0.006  # what the 2 Hz filter moves between quarters
    assert abs(u["contrast"]) < 0.006 and 0.01 < u["total"] - u["snow"] < 0.05
    assert np.abs(u["at_ski"] - 0.12).max() < 0.006


def test_loss_lands_in_the_right_quarter(real):
    u = R.summary(R.score("A1", real=real)["real"])
    assert np.abs(u["quarters"] - [0.22, 0.22, 0.14, 0.06]).max() < 0.02  # steps are smoothed by the 2 Hz filter
    assert abs(u["early"] - 0.22) < 0.01 and u["contrast"] > 0.12


def test_exact_kinematics_give_the_same_number():
    """linked_turns has closed-form derivatives: compare with sums done without any filter or spline."""
    m = linked_turns(duration=20.0, rate=240.0, meta=dict(mass_kg=KG))
    m.com = m.p.mean(1)
    a = m.a.mean(1) + G * Z
    v = m.v.mean(1)
    b = R.book(m)
    i, j = 600, 4200
    hand = np.trapezoid((np.linalg.norm(a, axis=1) * np.linalg.norm(v, axis=1))[i:j + 1]) / 240
    assert abs((b["work"][j] - b["work"][i]) / hand - 1) < 0.005


def test_same_run_scores_zero_and_rate_does_not_matter(real):
    for fs in (240.0, 416.0):
        c = R.compare([R.score("A1", [slider(early_heavy, fs=fs)], real=real)])
        h = R.headline(c)
        assert h["r4b.completed"] >= 0.9 and h["r4b.loss_total"] < 0.002 and h["r4b.loss_early"] < 0.004 and h["r4b.loss_late"] < 0.004
        assert h["r4b.helper_work"] == 0 and h["r4b.peak_load"] < 0.02


def test_pieces_falls_and_missing_turns(real):
    n = len(R.real_windows(real))
    a = slider(early_heavy, seconds=13.0)
    c = R.compare([R.score("A1", [a], real=real)])["A"]
    assert 0.3 < c["completed"] < 0.7 and c["real"]["turns"] == c["sim"]["turns"] == round(c["completed"] * n)
    a.meta["fell_at"] = R.real_windows(real)[2][1] + 0.1
    assert R.compare([R.score("A1", [a], real=real)])["A"]["sim"]["turns"] == 3
    assert R.headline(R.compare([R.score("A1", [], real=real)]))["r4b.completed"] == 0.0


def test_mass_centre_without_gear_moves_loss_between_quarters_and_putting_it_back_repairs_it():
    """The fault found on 26 December 2026: the files' mass centre leaves out skis and boots. Body mass centre 0.1 m to and fro over the ankles, once per turn, on a run of constant loss."""
    true = slider(lambda p: 0.12)
    feet, c0 = true.p.mean(1), true.com
    t0, T = true.turns[0]["t0"], np.mean([x["t1"] - x["t0"] for x in true.turns])
    v = gs.unit(np.gradient(feet, axis=0))
    rock = 0.1 * np.cos(2 * np.pi * (true.t - t0) / T)[:, None] * v
    M = KG
    kg = R.with_gear(true).meta["gear_kg"]
    file = R.dataclasses.replace(true, com=((M + kg) * c0 - kg * feet) / M + rock)  # the body rocks, the feet and the mass centre of everything do not
    whole = R.dataclasses.replace(true, com=c0 + rock * M / (M + kg), meta=true.meta | dict(mass_kg=M + kg))
    q = lambda m: R.summary(R.score("A1", real=m)["real"])["quarters"]
    assert np.abs(q(file) - q(whole)).max() > 0.01
    assert np.abs(q(R.with_gear(file)) - q(whole)).max() < 1e-6


def test_the_worse_target_counts():
    a = dict.fromkeys(R.IDS, 0.02)
    b = dict.fromkeys(R.IDS, 0.04)
    w = R.worse(a, b)
    assert w["r4b.loss_total"] == 0.04 and w["r4b.loss_contrast"] == 0.02 and w["r4b.completed"] == 0.02
    assert R.worse(a, b | {"r4b.loss_late": None})["r4b.loss_late"] is None


def test_other_path_does_not_count_as_finished(real):
    slow = slider(early_heavy, period=5.5)
    assert R.compare([R.score("A1", [slow], real=real)])["A"]["completed"] < 0.4
    late = slider(early_heavy)
    late.meta["t_real0"] = real.turns[0]["t1"] - real.turns[0]["t0"]  # half a turn cycle late: every turn is to the wrong side
    assert R.compare([R.score("A1", [late], real=real)])["A"]["completed"] < 0.1


def test_uniform_friction_passes_the_total_and_fails_the_rest():
    real = slider(lambda p: 0.25 if p < 0.5 else 0.13 if p < 0.75 else 0.04)
    mean = R.summary(R.score("A1", real=real)["real"])["snow"]
    h = R.headline(R.compare([R.score("A1", [slider(lambda p: mean)], real=real)]))
    ok = {i: api.passes(i, h[i]) for i in R.IDS[:6]}
    assert ok["r4b.loss_total"] and not ok["r4b.loss_early"] and not ok["r4b.loss_late"] and not ok["r4b.loss_contrast"]


def test_double_speed_is_caught(real):
    fast = slider(early_heavy)
    fast.t = fast.t / 2  # saboteur S3: same path, twice the speed
    w = [(a / 2, b / 2) for a, b, _ in R.real_windows(real)]
    h = R.headline(R.compare([R.score("A1", [fast], windows=w, real=real)]))
    assert not all(api.passes(i, h[i]) for i in R.IDS[:6])


def test_hidden_helper_is_noticed():
    m = slider(lambda p: 0.12, helper=0.06)
    u = R.summary(R.score("A1", real=m)["real"])
    assert u["snow"] < 0.08  # a push shows up as missing loss
    b = R.book(m)
    f = b["f"] * KG + 0.5 * R.RHO * R.CDA * np.linalg.norm(b["v"], axis=1)[:, None] * b["v"]  # what must push from outside besides air
    m.snow_force = np.repeat(f[:, None] / 2, 2, 1)
    assert R.summary(R.score("A1", real=m)["real"])["gap"] < 0.025  # the forces pass the filter twice here
    m.snow_force = m.snow_force - 0.06 * KG * G / 2 * gs.unit(b["v"])[:, None]
    assert R.summary(R.score("A1", real=m)["real"])["gap"] > 0.05
    m.meta["helper_W"] = (0.06 * KG * G * np.linalg.norm(b["v"], axis=1)).tolist()
    assert R.summary(R.score("A1", real=m)["real"])["helper"] > 0.03
    del m.meta["helper_W"]
    assert R.summary(R.score("A1", real=m)["real"])["helper"] is None  # not declared is not zero


def test_force_check_ignores_the_filter_at_the_end_of_a_piece():
    """A turn that ends 0.01 s before its piece does once read 0.38 g of hidden force (gs-lock's write-up)."""
    m = stand_in(None)[0]
    m.snow_force = m.snow_force.copy()
    m.snow_force[-8:] = 0  # the ski leaves the snow at the very end
    b = R.book(m)
    end = b["t"][-1]
    assert b["gap"][-1] > 0.05
    assert R.per_turn(b, [(end - 1.9, end - 0.01)])[0]["gap"] < 0.05
    assert R.per_turn(b, [(end - 0.2, end)])[0]["gap"] is None


def test_locked_runs_need_the_lock(monkeypatch):
    monkeypatch.setattr(gs, "_SEEN", set())
    with pytest.raises(api.LockedError):
        R.score("D1")


def stand_in(real):
    """A simulated skier that is the real one with a little more friction, cut in two pieces; it knows its snow force."""
    m = slider(lambda p: early_heavy(p) + 0.01)
    b = R.book(m)
    f = b["f"] * KG + 0.5 * R.RHO * R.CDA * np.linalg.norm(b["v"], axis=1)[:, None] * b["v"]
    m.snow_force = np.repeat(f[:, None] / 2, 2, 1)
    p = np.linalg.norm(f, axis=1) * np.linalg.norm(b["v"], axis=1)
    m.glide_W, m.cut_W, m.pack_W = (np.repeat(x * p[:, None] / 2, 2, 1) for x in (0.054, 0.10, 0.01))
    return [m]


@pytest.mark.parametrize("locked", [False, True])
def test_rung_from_end_to_end(monkeypatch, tmp_path, real, locked):
    """The path of the one locked run, rehearsed on made-up skiers: it must not be the place where a crash is found."""
    monkeypatch.setattr(gs, "load_run", lambda run: real)
    monkeypatch.setattr(R, "as_published", lambda run: real)
    monkeypatch.setattr(R, "by_snow_clock", lambda run: real)
    monkeypatch.setattr(R, "simulated", lambda run, snow="race", core="a": stand_in(real))
    monkeypatch.setattr(R, "unlocked", lambda name: locked)
    monkeypatch.setattr(R, "SCRATCH", tmp_path / "s"), monkeypatch.setattr(R, "RECORD", tmp_path / "r")
    monkeypatch.setattr(R, "tuned_friction", lambda: 0.16)
    res = R.run(R.IDS[:6] if locked else R.IDS)
    assert {r.split for r in res if r.id in R.IDS[:6]} == {"locked" if locked else "dev"}
    assert all(api.verdict(r) == "PASS" for r in res if r.id in R.IDS[:6]), [(r.id, r.value) for r in res]
    assert api.group_verdicts(res)[0]["verdict"] == "PASS"
    assert "strength is untested" in res[0].note and (tmp_path / "s").exists() and (tmp_path / "r").exists() == locked
    text = next((tmp_path / "s").glob("*.md")).read_text()
    assert "nothing fitted" not in text and "Fitted to each of these runs" in text and "sync and suit yaw as in the files" in text
    assert any("whole track" in x for x in res[0].fitted)
    assert "worse, counts" in text and "| 0.023 | simulated skier, same motion" in text and "gear added" in text
    assert "race_twin" in text and "simple edge law" in text and "nan" not in text


def test_one_crashed_run_counts_as_unfinished_and_is_named(monkeypatch, tmp_path, real):
    monkeypatch.setattr(gs, "load_run", lambda run: real)
    monkeypatch.setattr(R, "as_published", lambda run: real)
    monkeypatch.setattr(R, "by_snow_clock", lambda run: real)
    monkeypatch.setattr(R, "SCRATCH", tmp_path)
    monkeypatch.setattr(R, "tuned_friction", lambda: 0.16)
    monkeypatch.setattr(R, "baselines", lambda runs: {})

    def sim(run, snow="race", core="a"):
        if run == "C1":
            raise RuntimeError("no convergence")
        return stand_in(real)
    monkeypatch.setattr(R, "simulated", sim)
    res = {r.id: r for r in R.run(R.IDS)}
    assert "C1 on race, core a crashed" in res["r4b.completed"].note and res["r4b.completed"].value == 0.0
    assert api.verdict(res["r4b.completed"]) == "MISS"


@pytest.mark.data
@pytest.mark.slow
def test_published_numbers_come_back():
    want = dict(A=0.155, B=0.154, C=0.159)
    got = {}
    for r in gs.DEV:
        m = gs.load_run(r)
        b = R.book(m)
        i, j = (round(x * gs.FS) for x in m.meta["skiing"])
        got.setdefault(r[0], []).append((b["energy"][i] - b["energy"][j] - b["air"][j] + b["air"][i]) / (b["work"][j] - b["work"][i]))
    assert all(abs(np.mean(got[k]) - v) < 0.005 for k, v in want.items()), got


@pytest.mark.data
@pytest.mark.slow
def test_dumb_models_fail_as_a_group():
    base = R.baselines(gs.DEV)
    ok = {n: [api.passes(i, h[i]) for i in R.IDS[:6]] for n, h in base.items()}
    assert ok["point mass, tuned friction"][0] and not any(ok["point mass, tuned friction"][1:4])
    assert not all(ok["glide friction only"])


@pytest.mark.data
@pytest.mark.slow
def test_wrong_sync_moves_the_quarters_but_not_the_total():
    a, b = (R.summary(R.score("A1", real=gs.build("A1", lag=x))["real"]) for x in (True, 0.0))
    assert abs(a["total"] - b["total"]) < 0.005 and a["quarters"][0] - b["quarters"][0] > 0.05
