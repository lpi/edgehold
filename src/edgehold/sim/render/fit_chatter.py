"""Where the numbers in chatter.py come from: python -m edgehold.sim.render.fit_chatter. Underfoot sensor of Beuken runs 4 and 5 (Apache 2.0, development runs), on the ski."""
import numpy as np
from scipy.signal import butter, sosfiltfilt, welch

EDGES = (8, 16, 31.5, 63, 125, 250, 340)


def main():
    from edgehold.data import beuken
    from edgehold.data.manifest import load
    fs, bands, crest, level = 700.0, [], [], []
    for r in load("beuken"):
        s = r.recording.stream("right", "ski", 0.0)
        R = beuken.to_ski(beuken.sensor_of(s))
        for g in s.segments():
            t = s.t[g]
            u = np.arange(t[0], t[-1], 1 / fs)
            if len(u) < 4 * fs:
                continue
            x = np.hstack([np.stack([np.interp(u, t, c) for c in (y[g] @ R.T).T], 1) for y in (s.acc / 9.81, np.degrees(s.gyro))])
            h = sosfiltfilt(butter(4, EDGES[0], "high", fs=fs, output="sos"), x, axis=0)
            for i in range(0, len(u) - int(4 * fs) + 1, int(4 * fs)):
                w = h[i:i + int(4 * fs)]
                if np.sqrt((w[:, :3] ** 2).sum(1).mean()) < 0.15:  # standing or on the lift
                    continue
                f, p = welch(w, fs, nperseg=1400, axis=0)
                df = f[1] - f[0]
                bands.append([p[(f >= a) & (f < b)].sum(0) * df for a, b in zip(EDGES[:-1], EDGES[1:])])
                rms = np.sqrt((w ** 2).mean(0))
                level.append(rms)
                crest.append(np.percentile(np.abs(w), 99.9, axis=0) / rms)
    b, level = np.sqrt(np.mean(bands, 0)), np.array(level)
    print(len(level), "windows of 4 s while moving. Band rms, g then deg/s, columns x y z x y z:")
    for a, z, row in zip(EDGES[:-1], EDGES[1:], b):
        print(f"  {a:5g}-{z:<5g}", row.round(4).tolist())
    print("spread of the window level, SD of its log:", np.log(level / np.exp(np.log(level).mean(0))).std(0).round(2).tolist())
    print("99.9th percentile over rms, median window (3.29 for plain Gaussian noise):", np.median(crest, 0).round(2).tolist())


if __name__ == "__main__":
    main()
