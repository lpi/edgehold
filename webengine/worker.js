// The analysis, off the page's own thread. Loads Python from files beside this one and nothing else.
import { loadPyodide } from './vendor/pyodide/pyodide.mjs';

let bridge, py;
const ms = () => Math.round(performance.now());

async function start() {
  const t0 = ms();
  const here = new URL('.', import.meta.url).href;
  py = await loadPyodide({ indexURL: here + 'vendor/pyodide/' });
  const t1 = ms();
  await py.loadPackage('numpy', { messageCallback() {} });
  const zip = await fetch(here + 'dist/edgehold.zip');
  if (!zip.ok) throw new Error('dist/edgehold.zip is missing: run webengine/pack.py');
  py.unpackArchive(await zip.arrayBuffer(), 'zip', { extractDir: '/home/pyodide/app' });
  py.runPython('import sys; sys.path.insert(0, "/home/pyodide/app")');
  bridge = py.pyimport('bridge');
  const v = bridge.versions();
  const info = v.toJs({ dict_converter: Object.fromEntries });
  v.destroy();
  return { ...info, python_ms: t1 - t0, start_ms: ms() - t0 };
}

const started = start();
started.then(info => postMessage({ op: 'ready', info }), e => postMessage({ op: 'failed', detail: String(e && e.stack || e) }));

onmessage = async ({ data }) => {
  try {
    await started;
    const t0 = ms();
    const out = JSON.parse(data.op === 'compare' ? bridge.compare(JSON.stringify(data.reports), JSON.stringify(data.cards), data.from)
      : bridge.analyse_bytes(new Uint8Array(data.bytes), data.name, JSON.stringify(data.history || []), Boolean(data.waiting)));
    postMessage({ op: 'result', id: data.id, out, ms: ms() - t0, wasm_mb: py._module.HEAPU8.length / 2 ** 20 });
  } catch (e) {
    postMessage({ op: 'result', id: data.id, ms: 0, out: { ok: false, error: 'The analysis could not run on this phone.', detail: String(e && e.stack || e) } });
  }
};
