// What the review page does with recordings, history, order, example, deleting and words. One case per fault of review/r-app.md and review/r-coach.md.
// Every recording here is a made-up answer, so this takes seconds and needs no Python in the page. The real analysis is tested in run.mjs.
//   node webengine/test/page.mjs [chromium|webkit] [words of one test]        needs only `npm install` in webengine/test
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { ROOT, card, metric, ok, open, report, run, same, skr, test } from './page-kit.mjs';

const two = () => ({ 'run1.skr': { bytes: skr([report('d-1', '2026-12-26T08:05:00Z')]) }, 'run2.skr': { bytes: skr([report('d-2', '2026-12-26T09:10:00Z')]) } });


// ---------------------------------------------------------------- 1. nothing is deleted that the skier was not asked about

test('clearing the example leaves the own recordings alone', async () => {
  const p = await open('phone', { recordings: two() });
  await p.analysed(2);
  await p.tab('files'); await p.page.click('#btn-load-example'); await p.tab('files');
  ok(await p.has('#example-banner'), 'the example banner shows');
  await p.page.click('#btn-delete-all');
  await p.page.waitForTimeout(200);
  same(p.deleted(), [], 'names the app was told to delete');
  same(Object.keys(p.app.disk), ['run1.skr', 'run2.skr'], 'recordings left on the phone');
  same(JSON.parse(p.app.library).map(f => f.name), ['run1.skr', 'run2.skr'], 'reports kept by the app');
  const s = await p.state();
  same([s.isExample, s.runCount], [false, 2], 'the own runs are back on screen');
  return p;
});

test('deleting an example run sends nothing either', async () => {
  const p = await open('phone', { recordings: two() });
  await p.analysed(2);
  await p.tab('files'); await p.page.click('#btn-load-example'); await p.tab('files');
  if (await p.page.locator('#btn-delete-current').count()) await p.page.click('#btn-delete-current');
  await p.page.waitForTimeout(150);
  same([p.deleted(), Object.keys(p.app.disk).length], [[], 2], 'deleted, left');
  return p;
});

test('delete all asks first, says how many, and can be cancelled', async () => {
  const p = await open('phone', { recordings: two() });
  await p.analysed(2);
  await p.tab('files'); await p.page.click('#btn-delete-all');
  same(await p.text('#delete-confirm-box p'), 'Delete 2 recordings from this phone? This cannot be undone.', 'question');
  await p.shot('delete-all');
  await p.page.click('#btn-cancel-delete');
  same([p.deleted(), (await p.state()).runCount], [[], 2], 'after Cancel');
  await p.page.click('#btn-delete-all'); await p.page.click('#btn-confirm-delete');
  await p.until(() => p.deleted().length);
  same([p.deleted(), Object.keys(p.app.disk), p.app.library], [['run1.skr', 'run2.skr'], [], '[]'], 'after Delete');
  return p;
});

test('delete this run asks first and names what goes with it', async () => {
  const p = await open('phone', { recordings: { ...two(), 'run3.skr': { bytes: skr([report('d-3', '2026-12-26T10:00:00Z'), report('d-4', '2026-12-26T10:20:00Z')]) } } });
  await p.analysed(3); await p.page.click('#btn-open-new-run');
  await p.tab('files'); await p.page.click('#btn-delete-current');
  same(p.deleted(), [], 'one tap deletes nothing');
  ok(/other run/.test(await p.text('#delete-confirm-box p')), 'the recording stays because it holds another run: ' + await p.text('#delete-confirm-box p'));
  await p.page.click('#btn-confirm-delete'); await p.page.waitForTimeout(150);
  same([p.deleted(), (await p.state()).runCount], [[], 3], 'one of two runs deleted, the recording stays');
  await p.page.click('#btn-delete-current');
  same(await p.text('#delete-confirm-box p'), 'Delete this run and its recording from this phone? This cannot be undone.', 'question for the last run of a recording');
  await p.page.click('#btn-confirm-delete'); await p.until(() => p.deleted().length);
  same(p.deleted(), ['run3.skr'], 'deleted');
  return p;
});

test('a recording that arrives after the question is not deleted', async () => {
  const p = await open('phone', { recordings: two() });
  await p.analysed(2);
  await p.tab('files'); await p.page.click('#btn-delete-all');
  p.app.disk['run3.skr'] = { bytes: skr([report('d-3', '2026-12-26T10:00:00Z')]) };
  await p.page.evaluate(() => window.edgeholdPhone.check()); await p.analysed(3);
  same(await p.text('#delete-confirm-box p'), 'Delete 2 recordings from this phone? This cannot be undone.', 'the question stays as it was');
  await p.page.click('#btn-confirm-delete'); await p.until(() => p.deleted().length);
  same([p.deleted(), Object.keys(p.app.disk), (await p.state()).runCount], [['run1.skr', 'run2.skr'], ['run3.skr'], 1], 'deleted, left, shown');
  return p;
});

test('a saved report opened from a file does not stand for the recordings on the phone', async () => {
  const p = await open('phone', { recordings: two() });
  await p.analysed(2);
  await p.choose('old.json', Buffer.from(JSON.stringify(report('old-1', '2026-02-01T09:00:00Z'))));
  same((await p.state()).runCount, 1, 'the opened report is on screen');
  await p.tab('files'); await p.page.click('#btn-delete-all'); await p.page.click('#btn-confirm-delete'); await p.page.waitForTimeout(150);
  same([p.deleted(), (await p.state()).runCount], [[], 2], 'nothing deleted, own runs back');
  return p;
});

test('a recording deleted while it is analysed again stays deleted, and no other takes its place', async () => {
  const r = two(); r['run1.skr'].incomplete = true;
  const p = await open('phone', { recordings: r });
  await p.analysed(2);
  p.app.disk['run1.skr'] = { bytes: skr([report('d-1', '2026-12-26T08:05:00Z')], { message: ' ' }) };
  await p.page.evaluate(() => { window.edgeholdPhone.check(); return new Promise(r => { const f = e => { if (e.detail.state === 'working') { window.removeEventListener('edgehold:status', f); window.dispatchEvent(new CustomEvent('edgehold:delete', { detail: { run_id: 'd-1', all: false } })); r(); } }; window.addEventListener('edgehold:status', f); }); });
  await p.analysed(3);
  same(JSON.parse(p.app.library).map(f => [f.name, f.reports.map(x => x.run_id).join()]), [['run2.skr', 'd-2']], 'library');
  return p;
});

test('in a plain browser the question speaks of the page, not of a phone', async () => {
  const p = await open('engine');
  await p.choose('run1.skr', two()['run1.skr'].bytes);
  await p.tab('files'); await p.page.click('#btn-delete-all');
  const q = await p.text('#delete-confirm-box p');
  ok(/this page/.test(q) && !/phone/.test(q), q);
  return p;
});

// ---------------------------------------------------------------- 2. the words on the screen

test('half a run gives no advice (r-coach 2)', async () => {
  const p = await open('phone', { recordings: { 'run1.skr': { ...two()['run1.skr'], incomplete: true } } });
  await p.analysed(1); await p.until(async () => !(await p.state()).isExample);
  same(await p.text('#review-state-badge'), 'Waiting for data', 'badge');
  const text = await p.main();
  ok(!/Coach:|Coach footer|Six turns|%|Boot tilt/.test(text), 'nothing from half a run: ' + text);
  same(JSON.parse(p.app.library)[0].cards.map(c => [c.state, c.observation, c.footer]), [['waiting', '', '']], 'stored card');
  await p.shot('waiting');
  await p.tab('day');
  ok(!(await p.has('[data-metric]')), 'no numbers of half a run in the Day view');
  p.app.disk['run1.skr'] = { bytes: skr([report('d-1', '2026-12-26T08:05:00Z')], { message: '' }), incomplete: false };
  await p.page.evaluate(() => window.edgeholdPhone.check()); await p.analysed(2); await p.tab('review');
  same(await p.text('#review-headline'), 'Card of d-1.', 'after the rest arrived');
  return p;
});

test('a saved report without a card says so (r-coach 3)', async () => {
  const p = await open('engine');
  for (const received of [0.996, 1]) {
    const r = { ...JSON.parse(readFileSync(path.join(ROOT, 'fixtures/run_report.json'), 'utf8')), received };
    await p.choose('run_report.json', Buffer.from(JSON.stringify(r)));
    same([await p.text('#review-state-badge'), await p.text('#review-headline')], ['No card', 'This file holds no coaching card.'], `received ${received}`);
    const text = await p.main();
    ok(!/[Ww]aiting|100%|No clear difference|consistent/.test(text), text);
  }
  await p.shot('no-card');
  return p;
});

const stem = (id, t, lag, changes, levels, more = {}) => report(id, t, { metrics: { turn_count: metric(18), turn_duration_s: metric(2.1), edge_travel_deg: metric(45), boot_lag_s: metric(lag), inside_ski_slope: metric(0.61) }, changes, levels, ...more });
const level = (value, runs, state = 'present', limit = 0.06) => ({ state, value, limit, runs, reason: '' });
const change = (state, delta = null) => ({ state, delta, limit: 0.06, runs: ['a'], reason: '' });

test('the Day view agrees with the card, keeps the direction of a lag and the unit of the card (r-coach 4)', async () => {
  const p = await open('none');
  await p.page.evaluate(([r, c]) => window.edgehold.show(r, c), [[
    stem('a', '2026-12-26T08:00:00Z', 0.17, { boot_lag_s: change('same', 0.004), inside_ski_slope: change('same', 0.01), edge_travel_deg: change('up', 6) }, { boot_lag_s: level(0.168, ['x', 'y', 'a']), inside_ski_slope: level(0.61, ['x', 'y', 'a'], 'present', 0.7) }),
    stem('b', '2026-12-26T08:30:00Z', -0.05, { boot_lag_s: change('down', -0.1) }, { boot_lag_s: level(-0.05, ['x', 'y', 'b'], 'absent') }),
  ], [card('a'), card('b')]]);
  await p.tab('day');
  const row = (id, m) => p.text(`[data-run-id="${id}"] [data-metric="${m}"]`);
  const a = await row('a', 'boot_lag_s'), b = await row('b', 'boot_lag_s'), i = await row('a', 'inside_ski_slope');
  ok(/170 ms/.test(a) && /Inside boot later/.test(a) && /Average of 3 similar runs: 168 ms/.test(a) && !/Similar to earlier/.test(a), a);
  ok(/50 ms/.test(b) && /Outside boot later/.test(b) && /Earlier: 50 ms, inside boot later/.test(b), b);
  ok(/61%/.test(i) && !/0\.61/.test(i), i);
  // about the run and technique apart; only technique is ever highlighted (r-coach 8)
  same(await p.page.locator('[data-run-id="a"] .metric-group').allInnerTexts(), ['About the run', 'Technique'], 'groups');
  same(await p.page.locator('[data-run-id="a"] .metric-cmp-change').evaluateAll(n => n.map(x => x.closest('[data-metric]').dataset.metric)), ['boot_lag_s', 'inside_ski_slope'], 'highlighted');
  await p.shot('day-groups');
  return p;
});

test('no signed peak angles when zero is only the middle of the range, and no trace cut off (r-coach 8)', async () => {
  const p = await open('none');
  const t = Array.from({ length: 160 }, (_, i) => i / 10), wave = (top) => t.map(x => +(top * Math.sin(Math.PI * (x - 1) / 2)).toFixed(1));
  await p.page.evaluate(([r, c]) => window.edgehold.show([r], [c]), [report('a', '2026-12-26T08:00:00Z', { traces: [{ side: 'left', t, deg: wave(72) }, { side: 'right', t, deg: wave(55) }] }), card('a')]);
  await p.tab('turns');
  const text = await p.text('#turns-text-version');
  ok(/Left boot tilt travel: 72°/.test(text) && /Right boot tilt travel: 55°/.test(text), text);
  ok(!/peak|[+−-]\d+°/.test(text), text);
  const top = await p.page.locator('path.left-boot').first().evaluate(n => { const y = [...n.getAttribute('d').matchAll(/,([\d.]+)/g)].map(m => +m[1]); return [y.filter(v => v === Math.min(...y)).length, Math.min(...y)]; });
  ok(top[0] <= 2 && top[1] > 26, 'the top of the curve is drawn, not a flat line at the edge: ' + top);
  await p.shot('turns-72deg');
  return p;
});

test('chart and text mark the same switch, and the text names the turn (r-app 10)', async () => {
  const p = await open('none');
  const t = Array.from({ length: 900 }, (_, i) => i / 50);
  // the left boot is late by a different amount at every switch
  const right = (x) => 40 * Math.sin(Math.PI * (x - 1) / 2), left = (x) => right(x - 0.14 - 0.05 * Math.floor((x + 0.5) / 2));
  await p.page.evaluate(([r, c]) => window.edgehold.show([r], [c]), [report('a', '2026-12-26T08:00:00Z', { duration_s: 18, traces: [{ side: 'left', t, deg: t.map(left) }, { side: 'right', t, deg: t.map(right) }], metrics: { turn_count: metric(6), boot_lag_s: metric(0.2) } }), card('a')]);
  await p.tab('turns');
  for (let pair = 0; pair < 3; pair++) {
    const chart = Number(await p.page.getAttribute('g.lag-bracket', 'data-lag-ms')), text = await p.text('#turns-text-version');
    const said = text.match(/switch into turn (\d+), the (left|right) boot changed over about (\d+) ms/);
    ok(said, text);
    same([Number(said[3]), Number(said[1])], [chart, 2 * pair + 2], 'text against chart, and the turn in the middle');
    if (pair < 2) await p.page.click('#btn-next-pair');
  }
  await p.shot('turns-lag');
  return p;
});

test('one number of turns everywhere (r-app 7)', async () => {
  const p = await open('none');
  const turns = report('a', '', { count: 8 }).turns.map((t, i) => ({ ...t, number: i === 0 || i === 7 ? null : i, excluded: i === 0 ? 'entry' : i === 7 ? 'exit' : i === 3 ? 'gap' : '' }));
  await p.page.evaluate(([r, c]) => window.edgehold.show([r], [c]), [report('a', '2026-12-26T08:00:00Z', { turns, duration_s: 20, metrics: { turn_count: metric(6, { n: 5 }) } }), card('a')]);
  await p.tab('day');
  ok(/\b6\b/.test(await p.text('[data-metric="turn_count"] .metric-val')), 'Day view');
  await p.tab('turns');
  const seen = [await p.text('#turns-pair-label')];
  while (await p.page.locator('#btn-next-pair').isEnabled()) { await p.page.click('#btn-next-pair'); seen.push(await p.text('#turns-pair-label')); }
  same(seen, ['Turn 1 of 6 and run-in · Right, Left', 'Turns 2–3 of 6 · Right, Left', 'Turns 4–5 of 6 · Right, Left', 'Turn 6 of 6 and run-out · Right, Left'], 'Turns view');
  return p;
});

test('the Day view follows the level that the coach reads, whatever the single value is (#732, #763)', async () => {
  const p = await open('none');
  await p.page.evaluate(([r, c]) => window.edgehold.show(r, c), [[
    stem('cured', '2026-12-26T08:00:00Z', -0.031, { boot_lag_s: change('down', -0.5) }, { boot_lag_s: level(0.308, ['x', 'y', 'cured'], 'absent') }),
    stem('still', '2026-12-26T08:30:00Z', 0.055, { boot_lag_s: change('same', 0.01) }, { boot_lag_s: level(0.09, ['x', 'y', 'still']) }),
  ], [card('cured'), card('still')]]);
  await p.tab('day');
  const cured = await p.text('[data-run-id="cured"] [data-metric="boot_lag_s"]'), still = await p.text('[data-run-id="still"] [data-metric="boot_lag_s"]');
  ok(!/308|Average/.test(cured) && /31 ms/.test(cured), cured);
  ok(/Average of 3 similar runs: 90 ms/.test(still) && !/Similar to earlier/.test(still), still);
  return p;
});

// ---------------------------------------------------------------- 3. use

test('a way back from the example to the own runs (r-app 5)', async () => {
  const p = await open('phone', { recordings: two() });
  await p.analysed(2);
  ok(!(await p.has('#example-banner')), 'no banner over own runs');
  await p.tab('files'); await p.page.click('#btn-load-example');
  same([(await p.state()).isExample, await p.has('#btn-back-own')], [true, true], 'example with a way back');
  await p.shot('example-with-way-back');
  await p.page.click('#btn-back-own');
  same([(await p.state()).isExample, (await p.state()).runCount], [false, 2], 'own runs');
  return p;
});

test('no way back is offered when there is nothing to go back to', async () => {
  const p = await open('phone');
  same([await p.has('#example-banner'), await p.has('#btn-back-own')], [true, false], 'banner, button');
  return p;
});

test('local time, a heading for each day, numbers within the day (r-app 6)', async () => {
  const p = await open('none', { timezone: 'America/Denver' });
  await p.page.evaluate(([r, c]) => window.edgehold.show(r, c), [[report('c', '2027-01-09T17:10:00Z'), report('a', '2026-12-26T16:05:00Z'), report('b', '2026-12-27T01:30:00Z')], [card('c'), card('a'), card('b')]]);
  await p.tab('day');
  same(await p.page.locator('.day-heading').allInnerTexts(), ['Saturday 9 January 2027', 'Saturday 26 December 2026'], 'days');
  same(await p.page.locator('.run-item strong').allInnerTexts(), ['Run 1 of 1 · 10:10', 'Run 2 of 2 · 18:30', 'Run 1 of 2 · 09:05'], 'runs, newest first');
  same(await p.page.locator('.run-headline').allInnerTexts(), ['Card of c.', 'Card of b.', 'Card of a.'], 'each with its own card');
  await p.shot('two-days');
  await p.tab('review');
  ok(/9 Jan · Run 1 of 1 · 10:10/.test(await p.text('#review-run-meta')), await p.text('#review-run-meta'));
  return p;
});

test('runs go by start time, whatever the order of opening (r-app 8)', async () => {
  const p = await open('engine');
  await p.choose('late.skr', skr([report('d-1', '2026-12-26T10:00:00Z')]));
  await p.choose('early.skr', skr([report('d-2', '2026-12-26T09:00:00Z')]));
  const last = await p.page.evaluate(() => window.seen.library.at(-1).files.map(f => f.name));
  same(last, ['early.skr', 'late.skr'], 'order kept');
  ok(/Run 1 of 2/.test(await p.text('#review-run-meta')), 'the file just opened is shown, as run 1: ' + await p.text('#review-run-meta'));
  await p.page.click('#btn-next-run');
  same(await p.text('#review-headline'), 'Card of d-1.', 'next run');
  return p;
});

test('a run that had to be renamed is compared again under its new name', async () => {
  const p = await open('engine');
  await p.choose('a.skr', skr([report('d-1', '2026-12-26T09:00:00Z')]));
  await p.page.evaluate(() => { const post = Worker.prototype.postMessage; window.asked = []; Worker.prototype.postMessage = function (m, ...r) { if (m.op === 'compare') window.asked.push(m.from); return post.call(this, m, ...r); }; });
  await p.choose('b.skr', skr([report('d-1', '2026-12-26T10:00:00Z')]));
  same(await p.page.evaluate(() => window.asked), ['d-1b'], 'compared again from');
  await p.choose('c.skr', skr([report('d-3', '2026-12-26T11:00:00Z')]));
  same(await p.page.evaluate(() => window.asked), ['d-1b'], 'a run in order with its own number needs no second comparison');
  return p;
});

test('a file is known by its content, not its name (r-app 8)', async () => {
  const p = await open('engine');
  const a = skr([report('d-1', '2026-12-26T09:00:00Z')]), b = skr([report('d-1', '2026-12-26T09:20:00Z')]);
  await p.choose('run1.skr', a); await p.choose('run1.skr', b);
  same((await p.state()).runCount, 2, 'two files with one name are two runs');
  await p.choose('copy of run1.skr', a);
  same((await p.state()).runCount, 2, 'a copy is the same run');
  ok(/already open/.test(await p.text('#page-status')), 'and the page says so');
  const names = await p.page.evaluate(() => window.edgehold.buildExportZip().names.filter(n => n.startsWith('recordings/')));
  same(names, ['recordings/run1.skr', 'recordings/run1-2.skr'], 'both recordings are in the export, under different names');
  return p;
});

test('progress and errors show on every view, and "Getting ready" goes away (r-app 9)', async () => {
  const p = await open('phone');
  ok(await p.page.evaluate(() => window.seen.status.some(s => s.message === 'Getting ready')), 'it was said');
  ok(!(await p.has('#page-status')), 'and it is gone');
  for (const v of ['review', 'turns', 'day', 'files']) {
    await p.tab(v);
    await p.page.evaluate(() => window.dispatchEvent(new CustomEvent('edgehold:status', { detail: { state: 'working', message: 'Reading your run' } })));
    same(await p.text('#page-status'), 'Reading your run', v);
    await p.page.evaluate(() => window.dispatchEvent(new CustomEvent('edgehold:status', { detail: { state: 'ready', message: '' } })));
    ok(!(await p.has('#page-status')), v + ': cleared');
  }
  await p.tab('review');
  await p.choose('photo.skr', Buffer.from('GIF89a'));
  same(await p.text('#page-error-text'), 'This is not an Edgehold recording, or its beginning is damaged.', 'error on Review');
  await p.shot('error');
  await p.page.click('#btn-close-error');
  ok(!(await p.has('#page-error')), 'closed');
  await p.choose('notes.txt', Buffer.from('hi'));
  ok(/\.skr/.test(await p.text('#page-error-text')), 'wrong kind of file');
  return p;
});

test('the plain page says that it cannot analyse a recording, where the skier is', async () => {
  const p = await open('none');
  await p.choose('run1.skr', Buffer.from('x')); await p.page.waitForTimeout(100);
  ok(/analysis/.test(await p.text('#page-status')), 'message on Review');
  return p;
});

test('a new view starts at its top; the focus stays (r-app 11)', async () => {
  const p = await open('none', { width: 320, height: 568 });
  await p.page.evaluate(() => window.scrollTo(0, 9999));
  await p.page.focus('#btn-see-turns'); await p.page.keyboard.press('Enter'); await p.page.waitForTimeout(80);
  same([await p.page.evaluate(() => scrollY), await p.page.evaluate(() => document.activeElement.id)], [0, 'turns-heading'], 'See turns');
  await p.page.focus('#btn-next-pair'); await p.page.keyboard.press('Enter'); await p.page.waitForTimeout(80);
  same(await p.page.evaluate(() => document.activeElement.id), 'btn-next-pair', 'Next turns');
  while (await p.page.locator('#btn-next-pair').isEnabled()) { await p.page.focus('#btn-next-pair'); await p.page.keyboard.press('Enter'); }
  ok(await p.page.evaluate(() => document.activeElement !== document.body), 'at the last pair the focus is not lost');
  await p.page.evaluate(() => window.scrollTo(0, 9999)); await p.tab('day');
  same(await p.page.evaluate(() => scrollY), 0, 'Day');
  await p.shot('top-of-day');
  return p;
});

// ---------------------------------------------------------------- 4. the example is never the skier's skiing

test('a recording marked as example keeps the banner and is no history (r-app 4)', async () => {
  const p = await open('phone', { recordings: { 'example.skr': { bytes: skr([report('e-1', '2026-12-26T07:00:00Z')], { example: true }) } } });
  await p.analysed(1); await p.page.waitForTimeout(100);
  same([(await p.state()).isExample, await p.has('#example-banner'), await p.text('#review-headline')], [true, true, 'Card of e-1.'], 'the played example, with the banner');
  p.app.disk['run1.skr'] = two()['run1.skr']; p.app.disk['run2.skr'] = two()['run2.skr'];
  await p.page.evaluate(() => window.edgeholdPhone.check()); await p.analysed(3);
  const lib = JSON.parse(p.app.library), notes = Object.fromEntries(lib.map(f => [f.name, f.reports[0].notes[0]]));
  same(notes, { 'example.skr': 'history: ', 'run1.skr': 'history: ', 'run2.skr': 'history: d-1' }, 'history given to the analysis');
  await p.page.reload(); await p.until(async () => (await p.state().catch(() => ({}))).kind === 'own');
  same([(await p.state()).runCount, await p.has('#example-banner')], [2, false], 'after a restart: only own runs, no banner');
  return p;
});

test('an own run gives way to nothing, an example being read is not swapped', async () => {
  const p = await open('phone');
  await p.tab('files'); await p.page.click('#btn-load-example');
  const before = await p.text('#review-headline');
  p.app.disk['run1.skr'] = two()['run1.skr'];
  await p.page.evaluate(() => window.edgeholdPhone.check()); await p.analysed(1); await p.page.waitForTimeout(100);
  same([await p.text('#review-headline'), await p.has('#new-run-banner')], [before, true], 'the chosen example stays, the new run is announced');
  await p.page.click('#btn-open-new-run');
  same([await p.text('#review-headline'), (await p.state()).isExample], ['Card of d-1.', false], 'the new run');
  return p;
});

await run();
