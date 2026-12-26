# Lock log: beuken (runs 6 to 10 of folder 1_23), rung r5a

commit: 25c5140826f805631d644ea10721c879b8196f1e
fitted: roughness amplitude 7.79 mm (rms height of 0.3 to 3 m waves) on runs 4-5, underfoot sensor, three bands of |a|; nothing else was fitted to on-snow data except the slow motion and speed (6.7 and 7.2 m/s) that lead the ski, taken from runs 4-5
file: src/edgehold/sim/roughness/prediction.json bece282104f727e53887f5dffa9277f5516ecddc0a53c35aebfb60079d7744b1
file: src/edgehold/sim/roughness/script.npz f27dd73762d4aee31af4341fa4eeeec79c51a38b13017d7cb1fc857ff7b38a96
who: b1-vibration

Development numbers before opening (runs 4 and 5): band_low 0.89, band_mid 0.70, band_high 1.35, along_ski 2.38 dB. White noise passes the three band rows there, so WEAK is expected for them.
Fixed beforehand: spectrum slope 2; |a| for the band rows; the axis square to the ski for along_ski; sensors with over 1 % clipped samples on any channel are dropped; levels of run r are averaged over its moving, gap-free 4 s windows.
Core A as of 7e18d21, 81 nodes, 1664 steps/s, snow preset "recreational", 5 surfaces x 22 pieces of 12 s at 7 and at 9 mm.

result: scored once on 25 December 2026. band_low 0.74 dB (limit 4) WEAK, band_mid 0.77 (3) WEAK, band_high 1.85 (3) WEAK, along_ski 2.24 (3) PASS. White noise scores 0.31, 1.60, 1.27 and 6.29. Runs 6-10 are development data from now on.
later (26 December 2026, CRITERIA.md section 8): three guesses fitted on runs 4-5 were scored beside along_ski on runs 6-10: straight line in distance 0.25 dB, average of runs 4-5 0.17, one number 1.11. The value of 2.24 stays, the row reads WEAK.
