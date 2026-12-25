# Open data sets: source, licence, checksum, traps

Raw files are in `~/ski-coach-data`, or where `EDGEHOLD_DATA` points, outside git. Checksums are SHA-256 of the files as downloaded on 25 December 2026. `data/manifest.json` is the machine copy.

```
python -m edgehold data check          hashes, duplicates, clipping, sample rates, licences, locks
python -m edgehold data convert leg    raw files to derived/leg/*.skr and *.labels.json
python -m edgehold data table          what each set can and cannot test
```

In code: `from edgehold.data.manifest import load`, then `for r in load("leg"): r.name, r.recording, r.labels, r.meta`. This gives development data only.

## Leg sensors with video-timed turns (`leg`)

https://zenodo.org/records/22068548, CC BY 4.0. Credit A. Procházka and H. Charvátová, doi 10.1109/ACCESS.2025.3562686. One skier, three runs on one 2151 m slope, a WitMotion unit above each ankle, a watch
with GNSS, 462 turns timed from video.

Traps, all handled by the converter:

1. **The rate is not 100 Hz.** The "Chip time" column is a counter that adds 10 ms per sample. By the host's clock the units run at 99.03 to 99.29 Hz. Sample times in our files are on the host clock.
2. **Samples are missing and the counter hides it.** Over Bluetooth (runs 1 and 2) each unit lost 0.1 to 0.5 s of samples every 154 s. One straight line of time against sample number puts the legs up to 0.4 s apart. b1-turns found
   this. We write the losses as gaps; the lag between the legs' impacts then stays near zero. Losses under 0.08 s would not be found.
3. **"L" is not a left turn, and not the middle of a turn.** It is the switch *into a right turn*. The paper calls it "the top of the arch". With gyro (run 1), 84 % (left leg) and 92 % (right leg) of labels fall within 250 ms of that switch. The moment of greatest
   tilt manages 55 to 72 % even at its own best clock offset. `dir` in our labels is the turn that starts at `t`.
4. **The camera has its own clock.** Our estimate of its offset: 1.9, −4.1 and −5.9 s for runs 1 to 3, good to about 0.2 s. It was fitted on all turns, so a constant delay cannot be tested here. Heading from the watch gives the
   same differences between runs within 0.2 s; it cannot fix the offset itself, because the path turns later than the leg tips.
5. **Which unit is on which leg is not stated.** In run 1 the paper's plot of the right leg matches unit `ca:d6…`. Run 2 uses the same units. In run 3 the right leg was recognised by its signal, which is weaker evidence.
6. Gyro in run 1 only. The watch repeats a few time stamps; we drop the repeats.

- `zenodo-22068548/dl/Zaznam1BTall.xlsx`: `1bc03ab09d09014496809099e16f93cf8b3cdff5e629e29fec7fc6ba04bfcd87`
- `zenodo-22068548/dl/Zaznam2BTall.xlsx`: `c3e169efe4d232b2a4a328c733636477cbb345d0a439f3c96569e03c18875eef`
- `zenodo-22068548/dl/Zaznam3USBall.xlsx`: `0796babe9ca9cfe359b9cb105e60ac6d7a389961b5827373350ce48c11222443`

https://zenodo.org/records/17186128 holds the same three files again. It is not a second data set.

- `zenodo-17186128/dl/Zaznam1BTall (1).xlsx`: `1bc03ab09d09014496809099e16f93cf8b3cdff5e629e29fec7fc6ba04bfcd87`
- `zenodo-17186128/dl/Zaznam2BTall.xlsx`: `c3e169efe4d232b2a4a328c733636477cbb345d0a439f3c96569e03c18875eef`
- `zenodo-17186128/dl/Zaznam3USBall.xlsx`: `0796babe9ca9cfe359b9cb105e60ac6d7a389961b5827373350ce48c11222443`

## A sensor on each ski boot (`boots`): local use only

https://github.com/footballer10/ski_coach, commit dfa3840, has **no licence**. Two runs on snow (2 January and 13 February 2026), one skier, a WitMotion WT9011DCL strapped to each boot, sent over Bluetooth to an iPhone. These are the only
recordings from ski boots we have found.

1. **The app swaps y and z of the right accelerometer and leaves the gyro alone.** We swap them back. On both boots the gyro's z axis follows the unit's own yaw angle, and the boots agree axis by axis.
2. The true rate is 24.82 Hz. Stamps are arrival times on the phone, scattered by 20 ms and up to 0.27 s late. No lost samples were found.
3. Turns, "edge angles" and scores in the files are the app's own output, so we write no labels. There is no video and no reference. **The app's
   turn directions are the opposite of the measured yaw in all 33 turns.**
4. Where on the boot the strap sat is not stated. The header says `cuff`, which is our assumption.

- `gh-ski-coach/assets/sample_runs/presentation_run_1.json`: `010ba283aa58c9dcd5eed3cb9e0ccfa4a585ebba1d948d4f95c0ef0e130a1c81`
- `gh-ski-coach/assets/sample_runs/presentation_run_2.json`: `023983b8606d4e14d253f442a1b1b1bf38e19897440f329398ed8eaaae6d8f69`

## Sensors along a ski (`beuken`)

https://www.kaggle.com/datasets/leopoldbeuken/distributed-imu-sensors-on-an-alpine-ski, Apache 2.0. Paper doi 10.3390/s24061805. Ten sensors on the right ski, about 714 samples a
second, one skier on one warm day and one easy slope. Runs 4 and 5 of folder `1_23` are open. Runs 6 to 10 are locked.

Traps, all handled by the converter:

1. **The files disagree with the paper about the range.** The data stop at ±32 g and ±250 °/s. The paper says ±16 g and ±2000 °/s and that nothing saturates. The gyro does: 4 to 5 % of samples at the tip sensor, over 1 % at the
   sensors 0.63 and 0.76 m in front and 0.69 m behind. The accelerometers clip in at most 0.12 % of samples at any position (`clipped_acc_percent` in the index).
2. **Sensor order.** In the files, sensors 1 to 5 run from the binding to the tip. The paper's figures count the other way. 6 is underfoot, 7 to 10 run from the binding to the tail.
3. **Positions are not published as numbers.** `x_m` was measured by b1-vibration from the recordings: when the ski turns as one body, a sensor's extra acceleration is proportional to its distance. Our own fit agrees within
   0.015 m. The "10 cm" bar in the paper's Fig. 1 does not fit either.
4. **Axes differ along the ski.** x points to the tip on sensors 1 to 5 and to the tail on 7 to 10; on sensor 6, y points to the tip. `beuken.to_ski(sensor)` gives ski axes.
5. Steps between samples alternate between 1.39 and 1.40 ms and there are 34 to 50 gaps per run, up to 0.37 s. True times are kept, gaps stay gaps.
6. Leave out runs 1 to 3: the author's notes say the front sensors were "wonky" and were turned after run 3. They also exist twice, in `dump/`. Three of the four files in `5_17` are copies of the lab files. `4_29` has fewer sensors at about 200 Hz.

- `kaggle-beuken/dl/ds.zip`: `0415d9b62d3647a89c5c5f28e08296e953511cf7ede1d00f352c92e3edb96b51`

## A sensor on each ski (`hrasko`): local use only

https://github.com/RichardHrasko/ski-imu-analysis has **no licence**. Nothing from it may be copied into git or passed on.

Session BEZ IZOLACIE (one skier, nine runs, 47 minutes) is open. S IZOLACIOU is locked; it was downloaded and hashed, not opened. The hashes match those in the author's repository.

1. **The sample times are made up, but right.** The author's program writes row number × 0.005 s. We compared yaw rate with GPS heading in all nine runs: the gyro runs at 100.00 ± 0.01 Hz on both skis. The prepared files are an
   uncut stretch of the raw recording. The raw format has room for time stamps, but they are all zero in this session.
2. YQR is the left ski, JOR the right one.
3. **Do not compare left and right timing.** The left sensor is a steady 0.13 s behind the right one, most likely its clock. We leave it as it is.
4. The gyro scale the author states (1000 °/s full range) is right in yaw within a few percent on the left unit (b1-attitude, #415, against GPS course). The right unit reads about 3.3 °/s wrong while skiing, always the same way,
   although its bias at rest is steady. Our own check from still moments was too weak to settle the scale.
5. Turn bounds in the files come from the author's algorithm, so we write no labels. Run starts and ends are his as well, written as events.
6. Acceleration is 200 Hz in the source and is written at the gyro's 100 Hz (weights 1, 2, 1).



## Phone at 10 Hz with hand labels (`phone`): local use only

https://github.com/SkiUserAnonymous/SkiTurnDetection, commit 4907976, has **no licence**. 105 recordings, 86 minutes, two phones; their hashes are in `data/manifest.json`.
49 recordings with 883 turns are open. The 56 whose SHA-256 starts with 8 to f are locked.

1. **Vectors are stored as z, y, x.** Read in the usual order they form a left-handed frame, and every attitude integrated from the gyro goes wrong without any error message. The converter puts them back in order.
2. `TotalAcceleration` includes gravity and is what we write. `Accelerometer` in these files does not.
3. Stamps lie on an exact 0.1 s grid, so the author resampled. True instants are unknown by up to about 0.1 s.
4. "left" really is a left turn: yaw about vertical agrees in 98.7 % of open turns.
5. Open recordings by style: carving 16 (367 turns), skidded 25 (422), quick 3 (41), snowplough 5 (53 turns, two skiers; file names end in `_sp`). The split is by recording, so the same skiers appear in both halves.
6. The phone was strapped to the calf (Robak and Turek 2025, doi 10.1007/978-3-031-97567-7_8). An instructor set the labels from video. Which leg is not stated per file.

https://github.com/mszymocha/SkiC-LSTM, MIT, is by the same group (Szymocha, Kacprzak, Robak, Turek, arXiv 2608.07513). It holds **the same 105 recordings**, so it is no second data set, and it contains our locked half: do not
open its recordings for tuning. We use one table from it (style, skill level, slope, skier), which is where `meta["style"]` and `meta["skier"]` come from. The authors published these data under MIT there, so the set may one
day be treated as MIT. Until that is decided the stricter rule holds.

- `phone-styles/all_session_metadata.csv`: `08a4c93fe937f5091b2b1567dd217cf673058ced45380d6329c64772007f72b9`

## Giant slalom, five instructors (`gs`)

https://zenodo.org/records/18468439 and https://zenodo.org/records/22125670, CC BY 4.0, paper doi 10.1371/journal.pone.0347192. Stream b1-val-skiing owns the loader (`src/edgehold/data/gs.py`). Traps: the body pose is turned 90° from the track; pose and
track were synchronised by hand, off by −200 to +175 ms; edge angle from the suit is off by up to 22°; leave out the right leg in runs D2 and D3; the sideways tilt of the slope is not published.

- `zenodo-18468439/dl/Biomechanics_AllRuns.xlsx`: `3b966620b41ccc164d90aec9866cb90a9c5657704d9d979a653eb51198b2f56b`
- `zenodo-22125670/dl/FullBody_Kinematics_All_runs_raw.xlsx`: `58af3bc59e8307d94fdcd3b72027d4ee284c468a9cf49b1bc18997d7fdcbdc54`

## Not converted

| Set | Source and licence | What it is good for, and why it is not converted |
|---|---|---|
| `skipose` | https://github.com/yingtian22/SkiPose, commit f33a8c5, MIT | Whole-body motion capture with body-worn sensors, 60 Hz, 18 joints, about 32 s each: snowplough, two snowplough turns, stem christie, parallel. The only open wedge and stem motion we found. Filmed on an **indoor carpet slope**, so nothing about snow or speed. Positions are rounded to 1 cm. There is no ski orientation, only the ankle's. Lines are `{t}(x, y, z),(quaternion)` per joint; the joint order is not documented |
| `ski_sense` | https://github.com/vanbreugel-lab/2023_ski_sense_manuscript, commit 778c1d1, MIT, paper arXiv 2304.14307 | Strain gauges on a Moment Wildcat 108, an IMU under the boot (200 Hz, ±16 g, ±250 °/s, and the gyro clips) and GPS, in 60 s pieces on powder, groomed, icy and slushy snow. A second ski and other snows for vibration work. Strain is uncalibrated. Two of 14 pieces are on disk. Reading them needs pytables |
| `scores` | https://zenodo.org/records/23233863, CC BY 4.0 | Per-turn scores of a commercial boot sensor. Not raw signals, although the title says raw, and not truth. Use for repeatability only |
| `gopro` | https://zenodo.org/records/21777004, CC BY 4.0 | The camera's own motion, not a boot's. GNSS has fixes up to 494 km/h |
| `friction` | https://zenodo.org/records/25460697, CC BY 4.0 | Numerical results on ice. Not measurements |

- `gh-skipose/Basic Stance 2/label.txt`: `adfc370847b814fdf6969c4b062ae4ac3c923dbd8ef4d74a5174959ff61bbd96`
- `gh-skipose/Basic Stance 3/label.txt`: `0bc6f09324ec86c07c9df5d9eeac37c8e70ad1d98fe60998a74e71f91fe60f86`
- `gh-skipose/Left and right stem Christie turns/label.txt`: `0ab5ef6031adeb92822e4822aa26740cb7d5f2b06912e76c3b825b3ddcc0b7e2`
- `gh-skipose/Parallel Timing/label.txt`: `5457eebd50d9a374fdb61c24c5fd6b4a10fea832382e5ab0682c8e732e7cb65e`
- `gh-skipose/Snowplow Straight Descent 1/label.txt`: `48e22e2df042d2bb3cebd43f5109d0ed8889629087bddf69473e71e5f5185a0d`
- `gh-skipose/Snowplow Turn/label.txt`: `db52704fe295898fe2b6fcf42d9ce02e21a8dbb6e5fb717fd26b2836244f647f`
- `gh-skipose/Snowplow Turn 2/label.txt`: `7ffb5955bae7f8be409f998d68b3f26b313b32f670498dfe86898ddb3c099d8d`
- `gh-ski-sense/DATA/df_grmr1.hdf`: `4715155ca5a7036da3b204a07cb03d1269fc18fa5e07db4a5778950e916e0348`
- `gh-ski-sense/DATA/df_icy.hdf`: `534e889312627780d0259033be0cb67dcca46693ea0c2c84110296811117cb7b`
- `zenodo-23233863/dl/CARV_DATA.xlsx`: `acc4665f5bce7a47edcce45228f26035a23bf06cc7e03e9e5175972c2f54becc`
- `zenodo-21777004/dl/GX010060ap.csv`: `cc7e43ca8cf217928c4a5a4192e3cadfbe616a1412f5b858594111be0e8b3905`
- `zenodo-21777004/dl/GX010061hc.csv`: `1ad79216b549af95267f1774fb2f65eecca7375adc929c6ea86c42ac5f0b7f6a`
- `zenodo-25460697/dl/Ski_Ice_Thermal_Contact_Data_v1.0.zip`: `22bd60fd50773c2d9e742e31cc232cfc26cd01abffc47c234380551fa390a2a6`

## Numbers read from papers (`data/digitised/`)

The first four rows are **not in the public repository**: we found no licence that lets us pass their points on. Rungs r2a, r2b, r4a and `r3b.radius_skill` then read NOT SCORED, and their tests are skipped.
To score them, make the files yourself from the papers, with the columns named here. The recorded results in `validation/results` name the SHA-256 of the files we used.

| File | Source | Columns |
|---|---|---|
| `moessner2006_fig3_WC.csv`, `_XT.csv` | Mössner et al. 2006, figure 3, the two surveyed sledge tracks | no header; metres across, metres down the slope |
| `moessner2013_fig5.csv` | Mössner et al. 2013, doi 10.3189/2013JoG13J031, figure 5, printed values | `edge_deg,depth_mm,load_N` |
| `tada2005.csv` | Tada and Kobayashi 2005, Trans. Jpn. Soc. Ski Sci. 3(1):11, figures 13 to 15, read by eye | `fig,alpha_deg,gamma_deg,V_mps,PH_kPa,PT_kPa,PV_kPa` |
| `federolf2005_*.csv` (from b1-val-snow, commit 4fbb231) | Federolf, ETH thesis 2005, doi 10.3929/ethz-a-005035869, SHA-256 of the PDF `d7e177fe01f2faa0e2578b3de9b6f54a9f501c75c2081cbecfa2987099994dcd` | written by `tests/val_snow/digitise_federolf.py THESIS.pdf OUTDIR` |
| `reid2020_fig6.csv` | Reid et al. 2020, doi 10.3389/fspor.2020.00025, CC BY 4.0 | in the file |
| `thorwartl2023_curvature.csv` (from b1-val-snow, commit 4fbb231) | Thorwartl et al. 2023, Sensors 23:3997, CC BY 4.0, SHA-256 of the PDF `5e979743b805ed75ce652a13b276df382e59e8e89867bb54da029ba26802e242` | in the file |

Each file says how it was read and with what error.

## Papers used for the traps above

Procházka 2025 `a4f4dfc247d22e118609ddb3e2ec5f755b1bbb58965f18ce6e74f043e54a89ed` (CC BY 4.0). Beuken 2024, PMC10974825 (CC BY 4.0). Robak and Turek 2025 `0207632cb46f6beee5012522f2e8735b29d2f4cc304f4c5d8b7021010e93b17b`.

## Looked for and not found, or not opened (25 December 2026)

Search words: ski boot IMU, alpine skiing sensor, skiing accelerometer, snowplough, ski bending stiffness, snow penetration, ski turn detection, snowboard.

| Where | Result |
|---|---|
| Zenodo, figshare, Dryad, OSF, Hugging Face, Kaggle, DataverseNO | searched; nothing new with boot, ankle or ski signals |
| Mendeley Data | its own search returns an error. Its records are listed at DataCite, where we searched titles and descriptions: nothing usable |
| Harvard Dataverse | its own search gave no readable answer. Through DataCite, "skiing", "skier" and "snowplough" found nothing usable. **"ski" and "snowboard" failed, so this one is not fully covered** |
| GitHub | `boots`, `skipose`, `ski_sense` and the phone styles came from here. SkiMon (GPL-3.0) and Bobcat8799/ski-tracker (no licence) have small log files we did not open. AndreaFerroni/snowboard-imu-kinematics keeps its raw data private. Zane-t18/SkiIMU is water skiing |
| IEEE DataPort 10.21227/e3jv-7t50 | **Foot pressure of 27 beginner and intermediate snowplough skiers on a ski simulator, CC BY 4.0. Needs a login, not opened.** Six beginners were measured repeatedly while learning. Anybody with a free account could download it |
| Studies with a sensor on each boot (PMC7739568, PMC8199039, PMC8038779) | data "available on request" only. Nobody has written to the authors |
| arXiv 2411.08056, a beginner and an intermediate with body sensors and insoles | no data statement found |
| Mössner 2013 sledge paper, doi 10.1111/sms.12035 | abstract only; no open full text found |
| Soothski, stiffness of thousands of skis | a web tool, no download found |
| University of Colorado thesis on distributed ski sensing (J. Priest) | the site refused the download |
