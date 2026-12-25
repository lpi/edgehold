// Connects the review page (web/) to the Python analysis. Nothing in web/ has to know about it; load it beside the page:
//   <script type="module" src="../webengine/engine.js"></script>
//
// In:   'edgehold:analyse' {name, bytes: ArrayBuffer}      the skier opened a recording
//       'edgehold:delete'  {run_id, all}                    the skier deleted something
// Out:  window.edgehold.show(reports, cards)
//       'edgehold:status'  {state: 'loading'|'working'|'ready'|'error', message, detail}
//       'edgehold:library' {files, deleted: [names]}        whoever stores things (phone.js) saves this
//
// files = [{name, reports, cards, message}], oldest first. A file without runs stays in the list, so that it is not analysed again.
let worker, info, nextId = 1, files = [];
const waiting = new Map();

const say = (type, detail) => window.dispatchEvent(new CustomEvent('edgehold:' + type, { detail }));
const status = (state, message = '', detail = '') => say('status', { state, message, detail });

export function start() {
  if (worker) return worker.ready;
  status('loading', 'Getting ready');
  const w = new Worker(new URL('./worker.js', import.meta.url), { type: 'module' });
  worker = w;
  const drop = (detail) => { // a dead worker answers nobody: tell everyone waiting, and let the next request start a new one
    w.terminate();
    if (worker === w) worker = undefined;
    for (const f of waiting.values()) f({ out: { ok: false, error: 'The analysis stopped. Your recording is safe. Please try again.', detail } });
    waiting.clear();
    status('error', 'The analysis could not start. Your recordings are safe.', detail);
  };
  w.ready = new Promise((yes, no) => {
    w.fail = (d) => { drop(d); no(new Error(d)); };
    w.onmessage = ({ data }) => {
      if (data.op === 'ready') { info = data.info; status('ready'); yes(info); }
      else if (data.op === 'failed') w.fail(data.detail);
      else { waiting.get(data.id)?.(data); waiting.delete(data.id); }
    };
    w.onerror = (e) => w.fail(e.message || 'worker failed to load');
  });
  const limit = setTimeout(() => w.fail?.('no answer after 3 minutes'), 180000); // never leave the skier with "Getting ready" for good
  w.ready.finally(() => clearTimeout(limit)).catch(() => {}); // failures are reported through status
  return w.ready;
}

/** One file in, the object described in bridge.py out, plus ms and wasm_mb. Never rejects. */
export async function analyse(name, bytes, history = []) {
  start();
  const id = nextId++;
  const r = await new Promise((yes) => { waiting.set(id, yes); worker.postMessage({ id, name, bytes, history }, [bytes]); });
  return { ...r.out, ms: r.ms, wasm_mb: r.wasm_mb };
}

const show = () => window.edgehold?.show?.(files.flatMap(f => f.reports), files.flatMap(f => f.cards));

/** Put back what was saved earlier. */
export function restore(saved) {
  files = Array.isArray(saved) ? saved.filter(f => f && f.name && Array.isArray(f.reports) && Array.isArray(f.cards)) : [];
  if (files.some(f => f.reports.length)) show();
}

// One file at a time, in order, so that each run is compared with the runs before it. Runs keep their number when a file is analysed again.
let queue = Promise.resolve();
export function add(name, bytes, { incomplete = false } = {}) {
  return queue = queue.then(async () => {
    status('working', 'Reading your run');
    const at = files.findIndex(f => f.name === name), before = at < 0 ? files : files.slice(0, at);
    const r = await analyse(name, bytes, before.flatMap(f => f.reports));
    if (!r.ok) { status('error', r.error, r.detail); return r; }
    const taken = new Set(files.flatMap((f, i) => i === at ? [] : f.reports.map(x => x.run_id))); // after a deletion a number could come twice
    r.reports.forEach((x, i) => { let id = x.run_id; while (taken.has(id)) id += 'b'; taken.add(x.run_id = r.cards[i].run_id = id); });
    if (incomplete) r.cards = r.cards.map(c => ({ ...c, state: 'waiting', rule_id: 'waiting', headline: 'Waiting for the rest of this run.', win: '', drill: '', focus_turn: null }));
    const f = { name, reports: r.reports, cards: r.cards, message: r.message, incomplete };
    if (at < 0) files.push(f); else files[at] = f;
    say('library', { files, deleted: [] });
    status('ready', r.message);
    if (r.reports.length) show();
    return r;
  });
}

window.addEventListener('edgehold:analyse', (ev) => { ev.preventDefault(); add(ev.detail.name, ev.detail.bytes); });
window.addEventListener('edgehold:delete', ({ detail }) => {
  const old = files;
  files = detail.all ? [] : files.map(f => {
    const keep = f.reports.map(r => r.run_id !== detail.run_id);
    return keep.every(Boolean) ? f : { ...f, reports: f.reports.filter((_, i) => keep[i]), cards: f.cards.filter((_, i) => keep[i]) };
  }).filter((f, i) => f.reports.length || !old[i].reports.length);
  const left = new Set(files.map(f => f.name));
  say('library', { files, deleted: old.map(f => f.name).filter(n => !left.has(n)) });
});

export const engineInfo = () => info;
export const library = () => files;
