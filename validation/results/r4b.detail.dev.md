# r4b, skiers A to C, development

Real and simulated over the same turns. Drag area 0.31 m2, snow preset `race`, core A, nothing fitted to these runs.

| who | turns | total | snow | Q1 | Q2 | Q3 | Q4 | peak load, g | peak tilt, deg | m/s |
|---|---|---|---|---|---|---|---|---|---|---|
| A real | 29 | 0.181 | 0.151 | 0.231 | 0.205 | 0.139 | 0.050 | 1.87 | 49 | 12.0 |
| A simulated | 29 | 0.172 | 0.143 | 0.131 | 0.172 | 0.150 | 0.102 | 1.94 | 53 | 12.0 |
| B real | 24 | 0.178 | 0.159 | 0.241 | 0.202 | 0.166 | 0.052 | 1.90 | 52 | 11.1 |
| B simulated | 24 | 0.166 | 0.144 | 0.171 | 0.166 | 0.136 | 0.104 | 1.91 | 51 | 11.9 |
| C real | 11 | 0.185 | 0.162 | 0.210 | 0.214 | 0.140 | 0.089 | 1.98 | 53 | 11.8 |
| C simulated | 11 | 0.169 | 0.145 | 0.187 | 0.172 | 0.124 | 0.092 | 1.99 | 52 | 12.0 |

Run by run:

| who | turns | total | snow | Q1 | Q2 | Q3 | Q4 | peak load, g | peak tilt, deg | m/s |
|---|---|---|---|---|---|---|---|---|---|---|
| A1 real, 6 of 15 | 6 | 0.194 | 0.165 | 0.229 | 0.223 | 0.167 | 0.053 | 1.93 | 53 | 11.9 |
| A1 simulated | 6 | 0.180 | 0.152 | 0.129 | 0.201 | 0.161 | 0.093 | 2.07 | 55 | 11.8 |
| A2 real, 11 of 14 | 11 | 0.180 | 0.148 | 0.220 | 0.213 | 0.136 | 0.039 | 1.87 | 48 | 12.4 |
| A2 simulated | 11 | 0.164 | 0.131 | 0.115 | 0.162 | 0.133 | 0.097 | 1.90 | 53 | 13.0 |
| A3 real, 12 of 15 | 12 | 0.175 | 0.148 | 0.243 | 0.190 | 0.126 | 0.058 | 1.87 | 50 | 11.6 |
| A3 simulated | 12 | 0.177 | 0.151 | 0.150 | 0.167 | 0.163 | 0.112 | 1.90 | 51 | 11.1 |
| B1 real, 12 of 14 | 12 | 0.184 | 0.166 | 0.242 | 0.229 | 0.166 | 0.043 | 1.80 | 52 | 10.8 |
| B1 simulated | 12 | 0.173 | 0.151 | 0.175 | 0.187 | 0.139 | 0.091 | 1.93 | 51 | 11.7 |
| B2 real, 12 of 14 | 12 | 0.172 | 0.153 | 0.241 | 0.176 | 0.167 | 0.060 | 1.98 | 54 | 11.3 |
| B2 simulated | 12 | 0.159 | 0.138 | 0.165 | 0.145 | 0.132 | 0.114 | 1.89 | 51 | 12.1 |
| C1 real, 11 of 15 | 11 | 0.185 | 0.162 | 0.210 | 0.214 | 0.140 | 0.089 | 1.98 | 53 | 11.8 |
| C1 simulated | 11 | 0.169 | 0.145 | 0.187 | 0.172 | 0.124 | 0.092 | 1.99 | 52 | 12.0 |

| skier | turns finished | helper work | unexplained force, g | share cut | booked cut by quarter | compaction | glide |
|---|---|---|---|---|---|---|---|
| A | 0.66 | 0.000 | 0.041 | 0.620 | 0.082 0.108 0.090 0.044 | 0.000 -0.002 -0.003 -0.002 | 0.052 0.053 0.054 0.054 |
| B | 0.86 | 0.000 | 0.020 | 0.609 | 0.124 0.095 0.069 0.046 | -0.000 -0.001 -0.001 -0.000 | 0.052 0.053 0.054 0.054 |
| C | 0.73 | 0.000 | 0.016 | 0.631 | 0.132 0.104 0.070 0.047 | 0.000 -0.004 -0.001 -0.001 | 0.052 0.053 0.054 0.054 |

Largest share of steps with a joint at its limit: A1 0.182, A2 0.190, A3 0.146, B1 0.092, B2 0.091, C1 0.177.

How far the simulated body is from the suit, degrees, mean over the pieces of a run:

| run | trunk twist, median | trunk twist, 95 % | trunk tilt, median | boot heading, RMS | boot edge, RMS |
|---|---|---|---|---|---|
| A1 | 50 | 157 | 20 | 9 | 14 |
| A2 | 48 | 134 | 18 | 9 | 15 |
| A3 | 29 | 107 | 9 | 16 | 16 |
| B1 | 39 | 124 | 14 | 7 | 11 |
| B2 | 31 | 77 | 8 | 2 | 12 |
| C1 | 57 | 138 | 12 | 7 | 13 |

Pieces without a fall: A1 1 of 4, A2 2 of 4, A3 2 of 4, B1 3 of 4, B2 2 of 4, C1 1 of 4.

Real snow loss if the drag area is not 0.31:

| drag area | A early | A late | B early | B late | C early | C late |
|---|---|---|---|---|---|---|
| 0.2 | 0.229 | 0.069 | 0.237 | 0.057 | 0.227 | 0.084 |
| 0.31 | 0.216 | 0.057 | 0.228 | 0.051 | 0.218 | 0.074 |
| 0.5 | 0.191 | 0.036 | 0.214 | 0.040 | 0.202 | 0.058 |

Other snows and the simple edge law, headline numbers, and how far they move the simulated total:

| snow | total | early | late | contrast | finished | largest move of the total |
|---|---|---|---|---|---|---|
| race, core a | 0.016 | 0.067 | 0.052 | 0.050 | 0.659 | 0.000 |
| recreational, core a | 0.008 | 0.055 | 0.053 | 0.070 | 0.733 | 0.005 |
| race_052, core a | 0.015 | 0.065 | 0.058 | 0.050 | 0.600 | 0.006 |
| race_twin, core a | 0.014 | 0.074 | 0.064 | 0.048 | 0.533 | 0.017 |
| race, simple edge law | 0.018 | 0.080 | 0.067 | 0.043 | 0.864 | 0.016 |
