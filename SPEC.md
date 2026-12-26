# Edgehold: specification

Version 2.3, 26 December 2026 (2.3 changes the snow law in 4.2 and 4.3; the list is at the end of 4.3). This file wins over every other document. Numbers such as #242 are messages on the agents' internal board, which is not public;
facts from the early notes that still matter are in [docs/background.md](docs/background.md). "Assumed" means nobody has measured it.

## 1. What we are building

Two motion sensors, one on each ski boot, record accelerometer and, where present, gyro. Software turns that into turns, edge travel, rhythm and
one piece of advice, read on the chairlift. The hard parts are the simulator, its validation against real measurements, and the analysis. The sensor we plan for
is the Xiaomi Smart Band 10, one per boot; any other sensor can feed the same file format.

**Licence: Apache-2.0** for code and text, because it is permissive and includes a patent grant from contributors.
It gives no protection against other companies' patents. Data sets keep their own licences.

```
 drawn turns ─┐                                                  ┌─ truth (.motion.npz) ──► scorers only
 two-ski sim ─┼─► Motion ─► sensor model (cuff, strap, chip) ─► .skr ─► analysis ─► RunReport ─► coach ─► ReviewCard ─► screen
 real motion ─┘             + Red perturbation, 8 sensor grades   ▲
                                                                  └── real recordings from any device
```

Estimators read `.skr` files and nothing else. Truth travels in a separate file that analysis code is not allowed to import; a test enforces this.

## 2. Decisions on what the board disagreed about

| Question | Decision | Why |
|---|---|---|
| Separate side-force limit S·e·L (#2, #7), or one law (#18)? | One two-face law. Base and wall push only along their own normals | A waxed base cannot hold more than N·tan(edge + a few degrees). Two separate limits break that (#103, #158) |
| Strength plateau S0 under the base (#249)? | Keep it, marked as assumed and contradicted. Always sweep it on and off | Fig 5 shows no plateau up to 1.4 MPa; Federolf's pressures look like one. It sets depth on ordinary snow: 8.4 mm with, 3.0 mm without, at 700 N/m and 45° |
| Tail skidding in a perfect carve (#250)? | Every strip uses the tangent of its own loaded edge, in 3-D | Against the ski axis, a perfect carve cuts at 3 to 7° at the tail. The 3-D normal also gives the drag of pressing the groove |
| How to step skier and ski together (#245, #267)? | The core returns the load at the END of the step with three derivatives. The skier steps with TR-BDF2 | Averaging the force over a step blows up on stiff snow. Plain backward Euler lands 28 % too shallow at 416 steps/s |
| Halve published hardness because the test tool's wall carried load (#18)? | No. Report H both ways, side free and side held | Nobody measured the rig's side force (#125). At one angle the two readings differ only by a factor in H, so the fit error cannot tell them apart |
| Full snow simulation in Newton/Isaac, or a strip law? | Strip law in the simulator. Newton stays as an offline check on small pieces | Isaac Sim does not fit this GPU. Newton's snow solver ran, but gave 43 N where 492 N was measured, and missed the 15° cutting points by 40 % (#239) |
| Newton's jointed-body solver for the skier (#77), or our own? | Our own implicit solve. Newton is used once, to cross-check the joints | Passing the boot's inertial force to the ski one step late diverged in 9 of 9 cases (#186). The coupled step is the hard part, and we need its derivative |
| 41 nodes or 81? | 41 at 416 steps/s for motion below 10 Hz, 81 at 1664 or more for vibration | Error below 35 Hz from the nodes alone is 11 % with 41 and 2 % with 81; the 416 step adds about 20 % there (#186) |
| Free 19-joint skier (#6)? | Reduced skier first, then a full body tracking real motion. Free full-body control is out of scope | 1 of 400 random settings stayed up while carving, and even that was not a carve (#203, #225) |
| Main trajectory test: sledge or skiers? | Giant slalom energy loss, by quarter of the turn. The sledge is supporting evidence | A plain circle ties the published sledge model (#101). Peak load and force tilt check only the path (#201) |
| Boundary to estimators: 180-byte frames (#45) or something neutral? | Neutral `.skr`. The 180-byte frame stays as our own board's radio and flash format, with an importer | One interface, any device |
| One C99 core for phone and desk (#19)? | One **Python** core, run on the phone inside a web view (Pyodide). C99 only if that fails | Same aim, one source, no drift. All analysis happens after the run, so speed hardly matters. numpy only, so that the phone loads less. b1-phone tests this first |
| Flutter, Android first (#19)? | iPhone first: a thin Swift recorder around a web page | One platform first. The page and analysis can be tested here in a browser, and only the thin Swift part stays uncompiled |
| Headline number: peak edge or travel? | **Edge travel**: half the change from one peak to the opposite one | A crooked strap and a cross-slope tilt cancel. Peak edge error is 4.2° median, 9.2° at 90 % from the plane alone (#199) |
| Is a small plane-fit residual proof (#1)? | No, not on a boot | The worst bias (7.5°) has the smallest residual (#210) |
| Stem lag and inside-ski slope as headline wins (#136)? | Trend only, over 3 or more runs | Both missed their repeatability limits on real data (#52) |
| Wedge and left/right difference (#180, #257)? | Only with a flat reference that day, and measured against the snow plane. Otherwise withheld with a reason, never reported as 0 | Taking the middle of each boot's range as zero removes a steady wedge and a true left/right difference exactly. Two crooked straps can differ by 30° |
| Fixed rhythm limit 0.22? | Compare with the skier's own runs | 76 % of ordinary recordings exceed 0.22 (#197) |
| Vibration as a skid measure? | 8.5–35 Hz relative to the same run's quiet parts. Research only | Strap ringing moves 50–190 Hz by up to 3.6 times (#29). No labelled cuff data exist |
| Sound while skiing? | None in version 1 | Total delay is 0.3–0.5 s, and nothing may ask for attention mid-run |

## 3. Frames, units and signs

Code: `src/edgehold/frames.py`. SI units and radians everywhere inside. Degrees appear only in names ending in `_deg`. Gravity 9.81 m/s².
Quaternions are [w, x, y, z]; `q_AB` turns components in B into components in A. Boot index 0 is left, 1 is right.

| Frame | x | y | z | Origin |
|---|---|---|---|---|
| World W | horizontal, along the fall line for simulated slopes | left of x | up | start of run |
| Snow S | down the fall line, in the surface | left of x | n, out of the snow | as W |
| Ski K | to the tip | skier's left | out of the base, towards the boot | running surface under the boot centre |
| Shell B | parallel to K | parallel to K | parallel to K | boot hinge, 0.14 m above K (assumed) |
| Cuff C | forward | left | up the leg | hinge. `R_BC = Ry(phi) Rx(lam)`; phi > 0 is forward flex, lam sideways flex |
| Sensor I | any | any | any | in the cuff, assumed at (−0.06, 0, 0.25) m from the hinge. Estimators must not assume the mounting |

Both skis use the same axes. The right ski is not mirrored.

- **Edge** `= asin(n · y_K)`. Positive: the left side is raised and the RIGHT edge is in the snow. A clean right turn has edge > 0 and yaw rate about n < 0.
- **Attack** is the angle in the snow plane from travel to ski axis, positive anticlockwise from above. A right turn with the tip turned in has attack < 0.
- **Local** edge and attack of a strip are measured against the tangent of its own loaded edge (4.4). `attack` in files and tables is under the boot, against the ski axis.
- **Accelerometer** output is specific force `a − g`: at rest it reads +9.81 along up.
- **Travel** per turn pair is (highest − lowest tilt)/2.
- `n` is the local mean snow normal, without roughness.

## 4. Simulator

### 4.1 Tiers

| Tier | What | Used for | May not be used for |
|---|---|---|---|
| 0 | Drawn turns with exact derivatives (`motion.linked_turns` and variants) | checking code and estimator limits | any claim about skiing |
| 1 | One ski on snow: beam, two-face contact, trench. Two independent cores, A and B | rungs 1 to 3, vibration | |
| 2 | Reduced skier on two skis: trunk, two actuated legs, balance control | labelled turns and faults | tuning coaching without a real-data check |
| 3 | Full body tracking measured joint motion with limited torque | giant slalom test, rung 4b | |
| M | Measured motion fed straight to the sensor model | estimator tests on turns no simulator of ours made | absolute edge truth (suit offsets reach 22°) |
| N | Newton snow blocks (GPU) and joint cross-check (CPU) | mechanism checks | setting any parameter of tiers 1 to 3 |

Agreement between tiers, or between A and B, is **verification**. Only comparison with a real measurement is validation.

### 4.2 Contact law on fresh snow, per metre of loaded edge, one strip

All directions belong to the strip, not to the ski: `t` is the unit tangent of its loaded edge in space (4.4), so it dips where the ski bends into the snow. `c` is the direction across the base to the skier's left, square to `t`.
`s = sign(n · c)`, with sign(0) = +1: +1 on the right edge. `a = asin|n · c|` is the local edge angle, twist included.

```
n_b = t × c                  base normal, towards the boot
n_w = s c                    inside-wall normal, up and away from the turn
m   = −s (n × t) / |n × t|   in the snow plane, towards the inside of the turn
u                            velocity of the strip relative to the snow, bending and twisting included
e                            depth of the loaded edge below the undisturbed surface, along n
v_out  = −u·m                outward speed across the edge;   v_sink = −u·n
v_c    = max(0, v_out + min(0, v_sink / tan a))        cutting speed: 0 when the strip does not advance into the snow
δ(a)   = max(atan mu, table 0:3°, 15:9°, 45:6°, 63:0°, 90:0°, linear between)
S      = max(S0, R),  R = S90 (1 + π/2 − a) (v_c / 1 m/s)^0.47 / (1 + tan δ / tan a)      S = S0 when v_c = 0

base   pressure p(z) = min(H z, S) at every point, z = its depth. A point at distance r from the edge has z = e − r sin a.
       wetted length w = min(W, e / sin a)
Fb   = ∫ p dr over w                             along +n_b
wall   same pressure with S0, on the side of the ski: z = e − r (n · n_b), wetted length min(sidewall, e / (n · n_b))
Fw   = ∫ p dr                                    along +n_w, at every depth only while the wall is pressed there (4.3)
       If the far edge is buried too, e2 = e − W sin a > 0, the outer sidewall pushes back: subtract the same integral for e2. So Fw = 0 on a flat ski.
T    = Fb [mu tanh(v_t/v0) + (tan δ − mu) tanh(min(v_c, max(0, v_t))/v0)]   along −n_w,  v_t = u·n_w
Fg   = mu Fb tanh(u·t/v0)                        along −t,  v0 = 0.05 m/s
```

The integrals have closed forms: with `I(z) = ∫ min(Hz, S) dz`, `Fb = (I(e) − I(e − w sin a)) / sin a`, and the flat limit is `W min(He, S)`; use it below 10⁻⁴ rad. The load acts at its own centre of pressure, which moves smoothly. T and Fg act there too; Fw acts at its own centre on the sidewall. Below 10⁻⁴ rad v_c = 0.
`n · n_b` equals cos a wherever the edge runs level. On the pitched shovel it is 25 to 28 % smaller. The second part of T is the extra force tilt of cutting; it fades out when the strip no longer slides
outward along its own base (it sinks faster than it slides), so T never pushes along with the sliding. In steady cutting nothing changes.
Do not use a fixed grid across the width: it misses hard snow completely (#30).

Consequences used as tests, in the plane across the edge:
vertical load `Fb cos a + Fw sin a − T sin a`, side force `Fb sin a − Fw cos a + T cos a`. Side over vertical never exceeds `tan(a + δ)`. Pressed straight down into fresh snow, base and wall balance: no side force, and the wall carries
sin²(a) of the load. Braking in a skid is about `N tan(a + δ) sin(attack)`. There is never any suction.
Because `n_b` leans back where the ski dips, pressing the groove brakes the ski by exactly the work of compacting the snow, provided the trench is remembered (4.3): the tail must not push the ski forward again.

### 4.3 Trench memory

The trench belongs to the snow, at fixed places in the world. Strips that come later, usually the tail, meet what earlier strips left. The law is stated per place; how you store it is your choice (a grid that follows the contact
width, a polyline, one face per station), as long as `trench.json` is met.

**The path counts, also inside a step.** Between two steps the two bottom corners of the strip move in straight lines. Everything the base or the side of the ski passes on the way is remembered BEFORE the force at the end of the step is
worked out, in every trial, not only when a step is accepted. Whoever compares the end position with the trench as it was at the start of the step gets energy from nothing: a base that moves inward and up is then pushed
by snow that it never pressed, because its own edge went through there a moment ago.

**Base.** Every place in the snow remembers `z_max`, the deepest the base has been there, the path up to now included. Snow that the lower edge swept through sideways has `z_max` = the depth of the edge when it passed.
Where the base is now at depth z:

```
z = z_max:   p = min(H z, S)                                          loading: it is now as deep as it has ever been
z < z_max:   p = max(0, min(H z_max, S0) − K (z_max − z))             unloading,  K = max(Ku, 10 H)
z ≤ 0 or outside the base:   p = 0
```

A ski that stands still is at `z = z_max`, so it is carried by the full pressure and does not sink. The loading pressure must not depend on the speed of approach: with such a factor a ski at rest under 700 N/m sinks 6 mm every second, for ever.
Fresh snow beside the trench is still fresh, a change of edge needs no special rule, and speed never strengthens snow that is being left.

**Wall.** The same rule with depth and sideways position exchanged. Every place along the track remembers, **for every depth z** and separately for right-edge and left-edge trenches, `y_in(z)`: the furthest inward that the side of the ski has
been at that depth, the path up to now included. With y positive outward and the loaded edge at (Y, e), the side of the ski at depth z is now at `y(z) = Y − (e − z) tan a`. Along the side of the ski:

```
gap(z) = (y(z) − y_in(z)) cos a                                       0 where the side is as far inward as it has ever been
p(z)   = min(H z, S0)                              if gap = 0          pressed
p(z)   = max(0, min(H z, S0) − K gap(z))           if gap > 0          left behind
```

`Fw = ∫ p dr` over the wetted side. If the far edge is buried, subtract the fresh-snow integral for e2 as in 4.2, and never let the difference go below 0. The memory of all depths starts again when a strip comes down from the air and nothing under its wetted base has been pressed before.
On a pitched strip `y(z)` is the point of the side at depth z in 3-D: r = (e − z) / (n · n_b) up along n_b. The path matters here too: a strip that sinks while it slides outward is already leaving the wall it has just made.

**What follows, and is tested.** With friction off and v_c = 0, the work done on the snow along ANY path is `min(H z, S0)` times the cross-section newly swept by the base and the side, apart from the elastic part (S0²/2K, at most 5 J per m² of face).

**Limits of this memory.** Snow lifted by the top of a buried ski costs nothing. A wall that a ski made in the air gap of an older trench on the same side is found only through the restart rule. Both leave out some braking and never add energy.

Cores need a switch `memory=False`, for comparison. Without a stored point the wall gives `Fw tanh(max(0, −u·n_w)/v0)`.

`validation/law.py` holds this law in brute-force form. `make_vectors.py` makes from it `vectors/strip.json` (144 cases), `vectors/trench.json` (22 paths) and `vectors/steps.json` (10 paths with every step listed, as coarse as 10 mm).
`check_law.py` tried the law before anyone built on it:

- One metre of ski, 700 N/m, 20, 45 and 65° edge, two snows: holds with the load tilted 2° less than the edge, creeps 2° above it (18 to 92 mm/s), runs away beyond edge + δ. No face ever pulled.
- Any path, base and wall, compared with a separate count of the newly swept cross-section: equal within 1 % for pressing, retreating inward and up, sinking while sliding outward, rolling in place, and a shallow mark followed by a deeper tail.
- A stiff ski with sidecut gliding straight on its edge at 5 to 60°, three snows: backward pull equals the work left in the snow within 1 %. With one wall point per place it was up to 45 % short.
- Press, slide, lift and repeat: a later lap gives back at most 0.3 % of what the first lap took (0.2 J/m on race snow). This is elastic energy at the ends of the contact.
That checks the equations, not snow. Open question: δ was measured only at 0.26 m/s and faster. Whether a resting edge has more than friction is unknown, so report carving grip also with δ = atan mu.

**Changed in 2.3**, 26 December 2026, after the reviews. (1) The wall is remembered for every depth, not as one point per place. With one point, a wide shovel's shallow mark hid the solid snow below it, and a ski gliding straight
on its edge cut its trench partly for nothing (`r1.plough`). (2) The path inside a step, in every trial. (3) Sidewall depth with n · n_b instead of cos a. (4) The fade of the cutting part of T. (5) Forces count per metre of loaded edge, not per metre along the ski's axis: on the turned-up shovel the edge is up to 1.4 times longer, and the compaction book of a glide was 3 to 10 % open without it (found by b2-core-a). Unloading still starts from S0, not S.

### 4.4 Ski

Beam along x for bending `w` along z_K, plus linear twist `τ`, positive towards the right edge. Stiff in its own plane. All shapes are functions of `Ski` in `sim/api.py`, so that both cores have the same ski: `EI(x)`, `GJ = 0.36 EI`, `half_width(x)`,
`rest_height(x)` (camber puts the ends below the boot, then the shovel rises; the tail does not), `rho` (mass spread evenly), `twist_inertia(x)`. Damping is proportional to stiffness, with one factor β = 2ζ/ω₁ for bending and twist, ω₁ being
the ski's own first free-free bending mode. Per strip:

```
centre line   r_c(x) = origin + x x_K + (w + rest_height) z_K
across        c0 = y_K cos τ + z_K sin τ,   s = sign(n · c0)
loaded edge   r_e(x) = r_c − s · half_width · c0,          e = local surface height − n · r_e
tangent       t = unit vector along d/dx of [r_c − s κ half_width c0],  κ = min(1, 4 (1 − w/W)) held fixed, w/W the wetted share of the base
              c = c0 made square to t
length        a stretch dx of ski carries |d/dx of [r_c − s κ half_width c0]| dx metres of edge
```

κ turns the edge tangent into the centre-line tangent as the ski goes flat, so nothing jumps when the edge changes. Checked with these formulas on a ski bent exactly into its groove, 20 to 60°: outward speed is at most 0.05 % of the
ski's speed at every strip, against 5 to 10 % when measured from the ski axis (`r1.carve_clean`).

The boot loads the ski over 0.30 m. Sole height and pitch are the least-squares line of `w` over that length, held by two multipliers, which is the same as an even force plus a pitch moment that varies linearly. `τ(0) = 0`.
Sideways, fore-aft and yaw are rigid.

### 4.5 Coupling

`sim/api.py` is the contract. The skier proposes sole pose, velocity and acceleration at the end of a step. The core solves beam, contact and trench implicitly for that motion. It returns the load on the boot **at the end of the step**, ski weight and
inertia included, and its derivatives with respect to pose, velocity and acceleration. `commit()` accepts the step. The skier model iterates until both agree, normally 2 to 5 rounds.

The recommended rule is TR-BDF2, written out in `sim/guided.py`: second order, and stiff contact dies out instead of ringing. Plain backward Euler is first order; averaging the force over the step is unstable on stiff snow (#267).
Inside the core any implicit second-order method is allowed, with as many substeps as it needs. Explicit contact is forbidden: on a flat ski it stays finite and invents 30 % extra impulse (#75).

Each core module also offers:

- `strip(edge, load_per_m, v_cross, width, snow) -> (depth, side_per_m)` and `strip_path(edge, depth, y, width, snow) -> (Fb, Fw, moment)`, for the vectors.
- `steady_carve(edge, load, speed, cop, ski, snow, nodes) -> dict(radius, depth, twist_tip, twist_tail)`. The load acts along the **base** normal, at x = cop. Radius is fitted to the boot-to-tail track.
  Here and in `steady_skid` the load is the force of the snow; ski weight and inertia are left out. Free: height, pitch, drift, yaw rate; snow force along y_K and moment about z_K are zero. Where two steady states exist (nose up, or level and deeper; light loads), the one a travelling ski ends in counts.
  It needs snow strips of about 5 mm along the ski.
- `steady_skid(edge, attack, load, speed, ski, snow, nodes) -> dict(side, brake, yaw_moment, depth)`. Edge, attack and speed are imposed, signed as in section 3: **a normal skid has edge and attack of opposite sign**. The load acts along
  the **snow** normal. Straight path; free: height and pitch, with no moment about the horizontal axis across the ski. `side` is positive to the left of travel. Full definitions: board #297.

**Core A** (`sim/core_a*`, Opus, Python with numba) and **core B** (`sim/core_b*`, Gemini Neon, C++17 through ctypes) are written from this section alone. Neither copies `validation/law.py`.
Neither author reads the other's code or tests until both had posted a commit hash. b1-core-compare then runs
`validation/ab_cases.json`. Differences are explained, never tuned away.

### 4.6 Parameters

| Name | Default | Range to sweep | Origin |
|---|---|---|---|
| H, race / recreational / spring | 0.21 / 0.16 / 0.022 N/mm³ | 0.02–90 | Mössner 2013 p. 1176, converted there from Federolf. Range from 236 tests. The curves we can check stop at 1.73 mm depth; deeper is extrapolation |
| S0, same order | 0.40 / 0.086 / 0.094 N/mm² | 0.04–0.40, and off | a side-shear strength; using it as a ceiling on pressure is **our assumption, and Fig 5 contradicts it**. Race is capped at the highest value measured directly; the converted 0.52 is a sweep case |
| pressing ceiling from plate tests: `race_plate`, `average_plate` in `SNOWS_SWEEP` | H 1.12 / 0.31, S0 1.31 / 0.37 | – | fitted to Federolf 2005 fig 68, seen data, force error 24 and 20 %. Sweep cases only: other pistes in the same source need 0.18 to 0.28 of the racing value, a ski hall 0.07. A ceiling that grows as the edge gets flatter, S0 (1 + π/2 − a), fits a left-out angle a little better (29 against 33 %); not in the law |
| S90, exponent | 45 kPa, 0.47 | ±15 %, 0.3–0.6 | fitted to Tada & Kobayashi 2005: one snow of 554 kg/m³, 0.26–5 m/s. On race snow S0 wins, so speed has no effect there |
| factor 1 + π/2 − a | – | – | derived, slip-line theory for a smooth face |
| δ table | see 4.2 | ±3°, and atan mu only | read from the same data at 15, 45 and 90°, at 0.26 m/s and faster. Cause unknown. Interpolated between; never below atan mu |
| how S0 joins the speed term | `max` | also `sum`, `scale` | assumed |
| Ku | 15 MPa/mm, at least 10 H | 5–50 | Federolf 2004, one indoor snow. The floor keeps hard snow from giving energy back |
| mu | 0.054 | 0.023–0.139 | field mean, doi 10.3389/fmech.2021.728722. Fixed at 0.054 when scoring |
| EI 820 → 60 N·m², GJ/EI 0.36 | | ×0.5–2 | fitted to three numbers from one ski; 12 % soft on deflection. GJ from one touring ski |
| ski mass, damping, sole length, hinge height | 1.6 kg, 1 %, 0.30 m, 0.14 m | | assumed |
| camber, shovel, side height | 6 mm; 80 mm long, 40 mm high; 12 mm | | assumed; shapes in `Ski` |
| drag area | 0.31 m², air 1.13 kg/m³ | 0.2–0.5 | same assumption as used to reduce the giant slalom data |
| roughness | one amplitude, slope fixed beforehand | | fitted on Beuken runs 4–5 only |

Not covered: ice where depth nears the edge radius, crossing speeds above 5 m/s (hockey stops), powder, slush. Say "no data", do not extrapolate quietly.

### 4.7 Skier

**Reduced skier (tier 2).** Trunk with mass and inertia. Two legs, each with limited axial force, hip torque in three axes and ankle flex. Two cores as feet.
Only gravity, air and snow push from outside. Edge is regulated, not set: a steady skid needs edge equal to load tilt within the friction angle (#202).
Extra edge grows from 0° at the start to about 8° at the end of a turn in real instructors (#206). One set of gains serves all runs. A fault changes exactly one
named number. Falls are reported, not dropped.

| Case | Change | Is it a fault? |
|---|---|---|
| `stem` | one leg's edge command late by 50–400 ms | yes |
| `wedge` | constant toe-in at gentle, steady speed on easy ground | yes |
| `flat_inside` | inside edge at 50–60 % of outside when strong, 80 % when weak | yes |
| `late_load` | load transfer 0.2 s late | yes, but no boot metric sees it |
| `skidded_entry` | extra pivot in the first third | yes, but no metric for it may be shown yet |
| `uneven_rhythm` | switch times spread by 25 % | yes |
| `speed_only` | speed and slope change, nothing else | no |
| `brake_on_purpose` | whole turns skidded to control speed | no |
| `safety_wedge` | the same wedge on steep ground, or while speed falls | no |

A turn is called a **carve** only if the tail's attack against its own edge is 2° or less AND path radius / (sidecut × cos(edge)) is between 0.60 and 1.15. Slip alone gave a false carve (#225).
Step skier and skis together with TR-BDF2, as in `sim/guided.py`, and commit each of its two stages.
**Kill rule:** if by hour 4 of the build stage no single gain set holds both a carve and a 10 s skid, post it. Tier 2 then makes faults by editing tracked real motion.

**Tracking real skiers (tier 3).** First, and enough for the main test: a reduced body whose feet follow the measured boot attitude and whose legs follow the measured length. (On skiers A–C, leg pumping moves the loss of a
quarter turn by 0.008 on average, 0.02 at most, #252.) Only then a full segment model with bounded joint torques, tracking the open 240 Hz poses.
Inputs allowed: slope, body mass and height, joint targets, start state. Path, turn time and later speed are results.
Heinrich 2022 (computed, not measured) found peaks of 1.27 (hip), 1.02 (knee) and 0.85 (ankle) N·m/kg in one turn with one body weight on the leg. Those are what that turn **needed**, not what a leg can do. Limit joints at 4.0, 3.5 and
2.5 N·m/kg (assumed), and report peak torques and the share of steps at a limit.
A balance helper is an outside force and does work, which is exactly what the main test measures. Its work is scored (`r4b.helper_work`).

### 4.8 `Motion`

`src/edgehold/motion.py`. Uniform time step. Per boot: hinge position, attitude, velocity, angular velocity, both accelerations, snow normal, cuff flex, and where known
snow force, moment on the boot, power lost by cutting, compaction and friction, attack, slip, grip margin and depth. Simulated and measured motion must state `meta["mass_kg"]`. Turns carry `t0, t1, dir, style, fault`. Accelerations must be the exact ones of the integrator, not differences.

## 5. Recording format SKR1 (`.skr`)

Code: `src/edgehold/recording.py`. Little endian, append only, so a crash loses at most the last chunk.

`53 4B 52 31 0D 0A 1A 0A`, then chunks: type (4 ASCII letters), payload length u32, payload, CRC-32 (zlib) of the three. Largest payload 1 MiB.

| Chunk | Payload |
|---|---|
| `HEAD`, once, first | JSON: format, session, created_utc, source, app, notes, streams. Each stream: id, side (left, right, none), place (cuff, shell, ski, leg, body), device, rate_hz, acc {range_g, scale}, gyro {range_dps, scale} or null, clock {resolution_ns, error_ppm or null}; `x_m`, metres in front of the boot centre, only for a sensor on a ski. Any other key is refused |
| `IMU_` | stream u8, flags u8, n u16, epoch u32, first sample index u64, device time of first sample i64 ns, sample period f64 ns, samples known lost just before u32, temperature f32 °C, host arrival i64 ns (−2⁶³ if unknown). If flag bit 0: n × i32 µs offsets. Flag bit 1: these are true uneven sampling times, not jittery stamps. Then n × 6 i16 (accel xyz, gyro xyz) or n × 3 |
| `CLKB` | clock beat: stream u8, 3 pad, epoch u32, device time i64 ns, host arrival i64 ns |
| `GNSS` | host time i64 ns, lat f64, lon f64, then f32: altitude, speed, course °, horizontal, vertical and speed accuracy. NaN if missing |
| `BARO` | host time i64 ns, pressure f32 Pa, temperature f32 °C |
| `EVNT` | JSON with t_host_ns and type: run_start, run_end, stomp, still, mount_changed, note |

- Physical value = count × scale (m/s², rad/s). The sensor's own axes are kept.
- A restart is a new epoch. Missing samples are missing: the reader starts a new segment. Nobody interpolates across it. The one exception is inside the estimators: `align.carry()` may carry a hole of at most 0.32 s, one lost radio block, in a copy of its own, with a stated error (22° per second of hole about each axis). The recording and its gaps stay as they are, and `RunReport.bridged` lists every hole that was carried. A gap is a new epoch, a jump in sample index, or a step more than 3 periods from the expected one. Jitter is not a gap.
- Use `t`: stamps with the jitter smoothed out by a line of time against index in each segment. `t_raw` holds the stamps as written.
- Sample times come from the device. Never assume the declared rate: a "100 Hz" public set really runs at 98.8–99.3 Hz, and that alone took a detector's score to zero (#101).
- The host clock is the phone's. `render()` makes host time equal to `Motion.t`, apart from injected errors, which it lists in the truth file. `labels.json` is on the host clock; a label's `t` is the switch into the turn.
- Arrival time is always late. The two sensors are aligned with beats and block arrivals (`analysis/align.py`).

## 6. Sensor model

`sim/render.py`, `render(motion, grade, rng, red=None, ...) -> .skr`. Steps, each with its own switch: hinge flex and sideways flex → lever arm including
angular acceleration → strap resonance 40–200 Hz → mounting rotation → chip bandwidth and delay, scale, bias, temperature drift, noise, clipping, rounding → true rate and
clock drift → block loss, outages, restart. What was injected goes in a sidecar truth file, never in the `.skr`.

Sideways flex is `lam = M / k`, with M the moment of the leg on the boot about +x_K, which is minus `boot_moment · x_K`; k = 25 N·m/deg, sweep 10–60 (assumed lever arm). In a loaded turn `lam` has the sign of `edge`: the cuff
tips further into the turn than the ski, so a cuff sensor reads too much edge. Measured motion has no moment: share the load between the feet by a stated rule and write it to the truth file.
Forward flex −1 to +11° (Petrone 2013, through #16), on top of the boot's fixed forward lean, which belongs to the mounting.
Sweep its **phase** against heading, not only its size.

Eight grades, `src/edgehold/grades.py`. They are scenarios, not specifications of products.

| Grade | Rate | Range | Loss | Meaning |
|---|---|---|---|---|
| g0 | 416 Hz | 32 g, 4000 °/s | 0 | ideal |
| g1 | 416 Hz | 16 g, 2000 °/s | 0 | reference logger |
| g2 | 104 Hz | 16 g, 2000 °/s | 0.2 % | own board over Bluetooth |
| g3 | 100 Hz | 8 g, 2000 °/s | 1 % | good watch |
| g4 | 50 Hz | 8 g, 2000 °/s | 3 % | cheap watch, fast |
| g5 | 25 Hz | 4 g, 1000 °/s | 5 % | cheap watch, slow |
| g6 | 50 Hz | 8 g, no gyro | 3 % | accelerometer only |
| g7 | 25 Hz | 4 g, no gyro | 5 % | accelerometer only, slow |

The **Red perturbation** (`grades.RED`) is frozen: cuff pitch 4.6° at four phases, sideways flex 3° per 72 N·m, strap roll −10 to +20°, 5° of camber change mid-turn, strap ringing,
5 % rate error, 50 ms clock step, 10 % gyro gain, a true 8° asymmetry. Every estimator result is reported with and without it.

## 7. Data

Raw files stay in `~/ski-coach-data`, or where `EDGEHOLD_DATA` points, outside git. `data/SOURCES.md` records source, licence and checksum. Converted files go to `derived/SET/` in the same folder:
recordings as `.skr`, measured motion as `.motion.npz`, labels as `labels.json` (`{"turns": [{"t": s, "dir": "left"}], "source": ...}`).
Numbers read from papers are in `data/digitised/`, with the reading error in the file. Tables from papers whose licence does not clearly allow it are not published; rows that need them then read NOT SCORED.

| Set | Licence | Use | Traps |
|---|---|---|---|
| Zenodo 18468439 + 22125670, giant slalom, 5 instructors | CC BY 4.0 | rung 4b, tier M | pose is turned 90° from track; hand-synchronised, off by −191 to +259 ms; suit edge is not truth; drop the right leg in D2 and D3 |
| Zenodo 22068548, leg sensors with video-timed turns | CC BY 4.0 | rung 5b | true rate about 99 Hz; gyro in run 1 only; 17186128 is the same data |
| Kaggle Beuken, sensors along a ski | Apache 2.0 | rung 5a | clips at ±32 g and ±250 °/s; use 1_23 runs 4–10; many duplicate files |
| Hrasko, a sensor on each ski | none: local only | rung 5c | time stamps are generated, not measured |
| SkiTurnDetection, phone at 10 Hz, hand labels | none: local only | rung 5b | |
| Zenodo 23233863, commercial scores | CC BY 4.0 | repeatability only | not raw signals and not truth |

Data without a licence is never copied into git, not even in part.

## 8. Analysis and coaching

Order: `align → attitude → turns → skid → metrics → pipeline.analyse(recording, history) -> RunReport`. Types: `analysis/types.py`, `report.py`.

What a boot sensor cannot know, whatever the filter: a constant roll of the strap; cuff bend in step with heading; sideways cuff bend; the snow plane while going straight; which boot it is on. So:

- Tilt comes from the integrated gyro, held by the plane that the ski's long axis sweeps. Edge is `asin(n·y)`. In a balanced turn the accelerometer hides about 45° of a 50° edge (#192).
- The long axis is pooled over the day and refitted only after a `mount_changed` event.
- Zero is the middle of the range (`reference: "boot"`) unless a flat reference passed that day (`"flat"`): several still or gliding moments at opposite headings. With `"boot"`, a steady wedge and a true left/right
  difference vanish exactly, so both are returned with `valid=False` and the reason "Needs a flat reference today", never as 0.
  The left/right number contains the zero error of both boots, and a sideways slope at the flat place moves both the same way, so the two errors are added. It is withheld if the sum is above 8°. Today each boot claims
  4.1° at best, so it is nearly always withheld.
- A steady lag of the wrong sign, or an inside ski that tips more than 1.43 times as far as the outside one, makes the app ask the skier to check left and right; nothing is then coached from the pair.
- Without a gyro, only turn count, rhythm, turn time and speed are attempted.

| Metric | Policy | Use | Smallest change that means something | Basis |
|---|---|---|---|---|
| turn count, turn time | show | context | –; 0.3 s | #198, #152 |
| edge travel | show, labelled "boot" | context | 4° | #193, #120: two independent estimates |
| speed, turn-average radius | show, from phone GNSS | context | 1 m/s | PMC12349078 |
| rhythm | show | technique | 0.10 in spread | #198, #152 |
| boot-to-boot lag, inside-ski slope | trend over 3 or more runs | technique | 60 ms; 0.3 | #52, #122 |
| wedge; left/right edge difference | flat reference only | technique | 5°; 8° | #23, #120, #257 |
| where edge builds in the turn | research | technique | 0.08 of the turn | #152, exploratory |
| skid class, vibration, absolute peak edge, edge rate | research, never shown | | | no labelled data |
| fore-aft, weight split, newtons, skid degrees, upper body, total score | not measured, and we say so | | | #31 |

**Context** describes the run. It is never a cue and never a win, so more edge travel is not praised. **Technique** may lead to a cue or a win if its policy allows and the metric is valid.
"Where edge builds" is the share of the turn, from switch to switch, at which |tilt| first reaches half of that turn's peak.

Two triggers, kept apart. A **level** seen in 3 comparable runs: lag above 60 ms, inside-ski slope below 0.70 (a guess), wedge above 5°; and the present run must lie nearer to the limit than to health. Runs that are parts of one descent (a wait, a file cut by the app) count once. A **change** against the skier's own earlier runs: rhythm, and every win. A fault that is always there
never shows as a change. Runs are comparable if mounting (`mount_id`), slope, speed and turn size are alike; b1-metrics sets the numbers.

**Coaching rules.** No sound and no prompt while moving. The skier taps Review when seated. The first recorded run is a warm-up without advice and says why ("Learning your boots"). At most one focus per run, 12 words or fewer, about
what the skis do on the snow, phrased as something to try. Edge angle is never a target, because more edge mostly means more speed (#21). A win appears only for a technique change above the table's limit,
against two or more earlier runs. "No clear difference" is a proper, calm answer. The card may go from "waiting" to a result when the turns have arrived; a coaching headline never changes while it is on screen.

**A wedge is a safe way to control speed.** It is never criticised. A cue about it needs a flat reference, easy ground and steady gentle speed, and is an invitation: "Try letting your skis run parallel at the end of easy turns."
On steep ground, with falling speed, or with slope or speed unknown: no wedge cue. The same holds for any cue that would make a braking skier go faster.

## 9. App

`web/` is a static page: review card, turn traces, history, file import, export. It reads `RunReport` and `ReviewCard` JSON and needs no network.
`webengine/` runs `edgehold.analysis` and `edgehold.coach` unchanged in Pyodide. These two packages may import only numpy and the standard library; a test checks it. Filters and peak finding are in `analysis/filters.py`.
`ios/` is Swift: Bluetooth and motion recording to `.skr`, GNSS, background operation, and a web view showing `web/`. It is labelled **uncompiled** until somebody has built it on a Mac.
No account, no server, no analytics. Dark ink on white, buttons 56 points or more, gaps drawn as gaps. The go or no-go test must use WebKit, not only Chromium: iPhone web views have a tight memory limit and do not load local files like a server does. If it fails, the fallback is a C99 port tested against the Python results, in a later stage.

## 10. Repository

| Path | Holds |
|---|---|
| `src/edgehold/{frames,recording,motion,grades,report,fixture}.py`, `sim/{api,guided,stub_core}.py`, `analysis/{types,filters}.py`, `validate/api.py`, `tests/*.py`, `validation/*` outside results, saboteurs, grades and predictions | the shared interface. Change it only on purpose, in a change of its own (CONTRIBUTING.md) |
| `docs/background.md` | facts from the early notes, with sources |
| `src/edgehold/sim/`, `analysis/`, `coach/`, `data/`, `validate/rungs/` | one module or folder per stream |
| `validation/` | CRITERIA.md, criteria.json (frozen), `law.py` (reference law, not to be copied into a core), vectors, lock log, results. `results/` and `locklog/SET.md`: only by the stream that owns the rung |
| `data/` | SOURCES.md, digitised numbers |
| `web/`, `webengine/`, `ios/`, `firmware/`, `hardware/`, `docs/` | app, firmware, mounts, guides |
| `tests/` | shared tests; each stream adds its own folder |

`./check.sh` sets up the environment and runs the fast tests of every part, `./check.sh all` everything. `python -m edgehold` lists the commands; `endtoend` runs the whole chain on simulated runs and scores it against the truth. Python 3.12, managed by uv. Dependencies are in `pyproject.toml`; the phone code may use numpy only. Put slow tests behind `@pytest.mark.slow`, and tests needing the open data behind `@pytest.mark.data`.
A rung is a module in `validate/rungs/` with `IDS` and `run(ids)`; it is found by itself.


## 11. Out of scope for version 1

Live feedback on the descent. Free full-body control. Full-slope particle snow. Powder, moguls, ice and jumps: they are not detected, and nothing in version 1 notices them. Fore-aft balance, pressure and force.
A total score. Android, watch apps and app stores. Social features and cloud. A custom circuit board. Any one device's firmware beyond a small reference. Copying from unlicensed projects.
Building on the prior project `slope` (MIT) was considered: it is our baseline to beat and we may read its files, but its mounting estimate repeats worse than ours (6.8° and 12.5° against 3.7° and 1.4°, #54).

