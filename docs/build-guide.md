# Build guide: a Smart Band 10 on each ski boot

You need two Xiaomi Smart Band 10, a 3D printer or a printing service, a few bolts and an evening. **Nothing is soldered.** Parts have ids such as A1; [buying.md](buying.md) lists them with links.
The order matters: buy **one** band, test it, fit it on one boot, and only then buy the second.

The older recorder that you solder yourself is in the [appendix](#appendix-the-self-built-recorder-a-reference). You do not need it.

**Nothing in this guide has been built yet.** The mount exists as drawings that a script has checked. If a step does not work, the guide is wrong, not you: write down what happened.

## Open questions first

What nobody has tried:

1. **The mount on a boot.** It has never been printed. The default boot sizes are assumptions. Many power straps are riveted or screwed to the back of the cuff, and some boots have no gap for the lip.
2. **A real band with our software.** The desk test, the iPhone app and the conversion to `.skr` exist. All of them have met only a pretend band that we wrote. The app has never been compiled on a Mac.
3. **The band in the cold.** We found no temperature limit on [Xiaomi's page](https://www.mi.com/global/product/xiaomi-smart-band-10/specs/) (read 26 December 2026), in either direction.
4. **The band wet, in this mount.** Xiaomi gives 5 ATM for a new band and says that it wears off. What snow and melt water do to its touch screen while it records is unknown.
5. **A strap across the screen.** The strap that holds the band presses on the touch screen. It might pause or end the workout, and with it the data. Test 6.1 looks for that.
6. **A fall.** Nobody knows what the plastic does in the cold when a ski, a pole or the ground hits it, or what it does to your leg.
7. **Radio** from a boot, through the leg, to a jacket pocket, and two bands at once.

## 1. Buy one band

One A1, the **regular** model. The Pro is a different size, and the Ceramic Edition is 1.4 mm wider: neither fits our insert. If you have no band yet, you can already do sections 3 and 4.

## 2. Desk test

It decides whether the band is good enough: does the motion data arrive at all, how fast, how much is lost, and how hard a knock can it measure? There are two ways.

| You have | Follow | You get |
|---|---|---|
| a Linux computer with Bluetooth, and a Mac to fetch the band's login key | [band-desk.md](streams/band-desk.md), about ten minutes after pairing | a report with yes or no for each question |
| an iPhone and a Mac with Xcode | [ios/README.md](../ios/README.md), "First build on the Mac" and "First test" | a `.skr` file and the band's raw data. band-desk.md makes the same report from the raw data |

Both start by pairing the band with Xiaomi's **Mi Fitness** app. Do not reset or unpair it afterwards: that changes its key.

**Go on if** the report says yes to: data arrive, at least 95 samples a second, less than 1 % lost, gyro right within 3 %. If not, stop here and do not buy the second band. Tell us in words what the report says; keep the files and the key to yourself.

## 3. Measure your boots

The mount is made to these five sizes. Use the caliper and ruler (T4). Close the buckles as for skiing.

| Name | What to measure at the back of the cuff | Default, mm |
|---|---|---|
| `strap_w` | height of the power strap | 50 (45 is also common) |
| `strap_t` | thickness of the strap | 3.5 |
| `strap_drop` | from the top edge of the plastic cuff down to the top edge of the strap | 10 |
| `cuff_wall` | thickness of the plastic shell at its top edge | 5 |
| `cuff_r` | radius of the curve at the back. Bend a strip of card around it, or try the rims of cups and jars | 60 |

- Measure **both** boots and write two lists. They can differ.
- Between two radii, choose the **smaller**. Then the mount rests on its two outer edges and cannot rock.
- Look for rivets or screws where the strap meets the cuff. The mount sits **beside** them, towards the outside of the boot. It does not have to be exactly at the back, because the software learns how it sits.
- Push a 3 mm strip of card between shell and liner at that place. If it will not go in, add `lip=no` to the sizes and rely on rubber and tape.
- `strap_drop` under 4.5 mm: the lip reaches the edge of the shell only if the strap can sit a little lower there. The script says how much.

## 4. Make the files and print

You need [uv](https://docs.astral.sh/uv/). In the folder of this repository, with **your** numbers, once for each boot:

```
uv run hardware/mount.py --side left --set strap_w=45 strap_t=3 strap_drop=12 cuff_wall=5 cuff_r=60
uv run hardware/mount.py --side right --set strap_w=45 strap_t=3 strap_drop=12 cuff_wall=5 cuff_r=62
uv run hardware/check.py hardware/my-parts
```

The files appear in `hardware/my-parts/`, as STL for printing and STEP for changing. Each command writes only the boot it names. It prints every size, and whether you gave it or it is a **DEFAULT**: apart from `lip`, no default should be left. To change one size,
give the whole list again. The third command must end with `ALL CHECKS PASS`. It checks shape and fit on the drawing, not strength.

| What | File | Colour |
|---|---|---|
| Base, left: round ear | `hardware/my-parts/base-left.stl` | blue |
| Base, right: pointed ear | `hardware/my-parts/base-right.stl` | orange |
| Insert for the band, one for each base | `hardware/parts/insert-band10.stl`, ready made, the same for every boot | same as its base |

Colour and shape both mark the side, so you can tell them apart with cold hands or if you see colours differently. The bases in `hardware/parts/` are for the default boot. Do not print those.

![Left and right bases](../hardware/img/mount-bases.png)

- Material: PETG or ASA (M1). Not PLA: it softens in a hot car. ASA fumes: air the room.
- 0.2 mm layers, 4 outer lines, 40 % filling. The files are already turned the right way: bases stand on a side face, with a brim; the insert lies flat. No supports are intended.
- **Print one base and one insert first.** Try them on the boot and with the band before printing the rest.

**If the band rocks in the insert,** the raised part on its back is larger than the hollow, whose size we guessed (20 × 16 mm, for a height of 1.2 mm). Measure the raised part: along the band, across it, height. Then make your own insert:

```
uv run hardware/mount.py --watch 46.57 22.54 10.95 --bump 22 17 1.5 --name myband
uv run hardware/check.py hardware/my-parts
```

This writes only `insert-myband`; your bases stay as they are. Above a height of 1.6 mm the floor of the insert gets too thin, and the check says so. The hollow is centred; if the raised part is not, tell us. The first three numbers are Xiaomi's size of the band; change them if yours differs.

## 5. Put it together and on the boot

![Cut through the mount. The band is on the right](../hardware/img/mount-section.png)

All bolts are in M2.

1. Press two **plain** nuts into the pockets inside the strap tunnel of the base.
2. Lay the insert on the base, countersunk holes outside. Put in two **countersunk** M3 × 10 bolts and tighten until snug. Their heads must sit just below the surface. The band will lie on them, so they cannot work loose far.
3. Glue thin non-slip rubber (M4) to the curved inside of the base. Trim the edges.
4. Take the band out of its wrist strap and set it in the cradle, screen outside. Thread the hook-and-loop strap (M3) through both slots, under the plate and over the band. Pull tight.
5. Shake it next to your ear. Nothing may rattle: a rattle ruins the signal.

![On the cuff. The band is in the middle picture](../hardware/img/mount-on-cuff.png)

6. Blue with the round ear goes on the **left** boot, orange with the pointed ear on the **right**. The lip is at the top.
7. Open the power strap. Thread its free end through the tunnel and slide the mount towards the back, up to the rivets. If the end is too thick for the tunnel, print the base with a larger `strap_t`.
8. Hook the lip over the edge of the plastic shell, **between shell and liner**. Push the mount down until the lip rests on the edge. Left half a millimetre high, it can turn by about 2 degrees, and that would look like edge angle.
9. Put on the boot and close the strap as usual. The strap itself presses the mount on.
10. **Tether, always.** Tie cord (M7) through the ear, then through the insert's hole, and to a buckle or the strap's fixed end. Keep the loop short, so that it cannot catch on anything. The cord holds the mount. The **band** is held only by the
    hook-and-loop strap: look at it on every lift.
11. Put bright tape (T5) half on the mount and half on the shell, and cut it at the joint. If the halves no longer line up, the mount has moved. Note the time.
12. Twist the mount hard by hand. It must not move on the shell.

## 6. Check it on the boot

Record with the iPhone app, or indoors with `bandtool record` ([bandtool](../bandtool/README.md)), and copy the `.skr` file to your computer. In the commands, FILE.skr is that file. Add `--side right` for the right boot if both are in one file.
The app starts a new file now and then; judge each one that is 10 minutes or longer.
These limits are for a band. It keeps no copy of what it sends, so a little loss is normal, and the software leaves out the turns that it touches.

### 6.1 Walk
Boot on, band in the mount, phone in the jacket pocket that you will use. Walk about for 20 minutes: stairs, sitting, standing, a few hops. Then:
```
uv run python hardware/bench.py soak FILE.skr --band
```
**Pass:** at least 95 samples a second, at most 3 % lost, no hole longer than 2.5 seconds. Under 10 minutes it will not judge. Look at the band as well: the workout must still be running, although the strap touched the screen all the time.
A pass says that the link is good enough to go on, not that the analysis will cope. It copes with 3 % lost in blocks. With 3 % lost as **single** samples it found no run at all on 26 December 2026, and that is being repaired. So write down the number of `holes` too.

### 6.2 Six faces: checks the accelerometer
Take the band out of the mount. Lay it still for 10 seconds on each of its six sides, on a level table. Lean it against something heavy where it will not stand.
```
uv run python hardware/bench.py faces FILE.skr
```
It prints offset and scale for each axis. If you missed a face, it tells you which. **Pass:** every axis within 100 mg and 5 %, and all six positions agree with gravity to 1 % after correction. The gyro was checked at the desk.

### 6.3 Wet
Start a recording and hold the band in its mount under a cold running tap for a minute. **Pass:** the workout is still running and data still arrive. Dry it, and dry its charging contacts before the next charge.

### 6.4 Cold
Start a recording with a full battery. Put the band in its mount into the freezer at about −18 °C for one hour, the phone right outside. Then run the command of 6.1. **Pass:** the same limits, and the band is still on. Write down the battery at the start and the end.
If the data stop as soon as the door closes and return when it opens, the metal door blocks the radio. Then test outdoors on a cold evening.
Afterwards let the band warm up indoors for 2 hours. **Never charge it cold:** that damages this kind of battery.

## 7. The second band

Buy it when the first has passed sections 2 and 6. Pair it, give it the other side, print the second base and insert, and repeat 6.1 to 6.4 with it. Then both together:

1. Hold the two bands firmly together and record for 20 minutes on the table. Knock them hard at the start, in the middle and at the end.
2. Run the command of 6.1 twice, with `--side left` and with `--side right`. Both must pass.
3. band-desk.md has the same test on Linux (`bench --band left=left --band right=right`). It reports how far apart the two bands place the same knock. The coach speaks
   about delays between the boots from 0.06 seconds on, so this must be well below that. Nobody has measured it.

## 8. Before you ski

- The band stands out about 30 mm behind the cuff. Try walking, sitting down and touching the back of the boot against a chair, as on a chairlift.
- If you feel the lip against your leg, take the mount off. A pressure point gets worse during the day.
- Buckles, walk lever and bindings must work exactly as before.
- Do not look at a screen while moving. After a hard fall, check the mount, the strap and the tether before going on.
- It is hard plastic on the back of your leg, and nobody has tested it in a fall. Start on an easy slope.
- Each day: check bolts, tether, hook-and-loop strap and tape marks. Leave each band on its boot and the same way round all day.
- In the evening: 2 hours indoors, then dry and charge.

What to record on the first ski day, and how, is in [first-ski-day.md](first-ski-day.md). Its Part 1 also wants a sensor on a **ski**. We have no plate for a band there, only for the recorder below.

## Where the numbers come from

- **Maker's data:** size of the band and 5 ATM (Xiaomi). For the recorder: box torque and IP68 (Hammond drawing), 50 mA charging and the double press (Seeed's wiki), chip offset and drift (ST datasheet, through stream imu-a). The 0 °C charging limit
  comes from the data sheet of a similar cell; Adafruit's page for ours gives no temperature.
- **Calculated from drawings:** that parts fit, 40 and 30 mm of stand-out, the play of the lip. `uv run hardware/check.py` repeats this.
- **From our simulated band:** the limits in 6.1. Its losses are guesses (1 % in small pieces and one hole of 2 seconds in 3 minutes). In 8 made-up recordings of 20 minutes it lost 1.7 to 2.4 % on each boot, and passed.
- **Our choices, not standards:** all other pass limits, waiting times, print settings.

---

## Appendix: the self-built recorder (a reference)

**Not needed for the bands, and no longer developed.** Kept for people who want a sensor with its own memory and open software. You must be able to solder. Its software compiles but has never run on a board. The review of 25 December 2026 found faults in it that nobody has
repaired. Uploading it has not been tried. A laptop receiver exists (`firmware/receiver.py`) but has never met a radio. Until it or the phone app has worked with a board, stop after Recorder 2: tests 3.2 to 3.6 need recordings.

### Recorder 1. Battery safety. Read before opening the cell's bag

- **Polarity.** Connector wiring differs between makers, and a reversed cell can destroy the board or the cell. Always measure first (step 2 of Recorder 2).
- **Never charge below 0 °C, and never a box that has just come in from the cold.** Charging a cold lithium cell damages it inside, and it can fail later. Let the closed box warm up indoors for **2 hours**, then charge. The software cannot
  switch the charger off: the board starts charging as soon as USB is plugged in.
- Charge at home, on tile or metal, where you can see it. At the board's 50 mA a full charge takes about 8 hours (calculated).
- Never solder on the cell or its wires. Never press, bend or pierce it.
- Swollen, dented, wet or smelling sweet: do not use or charge it. Unplug it if that is safe, put it outdoors away from anything that burns, and take it to a battery collection point.
- After a hard crash, or if water got in, open the box at home and look at the cell before the next charge.

### Recorder 2. Build one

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
7. **Test the empty box for water now** (test 3.1), before anything goes in.
8. **Fix the board.** Thin tape (M5) between lid and shim, and between shim and board. The board's stop end points away from the USB socket, and the wires lie in the groove. Leave 10 mm free in front of the socket for the cable.
   Press for a minute. The board must not move at all, because it carries the sensor. No foam below it.
9. **Lay the cell** in the box, flat side on the floor, held by one strip of tape. Put 2 mm foam (M8) over it and a silica gel bag beside it. No screw or solder point may touch the cell.
10. **Plug in the cell.** This starts the recording: the plug is the only switch. Check for the green flash, lay the wires flat, close the lid. The rubber ring must be clean, in its groove, and nowhere pinched.
    Tighten the four screws crosswise, gently: the maker says 0.5 to 0.7 Nm.
11. **Label** the box with its side. The software must be told the side as well, once (command SET in `firmware/PROTOCOL.md`).

To stop: open the box indoors, when it is dry and warm, and unplug the cell.

### Recorder 3. Test it before it goes near snow

Write down every result. Repeat 3.3 and 3.4 for each recorder. They work for any sensor, once its data is in a `.skr` file. For our recorder, `firmware/import_frames.py` makes that file.

#### 3.1 Water: empty box first
Put dry tissue in the closed, empty box. Hold it under 30 cm of water for 30 minutes with a weight. **Pass:** tissue dry. The box is rated IP68 by its maker, but you cut its posts and closed it yourself. Test again after every repair, always empty.

#### 3.2 It records
Record for 20 minutes on the table.
```
uv run python hardware/bench.py soak FILE.skr
```
**Pass:** no restarts, no gaps, nothing lost. The true rate may differ from the declared one by several percent. That is normal, and the software measures it.

#### 3.3 Six faces: checks the accelerometer
Lay the box still for 10 seconds on each of its six sides, on a level table. Lean it against something heavy where it will not stand.
```
uv run python hardware/bench.py faces FILE.skr
```
It prints offset and scale for each axis. If you missed a face, it tells you which. **Pass:** every axis within 100 mg and 5 %, and all six positions agree with gravity to 1 % after correction. The chip's datasheet allows offsets of about 40 mg;
ignoring that would tilt an angle by about 2°.

#### 3.4 Full turns: checks the gyro
1. Tape a ruler to the table. Lay the box against it. Wait 5 seconds.
2. Turn the box flat on the table through exactly **5 full turns**, taking 10 to 40 seconds, and end against the ruler. Wait 5 seconds.
3. Repeat with the box standing on its side, and again on its end, each in a new recording.
```
uv run python hardware/bench.py turn FILE.skr --turns 5
```
**Pass:** within 5 % on all three axes. Write the percentages down: 3 % too much turns a true 60° swing into 62°. More than 10 % off usually means a miscounted turn.

#### 3.5 Freezer
Close the box indoors and put it in the freezer at about −18 °C.
- **With a phone or laptop receiving beside the freezer:** 8 hours. **Pass:** `bench.py soak` finds no restart and nothing lost.
- **Without:** the memory is full after about 23 minutes. Leave the box in for 3 hours. **Pass:** the light still flashes afterwards, and the 23 minutes have no gap.

The output also shows how far the gyro's zero moved with temperature. A degree or two per second is expected from the datasheet.
Afterwards leave the box **closed** for 2 hours indoors. Opened cold, it collects water inside. Then measure the cell: **pass** above 3.5 V. Only now charge.

#### 3.6 Two recorders together
Tape both to one bar. Record 20 minutes and knock the bar hard at the start, middle and end. The knocks must line up within 10 ms after the software has matched the clocks.

### Recorder 4. Mount it

Bases as in sections 3 and 4. For each boot print `insert-recorder` instead of the band's insert, and for each recorder one `board-shim`. Assemble and fit as in section 5, with these differences:

- **Step 4:** lid towards the insert, two **pan head** bolts with washers through the slots in the flange, two **locking** nuts in the pockets behind (M2).
- **Step 10:** the cord goes through the ear, then around the box.
- It stands out about 40 mm behind the cuff.

![Inserts](../hardware/img/mount-inserts.png)

### Recorder 5. The unit on the ski (first ski day only)
Bolt a recorder to `ski-plate` with pan head bolts, washers and locking nuts (M2). Clean and dry the flat top of the ski **indoors**, just in front of or behind the binding, clear of every moving part. Stick the plate down with foam tape (M6), press
for a minute, and leave it overnight. Tie cord (M7) through both end holes and around the binding's fixed base, not around a part that moves or releases. Step in and out of the binding five times and check that it opens and closes freely.

### Recorder 6. Everyday care

- Do not open the box on the mountain.
- In the evening: 2 hours closed indoors, then open, unplug, look at the cell and the tissue-dry inside, charge.
- Store the cell half full, unplugged.
