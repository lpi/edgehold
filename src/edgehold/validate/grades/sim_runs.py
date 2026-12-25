"""Long runs of the physics skier (b1-skier-sim, core A) as a third motion source: python -m edgehold.validate.grades.sim_runs OUT [JOBS]
About 15 s of processor time per second of skiing, so on the cloud machine. Finished files are kept: run it again to go on."""
import json
import pathlib
import sys
import time
from concurrent.futures import ProcessPoolExecutor

SECONDS = 60.0
CASES = {"carve": ("healthy", 0.0, dict(conditions="carve")), "skid": ("healthy", 0.0, dict(conditions="skid")), "brake": ("brake_on_purpose", 0.5, {})}


def one(job):
    out, name, skier, run = job
    from edgehold.sim import scenarios as sc
    from edgehold.sim.scenarios.library import write
    f = pathlib.Path(out) / f"{name}-{skier}-{run}.motion.npz"
    if f.exists():
        return f"{f.name} is there"
    case, strength, more = CASES[name]
    t = time.time()
    try:
        m = sc.make("simulated", case, strength, seed=skier, run=run, duration=SECONDS, **more)
    except Exception as e:
        return f"{f.name} failed: {type(e).__name__}: {e}"
    tmp = f.with_name("tmp-" + f.name)
    write(m, tmp)
    tmp.rename(f)
    return f"{f.name}: {m.t[-1]:.0f} s, {len(m.turns)} turns, {json.dumps(m.meta['truth']['styles'])}, fall {m.meta['fall']}, {time.time() - t:.0f} s"


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(out, n, s, r) for s in (0, 1) for r in range(3) for n in CASES]
    with ProcessPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 5) as ex:
        for line in ex.map(one, jobs):
            print(line, flush=True)
