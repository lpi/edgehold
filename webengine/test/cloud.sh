#!/bin/bash
# Clock times on a machine that is not busy. It installs node and Playwright's browsers. From the
# repository root, after ./check.sh all has filled webengine/vendor, webengine/dist and out/engine: bash webengine/test/cloud.sh
set -e
cat /proc/loadavg; lscpu | grep 'Model name'
cd webengine/test
N=$HOME/node-lts; if ! command -v node >/dev/null; then mkdir -p $N; curl -fsSL https://nodejs.org/dist/v22.21.1/node-v22.21.1-linux-x64.tar.xz | tar xJ -C $N --strip-components=1; export PATH=$N/bin:$PATH; fi
npm install --no-audit --no-fund
npx playwright install --with-deps webkit chromium 2>&1 | grep -v '%' | tail -3
cd ../..; mkdir -p out/engine-cloud
for b in ${BROWSERS:-webkit}; do node webengine/test/run.mjs $b 3 | tee out/engine-cloud/$b.log || true; cat /proc/loadavg; done
cp out/engine/results-*.json out/engine-cloud/
