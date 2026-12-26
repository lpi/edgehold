# b2-guides: mount script, build guide and buying list for two Smart Bands

26 December 2026. Nothing here has been printed, worn, bought or tried with a real band.

## What was wrong and what changed

| Finding | Reproduced | Now |
|---|---|---|
| r-app 2: the guide's second mount command put the default bases back | yes: base-left 24.1 × 74.0 mm, then 24.6 × 77.0 mm, and the STL files equal to the default ones | `--watch` writes only the insert. `--set` needs `--side left`, `right` or `both` and writes only that base. Measured parts go to `hardware/my-parts/`, not over the standard files |
| r-app 2: the second boot overwrote the first | yes, by reading and running | one command per boot. A call that would drop a size you gave before, or put default bases into that folder, is refused |
| r-app 3: no band route in the guide, and the soak test fails our own simulated band | yes: run1 left of the demo day, 2.82 % lost, one hole of 2.1 s, FAIL | the band route is sections 1 to 8. The recorder is an appendix, its text unchanged except for numbering and for a sentence on known faults. `bench.py soak --band` |
| r-coach 6: the list said to buy recorder parts today, listed the dropped watch, and denied the app and the converter | yes, by reading | one band now, the second after its tests. The watch is gone. App and converter are described as existing and untested |

`mount.py` prints every size and whether it was given or is a DEFAULT, and stores the sizes beside the files. `check.py FOLDER` is new: it compares the files on disk with those sizes and checks closed surface, wall thickness, collisions with the band and turning on the cuff.

## Pass limits for a band

At least 95 samples a second, at most 3 % lost, no hole over 2.5 s, 10 minutes or longer. A restart is not a failure by itself, but the time missing around it counts. These are our choices.
They come from what our simulated band loses (guessed: 1 % in pieces, 2 s in 3 minutes): over 8 seeds of 20 minutes it lost 1.65 to 2.43 % per boot, longest hole 2.07 to 2.21 s, and 16 of 16 passed. A hole of 3.25 s, a loss of 4 % and a rate of 52 Hz fail.
The desk test keeps its stricter limit of 1 % at one metre. Agreed with b2-band (board #712, #753), who asked for two things, both done: loss is counted from the sample index, and holes are counted, not segments.
**A pass is not proof that the analysis copes.** b2-band found (#751) that 3 % lost in blocks of 10 leaves all 31 turns of a drawn run, but 3 % lost as single samples leaves no run. That is with b2-metrics. If it is not repaired, the limit needs a second number for holes per minute.

## Found on the way

- **A strap close to the top edge.** With `strap_drop` under 4.5 mm the lip is drawn above the edge of the cuff. If the strap cannot go lower there, the mount can turn by 8° (0 mm) or 4.6° (3 mm), and that reads as edge angle one for one. The old checks did
  not look at it. The design is unchanged; `mount.py` warns, `check.py FOLDER` fails, the guide explains.
- Left 0.5 mm high, the lip allows 1.7°, not "about a degree" as the guide said.
- The Ceramic Edition of the band is 1.4 mm wider and does not fit the insert (Xiaomi's page). The buying list says so.
- The size of the raised part on the band's back is still a guess. The guide shows how to make an insert with the measured size; above 1.6 mm of height the floor gets thinner than our limit.
- The strap that holds the band lies across its touch screen. Whether that stops the workout is unknown; it is an open question in the guide, and test 6.1 looks for it.

## How it was tested

- `uv run pytest hardware`: 61 tests, about 2 minutes. The order test runs left, right and insert both ways round; the guide's own mount commands are read from the guide and run. With the old `mount.py` none of the 12 tests in `test_mount.py` passes.
- All commands of the guide as printed, in a fresh clone: mount and check commands end with ALL CHECKS PASS and leave the standard parts unchanged. The bench commands ran on made-up recordings. `firmware/build.sh` compiled on the cloud machine; nothing was loaded on a board.
- Rehearsal with bandtool's pretend band, in real time: 11 minutes recorded, `bench.skr` written, `soak --band` says PASS (99.6 a second, nothing lost). It shows that the files fit together, and nothing about a real band.
- Prices: nine of twelve were read again on 26 December. Polymaker, Pimoroni and DigiKey refused; their prices are marked as not checked again. Stock was not checked again.

## Open

1. Everything that needs a printer, a boot or a band: see "Open questions first" in the guide.
2. The first ski day wants a sensor on a ski. There is a plate for the recorder, none for a band. Not built, because nobody has asked for it and the mount was not to be redesigned.
3. The pictures still show the recorder box beside the band.
