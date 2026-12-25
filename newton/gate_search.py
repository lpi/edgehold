"""Search for settings at which the elastic column (and then the punch) is right. Every try is appended to results/gate_search.jsonl."""
import json, sys, warnings
warnings.filterwarnings("ignore")
from mpm import run
out = "newton/results/gate_search.jsonl"
for line in sys.stdin:
    if not line.strip():
        continue
    kw = eval(f"dict({line})")
    try:
        r = run(**kw)["result"]
    except Exception as e:
        r = dict(error=repr(e)[:300])
    keep = {k: r[k] for k in ("force_N", "exact_N", "slope", "pressure_kPa", "ratio", "particles", "step_ms", "steps", "gpu_MiB", "error") if k in r}
    open(out, "a").write(json.dumps(dict(settings=kw, result=keep)) + "\n")
    print(line.strip(), "->", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in keep.items() if k in ("slope", "ratio", "step_ms", "error", "force_N")}, flush=True)
