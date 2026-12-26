/**
 * Fast Node unit tests for web/ modules (zero external dependencies).
 * Run: node web/tests/unit.mjs
 */

import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import { S } from '../js/strings.js';
import {
  buildBootSamples,
  buildTurnPairs,
  computeLagBrackets,
  contrastRatio,
  frameTurnPair,
  pairTitle,
  pickLag,
  reduceTrace,
  tiltRange,
  tiltTravel,
} from '../js/trace.js';
import { buildRunMetrics, RESEARCH_METRICS } from '../js/metrics.js';
import { buildExportZip } from '../js/zip.js';
import { contentId } from '../js/content-id.js';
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
const stem = ex.reports[ex.defaultIndex], stemCard = ex.cards[ex.defaultIndex];
assert.equal(stemCard.rule_id, 'boot_lag', 'The run shown first is the stem that the card coaches');
const side = (r, name) => buildBootSamples(r.traces.find((t) => t.side === name), r.gaps);
const [stemL, stemR] = [side(stem, 'left'), side(stem, 'right')];
const lags = computeLagBrackets(stemL.samples, stemR.samples, 0, stem.duration_s, Math.max(stemL.gapLimitSec, stemR.gapLimitSec));
// A stem is late in the boot on the INSIDE of the new turn, so the late boot changes with the direction. A clock error is late in the same boot every time.
const late = lags.map((l) => ({ dir: l.dir === 'L->R' ? 'right' : 'left', boot: l.firstBoot === 'Left' ? 'right' : 'left' }));
assert(late.length >= 8 && late.filter((l) => l.dir === l.boot).length >= 0.9 * late.length, `Not a stem: ${JSON.stringify(late)}`);
// Day view and card of the same run, side by side
const stemRows = Object.fromEntries(buildRunMetrics(stem, ex.reports.slice(0, ex.defaultIndex)).map((r) => [r.key, r]));
assert(stemRows.boot_lag_s.meaningful && /Average of 3 similar runs/.test(stemRows.boot_lag_s.comparison), `Day view must show what the card coaches: ${stemRows.boot_lag_s.comparison}`);
assert(stemCard.observation.includes(`${Math.round(stem.levels.boot_lag_s.value * 1000)} ms`), `Card and level differ: ${stemCard.observation}`);

// One number of turns: metric, list, and every "N turns" on the card (review r-app 7: one run, three counts)
ex.reports.forEach((r, i) => {
  const count = r.metrics.turn_count.value, listed = Math.max(...r.turns.map((t) => t.number ?? 0));
  const said = [ex.cards[i].observation, ex.cards[i].footer].flatMap((x) => [...x.matchAll(/(\d+) turns/g)].map((q) => Number(q[1])));
  assert.deepEqual([...new Set([count, listed, ...said])], [count], `Run ${i + 1}: more than one number of turns: ${[count, listed, ...said]}`);
});

// 6b. Largest tilt sets the scale, travel needs no zero, and chart and text get one switch
assert.equal(tiltRange([{ deg: 41 }, { deg: null }]), 60);
assert.equal(tiltRange([{ deg: 41 }], [{ deg: -72 }]), 90);
assert.equal(tiltTravel([{ t: 1, deg: 50 }, { t: 2, deg: -40 }, { t: 3, deg: null }], 0, 4), 45);
assert.equal(tiltTravel([{ t: 1, deg: 50 }], 0, 4), null, 'One side only is no travel');
const twoLags = [{ startSec: 1, endSec: 1.2, lagMs: 204, firstBoot: 'Left', dir: 'L->R' }, { startSec: 2.9, endSec: 3.24, lagMs: 339, firstBoot: 'Right', dir: 'R->L' }];
assert.deepEqual([pickLag(twoLags, { startSec: 0, endSec: 6, spanSec: 6 }, [{ t0: 1, dir: 'right' }, { t0: 3, dir: 'left' }]).lagMs, pickLag([], { startSec: 0, endSec: 6, spanSec: 6 }, [])], [340, null]);
assert.equal(pairTitle([{ dir: 'left', number: 7 }, { dir: 'right', number: 8 }], [0, 1], 18), 'Turns 7–8 of 18 · Left, Right');
assert.equal(pairTitle([{ dir: 'left' }, { dir: 'right' }], [0, 1], 1), 'Turns 1–2 · Left, Right', 'An old report whose list and count differ: no total');

// 6c. The same content has the same id, another content another one
const bytesA = new Uint8Array([1, 2, 3]), bytesB = new Uint8Array([1, 2, 4]);
assert.equal(contentId(bytesA), contentId(new Uint8Array(bytesA)));
assert.notEqual(contentId(bytesA), contentId(bytesB));

// 7. Metrics allowlist & flat-reference withholding
const m = (value) => ({ value, valid: true, reason: '', n: 9, sd: null });
const all = { reference: 'boot', metrics: { turn_count: m(18), wedge_deg: m(0), vibration_ratio: m(1.4), peak_edge_deg: m(47), skid_index: m(0.2), slip_growth_deg: m(8), extra_turning_deg: m(5) } };
const rows = buildRunMetrics(all, []);
assert.deepEqual(rows.map((r) => r.key), ['turn_count', 'wedge_deg'], 'Only metrics on the list are shown, never a research metric');
assert(!rows[1].valid && rows[1].displayValue === S.day.withheldValue, 'Wedge must be withheld without flat reference, never 0');
assert.equal(buildRunMetrics({ ...all, reference: 'flat', metrics: { wedge_deg: m(2) } }, [])[0].displayValue, '2°', 'Wedge shown when flat reference passed');
assert(![...ex.reports].some((r) => Object.keys(r.metrics).some((k) => RESEARCH_METRICS.has(k))), 'No research number in the page\'s files');

// 8. Validate every Example Day report & card against Python edgehold.report schema
const pyExe = path.join(repoRoot, '.venv', 'bin', 'python');
if (!fs.existsSync(pyExe)) {
  console.error('The unit tests ask the Python analysis and coach too. Run `uv sync` in the repository first.');
  process.exit(1);
}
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

// 8b. The coach's own text check, and the lag worked out again from the picture alone
const day = spawnSync(pyExe, [path.join(repoRoot, 'web', 'tools', 'make_example.py'), '--check'], { encoding: 'utf8' });
assert.equal(day.status, 0, `Example day contradicts itself:\n${day.stdout}${day.stderr}`);
if (/^note:/m.test(day.stdout)) console.log(day.stdout.match(/^note:.*/m)[0]);

// 9. ZIP creation & Python zipfile verification
const skrSample = fs.readFileSync(path.join(repoRoot, 'fixtures', 'linked_turns.skr'));
const archive = buildExportZip({
  reports: ex.reports,
  cards: ex.cards,
  rawFiles: [{ name: 'linked_turns.skr', bytes: new Uint8Array(skrSample) }],
  isExample: true,
});
assert(archive.bytes[0] === 0x50 && archive.bytes[1] === 0x4b, 'ZIP magic bytes PK');
const tmpZip = path.join(os.tmpdir(), `edgehold-unit-test-${process.pid}.zip`);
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
