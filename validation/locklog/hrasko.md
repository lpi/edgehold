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
