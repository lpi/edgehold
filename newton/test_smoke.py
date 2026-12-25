"""CPU smoke test, no GPU: newton/.venv/bin/python -m pytest -q newton/test_smoke.py   (compiles Warp kernels the first time: a few minutes)"""
import math

import pytest

pytest.importorskip("newton")
import joints
import mpm


def test_elastic_column_small():
    """4 x 4 x 8 cells only, so 10 %. The real gate is 5 % at the settings of the snow runs (LIMITS.md)."""
    r = mpm.run(test="column", device="cpu", dx=2.5, dt=0.1, E=1e6, slice=10.0, length=10.0, height=20.0)["result"]
    assert r["finite"] and abs(r["slope"] - 1) < 0.1, r


def test_cut_pushes_back():
    r = mpm.run(test="cut", device="cpu", dx=5.0, dt=0.2, E=1e6, slice=20.0, height=20.0, travel=20.0, depth=5.0, ys=2e4)["result"]
    s, PH, PV = zip(*r["curve_mm_kPa"])
    assert r["finite"] and max(PH) > 5 and max(PV) > 5


def test_pendulum_and_exact_side():
    x = joints.compare("single", [joints.ROD(2.0, 0.6)], joints.G, joints.Y, 832)[0]
    assert math.isclose(x["f_exact"], math.sqrt(1.5 * joints.G / 0.6) / 2 / math.pi, rel_tol=1e-9)   # closed form of a hanging rod
    assert abs(x["err_f"]) < 0.01
