# Sensor model

`edgehold.sim.render` takes the true motion of two ski boots and writes what a cheap, badly strapped sensor would have recorded. No sensor has been compared with it on snow. It is a set of stated assumptions, most of them guesses.

## Use

```python
from edgehold.sim.render import render, IDEAL
r = render(motion, "g3", seed=1, red=True)
r.recording          # what an estimator may see (r.skr holds the bytes)
r.motion             # what really happened: score against this
r.truth              # everything injected or assumed
r.save("out/run1")   # run1.skr, run1.truth.json, run1.motion.npz
```

The default grade is `band`, the Xiaomi Band 10 at about 100 Hz. `band50` and `band50a` are the same at 50 Hz, without gyro in the second. Range, noise, loss and clock of the band are guesses until one arrives.

`python -m edgehold render FILE.motion.npz --grade all --red --plot --out out/render` does the same from a shell. Use `drawn` instead of a file for built-in turns.

- **Score against `r.motion`, not your input.** Red's camber and 8° asymmetry change what the skis did.
- **The default is not ideal.** The strap is crooked, the sensor axes are any of 24 ways, and the cuff bends. For exact checks use `only=IDEAL, mount="straight"`.
- **One effect at a time:** `only=("lever", "noise")`, or `off=("radio",)`. Names are in `EFFECTS` and `GROUPS`. Switching one off never changes the random draws of another.
- **A day with one mounting:** pass `setup=r.truth["setup"]` to the next run.
- **Phone speed is horizontal** and late by 0.3 to 1.0 s.
- **The seconds in the file are honest.** Host time is `Motion.t`. A sensor's stamps carry the grade's jitter, so a block can seem to arrive before its last sample at g3 to g7.

## What is modelled

| Step | Rule | Origin |
|---|---|---|
| Sideways cuff bend | moment / k, k = 25 N·m per degree, tips further into the turn | SPEC 6; lever arm assumed |
| Moment, if the motion has none | snow force × 34 mm × tanh(edge/5°). Without snow force: body mass × mean boot acceleration below 2 Hz, outside ski 50 to 70 % | assumed |
| Forward cuff bend | the motion's own, or 0 to 5° with every turn | assumed, inside the −1 to 11° of Petrone |
| Red's forward bend | 4.6° once per left-right cycle; phase 0 = in step with edge, 90 = with heading | frozen |
| Lever arm | sensor at (−60, 0, 250) mm from the hinge, ±10 mm; every derivative of the bend included | place assumed |
| Strap | one resonance, 60 to 200 Hz, damping 0.05 to 0.2, accelerometer only | assumed |
| Mounting | roll 3°, lean 14 ± 2°, turned round the leg 10° (standard deviations) | assumed |
| Low pass | gyro 0.32 × rate, accelerometer 0.5 × rate, second order | gyro: AN5130 Table 11, read by b1-firmware |
| Gyro lag | 10.8 ms at 104 Hz and 20 Hz; the data sheet's 75° is 10.4 ms | AN5130 |
| Bias, noise, gyro scale, rate, clock, jitter, loss | `grades.py` | scenarios |
| Accelerometer scale | 1 % | assumed; the data sheet gives no tolerance |
| Temperature drift | 0.5 mg and 0.05 °/s per °C; thermometer off by up to 15 °C | data sheet |
| Clock | constant error plus the cold curve of a watch crystal | assumed |
| Radio | 30 ms slots, repeats, stalls, one 8 s gap per 3 minutes that arrives late | hw-b's model, assumed |
| Phone speed | error median 0.52 m/s, quartile spread 0.82 (published 0.78) | PMC12349078, through the board |

Bias means the offset at the start of the recording. Noise is white. Sensitivity of the gyro to acceleration is available (`chip=dict(gyro_g_dps_per_g=...)`) and is zero by default, because no figure was found. `chip=dict(gyro_skiing_dps=3)` adds an offset that is zero at rest and full at 10 m/s; one real ski unit was off by 3.3 °/s that way (b1-attitude, #415).

### Vibration

Drawn turns and motion capture hold almost nothing above 10 Hz, so without help no grade ever clips. `chatter=1` adds noise with the level, colour and bursts of the underfoot sensor in Beuken runs 4 and 5. That sensor sat on the **ski**. How much reaches a cuff is unknown, so try 0.25, 0.5 and 1. Do not use it to judge skidding.

The sensing element saturates before its low pass, so a knock can spoil the slow signal without any sample reaching full scale. Largest error of the acceleration below 5 Hz, mean of three giant slalom runs at 50 Hz:

| Range | chatter 0.25 | 0.5 | 1 |
|---|---|---|---|
| ±16 g | 0.00 g | 0.01 g | 0.20 g |
| ±8 g | 0.01 g | 0.18 g | 0.77 g |
| ±4 g | 0.22 g | 0.68 g | 1.31 g |

imu-a clipped the real ski signal of two runs and found at most 0.17 g at ±16 g and 0.51 g at ±8 g. The noise at full strength is therefore somewhat harsher than those runs.

### Compared with real boots

The only open recordings from ski boots (`load('boots')`, 24.82 Hz, one skier, no licence, so only summaries here) show how shaky a real boot is. Rms of all axes in 4 s windows while moving:

| | 0.5–2 Hz | 2–4 Hz | 4–8 Hz | 8–12 Hz | gyro 8–12 Hz |
|---|---|---|---|---|---|
| Real boots, 34 windows | 0.45 g | 0.60 g | 0.79 g | 0.79 g | 13.6 °/s |
| Ours, no vibration, low pass | 0.36 | 0.27 | 0.47 | 0.26 | 5.1 |
| Ours, `chatter=1`, low pass | 0.37 | 0.28 | 0.50 | 0.41 | 8.7 |
| Ours, `chatter=0.5`, **no low pass** | 0.51 | 0.48 | 0.78 | 0.72 | 13.5 |
| Ours, `chatter=1`, no low pass | 0.78 | 0.82 | 1.30 | 1.31 | 22.3 |

- **Our clean recordings are far too quiet.** Use `chatter=0.5, lowpass=False` as the realistic case for a cheap sensor, and say when you did not.
- 0.5 without a low pass was picked from eight combinations by the acceleration rows, so those rows are a fit. The gyro column was looked at afterwards and agrees.
- This is one skier against five giant slalom runs of three others. Strong shaking behind a low pass would look alike, so it does not prove that the sensor has no filter.

`lowpass=100` on `band50` sends every second sample of a 100 Hz stream that was filtered for 100 Hz.

## Red

`red=True` draws one case from the frozen lists; `red=dict(items=("pitch",), pitch_phase_deg=90)` forces one. Each item was measured back from the recorded bytes in `tests/render`:

| Item | Measured back? |
|---|---|
| cuff pitch, four phases | yes: size within 5 %, phase within 3° |
| sideways bend | yes: 3° per 72 N·m outside, half of that inside |
| strap roll | yes, from gravity at rest, within 0.06°. During turns it cannot be told from edge |
| camber | yes: 5° of roll. The boot rolls with the snow, so edge to the snow is unchanged |
| strap ringing | yes, from the spectrum, within 2 Hz |
| rate, gyro gain | yes, within 0.1 % |
| clock step | yes: stamps, beats and arrivals all jump by 50 ms |
| the same 50 ms as a delay (`desync_kind="latency"`) | **no.** Only arrival times change, and nothing in the file tells that from a clock offset |
| true 8° asymmetry | yes: right turns get 4° more edge, left turns 4° less. A flat ski stays flat, so a flat reference stays honest |

Three choices the frozen text left open:
- Red's sideways bend replaces a simulated one, because both have the same cause, and comes on top of a measured one.
- Gain and rate errors get a separate sign for each boot.
- The clock step falls on the boot with the crooked strap.

## Checks

- With everything off the output equals `ideal_imu` to rounding.
- Rates and accelerations with bend, lever arm and mounting match numerical differentiation of the sensor's position and attitude.
- Changing labels, snow data or names leaves the bytes unchanged. The header holds no truth.
- 200 runs of 45 s took 41 s of processor time, without vibration.
- Figures for each grade, all looked at, are in `tests/render/figures` (giant slalom run B1, Hladnik et al., Zenodo 18468439 and 22125670, CC BY 4.0).

## Used with the real estimators

`tests/render/chain.py` runs motion, sensor model, `align`, `attitude` (babb2e4) and `find_turns` (c506650), one seed per case. This is verification on our own model, except that the motion of A1, B1 and C1 was measured.

| Sensor | Switches found within 0.3 s: drawn / wedge / A1, B1, C1 | Travel error, left and right boot, deg: drawn healthy | A1 | B1 | C1 |
|---|---|---|---|---|---|
| perfect | 0.94 / 0.78 / 1.00 | 0.0, 0.0 | 1.2, 0.9 | 1.3, 1.3 | 1.1, 0.9 |
| Band 10 | 0.94 / 0.61 / 1.00 | 0.1, 0.2 | 1.6, 0.9 | 5.2, 3.5 | 0.9, 1.8 |
| Band 10, shaken | 0.94 / 0.56 / 1.00 | 0.1, 0.3 | 2.0, 1.1 | 4.0, 3.4 | 1.1, 1.9 |
| Band 10, shaken, Red | 0.94 / **0.17** / 0.93–1.00 | 6.3, 6.2 | 3.4, 3.9 | 7.8, 4.7 | 1.7, 3.5 |
| 50 Hz, shaken | 0.94 / 0.50 / 1.00 | 0.2, 0.2 | 2.3, 1.6 | 6.0, 4.7 | 1.2, 3.0 |
| 50 Hz, no gyro | 0 everywhere, also with a perfect accelerometer: that part of `find_turns` returned nothing at this commit | – | – | – | – |

"Shaken" is `chatter=0.5, lowpass=False`. Travel is the median over the turns that got a value, 60 to 100 % of them.

One Red item at a time:
- **Gyro gain 10 %** costs 6° of travel on drawn turns and 2 to 3° on real motion. It is the most harmful item.
- **Camber** hides wedge turns: 0.11 found instead of 0.61.
- No other item costs more than about 1° over the run without Red.

## What it cannot tell you

- Whether a real cuff bends, rings or shakes like this. A sensor on the ski and one on the cuff, on snow, would settle it.
- Rotation of the sensor on a loose strap, slow creep of the strap during a day, and magnetic or barometer data are not modelled.
- Range and filtering matter only with `chatter` on, and then the answer depends on a share nobody has measured.
