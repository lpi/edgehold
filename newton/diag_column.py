"""Why is the elastic column too soft? Small columns on the CPU, one process per line of settings."""
import json, sys, warnings
warnings.filterwarnings("ignore")
from concurrent.futures import ProcessPoolExecutor

P = dict(height=10.0, solver="gauss-seidel", cbasis="pic", sbasis="P1d")
CASES = [dict(P, jitter=0.0), dict(P, tol=1e-9, iters=2000), dict(P, ppc=3), dict(P, sbasis="Q1d"), dict(P, scheme="gimp"), dict(P, dt=0.02), dict(P, E=5e6),
         dict(P, cbasis="S2"), dict(P, jitter=0.25), dict(P, sbasis="P0", scheme="gimp"), dict(P, jitter=0.0, ppc=3), dict(P, height=30.0), dict(P, sbasis="pic"), dict(P, vbasis="B2")]


def one(k):
    import mpm
    try:
        r = mpm.run(test="column", device="cpu", slice=3.0, length=3.0, **k)["result"]
    except Exception as e:
        r = dict(error=repr(e)[:300])
    return k, r


if __name__ == "__main__":
    one(dict(height=2.0))          # compile once, before the workers start
    with ProcessPoolExecutor(5) as ex, open(sys.argv[1], "w") as f:
        for k, r in ex.map(one, CASES):
            f.write(json.dumps(dict(settings=k, result=r)) + "\n"), f.flush()
            print(k, "slope", round(r.get("slope", -1), 3), "through 0", round(r.get("slope0", -1), 3), r.get("error", ""), flush=True)
            for l in r.get("layers", []):
                print("    ", l)
