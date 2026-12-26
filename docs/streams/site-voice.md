# Edgehold public voice and website choices

This document records the message, structure, drawing choices, and voice rules behind `site/` so that later public text (`README.md`, release notes, guides, and future pages) stays consistent.

## 1. Readers, in order, and the one thing each should remember

1. **A skier who carves cleanly on gentle runs, whose tails wash out when it gets steeper.**
   - *Remember:* Edgehold is an open-source effort to turn two cheap fitness bands on your boots into quiet chairlift feedback on what changed between your clean turns and your washed-out ones—and it is honest enough to tell you it is not ready for your boots yet.
2. **Someone who might help (code, physics, 3D printing, filming, skiing with sensors).**
   - *Remember:* You do not need to understand the whole project to help; five concrete, bite-sized jobs are open right now, each pointing directly at a file in the repository.
3. **A sceptic who wants the evidence.**
   - *Remember:* Limits were frozen before our software ran (with seen-data exceptions documented in `validation/CRITERIA.md` section 7), none was moved afterwards, misses and audit caveats are published beside passes, and the full scoreboard sits one click away on `evidence.html` (backed by `STATUS.md` and `validation/results/`).

## 2. Page structure

The first draft (`ready/site`) was honest, but opened like a specification, used internal jargon on the front page, and placed raw test tables where a visitor needed to understand the problem first.

The rewrite splits the site into two focused static pages (plus `404.html`):

- **`site/index.html`** follows the three readers in order:
  1. **Opening on snow:** starts with the wash-out problem on steeper pitches, followed immediately by a plain early-project box (nothing tried with a real band, iPhone, or boot yet; cannot reliably detect a wash-out yet; simulated skier failed its real test; and why joining is still worthwhile).
  2. **The snow-track drawing:** an inline SVG showing a clean carve beside a tail wash-out, seen from above, followed by a plain statement of what two boot sensors can and cannot measure.
  3. **How a ski day is meant to work:** three short steps (two cheap bands on the cuffs, quiet while skiing, one calm note on the lift) plus the safety and independence disclaimer.
  4. **Five concrete ways to help:** desk-testing a Xiaomi Smart Band 10, compiling the iPhone app in Xcode, printing and test-fitting the boot mount, fixing the simulated skier and snow physics, and sense-checking the first-ski-day filming and snow plan—each naming who it suits and linking to existing repository files, with an explicit note not to send recordings or videos yet.
  5. **Where it stands today:** plain-English summary of `STATUS.md` (25 December 2026) with no internal jargon, linking to `evidence.html`.
- **`site/evidence.html`** holds the sceptic's detail: definitions of `STATUS.md` terms, the full validation ladder tally with its pass breakdown by kind, held-out validation table, ten-seed simulated verification table, software/WebKit parity checks, known misses, and completely untested items.

## 3. Voice rules (for website, README, release notes, and public docs)

1. **Start on snow, with the skier's problem.** Introduce hardware, file formats, and physics only after the reader knows why they matter.
2. **Plain, warm, specific, short sentences.** Use words a skier actually says on a chairlift (*groomer*, *fall line*, *tails wash out*, *boots*, *cuffs*, *phone GPS*). Dry humour is welcome when it comes naturally (*"or swear you did"*); never force jokes.
3. **Keep internal words off front-door pages.** Translate internal project terms into everyday language on landing pages, README introductions, and release summaries:
   - Avoid `Core A` / `Core B` → say *the snow simulator* or *two independent snow solvers*.
   - Avoid rung IDs (`r5b.phone_skill`, `r4b.loss`, `r5c`, etc.) → say what the test actually measured (*finding turns on real skiing*, *simulated skier on real races*).
   - Avoid `.skr` / `.sbrl` → say *recordings* or *raw band logs*.
   - Avoid `WEAK` without explanation → explain that a simple model knowing nothing about skiing passes too (keep exact `STATUS.md` terms on `evidence.html` where cross-checking matters).
   - Avoid `GNSS` and `IMU` → say *phone speed* / *phone GPS* and *motion sensor* (or *boot sensor*).
4. **Hard bans:**
   - **No marketing superlatives** (*revolutionary*, *seamless*, *cutting-edge*, *game-changer*, *best-in-class*, *powerful*, *effortless*).
   - **No stock AI phrasing** (*delve*, *landscape*, *at its core*, *bridging the gap*, *empowers*, *unlock*, *built from the ground up*, *journey*, *here's why*, *whether you're X or Y*).
   - **No "not X, but Y" slogans** (or "not X — Y" contrasts dressed up as punchlines). State plainly what Edgehold does and what it does not do.
   - **No invented quotes, users, prices, or results.**
   - **Do not include personal details about the project author.** Speak to the shared experience on snow.
5. **Numbers come only from `STATUS.md` (or linked validation files).** Keep front-door summaries brief and light on numbers (four to six plain sentences with at most two or three numbers; put full test tables and counts on `evidence.html`). Explain every number in everyday words (for skill scores, say *0 means no better than chance*, not *0 is a coin flip*), keep verification (our models agreeing with math or each other) strictly separate from held-out validation (real skiing nobody tuned on), and state caveats right beside passes.
6. **Standing disclaimers and privacy boundaries:**
   - State plainly that Edgehold is an independent open-source project and is **not affiliated with Carv or Xiaomi**.
   - State plainly that Edgehold is **not a safety device** (no screens or attention while moving; never chase steeper or faster skiing).
   - State plainly that **AI agents wrote most of the code and text here** (read it with the same care as the work of a stranger).
   - **No upload forms and no requests to send recordings or videos** until consent and privacy handling are designed.
   - **Every public number must have a source file and row** recorded in `docs/streams/b2-public.md`. Never quote a pooled number where drawn runs hide real-motion errors, and never quote a single lucky seed as typical.

## 4. Inline SVG drawing rules

- The snow-track illustration (`site/index.html`) compares a **clean carve** and a **tail wash-out** on a left turn seen from above, with downhill pointing down.
- Physical geometry was generated from a kinematic path model: two thin parallel arcs for the clean carve with skis aligned tangent to the rails; the same clean entry above the fall line for the wash-out, opening below the fall line into a widening smeared fan as the tails drift outward and the skis pivot across the track.
- Always label schematic illustrations clearly as drawings (*"Drawing — not measured tracks"*).
- Use CSS custom properties (`--svg-*`) so the drawing stays crisp and high-contrast in both light and dark modes.
- Place paired panels in a responsive grid (two columns on desktop, one column on narrow phones) so inline SVG labels remain legible at 390 px without shrinking below readable size.

## 5. Visual review and read-aloud revision log

Screenshots were captured in headless Chromium at **390 px** and **1280 px** (plus 320 px overflow checks) in light mode, dark mode, and with `prefers-reduced-motion: reduce`, and inspected top to bottom across two revision passes.

**Issues caught from screenshots and fixed:**
1. **Header wrapping:** at 1280 px the `GitHub` button wrapped onto a second line, and at 390 px `Evidence` wrapped onto a second nav row. Widened `--measure` to `54rem` (while keeping prose at `42rem`), tightened nav labels (`Ski day`, `Help`, `Status`, `Evidence`), and set `flex-wrap: nowrap` on the mobile nav strip so both viewports hold clean single-row navigation.
2. **SVG label collisions and clipping:** in the initial `265 × 305` viewBox, `"Entry"` / `"Starts clean"` collided with `"Downhill"`, and side callouts clipped at the panel edges. Expanded the viewBox to `320 × 308`, shifted the curves into the middle, moved `"Downhill"` to top-left, and verified zero text clipping and zero label overlaps at 320, 390, and 1280 px.
3. **Top/bottom main padding eaten by CSS specificity:** `.container` (`padding: 0 1.75rem`) had higher specificity than `main` (`padding-top: 2rem`), pushing the hero eyebrow right up against the header border. Fixed with `main.container`.
4. **Mismatched card heights on `evidence.html`:** stacked the "What does not work yet" and "What is completely untested" cards cleanly instead of an uneven two-column split.
5. **Contrast bump:** darkened `--wash` in light mode from `#9a3412` to `#8c2d0b`, lifting minimum measured text contrast across the entire site to **8.01:1** in light mode and **8.78:1** in dark mode.

**Cuts made by reading aloud as all three readers:**
- Replaced developer phrasing on the front page (*"pipeline"*, *"phone browser engine"*, *"50 Hz"*) with plain words (*"the analysis"*, *"50 samples a second"*).
- Cut a third hero button (`Code on GitHub`, already in the header and help section) so mobile buttons stay compact.
- Trimmed duplicate wording between the drawing intro paragraph and its caption.
- Cut throat-clearing filler in task 1 (*"This removes our biggest guesses."*) and made task 5 speak directly to filming and skiing with sensors while keeping the no-upload rule explicit.

**Final checks (headless Chromium):**
- `0 px` horizontal overflow at 320 px, 390 px, and 1280 px on `index.html` and `evidence.html`.
- `0` external network requests, `0` console/runtime errors, `0` scripts.
- Keyboard `Tab` order walks cleanly from `Skip to content` through header links to page actions with visible focus outlines.
- `prefers-reduced-motion: reduce` switches `scroll-behavior` from `smooth` to `auto` and disables transitions.
- Final full-page screenshots saved locally in `out/site-390.png` and `out/site-1280.png` (git-ignored).
