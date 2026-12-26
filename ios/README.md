# Edgehold on the iPhone

**The app is UNCOMPILED.** It was written on Linux without Apple's tools. Nobody has built it or run it on an iPhone, and no sensor has been connected. Expect a few compile errors in the first build. An issue that quotes them helps.

What has been tested, on Linux: everything in `EdgeholdCore/` (file format, the band's login and stream against a made-up band, session files), and the web part in a desktop version of WebKit, Safari's engine.
**No real band has been connected.**

| Folder | What | State |
|---|---|---|
| `EdgeholdCore/` | Swift package without Apple code | compiled and tested on Linux with Swift 6.4.4 |
| `App/` | screens, Bluetooth, location, motion, web view | **UNCOMPILED**; checked only against the empty shells in `stubs/` |
| `project.yml`, `Edgehold.xcodeproj` | the Xcode project; the second is generated from the first with XcodeGen | never opened in Xcode |
| `prepare.sh` | collects page, Python and analysis into `Web/` (17 MB, not in git) | tested on Linux |
| `check.sh` | runs all checks that work without a Mac | |

## First build on the Mac

You need a Mac with Xcode 16 or newer from the App Store, an iPhone with iOS 16.4 or newer, a cable, and an Apple Account. No payment.

1. `open ios/Edgehold.xcodeproj` in the repository folder.
2. Xcode, Settings, Accounts: add your Apple Account. This makes a free "Personal Team".
3. Click the blue Edgehold project, target Edgehold, tab Signing & Capabilities. Choose your Personal Team. Change the Bundle Identifier from `org.example.edgehold` to something of your own.
4. Connect the iPhone, unlock it, tap Trust.
5. On the iPhone: Settings, Privacy & Security, Developer Mode, on. It restarts; then confirm. The switch appears only after the iPhone has met the Mac [1].
6. Choose your iPhone at the top of the Xcode window and press Run (the triangle).
7. If the iPhone refuses to open the app: Settings, General, VPN & Device Management, tap your account, Trust. (From memory, not from a source.)

If the project file does not open: `brew install xcodegen`, then `cd ios && xcodegen`, and go on with step 1.

The band test works without anything else. For the Runs tab, run `ios/prepare.sh` in Terminal once before building. It downloads Python for the web view (about 17 MB, checksums fixed in `webengine/fetch_pyodide.py`).

## First test: one Smart Band 10

1. Pair the band with the **Mi Fitness** app on the iPhone and let it finish. The band makes its login key only there. Do not install a firmware update if you can avoid it: the raw stream is not an official feature.
2. Get the key. On the iPhone: Files, Browse, On My iPhone, **Mi Fitness**, **MHWCahe** (spelled like that), the folder with a long number. Hold **VirtualDevice_registerList**, Compress, AirDrop the .zip to the Mac.
   On the Mac: `python3 ios/band_key.py VirtualDevice_registerList.zip`. Copy the 32 characters; with the same Apple Account on both, you can paste on the iPhone. Delete the .zip on both.
3. Close Mi Fitness completely (swipe it away). Two apps cannot talk to the band at once.
4. In Edgehold, tab **Band test**, "Add a band": choose the band in the list, choose the boot, paste the key, "Save this band".
5. **Start the test.** The line should go "Searching", "Connected, logging in", "Receiving", then "100 acc/s, 100 gyro/s". The band shows a workout meanwhile; that is how the stream is opened.
6. For ten minutes, with the phone locked for part of the time. What to do in which minute, and how to get the full report from the `.csv`: [band-desk.md](../docs/streams/band-desk.md), step 6.
7. **Stop**, then **Share files** to your own computer. Keep the files to yourself: please do not post recordings, reports or keys. An issue with the measured rate, range and gaps, typed in, is enough.

| It says | Meaning |
|---|---|
| "The band does not answer" or "refused" | Mi Fitness still holds the band. Swipe it away, or switch its Bluetooth permission off for the test |
| "The key does not fit" | Resetting or pairing again changes the key. Read it again |
| "Look at the band" | Accept the connection on its screen |
| No band in the list | Bluetooth permission; or the band is not paired with this iPhone |
| "The band started over, logging in again" | Nothing to do. It costs a second or two. After the fourth time the app connects anew |
| "No motion data" | Login works but the stream does not open. This is the unproven step. The report lists what the band sent instead; tell us in words |

The report answers what nobody knows yet: true rate, unit of the time stamps, gaps, the largest value before the sensor clips, and whether the gyro speaks rad/s. The `.skr` uses 32 g and 4000 °/s as file range; that is not a fact about the band.

## The rest of the app

1. **Example.** It is off at the start. Tab Runs, Sensors: switch the bands off and the example on. Press **Record**, wait 20 seconds, press **Review**. A run with a few turns should appear, marked as an example. It is drawn,
   not skied, and never becomes one of your runs. It ends by itself when a real sensor is switched on.
2. **Engine times.** Sensors, "Show the engine test page", "Analyse the test recording". Write down start time, analysis time and memory.
3. **Pocket test.** Record with the band for an hour with the phone locked in a pocket and music playing, then look for gaps in the report.

The recordings are also in the Files app under "On My iPhone", Edgehold, recordings. On the Mac: `python -m edgehold analyse FILE.skr`.

## What a free Apple Account can and cannot do

| | Free | Source |
|---|---|---|
| Run your own app on your own iPhone | yes | [2] |
| How long it opens | 7 days, then press Run again | [2] "Provisioning profiles … will expire 7 days from issuance" |
| Devices and apps | 3 devices, 3 apps on each, 10 App IDs in 7 days | [2] |
| Give the app to others, TestFlight, App Store | no | [3] "developers can't distribute apps" |
| Location in the background | **not confirmed.** Apple lists "Background modes" among the capabilities, but we could not read which account types have it. If Xcode refuses, tell us | [3] |

Rebuild the evening before a ski day: an app that expires on the mountain does not open. Updating should keep the recordings, but copy them off first. The paid programme removes the 7 day limit; it is your decision and not needed yet.

## What iOS allows while the phone is in a pocket

- Location updates that were started with the app on screen "keep the app running" in the background [4]. That is why the app asks for location although the boots measure the motion. Without it the recording stops soon after the screen goes dark.
- The band keeps nothing: what the phone does not receive is gone. Only the self-built recorder can fill gaps later.
- If iOS removes the app from memory, do not count on Bluetooth to bring it back: from iOS 26 only apps that set up the accessory with AccessorySetupKit are relaunched, and never after you swipe the app away [5]. Not built in yet.
- So **do not swipe the app away**, and look at it on the lift. If it did stop, open it: it goes on recording by itself. With bands, the time in between is lost; a self-built recorder would hold about 23 minutes at 104 Hz.
- If the review page crashes, only the page restarts. The recorder is separate.

Nobody has tested any of this for a whole day on snow, or measured the battery.

## How it works

```
sensor ── SensorSource ──► Recorder ──► day_001.skr, day_002.skr …   (one serial queue; sync every 2 s; only then "you may forget")
 Smart Band 10 · own boot recorder · this phone · file              │
                                                                 ▼ "something is finished"
                       web view: edgehold://app/web/  ◄── files ── ReviewPageModel ── library.json (reports)
                                 Python analysis in a worker
```

- A new sensor type is one class behind `SensorSource` (`Source.swift`). If it keeps its own copy of the data, it may let go of it only in `persisted()`.
- **Review** closes the current file and starts the next, so each analysis stays short. A file is also closed after 10 minutes at the next long stop, and after 30 minutes in any case; a run that is cut there counts as two.
- Band samples are written about a second late, and the first ones after ten seconds: only the samples that follow show whether a late time stamp was a loss. Review and Stop write what is waiting.
- Data that a boot delivers late goes into the file where it belongs. Until it has come, or for at most 15 minutes, the card says that it is waiting.
- The web view gets its files from `edgehold://app/…`, handled inside the app. There is no server, and the content policy forbids every other address.

## Not done

Clock beats for the bands (the two bands are lined up by arrival times only), battery display beyond a number, AccessorySetupKit, an app icon.

## Credit

The band's login and key location were published by freeband (MIT), Gadgetbridge and others; [band-desk.md](../docs/streams/band-desk.md) lists them. We used facts, not code.

## Sources

Opened on 25 December 2026.
[1] developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device ·
[2] developer.apple.com/support/compare-memberships ·
[3] developer.apple.com/help/account/reference/supported-capabilities-ios ·
[4] developer.apple.com/documentation/corelocation/cllocationmanager/allowsbackgroundlocationupdates ·
[5] developer.apple.com/documentation/technotes/tn3115-bluetooth-state-restoration-app-relaunch-rules
