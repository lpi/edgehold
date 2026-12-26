// Runs the engine in real browsers and compares every answer with desktop Python.
//   PLAYWRIGHT_BROWSERS_PATH=... node webengine/test/run.mjs [webkit|chromium] [starts]
// First: npm install (here), webengine/fetch_pyodide.py, webengine/test/make_recordings.py. Results: out/engine/results-BROWSER.json
import { spawn } from 'node:child_process';
import { readFile, writeFile, readdir } from 'node:fs/promises';
import { readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import { launch } from './browser.mjs';

const ROOT = path.resolve(import.meta.dirname, '../..'), OUT = path.join(ROOT, 'out/engine');
const kind = process.argv[2] || 'webkit', STARTS = Number(process.argv[3] ?? 3); // 0 starts: only the review page and the phone's side

const server = spawn('python3', [path.join(ROOT, 'webengine/serve.py'), '0'], { stdio: ['ignore', 'pipe', 'inherit'], env: { ...process.env, EDGEHOLD_SCRIPT: 'engine.js' } });
process.on('exit', () => server.kill()); // also after a crash: a server left behind keeps the job open for ever
const base = await new Promise(r => server.stdout.once('data', d => r(new URL(String(d).trim()).origin)));

// Memory: highest resident size of the process that runs the page, from the kernel (VmHWM), found among our own child processes.
const kids = (pid) => { try { return readdirSync(`/proc/${pid}/task`).flatMap(t => readFileSync(`/proc/${pid}/task/${t}/children`, 'utf8').trim().split(' ').filter(Boolean)).flatMap(c => [c, ...kids(c)]); } catch { return []; } };
const peakMB = () => Math.max(0, ...kids(process.pid).map(p => { try { const s = readFileSync(`/proc/${p}/status`, 'utf8'), c = readFileSync(`/proc/${p}/cmdline`, 'utf8'); return /WebProcess|type=renderer/.test(c) ? +s.match(/VmHWM:\s+(\d+)/)[1] / 1024 : 0; } catch { return 0; } }));

// CPU seconds used so far by those processes: on a shared machine this says more than the clock.
const cpu = () => kids(process.pid).reduce((a, p) => { try { const c = readFileSync(`/proc/${p}/cmdline`, 'utf8'), f = readFileSync(`/proc/${p}/stat`, 'utf8').split(') ')[1].split(' '); return /WebProcess|type=renderer/.test(c) ? a + (+f[11] + +f[12]) / 100 : a; } catch { return a; } }, 0);

// Same structure and words, numbers within 0.0001 of the unit shown (seconds, degrees); the worst difference is printed.
// The noise-free fixture is allowed 0.1: its attitude fit has several equal answers, and on the desk too the processor type decides which one comes out. Screen traces are rounded (0.1 degree, 0.01 s), so a difference in the 14th digit can flip the
// last shown digit: such flips are allowed in traces only, by one step, and counted.
let worst = 0, flips = 0, limit = 1e-4;
const differ = (a, b, at = '') => {
  const step = /^\.\d+\.traces\.\d+\.(deg|t)\./.exec(at);
  if (step && typeof a === 'number' && typeof b === 'number' && a !== b && Math.abs(a - b) < (step[1] === 'deg' ? 0.1001 : 0.01001)) { flips++; return ''; }
  if (typeof a === 'number' && typeof b === 'number') { const e = Math.abs(a - b); worst = Math.max(worst, e); return e > limit ? `${at}: ${a} / ${b}` : ''; }
  if (a && b && typeof a === 'object' && typeof b === 'object') { const k = Object.keys(a).sort(); if (k.join() !== Object.keys(b).sort().join()) return `${at}: keys`; for (const x of k) { const d = differ(a[x], b[x], `${at}.${x}`); if (d) return d; } return ''; }
  return a === b ? '' : `${at}: ${a} / ${b}`;
};

const res = { browser: kind, starts: [], files: {}, outside: [], errors: [] };
let bad = 0;
for (let n = 0; n < STARTS; n++) {
  const br = await launch(kind);
  res.version = br.version();
  const page = await br.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  page.on('request', r => { if (!r.url().startsWith(base) && !r.url().startsWith('blob:')) res.outside.push(r.url()); });
  page.on('console', m => { if (m.type() === 'error') res.errors.push(m.text()); });
  page.on('pageerror', e => res.errors.push(String(e)));
  await page.goto('about:blank');
  const blank = Math.round(peakMB());
  await page.goto(base + '/webengine/test.html');
  const info = await page.evaluate(() => window.engineTest.start());
  const c1 = cpu();
  const first = await page.evaluate(async () => { const b = await (await fetch('/out/engine/run3min_band.skr')).arrayBuffer(); const r = await window.engineTest.run('run3min_band.skr', b); return { ms: r.ms, mb: r.wasm_mb }; });
  res.starts.push({ ...info, start_cpu_s: c1, first_3min_ms: first.ms, first_3min_cpu_s: +(cpu() - c1).toFixed(2), load: readFileSync('/proc/loadavg', 'utf8').split(' ')[0], wasm_mb: first.mb, blank_page_mb: blank, process_peak_mb: Math.round(peakMB()) });
  if (n === STARTS - 1) {
    for (const f of (await readdir(OUT)).filter(f => f.endsWith('.skr')).sort()) {
      const c2 = cpu();
      const got = await page.evaluate(async (f) => window.engineTest.run(f, await (await fetch('/out/engine/' + f)).arrayBuffer()), f);
      const want = JSON.parse(await readFile(path.join(OUT, f.replace('.skr', '.expect.json')), 'utf8'));
      worst = 0; flips = 0; limit = f === 'linked_turns.skr' ? 0.1 : 1e-4;
      const d = want.ok !== got.ok ? `ok ${want.ok} / ${got.ok}: ${got.error}` : want.ok ? differ(want.reports, got.reports) || differ(want.cards, got.cards) || differ(want.message, got.message) : want.error === got.error ? '' : got.error;
      if (d) bad++;
      res.files[f] = { same: !d, difference: d, worst_absolute: worst, rounding_flips: flips, ok: got.ok, error: got.error, ms: got.ms, cpu_s: +(cpu() - c2).toFixed(2), wasm_mb: Math.round(got.wasm_mb) };
      console.log(`${d ? 'DIFFERENT' : 'same     '} ${f.padEnd(24)} ${String(got.ms).padStart(6)} ms ${String(res.files[f].cpu_s).padStart(6)} s cpu  worst ${worst.toExponential(1)}, ${flips} flips  ${got.ok ? got.reports.length + ' runs, ' + got.reports.reduce((a, r) => a + r.turns.length, 0) + ' turns ' + got.message : got.error} ${d}`);
    }
    res.process_peak_all_files_mb = Math.round(peakMB());
    await page.evaluate(async () => { await window.engineTest.run('linked_turns.skr', await (await fetch('/fixtures/linked_turns.skr')).arrayBuffer()); });
    await page.screenshot({ path: path.join(OUT, `page-${kind}.png`) });
  }
  await br.close();
}

// The review page itself: a file opened by the skier, then the iPhone's side of it with the app played by this script.
const br = await launch(kind), errs = (page) => { page.on('pageerror', e => res.errors.push(String(e))); page.on('console', m => { if (m.type() === 'error') res.errors.push(m.text()); }); page.on('request', r => { if (!/^(blob|data):/.test(r.url()) && !r.url().startsWith(base)) res.outside.push(r.url()); }); };
const check = (ok, what) => { console.log(ok ? 'ok   ' : 'FAIL ', what); if (!ok) bad++; };
const size = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 };
{
  const page = await br.newPage(size); errs(page);
  await page.goto(base + '/web/index.html');
  await page.setInputFiles('#file-input', path.join(ROOT, 'fixtures/linked_turns.skr'));
  await page.waitForFunction(() => !window.edgehold.getState().isExample, null, { timeout: 240000 });
  check((await page.evaluate(() => window.edgehold.getState().runCount)) === 1, 'opening a .skr in the review page shows one run');
  await page.screenshot({ path: path.join(OUT, `review-${kind}.png`) });
  await page.click('#tab-turns');
  await page.screenshot({ path: path.join(OUT, `turns-${kind}.png`) });
  await page.close();
}
{
  const page = await br.newPage(size); errs(page);
  const bytes = await readFile(path.join(OUT, 'run3min_band.skr')), fx = await readFile(path.join(ROOT, 'fixtures/linked_turns.skr'));
  let list = [{ name: 'a.skr', size: 1, incomplete: false }, { name: 'b.skr', size: 1, incomplete: true }], library = '[]';
  const told = [];
  await page.exposeFunction('tellApp', m => { told.push(m); if (m.op === 'save') library = m.files; });
  await page.addInitScript(() => { window.webkit = { messageHandlers: { edgehold: { postMessage: m => window.tellApp(m) } } }; });
  await page.route('**/web/index.html', async r => { const a = await r.fetch(); await r.fulfill({ response: a, body: (await a.text()).replace('webengine/engine.js', 'webengine/phone.js') }); });
  await page.route('**/library.json', r => r.fulfill({ contentType: 'application/json', body: library }));
  await page.route('**/recordings.json', r => r.fulfill({ json: list }));
  await page.route('**/recordings/a.skr', r => r.fulfill({ body: bytes }));
  await page.route('**/recordings/b.skr', r => r.fulfill({ body: fx }));
  const count = () => told.filter(m => m.op === 'analysed').length, until = async (n) => { const t = Date.now(); while (count() < n && Date.now() - t < 240000) await new Promise(r => setTimeout(r, 200)); };
  await page.goto(base + '/web/index.html'); await until(2);
  let lib = JSON.parse(library);
  const file = (n) => lib.find(f => f.name === n);
  check(lib.map(f => f.name).join() === 'b.skr,a.skr', 'phone: kept in the order of skiing (b.skr is from 00:00, a.skr from 09:00), not of opening');
  check(lib.length === 2 && file('a.skr').reports.length > 0 && file('a.skr').cards[0].state !== 'waiting' && file('b.skr').cards[0]?.state === 'waiting' && !file('b.skr').cards[0].observation && !file('b.skr').cards[0].footer, 'phone: two recordings analysed and saved, the incomplete one says it is waiting');
  const ids = lib.flatMap(f => f.reports.map(r => r.run_id));
  list[1] = { name: 'b.skr', size: 2, incomplete: false };
  await page.evaluate(() => window.edgeholdPhone.check()); await until(3);
  lib = JSON.parse(library);
  check(file('b.skr').cards[0]?.state !== 'waiting' && Boolean(file('b.skr').cards[0]?.observation) && lib.flatMap(f => f.reports.map(r => r.run_id)).join() === ids.join(), 'phone: the late data arrived, the card is finished and runs kept their names');
  await page.reload(); await page.waitForFunction(() => window.edgehold && !window.edgehold.getState().isExample, null, { timeout: 60000 });
  await page.waitForTimeout(1500);
  check(count() === 3, 'phone: after the page crashed and reloaded, runs come back without a new analysis');
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('edgehold:delete', { detail: { run_id: null, all: true } })));
  await page.waitForTimeout(300);
  check(library === '[]' && told.some(m => m.op === 'delete' && [...m.names].sort().join() === 'a.skr,b.skr'), 'phone: delete all tells the app which recordings to delete');
}
await br.close();
if (res.outside.length || res.errors.length) bad++;
console.log(JSON.stringify({ ...res, files: undefined }, null, 1));
await writeFile(path.join(OUT, `results-${kind}.json`), JSON.stringify(res, null, 1));
server.kill();
process.exit(bad ? 1 : 0);
