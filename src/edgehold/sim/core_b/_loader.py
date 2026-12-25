"""Compile and load the C++17 shared library for core B via ctypes."""
from __future__ import annotations

import ctypes
import hashlib
import os
import pathlib
import subprocess

PKG_DIR = pathlib.Path(__file__).resolve().parent
CPP_DIR = PKG_DIR / "cpp"
BUILD_DIR = PKG_DIR / "build"

BUMP_CB_TYPE = ctypes.CFUNCTYPE(ctypes.c_double, ctypes.c_double, ctypes.c_double)

_LIB: ctypes.CDLL | None = None
_LIB_KEY: str | None = None


def _source_hash() -> str:
    h = hashlib.sha256()
    for p in sorted(CPP_DIR.glob("*")):
        if p.is_file() and p.suffix in (".cpp", ".hpp", ".h"):
            h.update(p.name.encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def load_lib(sanitize: bool | None = None) -> ctypes.CDLL:
    global _LIB, _LIB_KEY
    if sanitize is None:
        sanitize = os.environ.get("EDGEHOLD_CORE_B_SANITIZE", "0") == "1"
    tag = f"{_source_hash()}_{'san' if sanitize else 'opt'}"
    if _LIB is not None and _LIB_KEY == tag:
        return _LIB

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    so_path = BUILD_DIR / f"libcore_b_{tag}.so"
    if not so_path.exists():
        tmp_path = BUILD_DIR / f"libcore_b_{tag}.{os.getpid()}.tmp.so"
        srcs = [str(p) for p in sorted(CPP_DIR.glob("*.cpp"))]
        cmd = [
            "g++",
            "-std=c++17",
            "-shared",
            "-fPIC",
            "-Wall",
            "-Wextra",
            "-Wpedantic",
            "-Werror",
            f"-I{CPP_DIR}",
        ]
        if sanitize:
            cmd += ["-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined"]
        else:
            cmd += ["-O2"]
        cmd += srcs + ["-o", str(tmp_path), "-lm"]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"Failed to compile core B C++ library:\n{proc.stderr}")
        os.replace(tmp_path, so_path)

    lib = ctypes.CDLL(str(so_path))
    _bind_signatures(lib)
    _LIB = lib
    _LIB_KEY = tag
    return lib


def _bind_signatures(lib: ctypes.CDLL) -> None:
    c_d = ctypes.c_double
    c_i = ctypes.c_int
    c_dp = ctypes.POINTER(c_d)
    c_vp = ctypes.c_void_p

    lib.core_b_strip.argtypes = [
        c_d, c_d, c_d, c_d,
        c_d, c_d, c_d, c_d, c_d, c_d, c_d, c_i,
        c_i, c_dp, c_dp,
        c_dp, c_dp,
    ]
    lib.core_b_strip.restype = None

    lib.core_b_strip_path.argtypes = [
        c_i, c_dp, c_dp, c_dp, c_d,
        c_d, c_d, c_d, c_d, c_d, c_d, c_d, c_i,
        c_i, c_dp, c_dp,
        c_dp, c_dp, c_dp,
    ]
    lib.core_b_strip_path.restype = None

    lib.core_b_create.argtypes = [
        c_dp,
        c_d, c_d, c_d, c_d, c_d, c_d, c_i,
        c_i, c_dp, c_dp,
        c_dp, c_vp,
        c_i, c_i, c_d,
    ]
    lib.core_b_create.restype = c_vp

    lib.core_b_destroy.argtypes = [c_vp]
    lib.core_b_destroy.restype = None

    lib.core_b_trial.argtypes = [
        c_vp,
        c_dp, c_dp, c_dp, c_dp, c_dp, c_dp,
        c_d, c_i,
        c_dp, c_dp,
        c_dp, c_dp, c_dp,
        c_dp, c_dp,
    ]
    lib.core_b_trial.restype = None

    lib.core_b_commit.argtypes = [c_vp]
    lib.core_b_commit.restype = c_i

    lib.core_b_get_state.argtypes = [c_vp, c_dp, c_dp, c_dp]
    lib.core_b_get_state.restype = None

    lib.core_b_diagnostics.argtypes = [c_vp, c_dp, c_dp, c_dp, c_dp]
    lib.core_b_diagnostics.restype = None

    lib.core_b_compaction_slice.argtypes = [c_vp, c_d, c_d, c_d, c_d, c_i]
    lib.core_b_compaction_slice.restype = c_d

    lib.core_b_track_depth.argtypes = [c_vp, c_i, c_dp, c_dp, c_d, c_dp]
    lib.core_b_track_depth.restype = None

    lib.core_b_beam_tests.argtypes = [c_dp, c_i, c_d, c_dp, c_dp]
    lib.core_b_beam_tests.restype = None

    lib.core_b_steady_carve.argtypes = [
        c_d, c_d, c_d, c_d, c_dp,
        c_d, c_d, c_d, c_d, c_d, c_d, c_i,
        c_i, c_dp, c_dp,
        c_i, c_d,
        c_dp, c_dp, c_dp, c_dp, c_dp, c_dp,
    ]
    lib.core_b_steady_carve.restype = None

    lib.core_b_steady_skid.argtypes = [
        c_d, c_d, c_d, c_d, c_dp,
        c_d, c_d, c_d, c_d, c_d, c_d, c_i,
        c_i, c_dp, c_dp,
        c_i, c_d,
        c_dp, c_dp, c_dp, c_dp, c_dp, c_dp,
    ]
    lib.core_b_steady_skid.restype = None
