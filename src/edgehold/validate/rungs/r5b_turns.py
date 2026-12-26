"""Rung 5b: does the turn finder find turns that somebody else timed?

r5b.turn_skill   leg sensors with video-timed turns (Zenodo 22068548, CC BY 4.0), run 1, each leg alone, +-250 ms. Seen data.
r5b.phone_skill  phone on the calf with hand-labelled turns (SkiTurnDetection, no licence, local only), +-500 ms. Open half unless the set is unlocked.

Skill = (F1 - chance) / (1 - chance). A match needs the same direction and is one to one. Chance is the mean F1 of 1000 random circular time shifts.

Which moment is compared. A turn has two: the boot starts to swing round (TurnSeg.yaw0) and the boot passes the middle of its tilt (TurnSeg.t0). The two sets
were labelled by different people. On development data the leg labels sit on t0 and the phone labels on yaw0, so each set is scored on that moment. This choice was
made on development data, before the locked half was opened.

Changed on 26 December 2026 (CRITERIA.md section 8): times are compared with SLACK, both halves of the leg run count, and a 12-line detector stands beside the phone score.

    python -m edgehold.validate.rungs.r5b_turns      add that detector to the recorded held-out row, scored as that row was, without slack
"""
import numpy as np

from ...analysis.align import align
from ...analysis.filters import lowpass
from ...analysis.turns import find_turns
from ...recording import Recording
from .. import api
from ..api import Result, unlocked

IDS = ["r5b.turn_skill", "r5b.phone_skill"]
SHIFTS = 1000
SLACK = 1e-9  # s: labels and samples of the phone set lie on the same 0.1 s grid, so many differences are exactly 0.5 s and rounding of 1e-15 s used to decide them
YAW_HZ = 0.4  # the only free number of yaw_sign(), best of 0.2 to 1.0 Hz on the open half (review/r-circular/phone_simple.py)
START = 0.3  # s: phone recordings are cut to the turns, and the first label is the cut itself, not a switch that anybody recorded


def hits(t, e, tol):
    """Largest number of one-to-one pairs no further apart than tol. Both sorted; taking the earliest partner is optimal when all windows are equally wide."""
    i = j = k = 0
    tol = tol + SLACK
    while i < len(t) and j < len(e):
        if abs(t[i] - e[j]) <= tol:
            i, j, k = i + 1, j + 1, k + 1
        elif e[j] < t[i]:
            j += 1
        else:
            i += 1
    return k


def f1(sets, tol):
    """sets: list of (label times, label is left, found times, found is left). Pooled F1, precision, recall."""
    k = n = m = 0
    for t, s, e, d in sets:
        k += sum(hits(np.sort(t[s == q]), np.sort(e[d == q]), tol) for q in (True, False))
        n, m = n + len(t), m + len(e)
    return 2 * k / max(n + m, 1), k / max(m, 1), k / max(n, 1)


def chance(sets, spans, tol, seed=0, n=SHIFTS):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        moved = []
        for (t, s, e, d), (a, b) in zip(sets, spans):
            moved.append((t, s, a + (e - a + rng.uniform(0, b - a)) % (b - a), d))
        out.append(f1(moved, tol)[0])
    return float(np.mean(out))


def skill(f, c):
    return (f - c) / (1 - c)


def events(rec, moment, excluded=("low_confidence",)):
    """Times and directions a user of the finder would get. Turns marked entry, exit, gap, slow or rough are real turns and count."""
    x = [q for q in find_turns(rec, align(rec)) if q.excluded not in excluded]
    return np.array([getattr(q, moment) for q in x], float), np.array([q.dir == "left" for q in x], bool)


def yaw_sign(s, fc=YAW_HZ):
    """The simple rival: yaw rate about mean gravity, smoothed; every change of sign starts a turn. s: one Stream. Returns times and left or not."""
    up = s.acc.mean(0) / np.linalg.norm(s.acc.mean(0))
    t = np.arange(s.t[0], s.t[-1], 0.1)
    w = np.interp(t, s.t, s.gyro @ up)
    w = lowpass(w - w.mean(), 10.0, fc)
    k = np.flatnonzero(np.diff(np.sign(w)) != 0)
    return t[k], w[np.minimum(k + 1, len(w) - 1)] > 0


def dumb(t, s, how, rng):
    """Turn lists that know the rhythm but not the turns."""
    d = np.diff(t)
    if len(d) == 0:
        return t, s
    if how == "metronome":
        e = np.arange(t[0] - rng.uniform(0, 1) * np.median(d), t[-1] + np.median(d) / 2, np.median(d))
    else:
        e = t[0] - rng.uniform(0, 1) * np.median(d) + np.r_[0, np.cumsum(rng.permutation(d))]
    first = rng.integers(2)
    return e, (np.arange(len(e)) + first) % 2 == 0


def broken(sets, tol, period):
    """The saboteurs S5 and S10: the same events, damaged. Every one of these must lose most of the score."""
    def damage(g):
        return f1([(t, s, *g(t, e, d)) for t, s, e, d in sets], tol)[0]
    return dict(right=damage(lambda t, e, d: (e, d)),
                quarter_cycle=damage(lambda t, e, d: (e + period / 2, d)),
                swapped=damage(lambda t, e, d: (e, ~d)),
                rate_1_percent=damage(lambda t, e, d: (t[0] + (e - t[0]) * 1.01, d)),
                rate_5_percent=damage(lambda t, e, d: (t[0] + (e - t[0]) * 1.05, d)),
                late_150_ms=damage(lambda t, e, d: (e + 0.15, d)))


def _text(d):
    return ", ".join(f"{k} {v:.2f}" for k, v in d.items())


HALVES = ("second", "first")  # the half that is scored; the camera offset is fitted on the other one


def leg_rows(run, tol=0.25, half="second"):
    """Per leg and for both: the camera offset is fitted on one half of the turns, everything else is scored on the other."""
    lab = run.labels["turns"]
    t, s = np.array([x["t"] for x in lab]), np.array([x["dir"] == "left" for x in lab])
    h = len(t) // 2
    fit, test = (slice(0, h), slice(h, None)) if half == "second" else (slice(h, None), slice(0, h))
    mid = (t[h - 1] + t[h]) / 2
    lo, hi = (mid, t[-1] + 1) if half == "second" else (t[0] - 1, mid)
    rec, rows = run.recording, {}
    for name, streams in [(x.side, [x]) for x in rec.streams] + [("both", rec.streams)]:
        e, d = events(Recording(rec.head, streams, rec.gnss, rec.baro, rec.events), "t0")
        near = lambda a, b, o: (e - o > a) & (e - o < b)  # noqa: E731
        offs = np.arange(-0.14, 0.141, 0.02)  # CRITERIA.md section 4 allows this rung to be blind to 150 ms, no more. With +-1 s it swallowed saboteur S5 (board #582)
        score = []
        for o in offs:
            k = near(t[fit][0] - 1, t[fit][-1] + 1, o)
            score.append(f1([(t[fit], s[fit], e[k] - o, d[k])], tol)[0])
        best = offs[np.isclose(score, max(score))]
        o = float(best[len(best) // 2])
        k = near(lo, hi, o)
        one = [(t[test], s[test], e[k] - o, d[k])]
        c = chance(one, [(lo, hi)], tol)
        rows[name] = dict(offset=o, sets=one, span=(lo, hi), chance=c, f1=f1(one, tol), skill=skill(f1(one, tol)[0], c), f500=f1(one, 0.5)[0])
    return rows, float(np.median(np.diff(t)))


def turn_skill():
    from ...data.manifest import load
    run = load("leg", only="run1")[0]
    both = {h: leg_rows(run, half=h) for h in HALVES}
    period = both["second"][1]
    legs = {(h, k): r for h, (rows, _) in both.items() for k, r in rows.items() if k != "both"}
    worst = min(legs, key=lambda k: legs[k]["skill"])
    w = legs[worst]
    t, s = w["sets"][0][:2]
    rng, base = np.random.default_rng(1), {}
    for how in ("metronome", "shuffled"):
        base[how] = float(np.mean([skill(f1([(t, s, *dumb(t, s, how, rng))], 0.25)[0], w["chance"]) for _ in range(200)]))
    note = "; ".join(f"{h} half, {k}: F1 {r['f1'][0]:.3f} (500 ms {r['f500']:.3f}), chance {r['chance']:.2f}, skill {r['skill']:.3f}, offset {r['offset']:+.2f} s" for h, (rows, _) in both.items() for k, r in rows.items())
    note += f". Until 26 December 2026 only the second half was scored. Damaged input, F1: {_text(broken(w['sets'], 0.25, period))}"
    return Result("r5b.turn_skill", w["skill"], data=f"leg run1 ({worst[1]} leg, {worst[0]} half, {len(t)} turns)", fitted=["camera offset of each leg, on the half that is not scored"], baselines=base,
                  spread=", ".join(f"{k} {h} half {r['skill']:.3f}" for (h, k), r in legs.items()), blind_to="a constant delay (one offset is fitted); one run, probably one skier", note=note)


def phone_sets(items):
    out = []
    for r in items:
        lab = [x for x in r.labels["turns"] if x["t"] > START]
        try:
            e, d = events(r.recording, "yaw0")
        except Exception as x:  # a recording that breaks the finder counts as one in which nothing was found
            e, d = np.zeros(0), np.zeros(0, bool)
            print(f"{r.name}: {type(x).__name__}: {x}")
        s = r.recording.streams[0]
        span = (float(s.t[0]) + START, float(s.t[-1]))
        k = (e > span[0]) & (e < span[1])
        out.append(((np.array([x["t"] for x in lab]), np.array([x["dir"] == "left" for x in lab]), e[k], d[k]), span, r.meta))
    return out


def simple_sets(items, fc=YAW_HZ):
    """The same labels as phone_sets, with the turns of yaw_sign()."""
    out = []
    for r in items:
        lab, s = [x for x in r.labels["turns"] if x["t"] > START], r.recording.streams[0]
        span = (float(s.t[0]) + START, float(s.t[-1]))
        e, d = yaw_sign(s, fc)
        k = (e > span[0]) & (e < span[1])
        out.append(((np.array([x["t"] for x in lab]), np.array([x["dir"] == "left" for x in lab]), e[k], d[k]), span, r.meta))
    return out


def pooled_skill(rows, tol=0.5):
    sets = [r[0] for r in rows]
    return skill(f1(sets, tol)[0], chance(sets, [r[1] for r in rows], tol))


RIVAL = "yaw rate changes sign (12 lines)"


def phone_table(rows, tol=0.5):
    """By style: turns, turns found, F1, chance, skill."""
    kind = lambda m: (m.get("style") or "unknown").split("_")[0]  # noqa: E731
    out = {}
    for k in sorted({kind(m) for _, _, m in rows}) + ["all"]:
        q = [r for r in rows if k in ("all", kind(r[2]))]
        sets, spans = [r[0] for r in q], [r[1] for r in q]
        f, p, r = f1(sets, tol)
        c = chance(sets, spans, tol, n=SHIFTS if k == "all" else 200)
        out[k] = dict(recordings=len(q), labels=sum(len(x[0]) for x in sets), found=sum(len(x[2]) for x in sets), f1=f, precision=p, recall=r, chance=c, skill=skill(f, c))
    return out


def phone_skill():
    from ...data.manifest import load
    locked = unlocked("phone")
    items = load("phone", locked=locked)
    rows = phone_sets(items)
    tab = phone_table(rows)
    sets, a = [r[0] for r in rows], tab["all"]
    rng, base = np.random.default_rng(1), {}
    for how in ("metronome", "shuffled"):
        base[how] = float(np.mean([skill(f1([(t, s, *dumb(t, s, how, rng)) for t, s, _, _ in sets], 0.5)[0], a["chance"]) for _ in range(50)]))
    base[RIVAL] = pooled_skill(simple_sets(items))
    by_skier = {}
    for r in rows:
        by_skier.setdefault(str(r[2].get("skier")), []).append(r[0])
    each = {k: f1(v, 0.5)[0] for k, v in by_skier.items()}
    bad = min(each, key=each.get)
    period = float(np.median(np.concatenate([np.diff(x[0]) for x in sets if len(x[0]) > 1])))
    note = "; ".join(f"{k}: {v['labels']} turns, {v['found']} found, F1 {v['f1']:.2f}, recall {v['recall']:.2f}, chance {v['chance']:.2f}, skill {v['skill']:.2f}" for k, v in tab.items())
    note += f". Worst skier: no. {bad}, F1 {each[bad]:.2f}. Damaged input, F1: {_text(broken(sets, 0.5, period))}"
    return Result("r5b.phone_skill", a["skill"], data=f"phone, {'locked' if locked else 'open'} half, {len(rows)} recordings",
                  fitted=["nothing on this half; thresholds and the labelled moment chosen on the open half"], baselines=base,
                  spread=f"{len(each)} skiers, F1 {min(each.values()):.2f} to {max(each.values()):.2f}",
                  blind_to="skiers: the same people, phones and days are in both halves; false turns outside runs, because recordings are cut to the turns", note=note,
                  split="locked" if locked else "dev")


def skid_guest():
    """The locked half may be opened once. b1-skid's frozen score of skidding by recording is therefore taken in the same opening, after ours, and cannot change ours."""
    import sys

    from ...data.manifest import load
    from ..api import ROOT
    lines = []
    sys.path.insert(0, str(ROOT / "tests/skid"))
    try:
        from labelled import slip_by_recording
        slip_by_recording(load("phone", locked=True), out=lines.append)
    except Exception as e:
        lines.append(f"crashed: {type(e).__name__}: {e}")
    (ROOT / "out").mkdir(exist_ok=True)
    (ROOT / "out/phone_locked_skid.txt").write_text("\n".join(lines) + "\n")


def run(ids):
    made = {"r5b.turn_skill": turn_skill, "r5b.phone_skill": phone_skill}
    out = [made[i]() for i in ids]
    if "r5b.phone_skill" in ids and "phone" in api.UNLOCKED:
        skid_guest()
    return out


def main():
    global SLACK
    from ...data.manifest import load
    with api.reopened("phone"):
        items = load("phone", locked=True)
        old, SLACK = SLACK, 0.0
        try:
            got = pooled_skill(simple_sets(items))
        finally:
            SLACK = old
    row = api.add_rivals("r5b.phone_skill.locked", {RIVAL: got}, "The 12-line rival was added on 26 December 2026 (CRITERIA.md section 8); the value is the one held-out score, unchanged")
    print(row["verdict"], round(row["value"], 3), {k: round(v, 3) for k, v in row["baselines"].items()})


if __name__ == "__main__":
    main()
