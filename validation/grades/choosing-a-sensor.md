# What to look for when choosing a sensor

25 December 2026, corrected on 26 December. For one sensor on each ski boot, with the analysis as it is today. No sensor of ours has been on snow. The numbers come from known motion sent through a made-up sensor, and from
real recordings made worse on purpose. A 90 % error means that nine runs in ten were closer than that.

## The short answer

- **50 samples a second is enough if the sensor smooths its signal before it thins it out.** Then even 25 is. If it does not smooth, take 100, and do not trust rhythm at either rate.
  Tested on a real ski that shook at 714 samples a second: [Is 50 readings a second enough?](is-50-hz-enough.md) has the numbers, and a ten-minute test for a band on a table.
- **A gyro is a must.** Without one there is no edge travel, and turns are found only when they are brisk.
- **Steady delivery matters more than rate.** Many short holes in the data do the most damage.
- **A better chip will not fix edge travel.** Its error comes mostly from the boot shaft bending: 5.5° with an ideal chip on a bending boot, 1.1° with a perfect sensor on a rigid one.

## Checklist

| Property | Ask for | What happens below that | Result behind it |
|---|---|---|---|
| Gyro | yes | At 50 Hz it finds 67 % of the turns, at 25 Hz 52 %. On two real boot recordings it finds no run at all | table.md; real.md |
| Samples a second | 50 | At 25, not smoothed: error of boot lag 0.10 s instead of 0.05, of rhythm 0.11 instead of 0.06. Smoothed first: no change down to 15 | sweeps.md, rate |
| Smoothing before thinning | yes | A real ski, 714 a second thinned to 51, not smoothed: tilt 3.4° off at any moment, edge travel moves by 1.6° (limit 4), rhythm by 0.09 (limit 0.05). Smoothed: 0.2°, 0.2° and 0.00. At 102, not smoothed: 1.9°, 0.7° and 0.07 | fifty.md |
| Lost samples | under 1 %, and under about 3 holes a minute per boot | At 3 % (9 holes a minute) turn count and turn time still hold, but only 41 % of turns get a boot lag. At 10 % 40 % of the turns are gone | sweeps.md, loss |
| Holes | few and long, not many and short | 5 % lost in holes of 5 s: 98 % of turns keep edge travel. The same 5 % in holes of 0.1 s: 30 % | sweeps.md, hole_s |
| Lost samples are counted | yes | If the sensor numbers its samples as if nothing happened, one hidden 2 s outage in 3 minutes leaves 70 % of the turns, and 1 % lost on top leaves 58 % | sweeps.md, loss, hidden |
| Time stamps | random error under half a sample: 10 ms at 50 a second, 5 ms at 100 | At one whole sample every number disappears. Never use Bluetooth arrival times as sample times | sweeps.md, jitter |
| True rate | known within 1 % | If it is 2 % off and nobody knows, 17 % of turns are lost; at 5 %, 42 %. A wrong label does no harm if the sensor stamps its own time | sweeps.md, rate_err |
| Gyro range | 500 °/s | 250 costs about 1° of edge travel, 125 loses more than half of the turns | sweeps.md, gyro range |
| Accelerometer range | ±8 g | ±4 g: 83 % of turns get edge travel instead of 93 %, and 50 % if all of the ski's shaking reaches the sensor. ±2 g is useless | sweeps.md, acc range |
| Gyro gain | within 5 % | 10 %: edge travel error 7.3° instead of 4.6° | sweeps.md, gyro scale |
| Accelerometer zero | within 30 mg, or calibrated on the six faces | At 100 mg the flat reference is never accepted, so wedge and left/right difference are gone. Nothing else changes | sweeps.md, acc bias |

**Do not pay for:** low noise (even 50 times the assumed noise changes only the flat reference), an exact crystal, more than 100 samples a second, or a perfectly straight strap (30° crooked costs nothing).

## What each kind of sensor gives you

With the crooked strap, bending boot and bad gyro of our worst case ("Red"), and no smoothing in the sensor. **Holds** = 90 % error within the limit, at least 80 % of turns get a value, and at least 95 % of
repeat runs show no false change.

| | limit | Band 10, 100 a second | Band 10, 50 a second | 25 a second, 5 % lost | 50 a second, no gyro | 25 a second, no gyro |
|---|---|---|---|---|---|---|
| turns found / right | 0.90 | **holds** 0.98 / 0.94 | **holds** 0.98 / 0.94 | **holds** 0.92 / 0.93 | 0.67 / 0.86 | 0.52 / 0.77 |
| turn time | 0.3 s | **holds** 0.18 | **holds** 0.17 | 0.21, only 78 % of turns | 1.2 | 3.4 |
| rhythm | 0.05 | 0.07 | 0.06 | 0.12 | 0.25 | 0.27 |
| edge travel | 4° | 6.6° | 6.3° | 8.0° | none | none |
| boot lag | 0.06 s | 0.08 | 0.08 | 0.33 | none | none |
| inside ski | 0.3 | 0.22, only 67 % of turns | 0.18, only 73 % | 0.28, only 18 % | none | none |
| wedge | 5° | 2.8°, only 18 % | 5.0°, only 13 % | 1 % of turns | none | none |
| left/right edge | 8° | 16° | 12° | 11° | none | none |

Range, loss and clock of the Band 10 are guesses until one arrives. Speed is left out: it comes from the phone and is 1.1 m/s off (limit 1) whatever the band does.

How to read the misses:
- **Rhythm** just misses with every sensor, also a perfect one (0.07). That is our method, not the hardware.
- **Edge travel** is mostly too high, and in much the same way in repeat runs of one skier. So comparing a skier with himself works better than the error suggests: 97 % of repeat runs showed no false change.
- **Wedge** and **left/right** need a flat reference. We find one in only about half of the runs even with a perfect sensor.

## Before you buy the second band

1. Log ten minutes. Count holes per minute, not only the percentage.
2. Compare its own time stamps with a clock: the true rate must be known within 1 %.
3. Drop it 25 times by 3 mm onto a folded newspaper or towel: the [drop test](is-50-hz-enough.md#what-to-do-when-the-band-arrives) says whether it smooths first.
4. Lay it on all six faces, and turn it five full turns on a flat table: accelerometer within 30 mg, gyro within 5 %.

## What this cannot tell you

- **How much your boot shaft bends and shakes.** Both are assumed. The tables take half of a ski's shaking, but our few recordings from boot shafts and legs do not show that they shake less than skis.
  Bending is assumed too, and bending is the largest error here. Only one sensor on the ski and one on the boot, on snow, can settle it.
- Whether a real band clips, loses data in the cold or in a pocket, or smooths first. Nobody here has held one.
- **Beginners.** The people behind these numbers are three instructors, one skier with sensors on the skis and one on the legs. Wedges are drawn or edited, not real.
- Whether the numbers help you ski better.

Corrected on 26 December 2026: this page used to say that 50 a second is enough without a condition, and gave a change of boot lag on two real skis as evidence. Those recordings of 100 a second hold nothing above
50 Hz, so they could not show what a sensor without smoothing does, and the clocks of the two skis are not tied, so a lag between them is no evidence.

Figures: [rate](rate.png), [a real ski](fifty.png), [one property at a time](sweeps.png), [other real recordings](real.png). All cells: [table.md](table.md), [fifty.md](fifty.md), [sweeps.md](sweeps.md), [real.md](real.md), `cells.csv`.
