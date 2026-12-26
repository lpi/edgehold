#!/bin/bash
# Page and engine tests, with clock times, on a machine that is not busy. Leaves with 1 if anything failed. It installs node and Playwright's browsers. From the
# repository root, after ./check.sh all has filled webengine/vendor, webengine/dist and out/engine: bash webengine/test/cloud.sh
set -e
cat /proc/loadavg; lscpu | grep 'Model name'
cd webengine/test
N=$HOME/node-lts; if ! command -v node >/dev/null; then mkdir -p $N; curl -fsSL https://nodejs.org/dist/v22.21.1/node-v22.21.1-linux-x64.tar.xz | tar xJ -C $N --strip-components=1; export PATH=$N/bin:$PATH; fi
npm install --no-audit --no-fund
npx playwright install --with-deps webkit chromium 2>&1 | grep -v '%' | tail -3
cd ../..; mkdir -p out/engine-cloud
failed=0
for b in ${BROWSERS:-webkit}; do
  node webengine/test/page.mjs $b > out/engine-cloud/page-$b.log 2>&1 || failed=1; cat out/engine-cloud/page-$b.log
  node webengine/test/run.mjs $b ${STARTS:-3} > out/engine-cloud/$b.log 2>&1 || failed=1; cat out/engine-cloud/$b.log
  cat /proc/loadavg
done
cp out/engine/results-*.json out/engine/*.png out/page/*.png out/engine-cloud/
echo "failed: $failed" | tee out/engine-cloud/verdict.txt
exit $failed
