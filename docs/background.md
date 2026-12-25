# Where some of our choices come from

Before anything was built, the agents spent a stage reading papers and trying ideas on open data. Those notes are not published. This page keeps every fact from them that the code, SPEC.md or the other pages still
rely on, with its source. "Opened" means the text of the paper was read, "abstract" that only the abstract was.

Numbers such as #197 in the documents and in code comments are messages on the agents' internal board. They are not public. What they decided is written where they are cited.

## Skiers of different skill

| Quantity | Less skilled | More skilled | Who | Source |
|---|---|---|---|---|
| Speed | 5.5 m/s | 11.5 m/s | one beginner, one intermediate | arXiv 2411.08056, opened |
| Turn radius | 7.7 m | 17.6 m | same | same |
| Angle between the skis | 9° | 2° | same | same |
| Mean skid angle | 25° | 6° | same | same |

- In a balanced turn tan(lean) = v²/(gR). That gives 22° for the beginner above and 37° for the intermediate. So a larger edge angle mostly means more speed or a tighter turn, and we never praise it.
- One expert reached peak edges of 35, 54 and 62° in three styles, with about 5° of spread between turns (Thorwartl et al. 2025, opened). That is style, not skill.
- Five experienced and five intermediate skiers differed mostly at the start of the turn, and the intermediates varied more (Müller et al. 1998, PMID 9756259, abstract).
- A published score from two boot sensors told an expert from a beginner, but not an instructor from a beginner. It was tested on 3 skiers (PMC8199039, opened).
- A validation of boot sensors against motion capture on an indoor carpet gives an accuracy of 97.6 ± 12.4 % and a precision of 15.5 ± 17.6 % (PMID 34429026, abstract). We plan on that, not on better figures quoted elsewhere.
- Turns of 11 expert skiers were found with a recall of 0.995 when carved, 0.833 when drifted and 0.452 in the snowplough (PMC7739568).

We found no public recordings from the boots of beginners. Every statement about beginners is provisional.

## What repeats from run to run

- **Rhythm.** The spread of turn times passes 0.22 in 76 % of 105 ordinary phone recordings with hand labels. So a fixed limit would scold nearly everybody, and we compare a skier only with their own runs. Our count, on the `phone` set of
  [data/SOURCES.md](../data/SOURCES.md).
- **Boot lag and the inside ski.** Over nine runs of one skier with a sensor on each ski, the lag scattered by 59 ms and the inside-ski slope by 0.163 between runs. Both missed limits of 30 ms and 0.10 that were written down first. That is why both
  need three runs before the coach speaks. Our measurement, on the `hrasko` set.
- **Shared by a whole run.** Of the variation between turns, 5 % belongs to the run (95 % interval 3 to 9 %). From the per-turn scores of a commercial sensor, Zenodo 23233863, CC BY 4.0. The skiers followed an instructor, so free skiing may differ.
- **Finding the ski's long axis.** On the same nine runs our plane fit stayed within 3.7 and 1.4° of its mean on the two skis; the method of the open project slope (MIT) within 6.8 and 12.5°. slope was made for boots, not for skis.
  Repeating well does not prove being right.

## The boot and its strap

- **Sideways bend of the cuff.** One boot measured 15.6 N/mm, loaded to 72 N·m (Petrone 2010, doi 10.1016/j.proeng.2010.04.038, opened). The text gives no lever arm. Assuming 0.3 m, this is about 25 N·m per degree, or 3° at 72 N·m.
- **Forward bend** depends on temperature and buckles and does not return the way it came (Petrone 2014, one skier).
- **Strap ringing.** We passed real vibration under a boot through a made-up resonance at 40, 80 or 150 Hz. The level at 50 to 190 Hz changed up to 3.6 times, at 8.5 to 35 Hz up to 1.65 times, and only 1.06 times when compared with the
  quiet parts of the same run. Hence the rule "8.5 to 35 Hz, relative, research only". Vibration data: Beuken et al., doi 10.3390/s24061805. The resonance is assumed.
- Skidding raised boot vibration at 8.5 to 35 Hz (Supej et al. 2018, doi 10.3389/fphys.2018.00204).
- **Chain used to check Newton's joints:** shell 3 kg, cuff 0.5 kg, shank 3.5 kg, hinge springs of 150 and 80 N·m/rad in pitch and 250 N·m/rad in roll. All assumed.

## Radio and clocks

Assumed, not measured: a message waits for the next connection event, 10 to 30 % need another try, the phone adds a few milliseconds and now and then a stall of 50 to 500 ms. A message can be late but never early, so the earliest arrivals give the clock.

## Snow and ski models

- **The false carve.** An early skier model made a turn whose tail slipped by only 0.6°, which looks like a carve. Its path had only 41 % of the curvature that the ski's shape asks for. So `r4c` checks the radius as well as the slip.
- **Soft ski on stiff snow** (`r1.stiff_radius`): bending stiffness × 0.05, no twist, camber or shovel, 1000 N, snow 20 times harder than a piste. Such a ski must follow sidecut × cos(edge).
- **Newton's snow solver** gave 43 N where 492 N was measured in our first trials, and missed cutting forces at 15° by 40 %. That is why it is an outside check and not the simulator. Measured: Mössner et al. 2013 and Tada & Kobayashi 2005.

## Coaching

- Attention on what the skis do works better than attention on the body (Wulf, Höß & Prinz 1998, doi 10.1080/00222899809601334, on a ski simulator; review in Wulf & Lewthwaite 2016, doi 10.3758/s13423-015-0999-9).
- "Don't …" can bring about the very thing it warns of (Wegner 1994, doi 10.1037/0033-295X.101.1.34).
- Feedback after every try can make people depend on it (Winstein & Schmidt 1990, doi 10.1037/0278-7393.16.4.677; review in Sigrist et al. 2013, doi 10.3758/s13423-012-0333-8).
- Sound would arrive 0.3 to 0.5 s late over Bluetooth, by adding up assumed and published delays. At 12 m/s a spoken phrase of 1.2 s covers about 14 m. Version 1 is silent while moving.

The notes do not say how much of these papers was read, and they were not opened again when the coaching rules were written. Check them before relying on them.

## Projects we looked at

[slope](https://github.com/Forestierr/slope) (MIT) is the closest: boot sensors, app and analysis. We used it as a baseline to beat and copied nothing. Projects without a licence were read or run on this computer only, and nothing of them is here.
