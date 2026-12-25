"""Writes freeband.json: the numbers freeband's own checker (ios/tests/protocol/check_vectors.py, MIT) expects from its Swift code.
Usage: python make_freeband.py PATH_TO_FREEBAND. The checker is run as it is, with an empty answer on its input, and its table `want` is read."""
import io
import json
import pathlib
import sys

src = pathlib.Path(sys.argv[1]) / "ios/tests/protocol/check_vectors.py"
sys.stdin = io.StringIO("{}")
space = {"__name__": "check"}
try:
    exec(compile(src.read_text(), str(src), "exec"), space)
except (SystemExit, KeyError, AssertionError):
    pass
names = ["crc_123456789", "okm", "ccm_short", "ccm_long", "ctr", "nonce_cmd", "confirm_cmd", "session_frame", "battery_cmd"]
out = {"source": "freeband 67c43320 (MIT, (c) its authors, see ../NOTICE): expected values of ios/tests/protocol/check_vectors.py", **{n: space["want"][n] for n in names}}
pathlib.Path(__file__).with_name("freeband.json").write_text(json.dumps(out, indent=1) + "\n")
