"""One set of compiler options for the whole core. Strict arithmetic, no fast maths. With it the compiler may reorder sums, and does so differently for code compiled in this process,
loaded from the disk cache, or a mix of both. The simulated skier is chaotic: one rounding becomes 10 cm after a few seconds, and another run falls (gs-lock, board #598).
Strict code gives the same bits every time and costs nothing measurable.

numba's disk cache looks only at the file a function is in. The kernel has the contact law compiled into it, so a change of contact.py alone would leave old
machine code in use without a word. Hence the stamp: if any source file of this package changed, its cached machine code is thrown away before use."""
import hashlib
import os
import pathlib

from numba import njit

HERE = pathlib.Path(__file__).parent


def _drop_stale_cache():
    stamp = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(HERE.glob("*.py")))).hexdigest()
    f = HERE / "__pycache__" / "sources.sha256"
    try:
        if f.exists() and f.read_text() == stamp:
            return
        f.parent.mkdir(exist_ok=True)
        for p in f.parent.glob("*.nb[ci]"):
            p.unlink(missing_ok=True)
        tmp = f.with_suffix(f".{os.getpid()}")
        tmp.write_text(stamp)
        tmp.replace(f)
    except OSError:
        pass  # a read-only installation: numba then does without a cache too


_drop_stale_cache()
jit = njit(cache=True, error_model="numpy", fastmath=False)
