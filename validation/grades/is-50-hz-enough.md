# Is 50 readings a second enough?

26 December 2026. Is the Smart Band 10 fast enough? No band has been measured yet, and no sensor of ours has been on snow.

**Yes, if the band smooths its signal before it thins it out. Then 50 a second gives the same answers as 714. If it does not smooth, turns, turn time and edge travel still hold, but rhythm does not, and the
tilt at any single moment is about 3° off.** Without a gyro, no rate helps. Which kind of band you have, you can find out on a table in ten minutes (below).

## Why smoothing matters more than the rate

A ski on snow shakes hundreds of times a second. On the real ski used here, 68 to 71 % of the up-and-down shaking is faster than 50 times a second. A sensor that takes 50 snapshots a second cannot see that as
shaking. It sees a slow movement that never happened, as car wheels in a film seem to turn backwards. A good sensor averages first, and the shaking is gone.

## What we did

One ski with a sensor under the foot, 714 readings a second, seven runs by one skier (Beuken et al. 2024). We made the recordings poorer in two ways, smoothed or not, ran our analysis, and compared with its own
answer at 714.

![How far each number moves](fifty.png)

| Does the rate spoil it? | 100 a second | 50, smoothed first | 50, not smoothed | 50 or 100 without a gyro |
|---|---|---|---|---|
| finding turns | no | no, 99 % found | no, 97 % found | **yes**, 33 to 39 % found |
| turn time (limit 0.3 s) | no | no, 0.00 s | no, 0.07 s | **yes**, 0.8 to 0.9 s |
| rhythm (limit 0.05) | not if smoothed; else **yes**, 0.07 | no, 0.00 | **yes**, 0.09, once 0.27 | **yes** |
| edge travel (limit 4°) | no | no, 0.2° | no, 1.6°, at worst 2.1° | no number at all |
| tilt at one moment (no limit set) | 0.2° smoothed, 1.9° not | 0.2° | 3.4° | no number at all |
| one boot later than the other | not tested on real data | not tested | not tested | no number at all |

Numbers: nine cases in ten move by less than this. 25 a second does as well as 50 if smoothed. A plain average inside the band is as good as a proper filter.

**"No" means the rate does not spoil the number. It does not mean that the number is right.** Edge travel has larger errors of its own, mostly from the bending boot shaft
([choosing a sensor](choosing-a-sensor.md)), and 1.6° comes on top of them.

**Rhythm is touchy for another reason.** It is the spread of the turn times, and a single glide of 6 seconds, counted as a turn or not, changes it more than anything else does. On one run it moved by 0.14 with a smoothed 100 a second.
Counting only the turns that both versions use, it moves by 0.03 or less in nine cases of ten, at 50 and 100 a second, smoothed or not. So the fault is in our formula.

## What to do when the band arrives

The band is at rest before you drop it and at rest after it has landed. So everything it felt in between, gravity taken off, must add up to zero. A band that smooths keeps that sum. A band that only takes snapshots
hits or misses the landing, and seems to end up flying.

1. Ask the band tool for the rate. **About 100 a second: use a folded newspaper. About 50: a folded towel.** Not the bare table.
2. Hold the band flat, about 3 mm above it (two coins). Let go. Wait two seconds. Do this 25 times.
   Too soft a surface makes every band look good. So if the answer is "smooths", do it once more on half as many layers. If the number then jumps to 0.5 or more, the band does not smooth.
3. The tool gives one number, the *leftover*: 0 means it adds up, 1 or more means the landing was missed.

| Middle value of at least 20 good drops | Meaning | Then |
|---|---|---|
| 0.15 or less | it smooths first | 50 a second is enough |
| 0.25 or more, and at least 3 of 20 drops seem to end up rising | it does not smooth | use 100 if the band offers it. Do not trust rhythm |
| 0.25 or more, but nearly all seem to end up falling | the landing was too hard for the sensor's range | more layers, or less height, and again |
| between | cannot tell | plan as if it does not smooth |

**Tried only in a simulation**, with made-up bands that send 50 or 100 a second and end their range at 8 or 16 g. Of 480 sittings with a band that smooths, all were called right. Of 480 with one that does not, 451 were
called right, 29 came out as "cannot tell" or "too hard", and none was called smooth. A band with a weak filter ends up in between about half the time ([output](drop-test.txt)). The first real band tests the test, too.

## What this cannot tell you

- **One ski, one skier, one warm day, one easy slope.** All seven runs have been looked at before. The comparison is with our own answer at 714, not with the truth.
- **On the ski, not on the boot.** We expected a boot to shake less, and said so earlier. Our recordings do not show it. In the range that all of them cover (5 to 12 times a second) the two recordings from boot
  shafts shake 1.0 to 1.4 g, the skis 0.5 to 0.7 g. Between 25 and 45 a second, sensors above the ankle show 0.4 to 0.9 g and the skis 0.2 to 0.5 g. Other skiers, other snow, other sensors, and those sensors may not smooth
  either, which would make them look worse than they are. So nobody here knows whether a boot is easier or harder than this ski. The first ski day has to show it.
- The logger left 34 to 50 tiny holes in every run. We closed those under 0.1 s first, to see the rate alone. With the holes left in, all verdicts for 50 and 100 a second are the same ([all numbers](fifty.md)).
- The rate the band really has, its range, and what it loses over Bluetooth. Lost readings do more harm than a low rate.

Data: Beuken et al. 2024, doi 10.3390/s24061805, Kaggle, Apache 2.0.
