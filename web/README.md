# Edgehold Web Review UI (`web/`)

Offline, zero-build, zero-network review interface built for chairlift reading in bright snow glare with ski gloves on.

## Serving locally

From the repository root or inside `web/`:

```bash
python3 -m http.server 8000 --directory web
```

Then open `http://127.0.0.1:8000/`. No build step, framework, or external network requests are used. Relative URLs only and zero inline scripts, so it also loads inside an iOS `WKWebView` custom scheme (`app://edgehold/web/index.html`).

## JavaScript interface

`window.edgehold.show(reports, cards, opts)` and the three events are described at the top of `js/app.js`; `webengine/engine.js` is the other side. What matters most:

- The page keeps **three sets of runs apart**: your own, saved reports opened from a file, and the example. One is on screen.
- **Deleting** acts on the set on screen. Only for your own runs does the page send `edgehold:delete`, after a question, with the keys of exactly the recordings that the question counted.
- A finished card that is on screen never changes its words. A waiting card may turn into its result.
- A report without a card is shown as such. The page makes up no advice.

## The example day

`js/example-day.js` is written by `tools/make_example.py`: drawn turns with a late inside boot, through the sensor model, the analysis and the coach. Do not edit it by hand.

```bash
uv run python web/tools/make_example.py            # draw, analyse, coach, write
uv run python web/tools/make_example.py --cards    # after a change in the coach's words: ask the coach again
uv run python web/tools/make_example.py --check    # do card, picture and numbers agree?
```

## Running tests

The unit tests ask the Python analysis and coach as well, so run `uv sync` in the repository first.

```bash
uv sync
node web/tests/unit.mjs
node web/tests/browser.mjs
(cd webengine/test && npm install) && node webengine/test/page.mjs chromium      # recordings, deleting, order, words: one case per known fault
```

`browser.mjs` serves `web/` on a local `127.0.0.1` HTTP server, drives the Chromium binary in `~/.cache/ms-playwright/` via Chrome DevTools Protocol, checks zero console errors, zero external network requests, button sizes (`>= 56 px`), computed WCAG contrast (`>= 7:1`), gap honesty, peak preservation, headline immutability, keyboard & screen-reader names, ZIP export validity, and saves iPhone & laptop screenshots into `web/screenshots/`.
