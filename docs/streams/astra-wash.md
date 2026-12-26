# Did the tail start to slide late?

Core A, three seeds per condition, frozen gains, 14 seconds per run. Each row counts complete turns only. A fall can remove the very turn of interest. Angles are degrees and speeds are m/s. Slip means signed outward tail motion relative to the edge. Slide measures attack under the boot. The numbers answer different questions.

The onset screen counts a single loaded sample. It can include ordinary release. The case names describe instructions given to the simulated skier. They cannot serve as labels for an actual wash-out. In particular, the second table has 18 positive screens in 34 speed controls.

```sh
uv run python -m edgehold.sim.skier.washout out/wash.json
uv run python -m edgehold.sim.skier.washout out/gentle.json --base carve --cases carve,washout_edge,washout_early,speed_only
uv run python -m edgehold.sim.skier.washout --read out/wash.json
uv run python -m edgehold.sim.skier.washout --read out/gentle.json
```

## Steep baseline

| Cause | Strength | Slip 1st half | Slip 2nd half | Worst turn | Largest slide, median / worst | Edge 1st / 2nd | Peak at | Turn s | Speed | Turns | Falls |
|---|---|---|---|---|---|---|---|---|---|---|---|
| steep | 0.0 | 11.1 | 2.7 | 5.4 | 7 / 10 | 26 / 23 | 0.47 | 1.90 | 9.6 | 18 | 0 of 3 |
| washout_edge | 0.3 | 13.3 | 3.9 | 5.6 | 9 / 10 | 28 / 21 | 0.39 | 2.11 | 10.3 | 7 | 0 of 3 |
| washout_edge | 0.8 | 13.5 | 5.6 | 6.6 | 14 / 15 | 28 / 7 | 0.21 | 3.91 | 11.7 | 5 | 0 of 3 |
| washout_early | 0.3 | 12.2 | 4.2 | 6.3 | 9 / 11 | 26 / 16 | 0.31 | 2.48 | 9.8 | 12 | 0 of 3 |
| washout_early | 0.8 | 14.5 | 5.6 | 6.8 | 14 / 16 | 28 / 8 | 0.26 | 3.94 | 12.2 | 5 | 0 of 3 |
| washout_late | 0.3 | 13.1 | 2.2 | 4.1 | 7 / 12 | 21 / 23 | 0.74 | 3.39 | 8.8 | 9 | 0 of 3 |
| washout_late | 0.8 | 12.4 | 2.0 | 3.2 | 8 / 15 | 15 / 26 | 0.72 | 4.39 | 8.6 | 6 | 0 of 3 |
| washout_ahead | 0.3 | 10.7 | 2.5 | 5.3 | 6 / 11 | 26 / 23 | 0.38 | 1.88 | 9.6 | 18 | 0 of 3 |
| washout_ahead | 0.8 | 10.8 | 2.6 | 5.6 | 8 / 13 | 27 / 22 | 0.41 | 1.90 | 9.5 | 18 | 0 of 3 |
| washout_inside | 0.3 | 11.1 | 2.8 | 6.2 | 7 / 10 | 24 / 26 | 0.51 | 1.91 | 9.5 | 18 | 0 of 3 |
| washout_inside | 0.8 | 9.3 | 1.9 | 4.5 | 6 / 10 | 23 / 27 | 0.50 | 1.92 | 9.6 | 16 | 1 of 3 |
| speed_only | 0.3 | 12.7 | 3.9 | 5.6 | 9 / 11 | 28 / 21 | 0.38 | 1.92 | 9.8 | 18 | 0 of 3 |
| speed_only | 0.8 | 14.8 | 5.4 | 6.4 | 9 / 11 | 30 / 22 | 0.37 | 2.05 | 10.8 | 16 | 0 of 3 |

Check the event before comparing causes. A first half within 2° of zero passes only the slip screen. A carve also needs the right radius. Late onset means the first sample above 5° with more than 150 N on the outside ski falls in the second half.

| Case | Strength | Turns | First half within ±2° | Slip grew | First half within ±2° and late onset |
|---|---|---|---|---|---|
| steep | 0.0 | 18 | 0 | 0 | 0 |
| washout_edge | 0.3 | 7 | 0 | 0 | 0 |
| washout_edge | 0.8 | 5 | 0 | 0 | 0 |
| washout_early | 0.3 | 12 | 0 | 0 | 0 |
| washout_early | 0.8 | 5 | 0 | 0 | 0 |
| washout_late | 0.3 | 9 | 0 | 0 | 0 |
| washout_late | 0.8 | 6 | 0 | 0 | 0 |
| washout_ahead | 0.3 | 18 | 0 | 0 | 0 |
| washout_ahead | 0.8 | 18 | 0 | 0 | 0 |
| washout_inside | 0.3 | 18 | 0 | 0 | 0 |
| washout_inside | 0.8 | 16 | 0 | 0 | 0 |
| speed_only | 0.3 | 18 | 0 | 0 | 0 |
| speed_only | 0.8 | 16 | 0 | 0 | 0 |

Slip and edge means use simulated snow loads. Separation below uses only ideal attitudes and known turn boundaries. Each cell gives balanced accuracy (runs scored). A dash means insufficient runs in one or both classes.

Strength 0.3: share of runs put with the right cause of two, with ideal boot attitudes

| | washout_edge | washout_early | washout_late | washout_ahead | washout_inside | speed_only |
|---|---|---|---|---|---|---|
| steep | 0.67 (6) | 0.67 (6) | 1.00 (6) | 0.67 (6) | 1.00 (6) | 0.83 (6) |
| washout_edge |  | 0.67 (6) | 1.00 (6) | 0.83 (6) | 0.83 (6) | 0.67 (6) |
| washout_early |  |  | 1.00 (6) | 0.83 (6) | 0.83 (6) | 0.50 (6) |
| washout_late |  |  |  | 1.00 (6) | 1.00 (6) | 1.00 (6) |
| washout_ahead |  |  |  |  | 0.83 (6) | 0.83 (6) |
| washout_inside |  |  |  |  |  | 0.83 (6) |

Strength 0.8: share of runs put with the right cause of two, with ideal boot attitudes

| | washout_edge | washout_early | washout_late | washout_ahead | washout_inside | speed_only |
|---|---|---|---|---|---|---|
| steep | 1.00 (6) | 1.00 (6) | 1.00 (6) | 0.67 (6) | 0.67 (6) | 1.00 (6) |
| washout_edge |  | 0.83 (6) | 1.00 (6) | 1.00 (6) | 1.00 (6) | 1.00 (6) |
| washout_early |  |  | 0.83 (6) | 0.83 (6) | 1.00 (6) | 0.83 (6) |
| washout_late |  |  |  | 1.00 (6) | 1.00 (6) | 1.00 (6) |
| washout_ahead |  |  |  |  | 1.00 (6) | 1.00 (6) |
| washout_inside |  |  |  |  |  | 1.00 (6) |

## Gentle carve baseline

| Cause | Strength | Slip 1st half | Slip 2nd half | Worst turn | Largest slide, median / worst | Edge 1st / 2nd | Peak at | Turn s | Speed | Turns | Falls |
|---|---|---|---|---|---|---|---|---|---|---|---|
| carve | 0.0 | 0.4 | 0.8 | 1.6 | 6 / 7 | 35 / 31 | 0.67 | 2.16 | 9.5 | 14 | 0 of 3 |
| washout_edge | 0.3 | 0.3 | 0.7 | 1.3 | 4 / 6 | 36 / 28 | 0.46 | 2.12 | 9.6 | 15 | 0 of 3 |
| washout_edge | 0.8 | 0.3 | 0.9 | 1.4 | 5 / 6 | 36 / 26 | 0.46 | 2.13 | 9.6 | 12 | 2 of 3 |
| washout_early | 0.3 | 0.3 | 1.1 | 2.0 | 4 / 6 | 36 / 26 | 0.43 | 2.13 | 9.7 | 14 | 1 of 3 |
| washout_early | 0.8 | 0.4 | 1.9 | 3.9 | 5 / 8 | 35 / 20 | 0.42 | 2.39 | 9.5 | 9 | 3 of 3 |
| speed_only | 0.3 | 0.3 | 1.1 | 2.1 | 5 / 8 | 39 / 27 | 0.40 | 1.95 | 10.1 | 17 | 0 of 3 |
| speed_only | 0.8 | 0.6 | 3.7 | 7.1 | 9 / 16 | 34 / 27 | 0.44 | 2.00 | 10.3 | 17 | 0 of 3 |

Check the event before comparing causes. A first half within 2° of zero passes only the slip screen. A carve also needs the right radius. Late onset means the first sample above 5° with more than 150 N on the outside ski falls in the second half.

| Case | Strength | Turns | First half within ±2° | Slip grew | First half within ±2° and late onset |
|---|---|---|---|---|---|
| carve | 0.0 | 14 | 14 | 13 | 4 |
| washout_edge | 0.3 | 15 | 15 | 12 | 1 |
| washout_edge | 0.8 | 12 | 12 | 11 | 3 |
| washout_early | 0.3 | 14 | 14 | 13 | 5 |
| washout_early | 0.8 | 9 | 9 | 9 | 8 |
| speed_only | 0.3 | 17 | 17 | 15 | 10 |
| speed_only | 0.8 | 17 | 17 | 17 | 8 |

Slip and edge means use simulated snow loads. Separation below uses only ideal attitudes and known turn boundaries. Each cell gives balanced accuracy (runs scored). A dash means insufficient runs in one or both classes.

Strength 0.3: share of runs put with the right cause of two, with ideal boot attitudes

| | washout_edge | washout_early | speed_only |
|---|---|---|---|
| carve | 0.50 (6) | 0.67 (6) | 0.67 (6) |
| washout_edge |  | 0.67 (6) | 0.67 (6) |
| washout_early |  |  | 0.50 (6) |

Strength 0.8: share of runs put with the right cause of two, with ideal boot attitudes

| | washout_edge | washout_early | speed_only |
|---|---|---|---|
| carve | 0.67 (6) | 1.00 (6) | 1.00 (6) |
| washout_edge |  | 0.67 (6) | 0.83 (6) |
| washout_early |  |  | 0.83 (6) |
