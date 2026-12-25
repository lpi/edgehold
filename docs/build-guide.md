# Build guide: recorder and boot mount

For someone who can solder. Parts have ids such as R1; they are listed with links in [buying.md](buying.md). Using a watch or a Movesense instead? Skip sections 3 and 4.

**Nothing in this guide has been built yet.** The mount exists as drawings that a script has checked. The recorder's software compiles but has never run on a board. Build one, test it, then build the rest. If a step does not work,
the guide is wrong, not you: write down what happened.

## Open questions first

1. **Getting data off the recorder.** The phone app is uncompiled. A laptop receiver exists (`firmware/receiver.py`) but has never met a radio. Until one of them works, stop after section 4: tests 5.2 to 5.6 need recordings.
2. **Loading the software.** `firmware/build.sh` compiles it. The upload step has not been tried on a board.
3. **Does the mount fit real boots?** The default boot sizes are assumptions. Many power straps are riveted or screwed to the back of the cuff, and some boots have no gap for a lip.
4. **Strength of the printed parts**, in the cold and in a fall: unknown.
5. **Radio range** from a boot, through the leg, to a jacket pocket: unknown.
6. **Which sample rate and range are really needed:** answered so far on made-up sensors and thinned real recordings, in [choosing-a-sensor.md](../validation/grades/choosing-a-sensor.md). No real band has been measured.

## 1. Measure your boot

Do this first, because the mount is made to these five sizes. Use the caliper and ruler (T4). Close the buckles as for skiing.

| Name | What to measure at the back of the cuff | Default, mm |
|---|---|---|
| `strap_w` | height of the power strap | 50 (45 is also common) |
| `strap_t` | thickness of the strap | 3.5 |
| `strap_drop` | from the top edge of the plastic cuff down to the top edge of the strap | 10 |
| `cuff_wall` | thickness of the plastic shell at its top edge | 5 |
| `cuff_r` | radius of the curve at the back. Bend a strip of card around it, or try the rims of cups and jars | 60 |

- Between two radii, choose the **smaller**. Then the mount rests on its two outer edges and cannot rock.
- Look for rivets or screws where the strap meets the cuff. The mount sits **beside** them, towards the outside of the boot. It does not have to be exactly at the back, because the software learns how it sits.
- Push a 3 mm strip of card between shell and liner at that place. If it will not go in, add `lip=no` and rely on rubber and tape.
- Make all sizes for **both** boots. They can differ.

## 2. Print the mount

![Left and right bases](../hardware/img/mount-bases.png)

```
uv run hardware/mount.py --set strap_w=45 strap_t=3 strap_drop=12 cuff_wall=5 cuff_r=60
uv run hardware/mount.py --watch 45 38 12 --name mywatch        # any other small sensor: length, width, thickness
```

The files appear in `hardware/parts/`, as STL for printing and STEP for changing. The files already there are for the default boot.

| For each boot | File | Colour |
|---|---|---|
| Base, left: round ear | `base-left` | blue |
| Base, right: pointed ear | `base-right` | orange |
| One insert | `insert-recorder`, `insert-band10`, `insert-movesense` or `insert-ax6` | same as its base |
| Recorder only: block under the board | `board-shim` | any |
| First ski day only, one: plate for the unit on the ski | `ski-plate` | any |

Colour and shape both mark the side, so you can tell them apart with cold hands or if you see colours differently.

- Material: PETG or ASA (M1). Not PLA: it softens in a hot car.
- 0.2 mm layers, 4 outer lines, 40 % filling. The files are already turned the right way: bases stand on a side face, with a brim; the rest lies flat. No supports are intended.
- Print one base first and try it on the boot before printing the rest.

![Inserts](../hardware/img/mount-inserts.png)

## 3. Battery safety. Read before opening the cell's bag

- **Polarity.** Connector wiring differs between makers, and a reversed cell can destroy the board or the cell. Always measure first (step 4.2).
- **Never charge below 0 °C, and never a box that has just come in from the cold.** Charging a cold lithium cell damages it inside, and it can fail later. Let the closed box warm up indoors for **2 hours**, then charge. The software cannot
  switch the charger off: the board starts charging as soon as USB is plugged in.
- Charge at home, on tile or metal, where you can see it. At the board's 50 mA a full charge takes about 8 hours (calculated).
- Never solder on the cell or its wires. Never press, bend or pierce it.
- Swollen, dented, wet or smelling sweet: do not use or charge it. Unplug it if that is safe, put it outdoors away from anything that burns, and take it to a battery collection point.
- After a hard crash, or if water got in, open the box at home and look at the cell before the next charge.

## 4. Build one recorder

![Wiring and layout](../hardware/img/recorder.png)

You need R1, R2, R3, R4, the printed `board-shim`, M5, M8, and the tools T1, T6 and T7.

1. **Load the software before soldering.** Connect the XIAO (R1) by USB (T6). Compile with `firmware/build.sh` and load the result. If the board does not show up, press its tiny reset button twice quickly.
   A short flash every 5 seconds is expected: **green** when alone, **blue** when connected, **red** when its memory is full or something is wrong. Unplug USB.
2. **Find plus and minus.** Set the meter (T1) to DC volts. Plug the cell (R2) into the loose lead (R3), keeping the two bare ends apart. Measure: about 3.7 to 4.2 V. If the display shows a minus sign, the red probe is on the
   negative wire. Mark the **positive** wire with tape, whatever its colour. **Unplug the cell.**
3. **Shorten and solder.** Cut the lead to about 80 mm. Tin the pads marked BAT+ and BAT− under the board. Solder the marked wire to **BAT+**, the other to **BAT−**. Keep the joints low, and let no solder bridge the pads.
4. **Check without the cell.** The meter must not beep between BAT+ and BAT−.
5. **Check with the cell.** Plug it in and measure between the pads: plus on BAT+. The light should flash green. Unplug.
6. **Prepare the box** (R4). Cut the four small posts off its floor, flush, with the cutters. Do not cut into the floor. Without this the cell lies on four plastic points.
7. **Test the empty box for water now** (test 5.1), before anything goes in.
8. **Fix the board.** Thin tape (M5) between lid and shim, and between shim and board. The board's stop end points away from the USB socket, and the wires lie in the groove. Leave 10 mm free in front of the socket for the cable.
   Press for a minute. The board must not move at all, because it carries the sensor. No foam below it.
9. **Lay the cell** in the box, flat side on the floor, held by one strip of tape. Put 2 mm foam (M8) over it and a silica gel bag beside it. No screw or solder point may touch the cell.
10. **Plug in the cell.** This starts the recording: the plug is the only switch. Check for the green flash, lay the wires flat, close the lid. The rubber ring must be clean, in its groove, and nowhere pinched.
    Tighten the four screws crosswise, gently: the maker says 0.5 to 0.7 Nm.
11. **Label** the box with its side. The software must be told the side as well, once (command SET in `firmware/PROTOCOL.md`).

To stop: open the box indoors, when it is dry and warm, and unplug the cell.

## 5. Test it before it goes near snow

Write down every result. Repeat 5.3 and 5.4 for each recorder. They work for any sensor, once its data is in a `.skr` file. For our recorder, `firmware/import_frames.py` makes that file.

### 5.1 Water: empty box first
Put dry tissue in the closed, empty box. Hold it under 30 cm of water for 30 minutes with a weight. **Pass:** tissue dry. The box is rated IP68 by its maker, but you cut its posts and closed it yourself. Test again after every repair, always empty.

### 5.2 It records
Record for 20 minutes on the table.
```
uv run python hardware/bench.py soak FILE.skr
```
**Pass:** no restarts, no gaps, nothing lost. The true rate may differ from the declared one by several percent. That is normal, and the software measures it.

### 5.3 Six faces: checks the accelerometer
Lay the box still for 10 seconds on each of its six sides, on a level table. Lean it against something heavy where it will not stand.
```
uv run python hardware/bench.py faces FILE.skr
```
It prints offset and scale for each axis. If you missed a face, it tells you which. **Pass:** every axis within 100 mg and 5 %, and all six positions agree with gravity to 1 % after correction. The chip's datasheet allows offsets of about 40 mg;
ignoring that would tilt an angle by about 2°.

### 5.4 Full turns: checks the gyro
1. Tape a ruler to the table. Lay the box against it. Wait 5 seconds.
2. Turn the box flat on the table through exactly **5 full turns**, taking 10 to 40 seconds, and end against the ruler. Wait 5 seconds.
3. Repeat with the box standing on its side, and again on its end, each in a new recording.
```
uv run python hardware/bench.py turn FILE.skr --turns 5
```
**Pass:** within 5 % on all three axes. Write the percentages down: 3 % too much turns a true 60° swing into 62°. More than 10 % off usually means a miscounted turn.

### 5.5 Freezer
Close the box indoors and put it in the freezer at about −18 °C.
- **With a phone or laptop receiving beside the freezer:** 8 hours. **Pass:** `bench.py soak` finds no restart and nothing lost.
- **Without:** the memory is full after about 23 minutes. Leave the box in for 3 hours. **Pass:** the light still flashes afterwards, and the 23 minutes have no gap.

The output also shows how far the gyro's zero moved with temperature. A degree or two per second is expected from the datasheet.
Afterwards leave the box **closed** for 2 hours indoors. Opened cold, it collects water inside. Then measure the cell: **pass** above 3.5 V. Only now charge.

### 5.6 Two recorders together
Tape both to one bar. Record 20 minutes and knock the bar hard at the start, middle and end. The knocks must line up within 10 ms after the software has matched the clocks.

## 6. Put the mount together

![Cut through the mount](../hardware/img/mount-section.png)

All bolts are in M2.

1. Press two **plain** nuts into the pockets inside the strap tunnel of the base.
2. Lay the insert on the base, countersunk holes outside. Put in two **countersunk** M3 × 10 bolts and tighten until snug. Their heads must sit just below the surface. The sensor will lie on them, so they cannot work loose far.
3. Glue thin non-slip rubber (M4) to the curved inside of the base. Trim the edges.
4. **Recorder box:** lid towards the insert, two **pan head** bolts with washers through the slots in the flange, two **locking** nuts in the pockets behind.
   **Watch, Movesense or AX6:** set it in its cradle. Thread the hook-and-loop strap (M3) through both slots, under the plate and over the sensor. Pull tight. A watch's own strap comes off first.
5. Shake it next to your ear. Nothing may rattle: a rattle ruins the signal.

## 7. Attach it to the boot

![On the cuff](../hardware/img/mount-on-cuff.png)

1. Blue with the round ear goes on the **left** boot, orange with the pointed ear on the **right**. The lip is at the top.
2. Open the power strap. Thread its free end through the tunnel and slide the mount towards the back, up to the rivets. If the end is too thick for the tunnel, print the base with a larger `strap_t`.
3. Hook the lip over the edge of the plastic shell, **between shell and liner**. Push the mount down until the lip rests on the edge. Left half a millimetre high, it can turn by about a degree, and that would look like edge angle.
4. Put on the boot and close the strap as usual. The strap itself presses the mount on.
5. **Tether, always.** Tie cord (M7) through the ear, then through the insert's hole or around the box, and to a buckle or the strap's fixed end. Keep the loop short, so that it cannot catch on anything.
6. Put bright tape (T5) half on the mount and half on the shell, and cut it at the joint. If the halves no longer line up, the mount has moved. Note the time.
7. Twist the mount hard by hand. It must not move on the shell.

**Before you ski**
- The recorder stands out about 40 mm behind the cuff, a watch or Movesense about 30 mm. Try walking, sitting down and touching the back of the boot against a chair, as on a chairlift.
- If you feel the lip against your leg, take the mount off. A pressure point gets worse during the day.
- Buckles, walk lever and bindings must work exactly as before.
- Do not look at a screen while moving. After a hard fall, check the mount and the tether before going on.
- It is hard plastic on the back of your leg, and nobody has tested it in a fall. Start on an easy slope.

### The unit on the ski (first ski day only)
Bolt a recorder to `ski-plate` with pan head bolts, washers and locking nuts (M2). Clean and dry the flat top of the ski **indoors**, just in front of or behind the binding, clear of every moving part. Stick the plate down with foam tape (M6), press
for a minute, and leave it overnight. Tie cord (M7) through both end holes and around the binding's fixed base, not around a part that moves or releases. Step in and out of the binding five times and check that it opens and closes freely.

## 8. Everyday care

- Check bolts, tether and tape marks at the start of each day.
- Do not open the box on the mountain.
- In the evening: 2 hours closed indoors, then open, unplug, look at the cell and the tissue-dry inside, charge.
- Store the cell half full, unplugged.

What to record on the first ski day, and how, is in `docs/first-ski-day.md` (stream b1-ski-day).

## Where the numbers come from

- **Maker's data:** box torque and IP68 (Hammond drawing), 50 mA charging and the double press (Seeed's wiki), chip offset and drift (ST datasheet, through stream imu-a). The 0 °C charging limit comes from the data sheet of a similar cell; Adafruit's
  page for ours gives no temperature.
- **Calculated from drawings:** that parts fit, 40 and 30 mm of stand-out, about a degree of play. `uv run hardware/check.py` repeats this.
- **Our choices, not standards:** pass limits, waiting times, print settings.
