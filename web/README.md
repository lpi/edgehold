# Edgehold Web Review UI (`web/`)

Offline, zero-build, zero-network review interface built for chairlift reading in bright snow glare with ski gloves on.

## Serving locally

From the repository root or inside `web/`:

```bash
python3 -m http.server 8000 --directory web
```

Then open `http://127.0.0.1:8000/`. No build step, framework, or external network requests are used. Relative URLs only and zero inline scripts, so it also loads inside an iOS `WKWebView` custom scheme (`app://edgehold/web/index.html`).

## JavaScript Interface (`window.edgehold`)

Agreed with `b1-phone` (`webengine/` and `ios/`):

1. **`window.edgehold.show(reports, cards, opts?)`**
   - `reports`: array of `RunReport` JSON objects (`src/edgehold/report.py`), chronological (newest last).
   - `cards`: array of `ReviewCard` JSON objects matching `reports` (newest last).
   - `opts` (optional): `{ isExample?: boolean, selectIndex?: number }`. Defaults `isExample` to `false` so real data clears the example-data banner.
   - **Immutability rule:** if the currently displayed run is in `state === "waiting"`, `show()` transitions it to its finished result when data arrives. Once a non-waiting coaching headline is shown on screen, `show()` never mutates that headline while that run remains on screen.
2. **Outgoing event `edgehold:analyse`**
   - Dispatched on `window` when the skier picks a `.skr` file:
     ```js
     window.dispatchEvent(new CustomEvent('edgehold:analyse', {
       cancelable: true,
       detail: { name: file.name, bytes: arrayBuffer }
     }));
     ```
   - `webengine/engine.js` calls `event.preventDefault()`, runs Python analysis in a Web Worker, and calls `window.edgehold.show(reports, cards)`.
3. **Incoming event `edgehold:status`**
   - `webengine/engine.js` dispatches `{ detail: { state: 'loading' | 'working' | 'ready' | 'error', message: string } }` on `window`.
4. **Outgoing event `edgehold:delete`**
   - Dispatched on `window` when the skier deletes a run or clears all runs:
     `{ detail: { run_id: string | null, all: boolean } }`.

## Running tests

```bash
node web/tests/unit.mjs
node web/tests/browser.mjs
```

`browser.mjs` serves `web/` on a local `127.0.0.1` HTTP server, drives the Chromium binary in `~/.cache/ms-playwright/` via Chrome DevTools Protocol, checks zero console errors, zero external network requests, button sizes (`>= 56 px`), computed WCAG contrast (`>= 7:1`), gap honesty, peak preservation, headline immutability, keyboard & screen-reader names, ZIP export validity, and saves iPhone & laptop screenshots into `web/screenshots/`.
