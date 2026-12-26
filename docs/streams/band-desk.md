# Desk test: is the Smart Band 10 good enough as our sensor?

**Nothing here has touched a real band.** The program runs against a pretend band that we wrote from the same published notes. If the notes are wrong, both are wrong.
The Mac script was tried only on made-up exports. The first real band settles it.

## When the band arrives

| Part | Time | You need |
|---|---|---|
| Steps 1 and 2: pair, bring the key to the server | 15 min | iPhone, Mac |
| Steps 3 to 5: connect, test, read the answers | 25 min | the server, a table, tape, a cloth, a newspaper, two coins |
| Step 6: the same on the iPhone | another evening is fine | a Mac with Xcode, see [ios/README.md](../../ios/README.md) |

Before the band arrives, try it with the pretend band, on the server in the repository's folder:
```
cd bandtool
uv sync
.venv/bin/python -m bandtool bench --fake --fast
```
It prints a whole report in about half a minute, with "PRETEND BAND" at the top. If that works, the program is ready.

### 1. Pair it with the iPhone (once)

1. Charge the band. Pair it in **Mi Fitness** and let it finish. Only this makes the login key.
2. If it offers a firmware update, decline if you can: the raw stream is not an official feature.
3. Afterwards do not reset, unpair or pair again. Each of these makes a new key.

### 2. Bring the key to the server (once per band)

The key is a password for the band. **Never paste it into a chat.** It ends up in one file on the server that only this account can read. Programs running under the same account, including
AI agents, could read that file too; ours never print it.

On the **iPhone**:
1. Files, Browse, On My iPhone, **Mi Fitness**, **MHWCahe** (it is spelled like that), the folder with a long number.
2. Hold the folder **VirtualDevice_registerList**, Compress. This one folder should hold the list of devices; the folders beside it hold health data, so do not send those.
3. Hold the new .zip, Share, AirDrop to your Mac.

On the **Mac**, in Terminal. NAME@SERVER is what you use for ssh, REPOSITORY the folder of this repository on the server:
```
cd ~/Downloads
scp NAME@SERVER:REPOSITORY/bandtool/mac/get_band_key.py .
python3 get_band_key.py VirtualDevice_registerList.zip --to NAME@SERVER --side left
```
It says which band it found, never the key, and keeps no copy. If the Mac has unpacked the .zip by itself, give the folder name without `.zip`. If it lists several entries, add `--band` and
the number. If `python3` is missing, run `xcode-select --install` first. Then delete the .zip on the iPhone and on the Mac, also from the Trash.

### 3. Connect

1. iPhone: **Settings**, Bluetooth, **off**. The switch in Control Centre is not enough. While the iPhone holds the band, the band is invisible to everything else.
2. Take the band off the charger, wake its screen, put it within a metre of the server.
3. On the server:
```
cd REPOSITORY/bandtool
.venv/bin/python -m bandtool scan
.venv/bin/python -m bandtool check
```
`check` should say `OK: logged in to Xiaomi Smart Band 10 …, battery … %, firmware …`. **If the band asks whether to connect, accept on the band** within three minutes.

### 4. The test

```
.venv/bin/python -m bandtool bench
```
It says what to do before each step and waits for Enter; `s` skips a step. The band shows a workout meanwhile; that is how the stream is opened. Ctrl-C stops cleanly.

| Step | Time | You do |
|---|---|---|
| still | 60 s | nothing, band on a solid table |
| turns | 30 s | exactly five full turns flat on the table, mark to mark |
| knock | 20 s | knock it hard on wood, one layer of cloth round it |
| drops | 90 s | let it fall 25 times, see below |
| buzz | 15 s | optional: lay it on an electric toothbrush or shaver |
| long | 60 s | nothing |

**The drops** show whether the band smooths the motion before it thins it out to its sending rate. If it does not, ski vibration leaks into the edge angle.

1. Fold a newspaper a few times and lay it on the table. If the program says TOWEL, the band sends only about 50 a second: then use a folded towel. Never the bare table.
2. Press Enter.
3. Hold the band flat, face up, 3 mm above the paper. That is two coins; take the coins away first.
4. Let go. Leave it alone for two seconds.
5. Pick it up and do it again, 25 times in all. A bad drop does not matter: at least 20 must count.
6. If the report says "smoothed first", do it once more on **half** as many layers: `.venv/bin/python -m bandtool bench --steps still,drops`. Too soft a surface makes every band look good.

Why this works: the band is at rest before and after. So everything it felt in between, gravity taken off, must add up to zero. A band that smooths keeps that sum. A band that only takes snapshots hits or misses the
landing. The program calls what is left over the *leftover*.

The report appears within a minute and is saved in `~/band-recordings/`. Then switch the iPhone's Bluetooth on again.

Later, for battery and clock: `… -m bandtool bench --steps still,long --long 60`. With two bands: `… bench --band left=left --band right=right`, both held together for the knocks.

### 5. What the answers mean

| Line in the report | Good | If not |
|---|---|---|
| Do motion data arrive? | yes | login works but no stream: band off the charger, on the wrist, screen awake, again. Tell us in words what `report.txt` says; do not post the file |
| At least 95 samples a second? | yes | 50 would still be worth testing |
| Less than 1 % lost? | yes | try again closer; this server is often busy. "0.0 %" beside a jitter of several ms is fine: a time stamp that comes early or late is not a lost sample |
| Jitter (in the line "Stamps") | a few ms or less | above 5 ms: tell us the number. The count of lost samples was tried up to that |
| Range | flattens at 16 g or more, or not at all | 8 g or less: hard landings and chatter will be cut off |
| Gyro right within 3 %? | yes | a fixed error can be corrected. "Do it again" means the turns did not add up |
| Drops | "smoothed first", on the full and on the half paper | see the next table |

| Leftover, middle of at least 20 good drops | Meaning | Then |
|---|---|---|
| 0.15 or less, and still low on half the paper | it smooths first | nothing to do; 50 a second would be enough too |
| 0.15 or less, but 0.5 or more on half the paper | it does not smooth | as in the next line |
| 0.25 or more, and at least 3 of 20 "end up rising" | it does not smooth | vibration leaks into the edge angle. Use 100 a second, and do not trust the rhythm number |
| 0.25 or more, but hardly any rising | the landing was too hard for the sensor's range | more paper, and again |
| between 0.15 and 0.25 | cannot tell | plan as if it does not smooth |
| "too few good drops" | fewer than 20 counted | leave it still for two full seconds each time |

The limits come from simulated drops: [is-50-hz-enough.md](../../validation/grades/is-50-hz-enough.md). The first real band tests the test, too. The report also prints what noise and knocks suggest; if they disagree, the drops win.

The first four and the gyro line decide. The other numbers go into the sensor model.

### 6. The same on the iPhone

The app has never been built or run. Build it first: [ios/README.md](../../ios/README.md), "First build on the Mac". Then:

1. The app needs the key as text. On the Mac, with the .zip from step 2: `python3 ios/band_key.py VirtualDevice_registerList.zip`. Copy the 32 characters.
2. iPhone Bluetooth on. Close Mi Fitness completely (swipe it away).
3. App, tab **Band test**, "Add a band": tap the band, choose the boot, paste the key, "Save this band".
4. "Start the test". The line should go "Searching", "Connected, logging in", "Receiving", then about "100 acc/s, 100 gyro/s". For the first ten seconds nothing is written to the recording: the app is measuring the rate.
5. Look at a clock with seconds and count from the moment the line says "Receiving". Minute 0 to 1: still. Minute 1 to 1:30: five full turns, as in step 4. Minute 1:30 to 2: knocks with the cloth. Minute 2 to 4: the drops. Then leave it lying, with the phone locked, until ten minutes are over.
6. "Stop". The report should say **PASS: both sensors at 95/s or more for 10 minutes, less than 1 % lost**.
7. "Share files" to your Mac. The `.csv` holds every sample as sent. The same report as on the server:
```
.venv/bin/python -m bandtool report band_….csv --phase still=5-55 --phase turns=60-90 --phase knock=92-120 --phase drops=122-240
```
   The numbers are seconds. If you were late somewhere, change them.

Tell us in words: did both work, samples a second, percent lost, jitter, range, gyro error, leftover. Keep the files to yourself.

## If the band refuses this server

It may. Nobody has shown a Linux computer talking to a Band 10 that is paired with an iPhone.

| What is known | From |
|---|---|
| A Mac that was not paired got no answer twice (20 s and 60 s) from a Band 10 **Pro**, although the band advertised itself as connectable. The paired iPhone got in | freeband, `findings.md` section 6 |
| A Band 10 shows its own question at a first connection, and the phone then asks for Bluetooth pairing. Before both are accepted, the login cannot succeed | my-band, ADR 0003 (one iPhone) |
| "The original phone must have its Bluetooth disconnected, or else the new phone won't be able to connect" (said of older models) | Xiaomi FAQ KA-515630 |
| Newer models have "Connect new phone" under Settings, System. With another Xiaomi account the band asks for a factory reset. Not stated for the Band 10 by name | the same page |

So a second host is probably possible only with the iPhone's Bluetooth off and after a yes on the band, and perhaps not at all. In this order:

1. Bluetooth really off in Settings, band restarted from its own menu (restart, not reset), then `check` again.
2. `… -m bandtool check --pair` and accept on the band. The band may remember this server afterwards; `bluetoothctl remove ADDRESS` makes the server forget the band, not the other way round.
3. **Skip the server.** Run the test on the iPhone with our app, which uses the connection the iPhone already has. That is the goal anyway. Step 6 has the times and the command.
4. Only if you want to, and knowing that it may cost the pairing and the key: "Connect new phone" on the band, then `check --pair`.
5. An Android phone with Gadgetbridge has received this stream from a Band 10, over Bluetooth Classic. It would prove the sensor, not the iPhone.

Not offered: a factory reset with our own pairing. It would change the key, and that way is untested everywhere.

## What the tool can and cannot send

Seven messages: two for the login, battery, model and firmware, workout 810 or 812 (start, pause, finish), the answer "yes, start", and the seconds on the band's screen; besides these only
"received" and the opening of the channel. `allow.py` rebuilds every outgoing message itself and lets it pass only if it is the same byte for byte, and one line in the whole program writes to the band.
Firmware, reset, unpairing, settings and the message that deletes health files are refused.

At the end the workout is paused, finished, and the link closed. What may remain: a short workout or some extra exercise minutes in Mi Fitness, the name "Edgehold" as last connected phone, and a
Bluetooth pairing if one was made. If the connection breaks at the wrong moment, the band may stay in the workout: `… -m bandtool close`, or end it on its screen.

## What was tested, and how

- Encryption against published values: RFC 5869, RFC 4231, NIST SP 800-38A and 38C, the CRC-16/ARC check value, and nine values from freeband's checker (MIT).
- The pretend band does its own framing, message coding and encryption, without code from the client. It loses, repeats and spoils packets, breaks the link, refuses the login, asks for consent on its screen, opens
  810 without data, restarts the session, and falls silent if the client does not confirm.
- Against the iPhone app's code (Swift, on Linux): 18 messages and frames equal; the app's outgoing messages pass our list and are understood by our pretend band. From the same radio pieces both programs write
  the same `.skr`, byte for byte, in three hard cases: jitter with losses at 104 Hz, a session that starts over at 120 Hz, one time stamp per message ([same_file.json](../../bandtool/vectors/same_file.json)).
- Jitter against loss: pretend bands at 50, 100, 104 and 120 Hz with up to 5 ms of jitter, late messages, and samples missing inside messages, as whole messages, or both ([b2-band.md](b2-band.md)).
- Send list: all 65,536 type and subtype pairs, near misses, wrong wrapping, and 30,000 random changes.
- Report: rate, drift, range, resolution, gyro scale, noise, smoothing (also with drops, at 50 and 100 Hz), doubled samples, losses, battery and two clocks were planted in the pretend band and found again. This tests arithmetic only.
- 17 deliberate breakages of the client: 16 were noticed at once. The other, a removed check of the channel number, showed a missing test, which is now there.
- On this server: the adapter scans, and BlueZ accepts the pretend band as a Bluetooth device (`python -m fakeband`). No phone has connected to it. The layer that talks to BlueZ ran only
  against a stand-in for its library.

Weak spots of the report: the range is certain only if a knock flattens at a usual value; five turns by hand are good to about 0.3 %; "smoothed?" can stay undecided; arrival times on a busy server vary, so
the clock needs minutes, better an hour. If whole messages carry stamps that are off together by 4 ms, the count of lost samples can be wrong; the details are in [b2-band.md](b2-band.md).

## Where each fact comes from

The code is ours. AGPL projects and projects without a licence were read for facts only.

| Fact | Source |
|---|---|
| Service FE95, 005E from the band, 005F to it; frame layout, checksum, opening message; login order, keys from HKDF "miwear-auth", AES-CCM and AES-CTR with the key as counter; phone type 1; battery and firmware fields; key location and its field `encryptKey`, region in the entry name, large values in `data/` | freeband (MIT), which credits Gadgetbridge and AstroBox |
| Workout 810: finish first, 500 ms, start, answer the question, repeat every 24 s, screen seconds, pause, finish; samples in fields 5 and 6; answer codes | Gadgetbridge (AGPL) |
| Fields 1 and 2 instead (used only if 5 and 6 are absent); login error codes | AstroBox (AGPL), through freeband's notes |
| Workout 812; 100 a second; values in m/s2 and probably rad/s, on a Band 9 | miband9-imu-recovery (AGPL) |
| The band can ask for consent first (login message 16), can restart the session, answers late; listen only on 005E | my-band (no licence) |
| The band's version number in the opening answer differs from ours and must be accepted | band9-rust-ios (no licence) |
| Compressing the Mi Fitness folder in Files; unpairing makes the key useless; tried by its author with a Band 10 | xiaomi-band-ios-export (MIT), README |
| Whether time stamps count ns or us | disputed; the tool measures it |
