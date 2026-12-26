# hrasko: session S IZOLACIOU

commit: a0941463c5c9e4e90d8be953618a53fb216c816e
fitted: on the development session: TRUST 0.02 (weight of the run-only bias). On real shins A to C and drawn turns: SPAN 6 s, SKIRT 2.5 and 0.3. Set by hand, not fitted: WIN 4 s, MIN_SWEEP 0.03, GAIN 0.05, SLIP 2.5 m/s, DRIFT 0.3 deg/s in 4 min, STEEP 40 deg, UNCLEAR 10 deg
who: b1-attitude

Development session (BEZ IZOLACIE): r5c.axis 3.48 deg pass, r5c.null_pairs 0.972 pass, r5c.travel_gain 5.74 deg miss, so the group r5c.travel misses.
Expected before opening: the group will miss again because of travel_gain (docs/streams/b1-attitude.md section 3). r5c.axis and r5c.null_pairs are open: both passed with little to spare.
Only the file names and sizes of the locked session were seen.

result: scored once on 25 December 2026. r5c.axis 90 deg MISS (a run without an axis counts as 90), r5c.null_pairs 0.418 MISS, r5c.travel_gain not a number MISS, group MISS.
Found afterwards, and changing nothing above: in "run 11" both sensors lie motionless, so there is no axis to find. Run 6 is a slower, shorter descent (24 m drop, 7.5 m/s).
Leaving out runs 6 and 11 after the fact, all rows still miss: axis 4.2 left and 6.4 right, pairs 0.64 and 0.81, travel_gain 6.1.
The session is development data from now on.

## Added on 26 December 2026 by b2-real-data. Nothing above was changed, and the result above stays the held-out result: a MISS in all three rows

The converter now marks intervals that hold no run, by the GPS track, the spread of the raw gyro and the author's own turn count, never by our estimates (`data/hrasko.py`, `not_a_run`).
It marks 6 (his detector found no turn) and 11 (after the end of the GPS track, both sensors still, no turn). A run without a value counts as 90 deg off instead of "not a number".

| Same session, seen data | limit | recorded, 11 intervals | new counting, 11 intervals | new counting, 9 runs | the same with the estimator of round 2 |
|---|---|---|---|---|---|
| r5c.axis, deg | 4 | 90 MISS | 90 MISS | 6.8 MISS (right; left 4.6) | 8.6 MISS (left; right 6.1) |
| r5c.null_pairs | 0.95 | 0.418 MISS | 0.418 MISS | 0.639 MISS (right 0.81) | 0.611 MISS |
| r5c.travel_gain, deg | 4 | not a number, MISS | 90 MISS | 6.0 MISS | 6.0 MISS |

(The 4.2 and 6.4 deg further up were measured from a mean axis that still held interval 6; from the mean of the nine runs it is 4.6 and 6.8.)
So the two empty intervals explain the extreme numbers, not the misses. The rung's development rows now take both sessions, and the worse one counts: 8.6, 0.611 and 6.0 at commit 855785f. Two of them
used to read PASS (3.48 and 0.972) on the first session alone. There the axis is 2.5 now; in the second session one run (the first, left ski, bad accelerometer) is what counts. That is stricter, and no limit moved.
