"""Bench tests of one sensor from a .skr recording. Works for any device that can be converted to .skr.

    uv run python hardware/bench.py faces FILE.skr              sensor laid still on at least six different faces, 10 s each
    uv run python hardware/bench.py turn FILE.skr --turns 5     still, five full turns on a table, still again
    uv run python hardware/bench.py soak FILE.skr               a long recording, for example in the freezer

Add --side right for the other boot. Tested on made-up recordings only (hardware/test_bench.py). The limits are our choices, not standards.
"""
import argparse
import sys

import numpy as np

from edgehold.recording import read_skr

G = 9.81
STILL_GYRO = np.radians(1.5)    # largest spread of any gyro axis in a still second
STILL_ACC = 0.25                # m/s^2, same for the accelerometer


def stills(s, min_s=3.0):
    """[(first, last+1)] sample ranges at rest, at least min_s long, never across a gap. The outer 0.5 s are dropped."""
    out = []
    for seg in np.unique(s.segment):
        i = np.flatnonzero(s.segment == seg)
        if len(i) < 20:
            continue
        dt = np.median(np.diff(s.t[i]))
        n = max(4, int(round(1.0 / dt)))
        k = len(i) // n
        if k == 0:
            continue
        a = s.acc[i[:k * n]].reshape(k, n, 3)
        ok = (a.std(1) < STILL_ACC).all(1)
        ok[1:] &= np.linalg.norm(np.diff(a.mean(1), axis=0), axis=1) < STILL_ACC     # slow turning is not still
        if s.gyro is not None:
            g = s.gyro[i[:k * n]].reshape(k, n, 3)
            ok &= (g.std(1) < STILL_GYRO).all(1) & (np.linalg.norm(g.mean(1), axis=1) < np.radians(6))
        edge = np.flatnonzero(np.diff(np.r_[0, ok.astype(int), 0]))
        for p, q in zip(edge[::2], edge[1::2]):
            if (q - p) * n * dt >= min_s:
                out.append((i[0] + p * n + n // 2, i[0] + q * n - n // 2))
    return out


def faces(s):
    """Offset (m/s^2) and scale per accelerometer axis, so that every resting position measures one g. Needs all six directions."""
    m = np.array([s.acc[p:q].mean(0) for p, q in stills(s)])
    if len(m) == 0:
        return dict(ok=False, why="nobody held still for 3 s")
    d = m / np.linalg.norm(m, axis=1, keepdims=True)
    seen = [f"{'+-'[j]}{'xyz'[k]}" for k in range(3) for j in range(2) if ((1 - 2 * j) * d[:, k]).max() < 0.9]
    if seen:
        return dict(ok=False, why=f"no still period with the sensor's {', '.join(seen)} axis pointing up. Turn the box to the missing faces")
    b, c = np.zeros(3), np.ones(3)
    for _ in range(20):
        r = c * (m - b)
        L = np.linalg.norm(r, axis=1)
        J = np.hstack([-(r * c) / L[:, None], r * (m - b) / L[:, None]])
        dx = np.linalg.lstsq(J, G - L, rcond=None)[0]
        b, c = b + dx[:3], c + dx[3:]
    raw, left = np.linalg.norm(m, axis=1) - G, np.linalg.norm(c * (m - b), axis=1) - G
    tilt = np.degrees(np.abs(b).max() / G)
    return dict(ok=bool(np.abs(b).max() < 1.0 and np.abs(1 / c - 1).max() < 0.05 and np.abs(left).max() < 0.1), positions=len(m),
                offset_mg=(b / G * 1000).round(1).tolist(), reads_too_much_percent=((1 / c - 1) * 100).round(2).tolist(),
                worst_g_error_before=float(np.abs(raw).max() / G), worst_after=float(np.abs(left).max() / G), tilt_error_deg_if_ignored=float(tilt))


def turn(s, turns=5.0):
    """Gyro angle between the first and last still period against the angle really turned."""
    if s.gyro is None:
        return dict(ok=False, why="this sensor has no gyro")
    q = stills(s)
    if len(q) < 2:
        return dict(ok=False, why="needs 3 s of stillness before and after the turns")
    (a0, a1), (b0, b1) = q[0], q[-1]
    i = slice(a1, b0 + 1)
    if len(np.unique(s.segment[i])) > 1:
        return dict(ok=False, why="samples are missing during the turns. Do it again")
    t = s.t[i]
    w0, w1 = s.gyro[a0:a1].mean(0), s.gyro[b0:b1].mean(0)
    f = ((t - t[0]) / (t[-1] - t[0]))[:, None]
    ang = np.trapezoid(s.gyro[i] - (1 - f) * w0 - f * w1, t, axis=0)
    got, want = float(np.degrees(np.linalg.norm(ang))), 360.0 * turns
    err = got / want - 1
    return dict(ok=abs(err) < 0.05, measured_deg=round(got, 1), true_deg=want, reads_too_much_percent=round(100 * err, 2),
                axis="xyz"[int(np.abs(ang).argmax())], zero_deg_per_s=np.degrees(w0).round(2).tolist(),
                clipped=bool(s.clipped[i].any()), note="more than 10 % off usually means a wrong number of turns" if abs(err) > 0.1 else "")


def soak(s):
    dt = [np.diff(s.t[s.segment == g]) for g in np.unique(s.segment)]
    rate = 1 / np.median(np.concatenate(dt))
    n_seg, n_epoch = len(np.unique(s.segment)), len(np.unique(s.epoch))
    lost = sum(int(s.index[s.epoch == e].max() - s.index[s.epoch == e].min() + 1 - (s.epoch == e).sum()) for e in np.unique(s.epoch))
    share = lost / (lost + len(s.t))
    d = dict(ok=n_epoch == 1 and share == 0, hours=round(float(s.t[-1] - s.t[0]) / 3600, 3), samples=len(s.t), rate_hz=round(float(rate), 3),
             declared_hz=s.head["rate_hz"], restarts=n_epoch - 1, gaps=n_seg - n_epoch, lost_percent=round(100 * share, 4))
    T = s.temp_c[np.isfinite(s.temp_c)]
    if len(T):
        d.update(coldest_c=round(float(T.min()), 1), warmest_c=round(float(T.max()), 1))
    q = stills(s)
    if s.gyro is not None and q:
        z = np.degrees(np.array([s.gyro[a:b].mean(0) for a, b in q]))
        d["gyro_zero_moved_deg_per_s"] = np.ptp(z, axis=0).round(2).tolist()
    return d


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("test", choices=("faces", "turn", "soak"))
    ap.add_argument("file")
    ap.add_argument("--turns", type=float, default=5.0)
    ap.add_argument("--side", default=None, help="left, right or none; default: the first sensor in the file")
    a = ap.parse_args(argv)
    ss = [s for s in read_skr(a.file).streams if a.side in (None, s.side)]
    if not ss or len(ss[0].t) < 20:
        print("FAIL: no samples for that side")
        return 1
    r = {"faces": faces, "turn": lambda s: turn(s, a.turns), "soak": soak}[a.test](ss[0])
    ok = r.pop("ok")
    print("PASS" if ok else "FAIL")
    for k, v in r.items():
        if v != "":
            print(f"  {k.replace('_', ' ')}: {round(v, 4) if isinstance(v, float) else v}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
