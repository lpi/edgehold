# Predictions filed before any ski day

For rung `r3c.track_depth` (limit: 25 % after subtracting the reading error). Nobody had measured a track when these files were made. Do not edit a file after the first ski day. A better model gets a new file with a date.

## The set that counts: 26 December 2026, b2-val-snow

| File | What |
|---|---|
| `pressing_ceiling.json` | The preset behind the reading `filed`: hardness, ceiling and angle rule, fitted on one racing piste. Committed before it was scored on anything else |
| `plate_2026-12-26.csv` | The plate test: depth at 5, 10, 20 and 40 kg on three snows and three readings, and what 12 readings can tell |
| `prints_2026-12-26.csv` | Standing prints at 15, 25 and 40°, and the plate at 45° |
| `grooves_a_2026-12-26.csv`, `grooves_b_2026-12-26.csv` | Carved grooves under the boot, one file per core. A missing file means that core was not ready |

**Three readings of one open question: how much pressure can snow take?**

| Reading | Race | Recreational | Spring |
|---|---|---|---|
| `plateau`, the simulator today | 0.40 MPa | 0.086 | 0.094 |
| `filed`, from Federolf's plate, shown at 45° | 1.43 | 0.39 | 0.097 (his ski hall; nobody pressed a plate into spring snow) |
| `none` | no limit | no limit | no limit |

**The plate decides, because one number does not depend on how hard the snow is: depth at 40 kg divided by depth at 5 kg.** Without a ceiling it is 2.8 on any snow. With one it is larger.

| | `none` | `filed` | `plateau` | Share of made-up tests that see a ceiling (`filed` / `plateau`) |
|---|---|---|---|---|
| recreational | 2.8 | 4.9 (2.8 to 7.4) | 7.6 (5.6 to 24) | 93 % / 100 % |
| race | 2.8 | 3.2 (2.8 to 6.1) | 4.4 (2.8 to 7.2) | 7 % / 82 % |
| spring | 2.8 | 6.8 (3.8 to 27) | 5.5 (2.9 to 25) | 100 % / 100 % |

- Brackets: hardness and ceiling halved and doubled. Made-up tests: 12 readings, 0.5 mm reading error, 15 % from spot to spot, hardness and ceiling both free in the fit.
- **How to read the result.** Fit hardness and ceiling to the 12 readings. On ordinary piste a ceiling of 0.08 to 0.09 MPa supports the simulator of today, 0.33 to 0.49 the filed preset (5 to 95 % of the made-up tests). Anything else is a new number for that snow.
- On race snow the filed ceiling cannot be reached by hand. "No ceiling seen" there supports neither `filed` nor `none`.

## How to read all files

- **Loads are along the base normal**, not vertical. **Depth** is that of the edge under the boot below the untouched surface. For prints and plate, load is per metre of contact.
- **Width**: `width_base_mm` is the sloping side only, `width_total_mm` adds the steep side. Both assume sharp shoulders. Real shoulders crumble, so expect wider.
- `low` and `high`: hardness and ceiling halved and doubled, for grooves also stiffness halved and doubled and 61 instead of 81 nodes, combined as if independent. This is the ignorance about one piste, not the range of all snows.
- **Use grooves at 40° of edge or less.** Above that the same law allows two steady states, ski level or nose up.

## The first set: 25 December 2026, b1-val-snow

`prints.csv`, `grooves_a.csv`, `grooves_b.csv`. Kept unchanged. Its reading `plate` had 1.3, 0.30 and 0.07 MPa without the rule for the edge angle, and its grooves come from core A before its repair.

`make.py` makes the dated files, `plots.py` the figures.
