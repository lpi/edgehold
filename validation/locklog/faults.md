# Lock log: faults (edited runs of skiers D and E), rows r6.fresh_*

commit: bc54634cc79cd33e312c797cdcca55a2b8e0b011
fitted: nothing on skiers D and E. Metrics, attitude and coach have constants chosen on drawn runs and on edited runs of skiers A to C
who: b2-scoring

What is joined: b2-attitude FINAL 9f82d05acc46, b2-metrics FINAL 8daf70830981, b2-coach FINAL eabeb2d423c7. A small patch to the coach, proposed by b2-metrics (board #810), is NOT in it: the coach stream had ended and nobody had decided on it at 14:41 UTC,
when all three final commits were there. Protocol, number of days and limits: CRITERIA.md section 8, first committed at 182715e, before any of these commits existed.

What was done with D and E before this: b2-scoring built all 120 kinds of edited motion once, to see that they build (E2 did not, D2 and D3 had a wild right boot; both repaired in the generator, section 8 says how). No sensor model, no analysis and no coach was run on them.
Streams working on the simulated skier have used D and E as seen data; attitude, metrics and coach have not.

Expected before opening, from b2-metrics' own bench on skiers A to C (board #797, #808): stem 0.6 to 0.9, uneven rhythm 0.5 to 0.8, flat inside ski 0.3 to 0.6, wedge 0.4 to 0.7 because the flat reference is refused on about a third of the days.
So r6.fresh_recall is expected to MISS, at 0.3 to 0.6. False cues 0 to 5 % per case. New instructors with other sync errors of the suit may do worse.

The days are computed on this server in one part, stamped with the commit above, because the cloud queue had not reached our jobs for hours; no number is printed before all days are there.

result: scored once on 26 December 2026, 15:31 UTC, 1000 days, no crash. r6.fresh_recall 0.31, MISS (limit 0.8), worst fault flat inside ski. Right cue on 42 % of stem days, 31 % flat inside ski, 33 % wedge, 46 % uneven rhythm; a wrong cue on 1 of 400. r6.fresh_false 0.01, PASS (limit 0.05). r6.fresh_blame 0.01, PASS (limit 0.02; one day in a hundred). A coach that never speaks passes both of those too.
The expectation held for the wedge just below its range and for flat inside; stem and rhythm came out lower than on skiers A to C. Skiers D and E are seen data for everybody from now on.
