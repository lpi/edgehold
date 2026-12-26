# Lock log: phone (SkiTurnDetection, recordings whose SHA-256 starts with 8 to f)

commit: 89988fa53a84b1a6a977ce6c6b65062939902aec
fitted: nothing on the locked half. Chosen on the open half: turns are compared at the start of the swing (TurnSeg.yaw0), labels in the first 0.3 s are the cut of the recording and left out, heading smoothed at 0.8 Hz (0.5 to 2.5 Hz gave skill 0.69 to 0.75), smallest swing 14 deg (10 and 20 changed the skill by 0.02)
file: tests/skid/labelled.py 16e1c8613047985d9c3a55e71b95b415a80f5d38112cbf81da544c23c94d830a
file: tests/skid/real.py 1968f6253f90a0cee04a178d0e3fb8ec26cd7bf88fe6134d89b67f7204b962d7
file: src/edgehold/analysis/skid.py 458b902bb8955d5eb85685a0ed23da96b950000c676cf63e959086a6d85a888f
who: b1-turns

What is scored: r5b.phone_skill, limit 0.5. Open half: skill 0.741 (F1 0.79, chance 0.21), 49 recordings, 834 turns, 11 skiers.
Expected before opening: 0.65 to 0.80. Weakest style expected: snowplough or carving, near 0.65.
Not a test on new people: the split is by recording, and the same skiers are in both halves.

In the same opening, after our score, b1-skid's frozen score of skidding by recording is taken (commit f0af5cebda81, board #439 and #472). Its expectations, written before:
AUC 0.93 (miss below 0.80), no swapped classes (miss at 2). Its output cannot change ours.

result: r5b.phone_skill 0.729, PASS (limit 0.5). 56 recordings, 842 turns, 876 found, F1 0.79, recall 0.80, chance 0.21. By style, skill: skidded 0.79, carving 0.63, snowplough 0.61, quick 0.91 (21 turns). Worst skier F1 0.51 (no. 2, a beginner in the snowplough). Opened once, 25 December 2026. The set is development data from now on.
later (26 December 2026, seen data, CRITERIA.md section 8): 14 of the 842 turns lay exactly on the 0.5 s limit and were thrown out by rounding; with 1e-9 s of slack the score is 0.749. The held-out score stays 0.729. A 12-line detector (sign of the smoothed yaw rate) scores 0.590 on this half under the old rule, so the limit of 0.5 was easy and the row reads WEAK. All 56 recordings share phone and day with one in the open half.
result of the guest score (b1-skid): AUC 0.73, below its own mark of 0.80, and 2 swapped classes, at its own mark for a miss. 38 of 55 recordings "unknown". A MISS on both.
