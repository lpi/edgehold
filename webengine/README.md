# The analysis inside a web page

The same Python files that run on the desk run in the review page, on the phone or in any browser. No server, no network.

```
python3 webengine/fetch_pyodide.py      Python 3.12.7 and numpy 2.0.2 for the browser, version and SHA-256 fixed (17 MB, not in git)
python3 webengine/pack.py               the unchanged files from src/edgehold (recording, report, frames, analysis, coach)
python3 webengine/serve.py              then open the address it prints: Files, open a .skr
```

`webengine/test.html` on the same server shows start time, analysis time and memory.

| File | What |
|---|---|
| `bridge.py` | the one function called from the page. Always answers with JSON; damaged files get a sentence, not an error |
| `worker.js` | loads Python away from the page, so the page never freezes |
| `engine.js` | events in, `window.edgehold.show()` out; keeps the list of files and their runs |
| `phone.js` | the same for the iPhone app: which recordings are new, saving, deleting |

**Two traps.** Files must arrive with a real `Content-Type` header: through a custom address scheme without one, WebAssembly refuses to stream and Python never starts. And `file://` does not work at all.

## Tests

```
uv run python webengine/test/make_recordings.py [REAL.skr ...]      recordings and the desktop's answers, in out/engine/
cd webengine/test && npm install && npx playwright install webkit && cd ../..
node webengine/test/page.mjs webkit                                 the page's rules about files, deleting, order and words, with a made-up analysis: seconds, no Python
node webengine/test/run.mjs webkit                                  every file compared with the desk, the review page, the phone's side of it
xvfb-run -a python3 webengine/test/scheme.py PATH/webkit-NNNN/minibrowser-gtk       the same through edgehold://app/, as in the iPhone app
```
Without administrator rights, unpack the libraries WebKit misses with `apt-get download` and `dpkg -x`, and copy them into its `sys/lib` folders.
`webengine/test/cloud.sh` measures clock times on a machine that is not busy.
