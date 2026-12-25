#!/bin/bash
# ./check.sh        set up the environment and run the fast tests of every part (about 5 minutes)
# ./check.sh all    also the slow tests and those that need the open data sets (about an hour) and the page in a real browser
# Words after that go to the main pytest, for example ./check.sh all -k turns
# A part whose tool is missing (node, swift, a browser) is named as SKIPPED, never passed over in silence.
cd "$(dirname "$0")" || exit 1
export PATH=$PATH:$HOME/.local/bin
uv sync -q || exit 1
SEL=(-m "not slow and not data"); [ "$1" = all ] && { ALL=1; shift; SEL=(); }
bad=0; list=()
part() { # NAME COMMAND...
  local n=$1; shift; echo "== $n"
  if "$@"; then list+=("ok       $n"); else list+=("FAILED   $n"); bad=1; fi
}
skip() { list+=("SKIPPED  $1: $2"); }
bands() { (cd bandtool && uv run -q python -m pytest -q); }
engine() { python3 webengine/fetch_pyodide.py && python3 webengine/pack.py && uv run -q python webengine/test/make_recordings.py && (cd webengine/test && npm install --no-audit --no-fund --silent) && node webengine/test/run.mjs chromium > out/engine/chromium.log || { tail -n 40 out/engine/chromium.log; return 1; }; }

part "simulator, analysis, coaching, validation" uv run -q pytest -q "${SEL[@]}" "$@"
part "mounts and recorder firmware (compiled for this computer)" uv run -q pytest -q hardware firmware
part "band tool against the pretend band" bands
part "band key reader" python3 -I ios/test_band_key.py
if command -v node > /dev/null; then part "review page, logic" node web/tests/unit.mjs; else skip "review page" "no node"; fi
if [ -n "$ALL" ]; then
  export CHROMIUM=${CHROMIUM:-$(ls -d "$HOME"/.cache/ms-playwright/chromium-*/chrome-linux64/chrome 2> /dev/null | tail -n 1)}
  if command -v node > /dev/null && [ -x "$CHROMIUM" ]; then
    part "review page in Chromium" node web/tests/browser.mjs
    mkdir -p out/engine; part "the analysis inside the page, Chromium, same answers as here" engine
  else skip "pages in a browser" "needs node and Playwright's Chromium"; fi
  if command -v swift > /dev/null; then part "iPhone app, the parts that build on Linux" ios/check.sh; else skip "iPhone app" "no swift here (ios/check.sh)"; fi
fi
echo; printf '%s\n' "${list[@]}"
exit $bad
