# Third-party notices

Edgehold is licensed under [Apache-2.0](LICENSE). This page lists what comes from others or is derived from their data.

## Included code and test values

**freeband**, https://github.com/cobanov/freeband, commit 67c43320, MIT License, Copyright (c) 2026 Mert Cobanov. `bandtool/vectors/freeband.json` holds nine expected values computed by its checker. No code was copied. The full licence text is in
[bandtool/NOTICE](bandtool/NOTICE).

**Published test values** in `bandtool/tests/test_crypto.py`: RFC 5869, RFC 4231, NIST SP 800-38A and 800-38C, and the check value of CRC-16/ARC.

## Included numbers and pictures made from open data

We changed all of these: converted, cut, fitted, averaged or drew them.

| Source | Licence | What is here |
|---|---|---|
| Hladnik et al., giant slalom of five instructors, https://zenodo.org/records/18468439 and https://zenodo.org/records/22125670, paper doi 10.1371/journal.pone.0347192 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | results of rungs r4b and r5e; pictures in `docs/streams/b1-skier-tracking`, `tests/render/figures`, `tests/scenarios/figures/edited.png`, `validation/endtoend`, `validation/results` |
| A. Procházka and H. Charvátová, leg sensors with timed turns, https://zenodo.org/records/22068548, doi 10.1109/ACCESS.2025.3562686 | CC BY 4.0 | results of rung r5b; `validation/grades/real.md` and `real.png` |
| L. Beuken et al., sensors along a ski, https://www.kaggle.com/datasets/leopoldbeuken/distributed-imu-sensors-on-an-alpine-ski, doi 10.3390/s24061805 | [Apache-2.0](LICENSE) | results of rung r5a; pictures in `docs/streams/b1-vibration`; `script.npz` and `prediction.json` in `src/edgehold/sim/roughness` |
| Scores of a commercial sensor, https://zenodo.org/records/23233863 | CC BY 4.0 | a few averages in `docs/` |
| Reid et al. 2020, doi 10.3389/fspor.2020.00025 | CC BY 4.0 | `data/digitised/reid2020_fig6.csv`, points read from figure 6 |
| Thorwartl et al. 2023, Sensors 23:3997 | CC BY 4.0 | `data/digitised/thorwartl2023_curvature.csv`, read from figure 3a |
| Thorwartl et al. 2023, Sensors 23:3997 | CC BY 4.0 | `data/digitised/thorwartl2023_states.csv`, read from figure 3 |
| Thorwartl et al. 2021, Sensors 21:4848 | CC BY 4.0 | `data/digitised/thorwartl2021_bench.csv`, read from figures 5a and 6 |

## Used here, not included

- **Data without a licence.** Three sets were analysed on our computers: phone recordings with turn labels (SkiTurnDetection), sensors on two skis (ski-imu-analysis) and sensors on two boots (ski_coach). Neither their files nor extracts are here, only
  our own scores and averages, file names and checksums. See [data/SOURCES.md](data/SOURCES.md).
- **Points read from papers for which we found no licence to pass them on**: Federolf 2005 (doi 10.3929/ethz-a-005035869), Mössner et al. 2006 and 2013 (doi 10.3189/2013JoG13J031), Tada and Kobayashi 2005. Single values are quoted with their source. The tables are left out.
- **Read for facts only.** Gadgetbridge, AstroBox and miband9-imu-recovery (AGPL-3.0), my-band and band9-rust-ios (no licence). No code was taken. Which fact came from where: [docs/streams/band-desk.md](docs/streams/band-desk.md).
- **slope**, https://github.com/Forestierr/slope, MIT: used as a baseline to compare with. No code was taken.

## Downloaded by scripts, each under its own licence

Pyodide (MPL-2.0), CPython (PSF-2.0) and numpy (BSD-3-Clause) by `webengine/fetch_pyodide.py`; arduino-cli and Seeed's board package by `firmware/build.sh`; Python packages by `uv`, listed in the `uv.lock` files; Playwright (Apache-2.0) by `npm`.
A built iPhone app contains Pyodide, CPython and numpy, so whoever passes one on must include their notices.

## Names

Carv is a product of Motion Metrics. Xiaomi, Mi Fitness and Smart Band are names of Xiaomi. Other names belong to their owners. Edgehold is not affiliated with or endorsed by any of them.
