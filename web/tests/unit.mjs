/**
 * Fast Node unit tests for web/ modules (zero external dependencies).
 * Run: node web/tests/unit.mjs
 */

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import { S } from '../js/strings.js';
import {
  buildBootSamples,
  buildTurnPairs,
  computeLagBrackets,
  contrastRatio,
  frameTurnPair,
  reduceTrace,
} from '../js/trace.js';
import { buildRunMetrics, RESEARCH_METRICS } from '../js/metrics.js';
import { buildExportZip } from '../js/zip.js';
import { createExampleDay } from '../js/example-day.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, '..', '..');

// 1. Strings check: "Edgehold" appears once (brand only)
function collectStrings(obj, prefix = '') {
  const out = [];
  for (const [k, v] of Object.entries(obj)) {
    const p = prefix ? `${prefix}.${k}` : k;
    if (typeof v === 'string') out.push([p, v]);
    else if (Array.isArray(v)) v.forEach((item, i) => out.push([`${p}[${i}]`, String(item)]));
    else if (v && typeof v === 'object') out.push(...collectStrings(v, p));
  }
  return out;
}
const allStrings = collectStrings(S);
const edgeholdHits = allStrings.filter(([, text]) => /edgehold/i.test(text));
assert.equal(edgeholdHits.length, 1, `Expected "Edgehold" once in strings.js, found: ${JSON.stringify(edgeholdHits)}`);
assert.equal(edgeholdHits[0][0], 'brand');

// 2. Contrast checks: every palette pair >= 7:1 WCAG AAA
const palettePairs = [
  ['#0B0F14', '#FFFFFF', 'primary ink on white'],
  ['#0B0F14', '#F1F5F9', 'primary ink on surface'],
  ['#0B0F14', '#E2E8F0', 'gap text on gap fill'],
  ['#1E293B', '#FFFFFF', 'secondary ink on white'],
  ['#1E293B', '#F1F5F9', 'secondary ink on surface'],
  ['#003380', '#FFFFFF', 'left boot / accent on white'],
  ['#003380', '#F1F5F9', 'accent on surface'],
  ['#14532D', '#FFFFFF', 'win green on white'],
  ['#14532D', '#F0FDF4', 'win green on win bg'],
  ['#881313', '#FFFFFF', 'danger / lag red on white'],
  ['#881313', '#FEF2F2', 'danger text on danger bg'],
  ['#7C2D12', '#FEF3C7', 'example / waiting badge'],
  ['#FFFFFF', '#0B0F14', 'white on primary button'],
  ['#FFFFFF', '#003380', 'white on active toggle'],
  ['#FFFFFF', '#881313', 'white on confirm delete'],
];
for (const [fg, bg, label] of palettePairs) {
  const ratio = contrastRatio(fg, bg);
  assert(ratio >= 7.0, `Contrast too low for ${label} (${fg} on ${bg}): ${ratio.toFixed(2)}:1`);
}

// 3. Trace continuity & peak preservation (144 gap cases + single-sample spike preservation)
const baseSamples = Array.from({ length: 12001 }, (_, i) => ({ t: i * 0.01, deg: 5, breakBefore: false }));
baseSamples[6012].deg = 53.5;
baseSamples[6013].deg = -47.2;
const whole = reduceTrace(baseSamples, 0, 120, 300, 0.015);
assert.equal(whole.paths.length, 1);
assert.equal(whole.gaps.length, 0);
assert.deepEqual(
  whole.paths[0].filter((s) => s.deg !== 5).map((s) => s.deg),
  [53.5, -47.2],
  'Single-sample positive & negative peaks must survive heavy decimation'
);
assert.throws(() => reduceTrace(baseSamples.slice().reverse(), 0, 120, 300, 0.015));

let gapChecks = 0;
for (const lost of [1, 2, 5, 10, 25, 50]) {
  for (const mode of ['drop', 'null', 'flag']) {
    const a = 6020;
    const b = a + lost;
    const input = baseSamples.flatMap((s, i) => {
      if (mode === 'flag') return i === b ? [{ ...s, breakBefore: true }] : [s];
      if (i < a || i >= b) return [s];
      return mode === 'drop' ? [] : [{ ...s, deg: null }];
    });
    for (const [start, end] of [[0, 120], [57, 63]]) {
      for (const width of [1, 240, 286, 360]) {
        const { paths, gaps } = reduceTrace(input, start, end, width, 0.015);
        const before = baseSamples[(mode === 'flag' ? b : a) - 1];
        assert.equal(paths.length, 2, `Expected 2 segments (${mode}, lost=${lost}, width=${width})`);
        assert.equal(gaps.length, 1);
        assert.equal(paths[0].at(-1).t, before.t);
        assert.equal(paths[1][0].t, baseSamples[b].t);
        assert.deepEqual(
          paths[0].filter((s) => s.deg !== 5).map((s) => s.deg),
          [53.5, -47.2]
        );
        gapChecks++;
      }
    }
  }
}
assert.equal(gapChecks, 144);

// 4. Real fixtures/run_report.json gap handling: explicit report.gaps [7.5, 7.625, "right"] MUST split right boot
const fixReport = JSON.parse(fs.readFileSync(path.join(repoRoot, 'fixtures', 'run_report.json'), 'utf8'));
const fixRight = fixReport.traces.find((t) => t.side === 'right');
const fixLeft = fixReport.traces.find((t) => t.side === 'left');
const builtR = buildBootSamples(fixRight, fixReport.gaps);
const builtL = buildBootSamples(fixLeft, fixReport.gaps);
const redR = reduceTrace(builtR.samples, 5.0, 9.5, 286, builtR.gapLimitSec);
const redL = reduceTrace(builtL.samples, 5.0, 9.5, 286, builtL.gapLimitSec);
assert.equal(redR.paths.length, 2, 'Right boot gap [7.5, 7.625] in fixture must split right path into 2 segments');
assert.equal(redL.paths.length, 1, 'Left boot has no gap in fixture');
assert(redR.paths[0].at(-1).t < 7.5, 'First right segment must end before gap start');
assert(redR.paths[1][0].t > 7.625, 'Second right segment must begin after gap end');

// 5. Turn pairing & framing
const shortTurns = [
  { index: 0, t0: 0.5, t1: 1.7, dir: 'right' },
  { index: 1, t0: 1.7, t1: 2.9, dir: 'left' },
];
const medTurns = [
  { index: 0, t0: 1.0, t1: 4.5, dir: 'right' },
  { index: 1, t0: 4.5, t1: 8.0, dir: 'left' },
];
assert.deepEqual(buildTurnPairs(shortTurns), [[0, 1]]);
const fShort = frameTurnPair(shortTurns, [0, 1], { durationSec: 10 });
const fMed = frameTurnPair(medTurns, [0, 1], { durationSec: 12 });
assert(fShort.startSec <= 0.5 && fShort.endSec >= 2.9);
assert(fMed.startSec <= 1.0 && fMed.endSec >= 8.0, 'Medium L+R pair must never be sliced in half');

// 6. Example day lag bracket & all 5 states check
const ex = createExampleDay();
const statesPresent = new Set(ex.cards.map((c) => c.state));
for (const st of ['warmup', 'steady', 'not_enough', 'focus', 'waiting']) {
  assert(statesPresent.has(st), `Example day missing state: ${st}`);
}
const r4 = ex.reports[3];
const r4L = buildBootSamples(r4.traces.find((t) => t.side === 'left'), r4.gaps);
const r4R = buildBootSamples(r4.traces.find((t) => t.side === 'right'), r4.gaps);
const lags = computeLagBrackets(r4L.samples, r4R.samples, 8.8, 13.8, 0.16);
assert(lags.length >= 1, 'Expected lag bracket on example run 4');
assert(Math.abs(lags[0].lagMs - 170) <= 30, `Expected ~170 ms lag, got ${lags[0].lagMs}`);

// 7. Metrics allowlist & flat-reference withholding
const r4Rows = buildRunMetrics(ex.reports[3], ex.reports.slice(0, 3));
for (const row of r4Rows) {
  assert(!RESEARCH_METRICS.has(row.key), `Research metric leaked into UI: ${row.key}`);
}
const wedgeRow = r4Rows.find((r) => r.key === 'wedge_deg');
assert(wedgeRow && !wedgeRow.valid && wedgeRow.displayValue === S.day.withheldValue, 'Wedge must be withheld without flat reference');
const r5Rows = buildRunMetrics(ex.reports[4], ex.reports.slice(0, 4));
const wedgeFlat = r5Rows.find((r) => r.key === 'wedge_deg');
assert(wedgeFlat && wedgeFlat.valid && wedgeFlat.displayValue === '2°', 'Wedge shown when flat reference passed');

// 8. Validate every Example Day report & card against Python edgehold.report schema
const pyExe = fs.existsSync(path.join(repoRoot, '.venv', 'bin', 'python'))
  ? path.join(repoRoot, '.venv', 'bin', 'python')
  : 'python3';
const schemaOut = execFileSync(
  pyExe,
  [
    '-c',
    `import json, sys
from edgehold.report import run_report, review_card
payload = json.loads(sys.stdin.read())
for r in payload["reports"]:
    obj = run_report(json.dumps(r))
    assert obj.run_id == r["run_id"]
for c in payload["cards"]:
    obj = review_card(json.dumps(c))
    assert obj.state in {"focus", "steady", "warmup", "waiting", "not_enough"}
print("schema-ok", len(payload["reports"]))`,
  ],
  { input: JSON.stringify({ reports: ex.reports, cards: ex.cards }), encoding: 'utf8' }
).trim();
assert.equal(schemaOut, 'schema-ok 6', `Python report.py schema check failed: ${schemaOut}`);

// 9. ZIP creation & Python zipfile verification
const skrSample = fs.readFileSync(path.join(repoRoot, 'fixtures', 'linked_turns.skr'));
const archive = buildExportZip({
  reports: ex.reports,
  cards: ex.cards,
  rawFiles: [{ name: 'linked_turns.skr', bytes: new Uint8Array(skrSample) }],
  isExample: true,
});
assert(archive.bytes[0] === 0x50 && archive.bytes[1] === 0x4b, 'ZIP magic bytes PK');
const tmpZip = path.join('/tmp', `edgehold-unit-test-${process.pid}.zip`);
fs.writeFileSync(tmpZip, archive.bytes);
try {
  const pyOut = execFileSync(
    'python3',
    [
      '-c',
      `import zipfile, json, sys
with zipfile.ZipFile(sys.argv[1]) as z:
    assert z.testzip() is None, "CRC check failed"
    names = z.namelist()
    assert "README.txt" in names
    assert "runs.json" in names
    assert "cards.json" in names
    assert "recordings/linked_turns.skr" in names
    runs = json.loads(z.read("runs.json"))
    assert len(runs) == 6
    assert "EXAMPLE DATA" in z.read("README.txt").decode()
print("zip-ok", len(names))`,
      tmpZip,
    ],
    { encoding: 'utf8' }
  ).trim();
  assert(pyOut.startsWith('zip-ok'), `Unexpected python zip output: ${pyOut}`);
} finally {
  fs.unlinkSync(tmpZip);
}

console.log(`UNIT TESTS PASSED: ${gapChecks} gap cases, ${palettePairs.length} AAA contrast pairs, fixture gap split, metrics allowlist, ZIP verified.`);
