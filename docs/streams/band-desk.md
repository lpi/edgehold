# Desk test: is the Smart Band 10 good enough as our sensor?

**Nothing here has touched a real band.** The program runs against a pretend band that we wrote from the same published notes. If the notes are wrong, both are wrong.
The Mac script was tried only on made-up exports. The first real band settles it.

## When the band arrives

About ten minutes at the server, after the band is paired and the key is there.

If the folder `bandtool/.venv` is missing on the server, set it up once with the two `uv` commands in [bandtool/README.md](../../bandtool/README.md). To see beforehand what the test looks like:
`.venv/bin/python -m bandtool bench --fake --fast`.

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
It says what to do before each step and waits for Enter. The band shows a workout meanwhile; that is how the stream is opened. Ctrl-C stops cleanly.

| Step | Time | You do |
|---|---|---|
| still | 60 s | nothing, band on a solid table |
| turns | 30 s | exactly five full turns flat on the table, mark to mark |
| knock | 20 s | knock it hard on wood, one layer of cloth round it |
| buzz | 15 s | optional: lay it on an electric toothbrush or shaver |
| long | 60 s | nothing |

The report appears at once and is saved in `~/band-recordings/`. Then switch the iPhone's Bluetooth on again.

Later, for battery and clock: `… -m bandtool bench --steps still,long --long 60`. With two bands: `… bench --band left=left --band right=right`, both held together for the knocks.

### 5. What the answers mean

| Line in the report | Good | If not |
|---|---|---|
| Do motion data arrive? | yes | login works but no stream: band off the charger, on the wrist, screen awake, again. Tell us in words what `report.txt` says; do not post the file |
| At least 95 samples a second? | yes | 50 would still be worth testing |
| Less than 1 % lost? | yes | try again closer; this server is often busy |
| Range | flattens at 16 g or more, or not at all | 8 g or less: hard landings and chatter will be cut off |
| Gyro right within 3 %? | yes | a fixed error can be corrected. "Do it again" means the turns did not add up |
| Smoothed before sending? | low-passed | not low-passed: ski vibration will leak into the edge angle, and the analysis must allow for it |

The first four and the gyro line decide. The other numbers go into the sensor model.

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
3. **Skip the server.** Run the test on the iPhone with our app, which uses the connection the iPhone already has. That is the goal anyway. Do the same steps, note the seconds, and copy the raw
   `.csv` to your own computer. The same report comes from: `… -m bandtool report band_….csv --phase still=5-60 --phase turns=70-100 --phase knock=110-130`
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
- Against the iPhone app (Swift, commit 7501cc0): 18 messages and frames equal; a whole session of the app decoded here gives its 38 `.skr` blocks byte for byte; the app's outgoing messages pass our
  list and are understood by our pretend band. The other way round, the app decodes our session of 670 samples bit for bit (its own test, board #461).
- Send list: all 65,536 type and subtype pairs, near misses, wrong wrapping, and 30,000 random changes.
- Report: rate, drift, range, resolution, gyro scale, noise, smoothing, doubled samples, losses, battery and two clocks were planted in the pretend band and found again. This tests arithmetic only.
- 17 deliberate breakages of the client: 16 were noticed at once. The other, a removed check of the channel number, showed a missing test, which is now there.
- On this server: the adapter scans, and BlueZ accepts the pretend band as a Bluetooth device (`python -m fakeband`). No phone has connected to it. The layer that talks to BlueZ ran only
  against a stand-in for its library.

Weak spots of the report: the range is certain only if a knock flattens at a usual value; five turns by hand are good to about 0.3 %; "smoothed?" can stay undecided; arrival times on a busy server vary, so
the clock needs minutes, better an hour.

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
