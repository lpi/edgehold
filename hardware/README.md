# hardware/

Printed boot mount, recorder drawings, parts list and bench tests. **Never printed, never worn, no sensor in hand.**
Start with [docs/buying.md](../docs/buying.md) and [docs/build-guide.md](../docs/build-guide.md).

| Command | Does |
|---|---|
| `uv run hardware/mount.py` | writes all parts to `parts/` (STL, STEP). `--set` for your boot, `--watch` for your sensor |
| `uv run hardware/check.py` | geometry: closed, wall thickness, collisions, fit. A few minutes |
| `xvfb-run -a uv run hardware/draw.py` | pictures of the mount |
| `uv run python hardware/draw_recorder.py` | wiring drawing |
| `uv run python hardware/bench.py` | six-face, full-turn and long-recording tests of a real sensor |
| `python3 hardware/check_links.py` | opens every shop link again |
| `uv run pytest hardware` | tests of the bench script, and that guide, list and files agree |
