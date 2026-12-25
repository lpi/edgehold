"""One-off studies behind docs/streams/b1-attitude.md sections 3 to 5, on real data. Not tests.
uv run python tests/attitude/causes.py gain|vertical|walk|gps|load|thin"""
import copy
import pathlib
import sys
from dataclasses import replace

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from edgehold.analysis import attitude as A
from edgehold.data import DATA
from edgehold.data.manifest import load
from edgehold.frames import qmatrix
from edgehold.motion import Motion, ideal_imu, linked_turns
from edgehold.validate.rungs.r5c_axis import BEFORE, cut, learn_mount, travel
from edgehold.validate.rungs.r5e_suit import GS, RUNS

D = np.pi / 180
Z = np.array([0, 0, 1.0])


def angle(a, b):
    return np.degrees(np.arccos(np.clip(A._unit(np.asarray(a, float)) @ A._unit(np.asarray(b, float)), -1, 1)))


def gain():
    """Exact drawn turns, known axis and bias, wrong gyro gain: what happens to travel, and how fast the fitted plane turns."""
    for heading in (20, 35, 50):
        for period in (3.0, 4.0, 6.0):
            m = linked_turns(60, 200, edge=42 * D, heading=heading * D, period=period)
            f, w = ideal_imu(m, 0)
            line = f"heading {heading} period {period:.0f} s, true travel 42.0:"
            for name, ww in (("roll x1.15", w * [1.15, 1, 1]), ("all x1.15", w * 1.15)):
                R = A.integrate(m.t, ww)[::8]
                F = A._unit(A._bell(np.einsum("nij,nj->ni", R, f[::8]), np.ones(101)))
                n, _ = A.snow_plane(R[:, :, 0], F, 25.0)
                y = np.arcsin((n * R[:, :, 1]).sum(1))[200:-200]
                line += f"  {name} reads {(y.max() - y.min()) / 2 / D:.1f}, plane turns {angle(n[300], n[600]) / 12:.1f} deg/s"
            print(line)


def vertical():
    """How far our vertical is off, on real motion with a perfect sensor."""
    new = []
    for name in RUNS:
        m = Motion.load(GS / f"{name}.motion.npz")
        m = replace(m, phi=0 * m.phi, lam=0 * m.lam)
        s0, s1 = m.meta["skiing"]
        for boot in (0, 1):
            f, w = ideal_imu(m, boot)
            for a in np.arange(s0, s1 - 28, 10.0):
                k = np.flatnonzero((m.t >= a) & (m.t <= a + 28))[::3]
                R = qmatrix(m.q[k, boot])
                p, _, _ = A.velocity_fit(m.t[k], R[0].T @ R, np.einsum("nij,nj->ni", R[0].T @ R, f[k]), np.array([1.0, 0, 0]), None, None, w[k][:, :, None], A.GAIN)
                new.append(angle(p[4:7], R[0].T @ Z))
    print(f"ours, true attitude given: median {np.median(new):.1f}, 90 % {np.percentile(new, 90):.1f} ({len(new)} stretches of 28 s)")


def beuken_raw(run):
    """Runs 1 to 5 only: 6 to 10 are locked. Straight from the archive, since runs 1 to 3 are not in the converted set."""
    import io
    import zipfile
    assert run in (1, 2, 3, 4, 5)
    p = ROOT / f"out/beuken_r{run}.npy"
    if not p.exists():
        p.parent.mkdir(exist_ok=True)
        z = zipfile.ZipFile(DATA / "kaggle-beuken/dl/ds.zip")
        a = np.genfromtxt(io.BytesIO(z.read(f"Outdoor Testing/Outdoor Testing/1_23/run{run}.txt")), delimiter=",", invalid_raise=False)
        np.save(p, a[np.isfinite(a).all(1)])
    a = np.load(p)
    return (a[:, 0] - a[0, 0]) / 1e6, a[:, 7:61].reshape(len(a), 9, 6)


def matched(t, wi, wj):
    """Rotation between two boards on one ski from 0.35 s mean rates."""
    n = len(t) // 250 * 250
    U, _, V = np.linalg.svd(wi[:n].reshape(-1, 250, 3).mean(1).T @ wj[:n].reshape(-1, 250, 3).mean(1))
    return U @ np.diag([1, 1, np.linalg.det(U @ V)]) @ V


def drift(t, wi, wj, C):
    d = np.einsum("nij,nj->ni", A.integrate(t, wi), wi - wj @ C.T)
    y = np.vstack([np.zeros(3), np.cumsum((d[1:] + d[:-1]) / 2 * np.diff(t)[:, None], 0)])
    k = max(1, round(0.2 / np.median(np.diff(t))) // 2) * 2 + 1  # a 0.2 s mean takes out ringing
    return np.stack([np.convolve(c, np.ones(k) / k, "same") for c in y.T], 1) / D


def walk():
    """Neighbouring boards on one ski must turn alike. How fast do their integrated attitudes part, and does thinning the samples make it worse?"""
    for i, j in ((4, 5), (5, 6), (6, 7)):
        T, Q = [], []
        for r in (1, 2, 3, 4, 5):
            t, s = beuken_raw(r)
            C = matched(t, s[:, i, :3], s[:, j, :3])

            def med(n, L):
                y, tt = drift(t[::n], s[::n, i, :3], s[::n, j, :3], C), t[::n]
                a = np.arange(3, t[-1] - L - 2, L / 2)
                return np.median(np.linalg.norm(y[np.searchsorted(tt, a + L)] - y[np.searchsorted(tt, a)], axis=1))
            T.append([med(1, L) for L in (1, 4, 16)])
            Q.append([med(n, 4) for n in (1, 2, 4, 7)])
        print(f"boards {i}-{j}: over 1, 4, 16 s {np.median(T, 0).round(1)} deg | 4 s, every 1st, 2nd, 4th, 7th sample {np.median(Q, 0).round(1)}", flush=True)


def hrasko():
    it = load("hrasko")[0]
    T = it.meta["run_times"]
    parts = [cut(it.recording, a - BEFORE, b) for a, b in T]
    M = learn_mount(parts)
    rest = {}
    for s in ("left", "right"):
        q = [A.still_moments(p.stream(s, "ski").t, p.stream(s, "ski").acc, p.stream(s, "ski").gyro, p.stream(s, "ski").segments()) for p in parts]
        b = [x[-1][2] if x else None for x in q]
        mid = np.median([x for x in b if x is not None], 0)
        rest[s] = [mid if x is None else x for x in b]
    for i, (p, (a, b)) in enumerate(zip(parts, T)):
        for s in ("left", "right"):
            st, x, y = p.stream(s, "ski"), np.array(M[s]["axis"]), np.array(M[s]["left"])
            C = np.stack([x, y, np.cross(x, y)]).T
            w, f = (st.gyro - rest[s][i]) @ C, st.acc @ C
            R = A.integrate(st.t, w)
            n, _ = A.snow_plane(R[:, :, 0], R[:, :, 2], 100.0)
            yield i, s, st.t, w, f, (np.einsum("nij,nj->ni", R, w) * n).sum(1), it.recording.gnss, a, b


def gps():
    """Turning about the snow normal with the bias taken at rest, against the phone's course. Each run: scale, drift and delay fitted."""
    out = {"left": [], "right": []}
    for i, s, t, w, f, r, g, a, b in hrasko():
        k = (g[:, 0] > a + 3) & (g[:, 0] < b - 2) & (g[:, 4] > 4)
        tg, course, best = g[k, 0], -np.unwrap(np.radians(g[k, 5])), None
        psi = A._bell(np.cumsum(r)[:, None] * 0.01, np.ones(101) / 101)[:, 0]
        for lag in np.arange(-2, 3.1, 0.1):
            H = np.stack([np.interp(tg - lag, t, psi), np.ones(len(tg)), tg - tg.mean()], 1)
            z = np.linalg.lstsq(H, course, rcond=None)[0]
            e = np.sqrt(np.mean((H @ z - course)**2))
            best = min(best or (np.inf,), (e, z[0], z[2] / D))
        out[s].append(best)
        print(f"run {i + 1} {s:5s} GPS = {best[1]:.2f} x gyro, drift {best[2]:+.1f} deg/s, rms {best[0] / D:.0f} deg")
    for s, v in out.items():
        print(s, "median scale and drift", np.median(v, 0)[1:].round(2), "drift from", np.min(v, 0)[2].round(1), "to", np.max(v, 0)[2].round(1))


def load_or_vibration():
    """The right unit's extra yaw rate in 4 s pieces against candidate causes; error for the run left out."""
    keep, Y, X, run = {}, [], [], []
    for i, s, t, w, f, r, g, a, b in hrasko():
        keep[s] = r
        if s == "right":
            for a0 in np.arange(a + 1, b - 4, 4.0):
                k = (t >= a0) & (t < a0 + 4)
                hp = f[k] - A._bell(f[k], np.ones(21) / 21)
                Y.append((keep["right"][: len(k)][k] - keep["left"][: len(k)][k[: len(keep["left"])]]).mean() / D if len(keep["left"]) == len(k) else np.nan)
                X.append([1, (hp**2).sum(1).mean() / 96, f[k, 2].mean() / 9.81 - 1, abs(w[k, 0]).mean(), f[k, 1].mean() / 9.81, w[k, 2].mean()])
                run.append(i)
    ok = np.isfinite(Y)
    Y, X, run = np.array(Y)[ok], np.array(X)[ok], np.array(run)[ok]

    def left_out(c):
        e = [Y[run == r] - X[run == r][:, c] @ np.linalg.lstsq(X[run != r][:, c], Y[run != r], rcond=None)[0] for r in np.unique(run)]
        return np.sqrt(np.mean(np.concatenate(e)**2))
    print(f"{len(Y)} pieces, right minus left {Y.mean():.1f} deg/s; rms left over: no model {np.sqrt((Y**2).mean()):.2f}, constant {left_out([0]):.2f}")
    for j, n in enumerate(("vibration power", "extra load", "roll rate", "side force", "yaw rate"), 1):
        print(f"  {n:16s} alone {left_out([j]):.2f}, with constant {left_out([0, j]):.2f}")


def thinned(s, rate, lp, phase):
    from scipy.signal import butter, sosfiltfilt
    out = {k: [] for k in ("t", "acc", "gyro", "segment")}
    for k, g in enumerate(s.segments()):
        t, a, w = s.t[g], s.acc[g], s.gyro[g]
        if t[-1] - t[0] < 0.5:
            continue
        fs = 1 / np.median(np.diff(t))
        if lp and 0.32 * rate < 0.45 * fs:
            a, w = (sosfiltfilt(butter(1, 0.32 * rate, fs=fs, output="sos"), x, axis=0) for x in (a, w))
        tt = np.arange(t[0] + phase / rate, t[-1], 1 / rate)
        for n, x in (("acc", a), ("gyro", w)):
            out[n].append(np.stack([np.interp(tt, t, c) for c in x.T], 1))
        out["t"].append(tt)
        out["segment"].append(np.full(len(tt), k))
    c = copy.copy(s)
    for k, v in out.items():
        setattr(c, k, np.concatenate(v))
    n = len(c.t)
    c.t_raw, c.index, c.epoch, c.clipped, c.temp_c, c.host_pairs, c.head = c.t, np.arange(n), np.zeros(n, int), np.zeros(n, bool), np.zeros(n), np.zeros((0, 3)), dict(s.head, rate_hz=rate)
    return c


def thin():
    """The estimator on real recordings thinned to lower rates, against the full recording."""
    def compare(rec, side, runs, name, full):
        r0 = copy.copy(rec)
        r0.streams = [rec.stream(side, "ski", 0.0)]
        ref, m = A.attitude(r0)[side], A.learn_mount([r0])
        for rate in (r for r in (100, 50, 25) if r < full):
            for lp in (True, False):
                E, V = [], []
                for ph in (0, 0.33, 0.66):
                    r = copy.copy(r0)
                    r.streams = [thinned(r0.streams[0], rate, lp, ph)]
                    a = A.attitude(r, None, m)[side]
                    for t0, t1 in runs:
                        g = np.arange(t0, t1, 0.04)
                        d = (np.interp(g, a.t, a.tilt) - np.interp(g, ref.t, ref.tilt)) / D
                        d = d[np.isfinite(d)]
                        E.append(d - np.median(d))
                        V.append(abs(travel(a.t, a.tilt, t0, t1) - travel(ref.t, ref.tilt, t0, t1)))
                e = np.concatenate(E)
                print(f"{name:13s} {rate:3d} Hz {'filtered' if lp else 'NOT filtered':12s} tilt differs {np.sqrt((e**2).mean()):.2f} rms, {np.percentile(abs(e), 95):.1f} at 95 %; run travel {np.nanmedian(V):.2f}", flush=True)
    it = load("hrasko")[0]
    T = it.meta["run_times"][:4]
    for side in ("left", "right"):
        compare(cut(it.recording, T[0][0] - 30, T[3][1] + 2), side, T, "Hrasko " + side, 100)
    for it in load("beuken"):
        s = it.recording.stream("right", "ski", 0.0)
        compare(it.recording, "right", [(s.t[0] + 30, s.t[-1] - 5)], "Beuken " + it.name, 700)


if __name__ == "__main__":
    dict(gain=gain, vertical=vertical, walk=walk, gps=gps, load=load_or_vibration, thin=thin)[sys.argv[1]]()
