# Predictions filed before any ski day

Filed on 25 December 2026 by b1-val-snow for rung `r3c.track_depth` (limit: 25 % after subtracting the reading error). Nobody had measured a track when these files were made.
Do not edit a file after the first ski day. A better model gets a new file with a date.

| File | What |
|---|---|
| `prints.csv` | Standing prints at 15, 25 and 40° and the plate test at 45°. Rigid strip, closed form |
| `grooves_a.csv`, `grooves_b.csv` | Carved grooves under the boot at 20 to 65° and 500, 900 and 1400 N on one ski, one file per core. A missing file means that core was not available |
| `make.py`, `plots.py` | How they were made |

- **Loads are along the base normal**, not vertical. **Depth** is that of the edge under the boot below the untouched surface. For the prints, load is per metre of contact.
- **Width**: `width_base_mm` is the sloping side only, `width_total_mm` adds the steep side. Both assume a clean groove with sharp shoulders. Real shoulders crumble, so expect wider.
- **reading** is the open question of rung 2, how much pressure snow can take: `plateau` as the simulator has it today (0.40, 0.086 and 0.094 MPa for race, recreational and spring), `plate` as Federolf's plate tests suggest (1.3, 0.30, 0.07 MPa), `none` without a limit.
- `low` and `high`: hardness and ceiling halved and doubled, for grooves also stiffness halved and doubled and 61 instead of 81 nodes, combined as if independent. This is the ignorance about one piste, not the range of all snows.

**Use grooves at 40° of edge or less.** There the two cores agree within 10 % at 900 N, except on spring snow at 40° (up to 18 %). Above that the same law allows two steady states, ski level or nose up, and the cores pick different ones: at 50° on recreational snow core A says 11.8 mm and core B 7.9.
Those rows are kept, but they are not a fair test of the snow.

**What decides the question.** On recreational snow at 40° and 900 N the three readings give 7.7 mm (`plateau`, both cores), 4.7 to 4.9 mm (`plate`) and 4.0 to 4.1 mm (`none`). `plateau` stands apart from the other two, but its band (6.3 to 18.3 mm) still
touches theirs, so one groove is not enough. On race and spring snow the three nearly agree and grooves cannot decide. How depth grows with load decides better, and the plate test decides best: `prints.csv` at 45°, 2700 N per metre, recreational: 22 mm, 7.3 mm or 4.9 mm.
