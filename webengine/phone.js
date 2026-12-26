// The page's side of the iPhone app. The app adds this file to web/index.html when it serves it; in an ordinary browser it is not loaded.
//
// The app answers these addresses:  /library.json      what 'save' stored last, or []
//                                   /recordings.json   [{name, incomplete, changed}] recordings on the phone, oldest first; the one being written is left out
//                                   /recordings/NAME   the bytes
// and takes messages {op: 'save', files} and {op: 'delete', names}. It calls edgeholdPhone.check() when a recording was finished or completed.
import { start, restore, add, library } from './engine.js';

const tell = (m) => window.webkit?.messageHandlers?.edgehold?.postMessage(m);
const get = async (path) => { const r = await fetch(path, { cache: 'no-store' }); if (!r.ok) throw new Error(path + ' ' + r.status); return r; };
window.addEventListener('edgehold:library', ({ detail }) => {
  tell({ op: 'save', files: JSON.stringify(detail.files) });
  if (detail.deleted.length) tell({ op: 'delete', names: detail.deleted });
});

const seen = new Map(); // name -> size when last analysed, in this life of the page
let busy;
async function check() {
  for (const r of await (await get('/recordings.json')).json()) {
    const known = library().find(f => f.name === r.name);
    if (known && !known.incomplete && !r.changed) continue;
    if (seen.get(r.name) === `${r.size} ${r.incomplete}`) continue;
    seen.set(r.name, `${r.size} ${r.incomplete}`);
    const out = await add(r.name, await (await get('/recordings/' + encodeURIComponent(r.name))).arrayBuffer(), { incomplete: r.incomplete });
    tell({ op: 'analysed', name: r.name, size: r.size, ok: out.ok, detail: out.detail || '' });
  }
}
window.edgeholdPhone = { check: () => busy = (busy || Promise.resolve()).then(check).catch(e => tell({ op: 'log', text: String(e) })) };

let saved = [];
try { saved = await (await get('/library.json')).json(); } catch (e) { tell({ op: 'log', text: 'library: ' + e }); }
restore(saved, { keeps: true });
start().then(i => tell({ op: 'log', text: 'engine ' + JSON.stringify(i) }), e => tell({ op: 'log', text: 'engine: ' + e }));
window.edgeholdPhone.check();
