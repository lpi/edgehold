# r4b, skiers D and E, the one locked run

Real and simulated over the same turns. Drag area 0.31 m2, snow preset `race`, core A, nothing fitted to these runs.

| who | turns | total | snow | Q1 | Q2 | Q3 | Q4 | peak load, g | peak tilt, deg | m/s |
|---|---|---|---|---|---|---|---|---|---|---|
| D real | 7 | 0.153 | 0.126 | 0.221 | 0.161 | 0.116 | 0.023 | 2.13 | 55 | 12.4 |
| D simulated | 7 | 0.146 | 0.121 | 0.118 | 0.148 | 0.116 | 0.091 | 1.90 | 51 | 12.1 |
| E real | 39 | 0.201 | 0.173 | 0.168 | 0.264 | 0.197 | 0.056 | 1.64 | 43 | 10.2 |
| E simulated | 39 | 0.188 | 0.154 | 0.122 | 0.211 | 0.161 | 0.108 | 1.61 | 45 | 11.1 |

Run by run:

| who | turns | total | snow | Q1 | Q2 | Q3 | Q4 | peak load, g | peak tilt, deg | m/s |
|---|---|---|---|---|---|---|---|---|---|---|
| D1 real, 7 of 15 | 7 | 0.153 | 0.126 | 0.221 | 0.161 | 0.116 | 0.023 | 2.13 | 55 | 12.4 |
| D1 simulated | 7 | 0.146 | 0.121 | 0.118 | 0.148 | 0.116 | 0.091 | 1.90 | 51 | 12.1 |
| E1 real, 12 of 15 | 12 | 0.206 | 0.179 | 0.188 | 0.272 | 0.206 | 0.045 | 1.64 | 41 | 10.1 |
| E1 simulated | 12 | 0.189 | 0.154 | 0.110 | 0.219 | 0.163 | 0.106 | 1.50 | 43 | 11.3 |
| E2 real, 15 of 15 | 15 | 0.199 | 0.171 | 0.168 | 0.271 | 0.183 | 0.055 | 1.59 | 43 | 10.1 |
| E2 simulated | 15 | 0.188 | 0.155 | 0.128 | 0.219 | 0.157 | 0.102 | 1.61 | 45 | 11.0 |
| E3 real, 12 of 15 | 12 | 0.198 | 0.170 | 0.147 | 0.248 | 0.204 | 0.068 | 1.75 | 44 | 10.3 |
| E3 simulated | 12 | 0.185 | 0.153 | 0.127 | 0.191 | 0.165 | 0.118 | 1.70 | 48 | 11.0 |

| skier | turns finished | helper work | unexplained force, g | share cut | booked cut by quarter | compaction | glide |
|---|---|---|---|---|---|---|---|
| D | 0.47 | 0.000 | 0.013 | 0.551 | 0.066 0.077 0.067 0.045 | 0.001 -0.002 -0.001 -0.000 | 0.054 0.053 0.054 0.054 |
| E | 0.87 | 0.000 | 0.014 | 0.651 | 0.073 0.150 0.104 0.051 | 0.001 -0.000 -0.000 -0.001 | 0.053 0.051 0.052 0.054 |

Largest share of steps with a joint at its limit: D1 0.347, E1 0.089, E2 0.094, E3 0.113.

Real snow loss if the drag area is not 0.31:

| drag area | D early | D late | E early | E late |
|---|---|---|---|---|
| 0.2 | 0.213 | 0.054 | 0.228 | 0.069 |
| 0.31 | 0.201 | 0.043 | 0.215 | 0.060 |
| 0.5 | 0.180 | 0.023 | 0.194 | 0.045 |

Other snows and the simple edge law, headline numbers, and how far they move the simulated total:

| snow | total | early | late | contrast | finished | largest move of the total |
|---|---|---|---|---|---|---|
| race, core a | 0.013 | 0.058 | 0.068 | 0.042 | 0.467 | 0.000 |
| recreational, core a | 0.014 | 0.047 | 0.068 | 0.054 | 0.644 | 0.014 |
| race_052, core a | 0.011 | 0.055 | 0.081 | 0.046 | 0.400 | 0.011 |
| race_twin, core a | 0.012 | 0.051 | 0.053 | 0.037 | 0.533 | 0.007 |
| race, simple edge law | 0.014 | 0.068 | 0.071 | 0.039 | 0.778 | 0.023 |

## Correction, 26 December 2026, by b1-val-skiing (no number above was changed, nothing was scored again)

- The line "nothing fitted to these runs" at the top is wrong. **No snow number** was fitted. But the loader solves the suit's clock error, its north and three angles per foot for each run, from that run's whole satellite track,
  and D1, E1, E2 and E3 went through it too. The clock shifts found by r-data's review are +138 ms on E2 and +259 ms on E3.
- The simulated skier is given the attitude of the real boots all along, so the timing of the turns is mostly given and not predicted.
- The real first and last quarters depend on the clock repair. With the file's own sync, skier E's first-half error is 0.061 instead of 0.049 (r-data). The group misses either way.
- Skier D's real numbers above cover only the 7 turns the simulated skier finished. Over all 15 turns the real total is 0.167 and the last quarter 0.043 (r-data). Against those, the total error would be 0.021 and not 0.007,
  and the last-quarter error 0.048 and not 0.068. CRITERIA.md asks for the same turns, so the recorded values stand.
