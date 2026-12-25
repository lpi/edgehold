#!/bin/bash
# Collects what the app shows and runs into ios/Web/: the review page, Python for the web view, the analysis, one example. Run it before every build
# that should contain new Python or page code. Works on a Mac and on Linux with nothing but python3 and the network (the first time only).
set -e
cd "$(dirname "$0")/.."
python3 webengine/fetch_pyodide.py
python3 webengine/pack.py
find ios/Web -mindepth 1 ! -name README.txt -delete; mkdir -p ios/Web/web ios/Web/webengine/vendor ios/Web/webengine/dist ios/Web/fixtures
cp -R web/index.html web/styles.css web/js ios/Web/web/
cp webengine/{engine.js,phone.js,worker.js,test.html,test.js} ios/Web/webengine/
cp -R webengine/vendor/pyodide ios/Web/webengine/vendor/
cp webengine/dist/edgehold.zip ios/Web/webengine/dist/
cp fixtures/linked_turns.skr ios/Web/fixtures/
cp fixtures/linked_turns.skr ios/Web/example.skr
cp LICENSE ios/Web/
du -sh ios/Web
