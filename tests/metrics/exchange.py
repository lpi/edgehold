"""Can the sensors tell by themselves which one is on the left boot? The inside boot turns on the smaller circle, so the two accelerometers must differ by the distance between the boots
times what the turning does, and the inside foot leads. Answer: not reliably (docs/streams/b2-metrics.md), so analysis/metrics.swapped() uses the skier's own lag instead. Not a pytest file.
python tests/metrics/exchange.py motion    the signal in the true motion of three giant slalom skiers, no sensor at all
python tests/metrics/exchange.py signals   the estimate from recordings: real boots, legs and skis (local data) and rendered runs. Positive = labels right, negative = exchanged"""
import sys

import numpy as np

from edgehold.analysis import align, attitude
from edgehold.analysis.filters import lowpass
from edgehold.data import DATA

HZ, FC = 25.0, 2.0
WEIGHT = 0.27, -0.17  # m: distance between the boots, and by how much the inside foot leads at 45 deg of tilt; the mean of skiers A to C


def second(x, fs):
    return np.gradient(np.gradient(x, 1 / fs, axis=0), 1 / fs, axis=0)


def motion():
    from edgehold.frames import qrot
    from edgehold.motion import Motion
    print("run | boots apart, m | fore-aft wander, m | distance read from the accelerations: all, sideways only, fore-aft only | lead of the inside foot, m")
    for p in sorted((DATA / "derived/gs").glob("[ABC]*.motion.npz")):
        m = Motion.load(p)
        fs = 1 / (m.t[1] - m.t[0])
        s = slice(*np.searchsorted(m.t, (m.turns[0]["t0"], m.turns[-1]["t0"])))
        x = qrot(m.q, np.broadcast_to([1.0, 0, 0], m.p.shape))
        h = lowpass(np.unwrap(np.arctan2(x[:, 0, 1], x[:, 0, 0])), fs, FC)
        left, ahead = np.stack([-np.sin(h), np.cos(h), 0 * h], 1), np.stack([np.cos(h), np.sin(h), 0 * h], 1)
        d = lowpass(m.p[:, 0] - m.p[:, 1], fs, FC)
        T, y = second(left, fs)[s], second(d, fs)[s]
        fit = lambda e: float(((T * e).sum(1) @ (y * e).sum(1)) / ((T * e).sum(1) @ (T * e).sum(1)))
        lead = []
        for q in m.turns:
            a, b = np.searchsorted(m.t, (q["t0"], q["t1"]))
            lead.append((d * ahead).sum(1)[a + (b - a) // 4:b - (b - a) // 4].mean() * (1 if q["dir"] == "left" else -1))
        print(f"{p.name[:2]} | {(d * left).sum(1)[s].mean():.2f} | {(d * ahead).sum(1)[s].std():.2f} | {(T * y).sum() / (T * T).sum():+.2f}, {fit(left[s]):+.2f}, {fit(ahead[s]):+.2f} | {np.mean(lead):.2f}")


def stretches(rec, clocks, att):
    pair = []
    for s in align.boots(rec):
        th, _ = align.to_host(clocks, s)
        pair.append([(q, th[q], s) for q in align.pieces(clocks, s) if th[q][-1] - th[q][0] > 6])
    for a in pair[0]:
        for b in pair[1]:
            t0, t1 = max(a[1][0], b[1][0]), min(a[1][-1], b[1][-1])
            if t1 - t0 < 8:
                continue
            e = np.linspace(t0, t1, int(np.ceil((t1 - t0) / 30)) + 1)
            for u, v in zip(e[:-1], e[1:]):
                t, out = np.arange(u, v, 1 / HZ), []
                for q, th, s in (a, b):
                    k = (th >= u - .5) & (th <= v + .5)
                    R = attitude.integrate(th[k], s.gyro[q][k] - np.nan_to_num(att[s.side].bias))
                    low = lambda x: np.stack([np.interp(t, th[k], c) for c in lowpass(x.reshape(len(x), -1), 1 / np.median(np.diff(th)), FC).T], 1)
                    out.append((low(np.einsum("nij,nj->ni", R, s.acc[q][k])), low(R).reshape(-1, 3, 3)))
                yield t, out


def score(rec):
    """(value, error): +1 if left is left, by the template WEIGHT. Unknown and fitted along: how the two sensors' frames differ and drift, both offsets, the lever arm, the clocks."""
    clocks = align.align(rec)
    att = attitude.attitude(rec, clocks)
    if any(not np.isfinite(a.axis).all() for a in att.values()):
        return None
    num = []
    for t, ((FL, RL), (FR, RR)) in stretches(rec, clocks, att):
        U, _, V = np.linalg.svd(FR.T @ FL)
        Q = (U @ np.diag([1, 1, np.sign(np.linalg.det(U @ V))]) @ V).T
        F, x, up = FR @ Q.T, RL @ att["left"].axis, FL.mean(0) / np.linalg.norm(FL.mean(0))
        n = np.linalg.eigh(x.T @ x)[1][:, 0]
        n = n * np.sign(n @ up) if abs(n @ up) > .8 else up
        left = np.cross(n, x)
        left /= np.linalg.norm(left, axis=1, keepdims=True)
        tilt = [np.interp(t, a.t[k], a.tilt[k]) if (k := np.isfinite(a.tilt) & np.isfinite(a.t)).sum() > 5 else np.zeros(len(t)) for a in att.values()]
        e = lowpass(np.mean(tilt, 0), HZ, FC)
        T, C, tau = WEIGHT[0] * second(left, HZ) + WEIGHT[1] * second(np.cross(left, n) * e[:, None], HZ), [], (t - t.mean()) / 10
        for i in np.eye(3):
            C += [np.cross(i, F), np.cross(i, F) * tau[:, None], RL @ i, RR @ i @ Q.T, second(RL @ i, HZ)]
        C.append(np.gradient(F, 1 / HZ, axis=0))
        k, sig = slice(12, -12), np.array([.2, .2, .5, .5, .05] * 3 + [.1])
        A = np.stack([c[k].ravel() for c in C], 1)
        H = np.linalg.pinv(np.vstack([A, np.diag(1 / sig)]))
        free = lambda v: v - A @ (H @ np.r_[v, np.zeros(len(sig))])
        y, T = free((FL - F)[k].ravel()), free(T[k].ravel())
        num.append((T @ y, T @ T, y @ y, len(t)))
    if not num:
        return None
    a = np.array(num).sum(0)
    b = a[0] / a[1]
    return b, np.sqrt((a[2] - b * a[0]) / (3 * a[3]) * HZ * .35 / a[1])


def signals():
    from days import band

    from edgehold.recording import read_skr
    from edgehold.sim import scenarios
    for f in ("boots/run1", "boots/run2", "leg/run1", "hrasko/bez-izolacie"):
        if (DATA / f"derived/{f}.skr").exists():
            print("real", f, "%+.2f +- %.2f" % (score(read_skr(DATA / f"derived/{f}.skr")) or (np.nan, np.nan)), flush=True)
    for source in ("drawn", "edited"):
        r = [score(band(scenarios.make(source, c, 1.0 if c != "healthy" else 0.0, k, 0, rate=104.0), k, red=True).recording) for c in ("healthy", "stem", "flat_inside") for k in range(6)]
        r = np.array([x for x in r if x])
        print(source, len(r), "runs: right sign", int((r[:, 0] > 0).sum()), "| right by more than twice the error", int((r[:, 0] > 2 * r[:, 1]).sum()), "| wrong by more than twice the error", int((r[:, 0] < -2 * r[:, 1]).sum()))


if __name__ == "__main__":
    globals()[sys.argv[1]]()
