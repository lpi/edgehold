# Stream Write-Up: `b1-review-ui`

> **Partly out of date.** The page was repaired after two reviews: see [b2-page.md](b2-page.md) and the top of `web/js/app.js` for the interface. The example day, delete, status and Day view described below are the old ones.

**Agent:** `b1-review-ui` (Gemini Neon)  
**Owned paths:** `web/`, `docs/streams/b1-review-ui.md`  
**Scope:** Offline, zero-build, zero-network chairlift review UI (`HTML`, `CSS`, plain ES modules) for Edgehold.

---

## 1. What Was Built

`web/` is a calm, positive-polarity chairlift review page designed to be read in bright snow glare with ski gloves on. It uses plain HTML, CSS, and JavaScript ES modules with **no framework, no build step, no inline scripts, no absolute URLs, and zero external network requests**. It works directly from any plain static file server (`python3 -m http.server --directory web`) as well as inside an iPhone `WKWebView` (`app://edgehold/web/index.html`).

### Files in `web/`
- `web/index.html` — semantic shell, relative asset paths, zero inline scripts, `data:,` icon (prevents `/favicon.ico` 404s).
- `web/styles.css` — daylight-first WCAG AAA (`>= 7:1` everywhere), every interactive button `>= 56 × 56 px`, `.large-text` scale mode, responsive from `320 px` to laptop (`1280 px+`), zero horizontal overflow.
- `web/js/strings.js` — every English UI string in one file. The name **Edgehold** appears once (`S.brand`), small (`14 px`).
- `web/js/trace.js` — gap-honest, peak-preserving boot-tilt reducer (`reduceTrace`), `RunReport.gaps` + `null` + timestamp-jump splitter (`buildBootSamples`), left–right turn pair framer (`buildTurnPairs`, `frameTurnPair`), zero-crossing boot-lag bracket finder (`computeLagBrackets`), plain-English text version generator (`describeTurnPairText`), and WCAG contrast math (`contrastRatio`). Strictly follows `SPEC.md` section 3 & `src/edgehold/report.py` signs (`+deg` = tipped right / right turn, `-deg` = tipped left / left turn).
- `web/js/metrics.js` — strictly allows only the 10 displayable metrics from `SPEC.md` section 8 / `report.py` (never shows the 6 research metrics), consumes `RunReport.changes` and `RunReport.levels` directly (with earlier-run median fallback), and withholds flat-reference metrics (`wedge_deg`, `lr_edge_diff_deg`) with their reason instead of ever reporting `0°`.
- `web/js/zip.js` — zero-dependency standard ZIP archive writer (STORE, UTF-8 names, IEEE CRC-32) exporting `README.txt`, `runs.json`, `cards.json`, per-run JSON files, and any opened `.skr` files.
- `web/js/example-day.js` — 6-run synthetic Example Day labelled everywhere as **Example data — not your skiing**, covering all 5 `ReviewCard` states (`warmup`, `steady`, `not_enough`, `focus`, `waiting`), boot gaps, paired lag, inside-ski flatness, flat vs. boot vs. withheld (`none`) references, and validated against Python's `edgehold.report.run_report()` / `review_card()`.
- `web/js/views.js` — DOM/SVG renderers for the four views: **Review**, **Turns**, **Day**, and **Files**.
- `web/js/app.js` — state controller, `window.edgehold` interface, headline immutability lock, keyboard shortcuts (`ArrowLeft`/`ArrowRight`), and custom events.
- `web/tests/unit.mjs` & `web/tests/browser.mjs` — zero-dependency Node unit tests and headless Chromium (CDP against `~/.cache/ms-playwright/`) E2E + screenshot suite.

---

## 2. Interface Agreed With Other Streams

### `b1-phone` (`#302`, `#308` on channel `interface`)
- **`window.edgehold.show(reports, cards, opts?)`**: takes chronological arrays (newest last) of plain `RunReport` and `ReviewCard` JSON objects. Calling `show()` externally defaults `isExample: false` (clearing the example-data banner).
  - **Headline immutability:** if the currently displayed run is in `state === "waiting"`, `show()` transitions it to the finished result when data arrives. Once a non-waiting coaching headline is shown on screen, `show()` never mutates that headline while that run remains on screen.
- **Outgoing `edgehold:analyse` event**: `CustomEvent('edgehold:analyse', { cancelable: true, detail: { name, bytes: ArrayBuffer } })` when the skier opens a `.skr` file. If `webengine/engine.js` calls `event.preventDefault()` (or has emitted `edgehold:status`), the UI shows calm analysis status; in standalone file-server mode without an engine, the UI explains cleanly that `.skr` analysis requires the local engine.
- **Incoming `edgehold:status` event**: `{ detail: { state: 'loading' | 'working' | 'ready' | 'error', message } }`.
- **Outgoing `edgehold:delete` event**: `{ detail: { run_id: string | null, all: boolean } }` when deleting one run or clearing all data.
- **iOS WebView readiness**: relative URLs only, zero inline scripts, zero speculative fetches to `../webengine/`.

### `b1-metrics` (`iface-data` `8650898`, `092bc91`, `6d0e059`)
- Merged `iface-data` (`6d0e059c81f6`). `web/js/metrics.js` reads `RunReport.changes` and `RunReport.levels` directly when present and ignores `RunReport.mount`. Every Example Day run round-trips cleanly through `edgehold.report.run_report()`.

### `b1-coach`
- `b1-coach` starts in the next stage after the first merge. All card states, headline length (`<= 12` words), external-focus phrasing, and rules follow `SPEC.md` section 8 and `docs/background.md`.

---

## 3. Screenshots of All States (iPhone `390×844`, `320 px`, Large Text, Laptop)

Every screenshot below was captured in headless Chromium served from a plain `127.0.0.1` HTTP file server and visually inspected. Two layout/visual issues caught during screenshot inspection were fixed before finalizing:
1. CSS `.banner { display: flex }` initially overrode native `[hidden]`, showing the `"New run ready"` bar prematurely -> fixed with `[hidden] { display: none !important; }` and asserted in `browser.mjs`.
2. In the paired boot-tilt SVG, the lag pill initially drew behind the right-boot path and Day metric units wrapped (`55\nms`) -> fixed by rendering the white-backed `+171 ms` lag pill after trace paths, switching to exact zero-crossing interpolation, and adding `white-space: nowrap` to metric values.

### Review — All 5 States (`focus`, `waiting`, `steady`, `warmup`, `not_enough`)

| Focus (headline + observation + win + drill) | Waiting for data (syncing, cue held) | Steady (no clear difference) |
| :---: | :---: | :---: |
| ![Focus state](../../web/screenshots/review-focus.png) | ![Waiting state](../../web/screenshots/review-waiting.png) | ![Steady state](../../web/screenshots/review-steady.png) |

| Warm-up (learning boots) | Not enough data (coaching paused) |
| :---: | :---: |
| ![Warm-up state](../../web/screenshots/review-warmup.png) | ![Not enough state](../../web/screenshots/review-not-enough.png) |

### Turns — Paired Boot Tilt (Solid vs Dashed + Unbridged Gap) & Timing-Only Fallback

| Paired boots on one axis with 420 ms gap & text version | Angles withheld (turn timing only, 0 angle paths) |
| :---: | :---: |
| ![Paired boot tilt with gap](../../web/screenshots/turns-paired-gap.png) | ![Turn timing only](../../web/screenshots/turns-timing-only.png) |

### Day (Metrics vs Earlier Runs + Honest Not-Measured List) & Files (Open, Example, Export ZIP, Delete)

| Day view | Files view |
| :---: | :---: |
| ![Day view](../../web/screenshots/day-view.png) | ![Files view](../../web/screenshots/files-view.png) |

### Accessibility & Responsive Layouts (`Large text`, `320 px`, `1280×800` Laptop)

| Large text mode (`390×844`) | Narrow phone (`320×568`) | Laptop (`1280×800`) |
| :---: | :---: | :---: |
| ![Large text mode](../../web/screenshots/review-large-text.png) | ![320 px narrow phone](../../web/screenshots/review-320px.png) | ![Laptop viewport](../../web/screenshots/laptop-review.png) |

---

## 4. Verification Results

Commands run:
```bash
node web/tests/unit.mjs
node web/tests/browser.mjs
./check.sh
```

| Check | Result | Evidence |
|---|---|---|
| Plain file server + zero network | **PASS** | 9 local same-origin requests, `0` external requests, `0` failed requests |
| Console & runtime errors | **PASS** | `0` console errors/warnings, `0` uncaught exceptions |
| Gloved touch targets (`>= 56 px`) | **PASS** | Every visible button `>= 56 × 56 px` across all 4 views at `320 px`, `390 px`, Large Text, and `1280 px` |
| WCAG AAA contrast (`>= 7:1`) | **PASS** | 15 palette pairs tested in unit tests; minimum computed rendered contrast across live DOM & SVG text is **8.42:1** (`>= 7:1`) |
| Responsive width (`320 px` – laptop) | **PASS** | `0 px` horizontal overflow at `320 px` (normal & large text), `390 px`, and `1280 px` |
| Gap honesty (no bridged gaps) | **PASS** | 144/144 unit gap cases (`drop`/`null`/`breakBefore`), `fixtures/run_report.json` right-boot gap `[7.5, 7.625]` splits into 2 SVG paths, Run 4 left-boot gap splits into 2 SVG paths with `GAP` marker |
| Peak preservation (no lost peak) | **PASS** | 1-sample `+53.5°`/`-47.2°` peaks survive `12,001 -> 300 px` decimation; 1-sample `+54.0°`/`-51.0°` peaks verified in rendered SVG path coordinates |
| Headline immutability | **PASS** | `waiting` transitions to `focus` via `window.edgehold.show()`; subsequent `show()` with a mutated headline for the displayed `run_id` leaves the shown headline unchanged |
| Research metrics & flat-ref honesty | **PASS** | All 6 research metrics blocked from DOM; `wedge_deg` and `lr_edge_diff_deg` show `Withheld` + reason when `reference !== "flat"`, never `0°`; all 6 `NOT_MEASURED` items displayed |
| Keyboard & screen reader names | **PASS** | `ArrowLeft`/`ArrowRight` step runs/turn pairs; CDP `Accessibility.getFullAXTree` verifies `0` unnamed buttons, headings, or `role="img"` SVGs |
| Branding constraint | **PASS** | `"Edgehold"` appears exactly `1` time in visible text (`14 px` small top-left brand) |
| ZIP export validity | **PASS** | Built ZIP (`README.txt`, `runs.json`, `cards.json`, `runs/*`, `recordings/*.skr`) passes Python `zipfile.ZipFile.testzip() is None` |
| Python `report.py` schema & repo tests | **PASS** | All 6 Example Day reports/cards parse via `edgehold.report.run_report()` / `review_card()`; `./check.sh` 35/35 passed |

---

## 5. What Is Not Yet Tested

- **Real iOS `WKWebView` / WebKit & Pyodide integration:** tested in Linux headless Chromium here; WebKit + `app://edgehold/` + `webengine/engine.js` integration belongs to `b1-phone` (and a real iPhone build on a Mac).
- **On-snow gloved / sunlight usability:** no real skier or outdoor snow-glare test has been run yet.
