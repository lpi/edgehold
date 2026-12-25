"""Which causes of a washing tail look alike from the boots? python -m edgehold.sim.skier.washout OUT.json [--core a] [--seeds 3] [--workers 5]

Every cause is put on the same skier on the same steeper slope, one number changed at a time (FAULTS in __init__.py). From each finished turn we take what
happened (tail slip) and what two boot sensors could in principle see (edge of both boots, turning of the boots, timing), all from the true motion, so
sensor errors come on top. This is our own model on core A: it can show that two causes give the same boot motion, not that real skiers do these things."""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

CASES = ("steep", "washout_edge", "washout_early", "washout_late", "washout_ahead", "washout_inside", "speed_only")
SEEN = ("extra_turn_deg", "edge_first_deg", "edge_second_deg", "edge_peak_at", "inside_over_outside", "turn_s")  # needs only boot attitude
TRUE = ("slip_first_deg", "slip_second_deg", "slip_growth_deg", "slip_from")


def features(m, turn):
    """One turn. Halves are halves of its duration; slip is the tail's angle to its own edge on the outside ski."""
    a, b = (m.t >= turn["t0"]) & (m.t < (turn["t0"] + turn["t1"]) / 2), (m.t >= (turn["t0"] + turn["t1"]) / 2) & (m.t < turn["t1"])
    w = a | b
    out = 1 if turn["dir"] == "left" else 0
    sp = np.linalg.norm(m.v, axis=2)
    slip = np.degrees(np.arctan2(m.slip[:, out], np.maximum(sp[:, out], 0.5)))
    N = np.maximum(np.einsum("tbi,tbi->tb", m.snow_force, m.n), 1.0)
    edge = np.abs(np.degrees(m.edge))
    yaw = np.abs(np.einsum("ti,ti->t", m.w[:, out], m.n[:, out]))
    mean = lambda x, k, b=out: float((x[k] * N[k, b]).sum() / N[k, b].sum())
    share = (m.t[w] - turn["t0"]) / (turn["t1"] - turn["t0"])
    gone = np.flatnonzero((slip[w] > 5) & (N[w, out] > 150))
    # turning beyond what edge and speed explain (#428): turn rate x cos(edge) stays level in a carve; its excess in the second half, in degrees
    q = yaw * np.cos(np.radians(edge[:, out]))
    q0 = np.median(q[a & (N[:, out] > 200)]) if (a & (N[:, out] > 200)).any() else np.nan
    extra = np.degrees(((yaw - q0 / np.cos(np.radians(edge[:, out])))[b]).sum() * m.t[1])
    return dict(slip_first_deg=mean(slip, a), slip_second_deg=mean(slip, b), slip_growth_deg=mean(slip, b) - mean(slip, a), slip_from=float(share[gone[0]]) if len(gone) else None,
                extra_turn_deg=float(extra), edge_first_deg=mean(edge[:, out], a), edge_second_deg=mean(edge[:, out], b), edge_peak_at=float(share[np.argmax(edge[w, out])]),
                inside_over_outside=float(edge[b, 1 - out].mean() / max(edge[b, out].mean(), 1)), turn_s=float(turn["t1"] - turn["t0"]), speed=mean(sp[:, out], w))


def one(job):
    from . import simulate
    case, s, seed, core, T = job
    row = dict(case=case, strength=s, seed=seed)
    try:
        m = simulate(case, s, seed, core, duration=T, base="steep" if case == "speed_only" else None)
    except RuntimeError as e:
        return row | dict(fall=str(e), turns=[])
    return row | dict(fall=m.meta["fall"], turns=[features(m, k) | dict(style=k["style"], slip_deg=k["slip_deg"]) for k in m.turns if not k["partial"]])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out")
    p.add_argument("--core", default="a"), p.add_argument("--seeds", type=int, default=3), p.add_argument("--workers", type=int, default=5), p.add_argument("--duration", type=float, default=14.0)
    p.add_argument("--strengths", default="0.3,0.8")
    a = p.parse_args()
    S = [float(x) for x in a.strengths.split(",")]
    jobs = [(c, s, k, a.core, a.duration) for k in range(a.seeds) for c in CASES for s in (S if c != "steep" else [0.0])]
    rows = []
    with ProcessPoolExecutor(a.workers) as ex:
        for f in as_completed([ex.submit(one, j) for j in jobs]):
            rows.append(f.result())
            json.dump(rows, open(a.out, "w"))
            print(json.dumps(rows[-1]), flush=True)


if __name__ == "__main__":
    main()
