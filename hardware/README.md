# hardware/

Printed boot mount for a Smart Band 10, parts list and bench tests, and for reference the drawings of a self-built recorder. **Never printed, never worn, no sensor in hand.**
Start with [docs/buying.md](../docs/buying.md) and [docs/build-guide.md](../docs/build-guide.md).

| Command | Does |
|---|---|
| `uv run hardware/mount.py --side left --set strap_w=45 ...` | the base for one measured boot, into `my-parts/` (not in git). `--side right` for the other. Prints which sizes were given and which are defaults |
| `uv run hardware/mount.py --watch 45 38 12 --name mywatch` | only an insert for another sensor, into `my-parts/` |
| `uv run hardware/mount.py` | all standard parts, for the default boot, into `parts/` |
| `uv run hardware/check.py` | the design: closed, wall thickness, collisions, fit. A few minutes |
| `uv run hardware/check.py hardware/my-parts` | your files, against the sizes they were made with |
| `xvfb-run -a uv run hardware/draw.py` | pictures of the mount |
| `uv run python hardware/draw_recorder.py` | wiring drawing |
| `uv run python hardware/bench.py` | six-face, full-turn and long-recording tests of a real sensor. `soak --band` for a sensor that keeps no copy |
| `python3 hardware/check_links.py` | opens every shop link again |
| `uv run pytest hardware` | tests of the scripts, and that guide, list and files agree. About 2 minutes |
