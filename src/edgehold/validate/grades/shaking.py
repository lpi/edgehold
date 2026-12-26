"""How hard do skis, legs and boot shafts shake in the recordings we hold?     python -m edgehold.validate.grades.shaking

Strength (rms of all three axes, mean taken off, 2 s windows) in frequency bands: acceleration in g, turning in deg/s. Different people, snow and sensors, and nobody knows whether the slower
sensors smooth before they thin out. If they do not, faster shaking has folded into these bands. So this cannot say what a boot does to a ski's vibration; it only shows what we may not claim."""
import numpy as np

from ...data import beuken
from ...data.manifest import load
from .fifty import underfoot

G = 9.80665
BANDS = [(.3, 3), (5, 12), (12, 25), (25, 45), (45, 100), (100, 350)]


def bands(s, t0, t1, edges=BANDS):
    """[(acceleration), (turning)] per band between two times; None above half the rate."""
    fs = 1 / np.median(np.diff(s.t))
    n = int(2 * fs)
    w, f = np.hanning(n), np.fft.rfftfreq(n, 1 / fs)
    out = []
    for x in (s.acc / G, None if s.gyro is None else np.degrees(s.gyro)):
        p = []
        for q in s.segments() if x is not None else ():
            for i in range(q.start, q.stop - n + 1, n // 2):
                if s.t[i] >= t0 and s.t[i + n - 1] <= t1:
                    v = x[i:i + n] - x[i:i + n].mean(0)
                    p.append((2 * np.abs(np.fft.rfft(v * w[:, None], axis=0)) ** 2).sum(1) / (n * (w @ w)))
        out.append([float(np.sqrt(np.mean(p, 0)[(f >= a) & (f < b)].sum())) if p and b <= fs / 2 * 1.02 else None for a, b in edges])
    return out


def show(name, v):
    say = lambda x, p: " ".join("    -" if q is None else f"{q:5.{p}f}" for q in x)
    print(f"{name:32s} g: {say(v[0], 2)}   deg/s: {say(v[1], 0)}", flush=True)


def main():
    print("bands, Hz:", BANDS)
    for r in ("run4", "run5", "run6", "run7", "run8", "run9", "run10"):
        s = underfoot(load("beuken", only=r, seen=int(r[3:]) in beuken.LOCKED)[0])
        show(f"beuken {r}, ski", bands(s, s.t[0] + 20, s.t[-1] - 20))
    for seen in (False, True):
        it = load("hrasko", seen=seen)[0]
        for s in it.recording.streams:
            v = [bands(s, a, b) for (a, b), no in zip(it.meta["run_times"], it.meta["not_runs"]) if not no]
            show(f"hrasko {it.name} {s.side}, ski", [[None if x[k][j] is None else float(np.median([y[k][j] for y in v])) for j in range(len(BANDS))] for k in (0, 1) for x in v[:1]])
    for it in load("leg"):
        for s in it.recording.streams:
            show(f"leg {it.name} {s.side}, above ankle", bands(s, s.t[0] + 30, s.t[-1] - 30))
    for it in load("boots"):
        a, b = it.meta["run_times"][0]
        for s in it.recording.streams:
            show(f"boots {it.name} {s.side}, cuff", bands(s, s.t[0] + a, s.t[0] + b))


if __name__ == "__main__":
    main()
