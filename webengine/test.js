import { start, analyse } from './engine.js';
const $ = (id) => document.getElementById(id), rows = {};
const show = (o) => { Object.assign(rows, o); $('nums').replaceChildren(...Object.entries(rows).map(([k, v]) => { const r = document.createElement('tr'); for (const x of [k, v]) r.insertCell().textContent = x; return r; })); };
window.addEventListener('edgehold:status', ({ detail }) => { $('state').textContent = detail.message || detail.state; if (detail.detail) $('out').textContent = detail.detail; });

async function run(name, bytes) {
  const size = bytes.byteLength, r = await analyse(name, bytes);
  show({ File: name, Size: (size / 1e6).toFixed(2) + ' MB' });
  if (r.ok) {
    show({ 'Analysis time': r.ms + ' ms', 'Python memory': Math.round(r.wasm_mb) + ' MB', Runs: r.reports.length, Turns: r.reports.map(x => x.metrics.turn_count?.value ?? 'withheld').join(', ') || 0 });
    $('out').textContent = r.message || JSON.stringify(r.cards, null, 1);
  } else $('out').textContent = r.error + '\n' + r.detail;
  return r;
}
window.engineTest = { start, run };
$('go').onclick = async () => run('linked_turns.skr', await (await fetch('../fixtures/linked_turns.skr')).arrayBuffer());
$('file').onchange = async ({ target }) => { const f = target.files[0]; if (f) await run(f.name, await f.arrayBuffer()); };
start().then((i) => show({ 'Start time': i.start_ms + ' ms', Python: i.python, numpy: i.numpy, Coach: i.coach })).catch(() => {});
