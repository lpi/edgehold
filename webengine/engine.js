// Connects the review page (web/) to the Python analysis. Nothing in web/ has to know about it; load it beside the page:
//   <script type="module" src="../webengine/engine.js"></script>
//
// In:   'edgehold:analyse' {name, key, bytes: ArrayBuffer}   the skier opened a recording; key says which content it is
//       'edgehold:delete'  {run_id, all, keys}               the skier deleted something: these recordings and this run, nothing else
// Out:  window.edgehold.show(reports, cards, opts)           opts: isExample, select, recordings, stored (see web/js/app.js)
//       'edgehold:status'  {state: 'loading'|'working'|'ready'|'error', message, detail}
//       'edgehold:library' {files, deleted: [names]}         whoever stores things (phone.js) saves this
//
// files = [{key, name, reports, cards, message, example, incomplete}], oldest skiing first. A file without runs stays in the list, so that it is not analysed again.
// A file whose header says source "example" is an example: it is shown with the banner, and no other recording is ever compared with it.
let worker, info, nextId = 1, files = [], stored = false;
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

const ask = async (message, give = []) => {
  start();
  const id = nextId++;
  const r = await new Promise((yes) => { waiting.set(id, yes); worker.postMessage({ id, ...message }, give); });
  return { ...r.out, ms: r.ms, wasm_mb: r.wasm_mb };
};

/** One file in, the object described in bridge.py out, plus ms and wasm_mb. Never rejects. */
export const analyse = (name, bytes, history = [], waiting = false) => ask({ op: 'analyse', name, bytes, history, waiting }, [bytes]);

const from = (f) => Date.parse(f.reports[0]?.t0_utc) || 0;
const sort = () => files.sort((a, b) => from(a) - from(b));
const own = () => files.filter(f => !f.example);

/** Hand over one kind of runs. select: the run to show now. */
function show(example = false, select = undefined) {
  const list = files.filter(f => Boolean(f.example) === example);
  window.edgehold?.show?.(list.flatMap(f => f.reports), list.flatMap(f => f.cards), {
    isExample: example, stored, select, recordings: list.map(f => ({ key: f.key, name: f.name, runs: f.reports.map(r => r.run_id) })),
  });
}

/** Put back what was saved earlier. keeps: whoever calls stores the recordings too, so deleting them is for good. */
export function restore(saved, { keeps = false } = {}) {
  stored = keeps;
  files = Array.isArray(saved) ? saved.filter(f => f && f.name && Array.isArray(f.reports) && Array.isArray(f.cards)).map(f => ({ ...f, key: f.key || f.name })) : [];
  sort();
  if (!own().some(f => f.reports.length) && files.some(f => f.example && f.reports.length)) show(true);
  if (own().length) show();
}

// One file at a time. Each run is compared with the runs skied before it, whatever the order of opening. Runs keep their number when a file is analysed again.
// key: which recording this is. The phone's names are its keys; in a browser the content decides, because two files may both be called run1.skr.
// opened: the skier chose this file just now, so show it.
let queue = Promise.resolve();
export function add(name, bytes, { incomplete = false, key = name, opened = false } = {}) {
  return queue = queue.then(async () => {
    const find = () => files.find(f => f.key === key);
    const old = find();
    if (opened && old && !old.incomplete) { // the same file again: nothing to work out
      status('ready', old.message || 'This recording is already open.');
      if (old.reports.length) show(Boolean(old.example), old.reports.at(-1).run_id);
      return { ok: true, reports: old.reports, cards: old.cards, message: old.message };
    }
    status('working', 'Reading your run');
    const r = await analyse(name, bytes, own().filter(f => f !== old).flatMap(f => f.reports), incomplete);
    if (!r.ok) { status('error', r.error, r.detail); return r; }
    if (old && !find()) { status('ready'); return r; } // deleted in the meantime, and it stays deleted
    const taken = new Set(files.flatMap(f => f.key === key ? [] : f.reports.map(x => x.run_id))); // after a deletion a number could come twice
    let renamed = false;
    r.reports.forEach((x, i) => { let id = x.run_id; while (taken.has(id)) { id += 'b'; renamed = true; } taken.add(x.run_id = r.cards[i].run_id = id); });
    // Half a run gives no advice. The coach is told so; this makes sure that nothing it said about half a run is shown.
    if (incomplete) r.cards = r.cards.map(c => ({ ...c, state: 'waiting', rule_id: 'waiting', observation: '', footer: '', win: '', drill: '', focus_turn: null }));
    const example = Boolean(r.example);
    files = [...files.filter(f => f.key !== key), { key, name, reports: r.reports, cards: r.cards, message: r.message, example, incomplete }];
    sort();
    if (!example && r.reports.length) await redo(from(r), renamed ? r.reports[0].run_id : undefined);
    say('library', { files, deleted: [] });
    status('ready', r.message);
    if (r.reports.length || !example) show(example, opened ? r.reports.at(-1)?.run_id : undefined);
    return r;
  });
}

/** An older recording came in after a newer one, or the rest of a run arrived: compare the runs after it again. Only the comparison and the card change.
 *  start: begin with this run instead, because it was renamed and its descent carries the old name. */
async function redo(since, start = own().find(f => since && from(f) > since)?.reports[0].run_id) {
  if (!start) return;
  const all = own().filter(f => f.reports.length);
  const r = await ask({ op: 'compare', reports: all.flatMap(f => f.reports), cards: all.flatMap(f => f.cards), from: start });
  if (!r.ok) return; // the old comparison stands
  const reports = new Map(r.reports.map(x => [x.run_id, x])), cards = new Map(r.cards.map(x => [x.run_id, x]));
  files = files.map(f => f.example ? f : { ...f, reports: f.reports.map(x => reports.get(x.run_id) || x), cards: f.cards.map(x => cards.get(x.run_id) || x) });
}

window.addEventListener('edgehold:analyse', (ev) => { ev.preventDefault(); add(ev.detail.name, ev.detail.bytes, { key: ev.detail.key, opened: true }); });
window.addEventListener('edgehold:delete', ({ detail }) => {
  const old = files;
  if (detail.keys) files = files.filter(f => f.example || !detail.keys.includes(f.key));
  else if (detail.all) files = files.filter(f => f.example);
  if (detail.run_id) files = files.map(f => {
    const keep = f.reports.map(r => f.example || r.run_id !== detail.run_id);
    return keep.every(Boolean) ? f : { ...f, reports: f.reports.filter((_, i) => keep[i]), cards: f.cards.filter((_, i) => keep[i]) };
  }).filter((f) => f.reports.length || !old.find(o => o.key === f.key).reports.length);
  const left = new Set(files.map(f => f.key));
  say('library', { files, deleted: old.filter(f => !left.has(f.key)).map(f => f.name) });
});

export const engineInfo = () => info;
export const library = () => files;
