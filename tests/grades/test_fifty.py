"""The 50 Hz study: does thinning fold what it should, and does the comparison count what it says?"""
import dataclasses
import pathlib

import numpy as np
import pytest

from edgehold.motion import linked_turns
from edgehold.sim.render import render
from edgehold.validate.grades import fifty as F
from edgehold.validate.grades import leftright as LR
from edgehold.validate.grades.real import WANT, worse


def stream(shake_hz=None, size=20.0):
    r = render(linked_turns(40.0, 832.0), "g1", 2, off=("radio",)).recording
    s = r.streams[0]
    if shake_hz:
        s = dataclasses.replace(s, acc=s.acc + size * np.sin(2 * np.pi * shake_hz * s.t)[:, None])
    return r, s


def test_vibration_above_half_the_new_rate_folds_only_without_a_filter():
    """The old real-data table thinned recordings that held nothing above 50 Hz, so this could not show in it."""
    _, calm = stream()
    fs = 1 / np.median(np.diff(calm.t))
    k = 8
    _, s = stream(shake_hz=fs / k + 1.0)  # one hertz above the new rate: comes back as a slow swing of 1 Hz
    slow = lambda x, y: float(np.std((x.acc - y.acc)[20:-20, 0]))
    assert slow(worse(s, k), worse(calm, k)) > 10  # all of it is there, disguised as motion
    assert slow(worse(s, k, True), worse(calm, k, True)) < 0.2
    assert slow(worse(s, k, "mean"), worse(calm, k, "mean")) < 2
    a, b = worse(s, k), worse(s, k, start=k // 2)
    assert len(a.t) == pytest.approx(len(b.t), abs=1) and b.t[0] - a.t[0] == pytest.approx(k / 2 / fs, rel=.05)


def test_thinning_keeps_the_sensors_own_ticks_across_a_hole():
    """Once the analysis carried short holes, a filtered 51 a second looked 1.7 deg worse than it is: the thinned index started anew after each hole, so holes were miscounted and not carried."""
    _, s = stream()
    k = 14
    lose = lambda a, n: np.r_[np.ones(a, bool), np.zeros(n, bool), np.ones(len(s.t) - a - n, bool)]
    for n in (9, 40):
        m = lose(5000, n)
        cut = dataclasses.replace(s, **{f: getattr(s, f)[m] for f in ("t", "t_raw", "acc", "gyro", "index", "epoch", "clipped", "temp_c")}, segment=np.r_[np.zeros(5000, int), np.ones(len(s.t) - n - 5000, int)])
        for start in (0, 4, 11):
            w = worse(cut, k, True, start=start)
            assert np.allclose(np.diff(w.t), np.diff(w.index) * k * np.median(np.diff(s.t)), rtol=1e-3)
            assert (np.diff(w.index) >= 1).all() and len(w.segments()) == 1 + (np.diff(w.index) > 1).sum()


def test_one_long_turn_moves_the_rhythm_number_but_not_that_of_the_same_turns():
    """Run 6 of Beuken: the rhythm number moved by 0.14 with a filter at 102 a second, because one glide of 6 s was counted at 714 and left out at 102."""
    t = np.cumsum(np.r_[0, np.tile([1.4, 1.6], 8), 6.0, 1.5])
    turns = [(a, b, "") for a, b in zip(t[:-1], t[1:])]
    cv = lambda q: F.cv([b - a for a, b, w in q if not w])
    full = dict(turns=turns, value=dict(rhythm_cv=cv(turns)), tilt=None)
    out = [(a, b, "exit" if b - a > 5 else w) for a, b, w in turns]
    c = F.compare(full, dict(turns=out, value=dict(rhythm_cv=cv(out)), tilt=None))
    assert abs(c["diff"]["rhythm_cv"]) > 0.4 and abs(c["rhythm_same_turns"]) < 1e-9
    assert c["recall"] == c["precision"] == 1 and c["kept"] == pytest.approx(17 / 18)
    assert F.compare(full, None) == dict(found=False)


def test_the_same_recording_gives_the_same_answer_and_a_lost_run_is_no_survival():
    r, s = stream()
    a = F.answer(dataclasses.replace(r, streams=[s]))
    c = F.compare(a, a)
    assert c["recall"] == c["precision"] == c["kept"] == 1 and c["tilt_rms_deg"] == 0 and set(c["diff"].values()) == {0.0}
    done = dict(run4=dict(closed={"714, as recorded": dict(value=a["value"]), "x": [c, dict(found=False)]}))
    q = F.cell(done, "closed", "x")
    assert q["recall"] == 0.5 and q["kept"] == 0.5 and q["edge_travel_deg_given"] == 0.5
    assert not F.survives(q, "edge_travel_deg") and not F.survives(q, "turn_count")


def test_boot_lag_is_not_read_from_two_skis_whose_clocks_are_not_tied():
    """'62 ms' of boot lag from Hrasko's two skis stood in the page as evidence against 50 a second without a filter."""
    from edgehold.validate.grades.real import against_full
    from edgehold.validate.grades.report import real_md
    r, _ = stream()
    d = against_full(r, ["as recorded", "1/4, raw"], [n for n in WANT if n != "boot_lag_s"])
    assert "boot_lag_s" not in d["1/4, raw"]["diff"] and "edge_travel_deg" in d["1/4, raw"]["diff"]
    text = real_md({"hrasko x": d})
    assert "| boot lag" not in text and "not tied" in text
    page = (pathlib.Path(__file__).resolve().parents[2] / "validation/grades/choosing-a-sensor.md").read_text()
    assert "62 ms" not in page


def sides(tip=0.0, gain=1.0):
    """A drawn run as felt by a perfect sensor on each ski. tip: the left ski really rolls further. gain: only its gyro says so."""
    from edgehold.frames import X, qaxis, qconj, qrot
    from edgehold.motion import G
    m = linked_turns(48.0, 100.0, 10.0, 4.0, np.radians(35), np.radians(40))
    w, f = {}, {}
    for k, s in enumerate(("left", "right")):
        q = qconj(m.q[:, k])
        w[s], f[s] = qrot(q, m.w[:, k]), qrot(q, m.a[:, k] + np.array([0, 0, G]))
        if s == "left":
            a = tip * m.edge[:, k]
            r = qconj(qaxis(X, a))
            w[s], f[s] = (qrot(r, w[s]) + np.gradient(a, m.t)[:, None] * X) * np.array([gain, 1, 1]), qrot(r, f[s])
    return LR.witnesses(w, f)["diff"]


def test_the_force_tells_a_ski_that_tips_further_from_a_gyro_that_exaggerates():
    true, false = sides(tip=0.2), sides(gain=1.2)
    assert true["roll"] == pytest.approx(8, abs=1.2) and false["roll"] == pytest.approx(8, abs=1.2)  # the gyro alone cannot tell
    assert true["force"] == pytest.approx(8, abs=1.5) and abs(false["force"]) < 0.5


@pytest.mark.data
def test_a_real_ski_at_50_a_second():
    """One run of Beuken: smoothed first, 51 a second gives the answer of 714; as it is, the tilt is off by degrees."""
    from edgehold.data.manifest import load
    from edgehold.validate.grades.estimators import bridge
    item = load("beuken", only="run4")[0]
    s = bridge(F.one_stream(item, F.underfoot(item)), F.CLOSED_S).streams[0]
    full = F.answer(F.one_stream(item, s))
    good, bad = (F.compare(full, F.answer(F.one_stream(item, worse(s, 14, f)))) for f in (True, False))
    assert good["tilt_rms_deg"] < 0.5 and abs(good["diff"]["edge_travel_deg"]) < 0.5 and good["kept"] > 0.95
    assert bad["tilt_rms_deg"] > 1.5
