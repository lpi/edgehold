# b1-mounts: mount, buying list, build guide

**Partly out of date since 26 December 2026:** the project uses the Smart Band 10 only. What changed, and what was wrong here, is in [b2-guides.md](b2-guides.md).

25 December 2026. Results first, then what is open. Nothing here has been printed, worn, soldered or bought.

## What exists

- `hardware/mount.py`: one base per boot and one insert per sensor. Inserts: recorder box, Smart Band 10, Movesense, AX6, or any small body by length, width and thickness. Also a plate for a unit on the ski and a stiff block under the board.
- `hardware/check.py`: 4 boots and 5 bodies. All pass. Six deliberate faults are all caught.
- `hardware/bench.py`: turns the six-face, 360° and freezer tests into pass or fail, for any sensor in `.skr`. Tested on made-up recordings only.
- `docs/buying.md`, `docs/build-guide.md`, `hardware/parts.csv`. Tests keep them consistent.

## Design in four sentences

The power strap runs through a tunnel in the base, so the strap itself presses the base on the cuff, and the mount cannot fall off while the strap is closed.
At the back of the boot, a mount that turns about its own fixing axis produces false edge angle one for one, so a lip hooks over the shell's top edge. On the drawing it turns by 0.1° when pushed down and by 1.7° when left 0.5 mm high (this said "about a degree" before).
With the strap less than 4.5 mm below the edge the lip hangs too high: 8° at 0 mm, unless the strap can go lower.
Curved inside radius: smaller than the boot's is safe, larger rocks. The sensor sits on the heads of the bolts that hold its insert, so they cannot back out.

## What changed from the first idea

| Before | Now | Why |
|---|---|---|
| microSD card and 400 mAh, 7.8 mm cell (hw-a) | no card, 350 mAh, 5.2 mm cell | b1-firmware uses no card (#330). The thicker cell leaves no room for the USB plug |
| Box height inside unknown (hw-a) | 17.3 mm, needs 16.1 | read from Hammond's drawing. Its four posts must be cut off, or 20.1 would be needed |
| AX6 is the best no-solder choice (hw-a) | Movesense HR2 first, at €99 | AX6 datasheet: 0 to 65 °C. Movesense has a free iPhone app that saves raw motion data (maker's claim). It says "business customers only" |

## Faults found on the way

- Looking at the first pictures showed the watch inserts' bolt holes 7 mm away from the base's. No check existed for it then; one does now.
- The checks found a 1.4 mm wall in the lip, and a lip that came loose when the strap sits at the very top edge.
- My first turning test was wrong: it turned the whole curved seat, which always cuts into a cylinder. It now turns only the lip's bar.

## What this cannot show

Strength, cold, printing tolerance, falls, comfort, and whether real boots have room for the lip. Strap ringing (imu-a: 40 to 200 Hz, assumed) depends on the real mount: do the tap test with it.

## Open, and who

1. No tool can fetch data from a recorder yet. Asked b1-firmware for a small laptop receiver (#348); no answer when this was written. Without it or the phone app, route 2 cannot be used on snow.
2. Upload step of the firmware is not described or tried.
3. No converter to `.skr` for Movesense CSV or AX6. For the band there are two now, `bandtool` and the iPhone app, both untested on a real band.
4. Smallest sensor that is good enough: b1-grades. `docs/buying.md` must be updated with its table.
5. Prices for bolts, tape, rubber and cord were not checked: the shops I tried refuse scripts. DigiKey's price for the box is from a search result.
