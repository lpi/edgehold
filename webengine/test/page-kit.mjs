// Helpers for page.mjs: the review page with engine.js or phone.js beside it, in a real browser, with a made-up analysis: every recording here is the answer itself, as JSON.
// So the rules about files, history, order, example and deleting are tested in seconds, without Python. The real analysis is tested in run.mjs.
//   node webengine/test/page.mjs [chromium|webkit] [words of one test]        needs only `npm install` in webengine/test
import { spawn } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import path from 'node:path';
import { launch } from './browser.mjs';

export const ROOT = path.resolve(import.meta.dirname, '../..'), SHOTS = path.join(ROOT, 'out/page');
mkdirSync(SHOTS, { recursive: true });
export const kind = process.argv[2] || 'chromium', only = process.argv[3] || '';
const servers = [];
process.on('exit', () => servers.forEach(s => s.kill()));
const serve = (script) => new Promise(r => { const s = spawn('python3', [path.join(ROOT, 'webengine/serve.py'), '0'], { stdio: ['ignore', 'pipe', 'inherit'], env: { ...process.env, EDGEHOLD_SCRIPT: script } }); servers.push(s); s.stdout.once('data', d => r(new URL(String(d).trim()).origin)); });
const bases = { engine: await serve('engine.js'), phone: await serve('phone.js') };
const browser = await launch(kind);

// ---------------------------------------------------------------- made-up recordings

export const metric = (value, extra = {}) => ({ value, valid: value !== null, reason: '', n: 10, sd: null, ...extra });
/** One report. Turns alternate, right first. */
export function report(id, t0_utc, over = {}) {
  const turns = Array.from({ length: over.count ?? 6 }, (_, i) => ({ index: i, t0: 1 + 2 * i, t1: 3 + 2 * i, dir: i % 2 ? 'left' : 'right', metrics: {}, excluded: '' }));
  const t = Array.from({ length: 160 }, (_, i) => i / 10), deg = t.map(x => +(40 * Math.sin(Math.PI * (x - 1) / 2)).toFixed(1));
  return { run_id: id, t0_utc, duration_s: 16, received: 1, reference: 'boot', gyro: true, turns, traces: [{ side: 'left', t, deg }, { side: 'right', t, deg }], gaps: [], notes: [], mount_id: 'm', slope_deg: 12,
    metrics: { turn_count: metric(turns.length), turn_duration_s: metric(2), edge_travel_deg: metric(40) }, changes: {}, steeper: {}, mount: {}, levels: {}, ...over, count: undefined };
}
export const card = (id, over = {}) => ({ run_id: id, state: 'steady', rule_id: 'steady', headline: `Card of ${id}.`, observation: 'Six turns.', win: '', drill: '', focus_turn: null, trace_mode: 'paired', footer: 'Footer.', ...over });
/** What a recording "contains": the answer the analysis will give. */
export const skr = (reports, over = {}) => Buffer.from(JSON.stringify({ ok: true, message: '', example: false, reports, cards: reports.map(r => card(r.run_id)), ...over }));

// The made-up worker: hands the answer back and writes down which history it was given.
const WORKER = `postMessage({ op: 'ready', info: { python: 'none' } });
onmessage = async ({ data }) => {
  await new Promise(r => setTimeout(r, 30));
  if (data.op === 'compare') return postMessage({ op: 'result', id: data.id, ms: 1, out: { ok: true, reports: data.reports, cards: data.cards, compared: true } });
  let out; try { out = JSON.parse(new TextDecoder().decode(data.bytes)); } catch (e) { out = { ok: false, error: 'This is not an Edgehold recording, or its beginning is damaged.', detail: '' }; }
  for (const r of out.reports || []) r.notes = ['history: ' + (data.history || []).map(h => h.run_id).join()];
  if (data.waiting && out.cards) out.cards = out.cards.map(c => ({ ...c, state: 'waiting', rule_id: 'waiting', headline: 'Waiting for your turns.', observation: 'Coach: 64% of the recording has arrived.', footer: 'Coach footer.' }));
  postMessage({ op: 'result', id: data.id, ms: 1, out });
};`;

// ---------------------------------------------------------------- a page

let failed = 0, passed = 0;
const tests = [];
export const test = (name, fn) => tests.push([name, fn]);
export function same(got, want, what) { const a = JSON.stringify(got), b = JSON.stringify(want); if (a !== b) throw new Error(`${what}: got ${a}, wanted ${b}`); }
export function ok(x, what) { if (!x) throw new Error(what); }

export async function open(script, { recordings = {}, library = '[]', width = 390, height = 844, timezone = 'Europe/Zurich' } = {}) {
  const base = bases[script] || bases.engine; // 'none': the page without any analysis beside it
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, hasTouch: true, timezoneId: timezone, acceptDownloads: true });
  const page = await context.newPage(), errors = [], outside = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('request', r => { if (!/^(blob|data):/.test(r.url()) && !r.url().startsWith(base)) outside.push(r.url()); });
  if (script === 'none') await context.route('**/web/index.html', async r => { const a = await r.fetch(); await r.fulfill({ response: a, body: (await a.text()).replace(/<script type="module" src="\.\.\/webengine[^>]*><\/script>/, '') }); });
  await context.route('**/webengine/worker.js', r => r.fulfill({ contentType: 'text/javascript', body: WORKER }));
  const app = { told: [], library, disk: { ...recordings } };  // the iPhone app, played by this script
  if (script === 'phone') {
    await page.exposeFunction('tellApp', m => { app.told.push(m); if (m.op === 'save') app.library = m.files; if (m.op === 'delete') for (const n of m.names) delete app.disk[n]; });
    await page.addInitScript(() => { window.webkit = { messageHandlers: { edgehold: { postMessage: m => window.tellApp(m) } } }; });
    await context.route('**/library.json', r => r.fulfill({ contentType: 'application/json', body: app.library }));
    await context.route('**/recordings.json', r => r.fulfill({ json: Object.entries(app.disk).map(([name, d]) => ({ name, size: d.bytes.length, incomplete: Boolean(d.incomplete) })) }));
    await context.route('**/recordings/*', r => r.fulfill({ contentType: 'application/octet-stream', body: app.disk[decodeURIComponent(r.request().url().split('/').pop())].bytes }));
  }
  await page.addInitScript(() => { window.seen = { library: [], status: [] }; window.addEventListener('edgehold:library', e => window.seen.library.push(JSON.parse(JSON.stringify(e.detail)))); window.addEventListener('edgehold:status', e => window.seen.status.push(e.detail)); });
  await page.goto(base + '/web/index.html');
  await page.waitForFunction((phone) => window.edgehold && (!phone || window.seen.status.some(s => s.state === 'ready')), script === 'phone');
  const p = {
    page, app, errors, outside,
    state: () => page.evaluate(() => window.edgehold.getState()),
    deleted: () => app.told.filter(m => m.op === 'delete').flatMap(m => m.names),
    text: async (sel) => (await page.locator(sel).first().innerText()).trim(),
    has: (sel) => page.locator(sel).first().isVisible(),
    main: async () => (await page.innerText('main')).replace(/\s*\n+\s*/g, ' | '),
    tab: (t) => page.click('#tab-' + t),
    analysed: (n) => p.until(() => app.told.filter(m => m.op === 'analysed').length >= n),
    until: async (f) => { const t = Date.now(); while (!(await f())) { if (Date.now() - t > 15000) throw new Error('waited 15 s for ' + f); await new Promise(r => setTimeout(r, 40)); } await page.waitForTimeout(60); },
    choose: async (name, buffer) => { const n = await page.evaluate(() => window.seen.status.length); await page.setInputFiles('#file-input', { name, mimeType: 'application/octet-stream', buffer }); if (name.endsWith('.skr') && script !== 'none') await page.waitForFunction(n => window.seen.status.slice(n).some(s => s.state === 'ready' || s.state === 'error'), n); await page.waitForTimeout(80); },
    shot: (name) => page.screenshot({ path: path.join(SHOTS, `${name}-${width}-${kind}.png`), fullPage: true }),
    close: () => context.close(),
  };
  return p;
}

/** Run all tests, print one line each, and leave with 1 if any failed. */
export async function run() {
for (const [name, fn] of tests.filter(([n]) => n.includes(only))) {
    let p;
    try {
      p = await fn();
      if (p?.errors.length) throw new Error('errors on the page: ' + p.errors.join('; '));
      if (p?.outside.length) throw new Error('requests to the outside: ' + p.outside.join());
      passed++; console.log('ok   ', name);
    } catch (e) { failed++; console.log('FAIL ', name, '\n        ', String(e.message).split('\n')[0]); }
    await p?.close().catch(() => {});
  }
  await browser.close();
  console.log(`${kind} ${browser.version()}: ${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
}
