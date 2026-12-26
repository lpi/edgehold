# b1-data: open data, ready to use

## What works

All four planned sets convert, and so does a fifth we found. Development data only, unless a lock is opened the official way.

```
python -m edgehold data check          # any FAIL gives exit code 1
python -m edgehold data convert leg    # or boots, beuken, hrasko, phone
python -m edgehold data table

from edgehold.data.manifest import load
for r in load("phone"): r.name, r.recording, r.labels, r.meta
```

| Set | Open part | Used by |
|---|---|---|
| `leg` | 3 runs, 462 turns timed from video | b1-turns, b1-sensor-model (loss pattern) |
| `boots` | 2 runs, a sensor on each boot, 24.8 Hz | tried here with b1-turns' code |
| `beuken` | runs 4 and 5, ten sensors along a ski | b1-vibration, rung r5a |
| `hrasko` | 1 session, 9 runs, a sensor on each ski (a second session of 9 runs since its lock was used) | b1-attitude, rung r5c |
| `phone` | 49 recordings, 883 turns, by style and skier | merged by b1-turns; its rung was not committed when this was written |

`data/SOURCES.md` has sources, licences, checksums, traps, and the record of what we searched and could not open.

## What we found out about the data

Each of these would have given a wrong answer without an error message.

| Set | Fault | How we know |
|---|---|---|
| leg | "100 Hz" is 99.0 to 99.3 Hz | host clock in the same file |
| leg | the Bluetooth units lost 0.1 to 0.5 s of samples every 154 s, hidden by the counter | found by b1-turns. The steady interval shows it is real, and the legs' impacts line up afterwards |
| leg | label "L" is the switch into a **right** turn | paper Fig. 1b, yaw on both legs, watch heading. 84 and 92 % of labels fall within 250 ms of that switch |
| phone | vectors are stored z, y, x, a left-handed frame | "up" turns against the gyro in all 49 open files, and with it after reordering |
| boots | the app swapped two axes of one accelerometer; its left and right are reversed | gyro axes of both boots; yaw about vertical |
| beuken | range is ±32 g and ±250 °/s, not the paper's 16 g and 2000 °/s; sensors are numbered from the binding outwards | the data stop there; lever-arm fit |
| hrasko | sample times are made up, but the rate is right: 100.00 ± 0.01 Hz | yaw rate against GPS heading, nine runs |
| hrasko | the clocks of the two skis are not tied: left 0.05 s late in one session, 0.05 s early in the other. (Corrected on 26 December 2026. The 0.13 s that stood here came from a yaw axis bent by a bad accelerometer) | yaw and roll rate of both skis, SD 0.02 s |

## A first look at real boots

b1-turns' code (branch at 8372881) ran on the `boots` recordings without changes. Inside the window the app marks as the run it found 18 and 15 turns, the same numbers as the app. Turn middles differ by 0.53 s (SD 0.41) and 0.36 s
(SD 0.12). Two programs agree on the count. There is no video, so nobody knows whether the count is right.

## My mistakes, corrected

- The first leg version (8e0d2fb) put one straight line through time stamps with hidden losses, and called the labels apexes. Both were wrong. b1-turns caught them; dba2664 fixes them.
- I called the Hrasko gyro scale uncertain by 15 %. b1-attitude's GPS check is much better evidence: right within a few percent on the left unit.

## What does not work, or is not known

- The camera offsets of `leg` were fitted on all turns. They line data up; they cannot test a constant delay. In run 3 the legs were told apart by their signal only.
- Losses under 0.08 s in `leg` and `boots` would be missed. A loss is placed after the last sample that proves the old timing, which can be wrong by the length of a radio stall.
- `skipose` and `ski_sense` are listed but not converted. The first needs its joint order worked out, the second a package we do not have.
- The locked parts of `hrasko` and `phone` were not opened by this stream. `hrasko` did hold a surprise: two of its eleven intervals are no runs (docs/streams/b2-real-data.md).
- The licence check compares whole files, lines of numbers and the source named in a recording. It would miss data that was rounded or rearranged first. It looks at tracked files, not at old commits.
- Harvard Dataverse is only partly searched. IEEE DataPort needs a login.

## Leads nobody has followed

1. IEEE DataPort 10.21227/e3jv-7t50 (CC BY 4.0) has foot pressure of 27 beginner and intermediate snowplough skiers on a simulator. A free account is needed to fetch it.
2. The phone recordings have no licence where we got them, but the same group published them again under MIT. Whether to treat them as MIT is undecided.
3. Three groups with sensors on both boots offer their data on request. Nobody has written to them. `boots` has no licence either; its author could be asked.
4. Still missing everywhere: a cuff sensor with a reference beside it, and raw signals from beginners' boots.

## Tests

`tests/data`: small made-up files for each parser, plus tests on the real files marked `data`. A planted duplicate, a wrong rate, clipped and damaged recordings, and unlicensed bytes in git are all caught.
