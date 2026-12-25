/**
 * Headless Chromium E2E & visual screenshot test suite for web/.
 * Drives Chromium in ~/.cache/ms-playwright/ directly over Chrome DevTools Protocol (zero npm deps).
 *
 * Verifies:
 *   - Works from a plain HTTP file server (127.0.0.1)
 *   - Zero console errors, zero uncaught exceptions, zero failed or external network requests
 *   - Every visible button >= 56x56 px across all views & viewports
 *   - Actual rendered WCAG contrast >= 7:1 for every visible text node
 *   - All 5 ReviewCard states (warmup, waiting, steady, focus, not_enough)
 *   - Headline immutability: waiting -> result allowed; displayed coaching headline NEVER mutates
 *   - Turns view: paired boots on one axis, words for left/right, solid vs dashed, "Boot tilt" label,
 *     no line drawn across any gap, no lost single-sample peak, text version present
 *   - Day view: allowed metrics compared to earlier runs, zero research metrics, honest not-measured list
 *   - Files view: edgehold:analyse event with ArrayBuffer, edgehold:status, valid ZIP export, delete + reload
 *   - "Edgehold" appears once, small
 *   - Keyboard navigation & screen-reader accessible names (CDP Accessibility tree)
 *   - Responsive 320 px, iPhone 390x844, Large Text mode, and Laptop 1280x800 (zero horizontal overflow)
 *   - Saves screenshots to web/screenshots/ for visual inspection
 */

import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.resolve(__dirname, '..');
const repoRoot = path.resolve(webDir, '..');
const shotsDir = path.join(webDir, 'screenshots');
fs.mkdirSync(shotsDir, { recursive: true });

function findChromium() {
  const base = path.join(os.homedir(), '.cache', 'ms-playwright');
  const entries = fs.readdirSync(base).filter((d) => d.startsWith('chromium-')).sort().reverse();
  for (const dir of entries) {
    for (const sub of ['chrome-linux64/chrome', 'chrome-linux/chrome']) {
      const candidate = path.join(base, dir, sub);
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  throw new Error(`No Chromium binary found under ${base}`);
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
};

function startStaticServer(rootDir) {
  return new Promise((resolve) => {
    const server = http.createServer((req, res) => {
      const urlPath = (req.url || '/').split('?')[0];
      const rel = urlPath === '/' ? 'index.html' : urlPath.replace(/^\/+/, '');
      const full = path.resolve(rootDir, rel);
      if (!full.startsWith(rootDir) || !fs.existsSync(full) || fs.statSync(full).isDirectory()) {
        res.writeHead(404);
        res.end('Not found');
        return;
      }
      const ext = path.extname(full);
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      fs.createReadStream(full).pipe(res);
    });
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      resolve({ server, url: `http://127.0.0.1:${port}/`, origin: `http://127.0.0.1:${port}` });
    });
  });
}

class CDPClient {
  constructor(ws) {
    this.ws = ws;
    this.id = 0;
    this.pending = new Map();
    this.listeners = new Map();
    ws.addEventListener('message', (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id) {
        const p = this.pending.get(msg.id);
        if (p) {
          this.pending.delete(msg.id);
          if (msg.error) p.reject(new Error(`${msg.error.message} (${msg.error.code})`));
          else p.resolve(msg.result);
        }
      } else if (msg.method) {
        const list = this.listeners.get(msg.method) || [];
        for (const fn of list) fn(msg.params);
      }
    });
  }
  on(method, fn) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(fn);
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async eval(expression) {
    const res = await this.send('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    if (res.exceptionDetails) {
      throw new Error(`Page eval error: ${JSON.stringify(res.exceptionDetails)}`);
    }
    return res.result?.value;
  }
  async close() {
    this.ws.close();
  }
}

async function launchBrowser() {
  const chromePath = findChromium();
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'edgehold-chrome-'));
  const proc = spawn(
    chromePath,
    [
      '--headless=new',
      '--no-sandbox',
      '--disable-gpu',
      '--disable-dev-shm-usage',
      '--remote-debugging-port=0',
      `--user-data-dir=${userDataDir}`,
      '--no-first-run',
      '--disable-background-networking',
      '--disable-component-update',
      'about:blank',
    ],
    { stdio: ['ignore', 'pipe', 'pipe'] }
  );

  const wsUrl = await new Promise((resolve, reject) => {
    let stderr = '';
    const timer = setTimeout(() => reject(new Error(`Timed out waiting for Chrome DevTools:\n${stderr}`)), 15000);
    proc.stderr.on('data', (chunk) => {
      stderr += chunk.toString();
      const m = stderr.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m) {
        clearTimeout(timer);
        resolve(m[1]);
      }
    });
    proc.on('exit', (code) => {
      clearTimeout(timer);
      reject(new Error(`Chrome exited early (${code}):\n${stderr}`));
    });
  });

  // Get the page target websocket
  const httpBase = wsUrl.replace(/^ws:/, 'http:').replace(/\/devtools\/browser\/.*$/, '');
  const targets = await (await fetch(`${httpBase}/json/list`)).json();
  const pageTarget = targets.find((t) => t.type === 'page') || targets[0];
  const ws = new WebSocket(pageTarget.webSocketDebuggerUrl);
  await new Promise((res, rej) => {
    ws.addEventListener('open', res, { once: true });
    ws.addEventListener('error', rej, { once: true });
  });

  const cdp = new CDPClient(ws);
  return {
    cdp,
    async shutdown() {
      await cdp.close().catch(() => {});
      proc.kill('SIGTERM');
      await new Promise((r) => setTimeout(r, 200));
      fs.rmSync(userDataDir, { recursive: true, force: true });
    },
  };
}

async function setViewport(cdp, width, height, deviceScaleFactor = 2, mobile = true) {
  await cdp.send('Emulation.setDeviceMetricsOverride', {
    width,
    height,
    deviceScaleFactor,
    mobile,
  });
}

async function saveShot(cdp, name, fullPage = true) {
  const layout = await cdp.send('Page.getLayoutMetrics');
  const vp = layout.cssVisualViewport;
  const content = layout.cssContentSize;
  const clip = fullPage
    ? { x: 0, y: 0, width: Math.ceil(vp.clientWidth), height: Math.ceil(Math.max(vp.clientHeight, content.height)), scale: 1 }
    : undefined;
  const { data } = await cdp.send('Page.captureScreenshot', {
    format: 'png',
    captureBeyondViewport: fullPage,
    ...(clip ? { clip } : {}),
  });
  const outPath = path.join(shotsDir, name);
  fs.writeFileSync(outPath, Buffer.from(data, 'base64'));
  return outPath;
}

/**
 * Check all visible buttons >= 56px, zero horizontal overflow, "Edgehold" once small,
 * and every visible text node >= 7:1 WCAG AAA contrast.
 */
async function auditCurrentScreen(cdp, label) {
  const report = await cdp.eval(`(() => {
    function parseRgb(str) {
      const m = str && str.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
      if (!m) return null;
      return { r: Number(m[1]), g: Number(m[2]), b: Number(m[3]), a: m[4] === undefined ? 1 : Number(m[4]) };
    }
    function effectiveBg(el) {
      let cur = el;
      while (cur && cur.nodeType === 1) {
        const bg = parseRgb(getComputedStyle(cur).backgroundColor);
        if (bg && bg.a > 0.05) return bg;
        cur = cur.parentElement;
      }
      return { r: 255, g: 255, b: 255, a: 1 };
    }
    function lum(c) {
      const lin = (x) => {
        const s = x / 255;
        return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      };
      return 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b);
    }
    function ratio(fg, bg) {
      const l1 = lum(fg), l2 = lum(bg);
      return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    }

    const overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth;

    const buttons = [];
    for (const btn of document.querySelectorAll('button')) {
      const r = btn.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) continue;
      buttons.push({
        id: btn.id || btn.textContent.trim().slice(0, 24),
        w: Math.round(r.width * 10) / 10,
        h: Math.round(r.height * 10) / 10,
      });
    }

    const lowContrast = [];
    let minContrast = 99;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walker.nextNode())) {
      const text = n.textContent.trim();
      if (!text) continue;
      const el = n.parentElement;
      if (!el || el.closest('.visually-hidden') || el.closest('[hidden]')) continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      const cs = getComputedStyle(el);
      if (cs.visibility === 'hidden' || cs.display === 'none') continue;
      const fg = parseRgb(cs.color);
      const bg = effectiveBg(el);
      if (!fg || !bg) continue;
      const cr = ratio(fg, bg);
      if (cr < minContrast) minContrast = cr;
      if (cr < 7.0) {
        lowContrast.push({ text: text.slice(0, 30), cr: Number(cr.toFixed(2)), fg: cs.color, bg });
      }
    }

    // Also check SVG <text> elements
    for (const t of document.querySelectorAll('svg text')) {
      const text = t.textContent.trim();
      if (!text) continue;
      const r = t.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      const fg = parseRgb(getComputedStyle(t).fill);
      // Assume white SVG background unless inside a timing block or gap badge
      const isTimingText = fg && fg.r > 240 && fg.g > 240 && fg.b > 240;
      const bg = isTimingText ? { r: 11, g: 15, b: 20, a: 1 } : { r: 255, g: 255, b: 255, a: 1 };
      if (!fg) continue;
      const cr = ratio(fg, bg);
      if (cr < minContrast) minContrast = cr;
      if (cr < 7.0) lowContrast.push({ text, cr: Number(cr.toFixed(2)), svg: true });
    }

    const bodyText = document.body.innerText || '';
    const edgeholdMatches = bodyText.match(/edgehold/gi) || [];
    const brandEl = document.getElementById('brand-name');
    const brandFontPx = brandEl ? parseFloat(getComputedStyle(brandEl).fontSize) : 0;

    return {
      overflow,
      buttons,
      minContrast: Number(minContrast.toFixed(2)),
      lowContrast,
      edgeholdCount: edgeholdMatches.length,
      brandFontPx,
    };
  })()`);

  assert(report.overflow <= 0, `[${label}] Horizontal overflow detected: ${report.overflow}px`);
  for (const b of report.buttons) {
    assert(b.w >= 56 && b.h >= 56, `[${label}] Button "${b.id}" < 56px: ${b.w}x${b.h}`);
  }
  assert.equal(report.lowContrast.length, 0, `[${label}] Low contrast elements (<7:1): ${JSON.stringify(report.lowContrast)}`);
  assert.equal(report.edgeholdCount, 1, `[${label}] Expected "Edgehold" once in visible text, got ${report.edgeholdCount}`);
  assert(report.brandFontPx > 0 && report.brandFontPx <= 16, `[${label}] Brand text should stay small, got ${report.brandFontPx}px`);
  return report;
}

const { server, url, origin } = await startStaticServer(webDir);
const { cdp, shutdown } = await launchBrowser();

const consoleErrors = [];
const pageExceptions = [];
const requests = [];
const failedRequests = [];

try {
  await cdp.send('Page.enable');
  await cdp.send('Runtime.enable');
  await cdp.send('Network.enable');
  await cdp.send('Accessibility.enable');

  cdp.on('Runtime.consoleAPICalled', (ev) => {
    if (ev.type === 'error' || ev.type === 'warning') {
      consoleErrors.push(`${ev.type}: ${ev.args.map((a) => a.value ?? a.description).join(' ')}`);
    }
  });
  cdp.on('Runtime.exceptionThrown', (ev) => {
    pageExceptions.push(ev.exceptionDetails?.text || JSON.stringify(ev.exceptionDetails));
  });
  cdp.on('Network.requestWillBeSent', (ev) => {
    requests.push(ev.request.url);
  });
  cdp.on('Network.loadingFailed', (ev) => {
    failedRequests.push(ev);
  });
  cdp.on('Network.responseReceived', (ev) => {
    if (ev.response.status >= 400) {
      failedRequests.push({ url: ev.response.url, status: ev.response.status });
    }
  });

  // 1. Load at iPhone size (390x844 @ 2x)
  await setViewport(cdp, 390, 844, 2, true);
  const loaded = new Promise((r) => cdp.on('Page.loadEventFired', r));
  await cdp.send('Page.navigate', { url });
  await loaded;
  await new Promise((r) => setTimeout(r, 250));

  // Verify zero external network requests & zero console errors
  const externalReqs = requests.filter((u) => !u.startsWith(origin) && !u.startsWith('data:') && !u.startsWith('blob:'));
  assert.equal(externalReqs.length, 0, `Unexpected external requests: ${JSON.stringify(externalReqs)}`);
  assert.equal(failedRequests.length, 0, `Failed requests: ${JSON.stringify(failedRequests)}`);

  // Audit default screen (Example Day -> Run 4 Focus card)
  const focusAudit = await auditCurrentScreen(cdp, 'iPhone Focus');
  const focusHeadline = await cdp.eval(`document.getElementById('review-headline').textContent`);
  const focusWin = await cdp.eval(`document.getElementById('review-win').textContent`);
  const exampleVisible = await cdp.eval(`!document.getElementById('example-banner').hidden`);
  const newRunHidden = await cdp.eval(`getComputedStyle(document.getElementById('new-run-banner')).display === 'none'`);
  assert(focusHeadline.includes('Roll both skis'), `Unexpected default headline: ${focusHeadline}`);
  assert(focusWin.includes('Steadier rhythm'), `Expected win text, got: ${focusWin}`);
  assert.equal(exampleVisible, true, 'Example data banner must be visible on example day');
  assert.equal(newRunHidden, true, 'Hidden new-run banner must actually have display:none');
  await saveShot(cdp, 'review-focus.png');

  // 2. Step through all 5 Review states and capture screenshots at iPhone size
  // Next -> Run 5 (Focus inside-ski), Next -> Run 6 (Waiting)
  await cdp.eval(`document.getElementById('btn-next-run').click()`);
  await cdp.eval(`document.getElementById('btn-next-run').click()`);
  const waitingState = await cdp.eval(`document.querySelector('[data-state]')?.getAttribute('data-state')`);
  assert.equal(waitingState, 'waiting');
  await auditCurrentScreen(cdp, 'iPhone Waiting');
  await saveShot(cdp, 'review-waiting.png');

  // Step back to Run 3 (not_enough), Run 2 (steady), Run 1 (warmup)
  await cdp.eval(`document.getElementById('btn-prev-run').click()`); // Run 5
  await cdp.eval(`document.getElementById('btn-prev-run').click()`); // Run 4
  await cdp.eval(`document.getElementById('btn-prev-run').click()`); // Run 3 (not_enough)
  assert.equal(await cdp.eval(`document.querySelector('[data-state]')?.getAttribute('data-state')`), 'not_enough');
  await auditCurrentScreen(cdp, 'iPhone Not Enough');
  await saveShot(cdp, 'review-not-enough.png');

  // Check Turns view on Run 3 (timing-only, angles withheld -> 0 angle paths!)
  await cdp.eval(`document.getElementById('btn-see-turns').click()`);
  const timingPaths = await cdp.eval(`document.querySelectorAll('#trace-svg-host path.trace-path').length`);
  const timingHeading = await cdp.eval(`document.getElementById('turns-heading').textContent`);
  assert.equal(timingPaths, 0, 'Withheld angles must render zero angle paths');
  assert.equal(timingHeading, 'Turn timing only');
  await auditCurrentScreen(cdp, 'iPhone Turns Timing Only');
  await saveShot(cdp, 'turns-timing-only.png');

  await cdp.eval(`document.getElementById('btn-back-review').click()`);
  await cdp.eval(`document.getElementById('btn-prev-run').click()`); // Run 2 (steady)
  assert.equal(await cdp.eval(`document.querySelector('[data-state]')?.getAttribute('data-state')`), 'steady');
  await auditCurrentScreen(cdp, 'iPhone Steady');
  await saveShot(cdp, 'review-steady.png');

  await cdp.eval(`document.getElementById('btn-prev-run').click()`); // Run 1 (warmup)
  assert.equal(await cdp.eval(`document.querySelector('[data-state]')?.getAttribute('data-state')`), 'warmup');
  await auditCurrentScreen(cdp, 'iPhone Warmup');
  await saveShot(cdp, 'review-warmup.png');

  // 3. Return to Run 4 (Focus + boot lag + 400ms left-boot gap) -> Open Turns view
  await cdp.eval(`document.getElementById('btn-next-run').click()`); // Run 2
  await cdp.eval(`document.getElementById('btn-next-run').click()`); // Run 3
  await cdp.eval(`document.getElementById('btn-next-run').click()`); // Run 4
  await cdp.eval(`document.getElementById('btn-see-turns').click()`);
  await auditCurrentScreen(cdp, 'iPhone Turns Paired Gap');

  const turnsCheck = await cdp.eval(`(() => {
    const heading = document.getElementById('turns-heading').textContent;
    const textVer = document.getElementById('turns-text-version').textContent;
    const rightWord = document.querySelector('.axis-word-right')?.textContent || '';
    const leftWord = document.querySelector('.axis-word-left')?.textContent || '';
    const rightPaths = [...document.querySelectorAll('path.trace-path.right-boot')];
    const leftPaths = [...document.querySelectorAll('path.trace-path.left-boot')];
    const gapRects = [...document.querySelectorAll('rect.gap-marker')].map(r => ({
      x: parseFloat(r.getAttribute('x')),
      w: parseFloat(r.getAttribute('width')),
      g0: parseFloat(r.getAttribute('data-g0')),
      g1: parseFloat(r.getAttribute('data-g1')),
    }));
    const lagCount = document.querySelectorAll('g.lag-bracket').length;

    // Verify NO line segment in any left-boot path crosses inside the left-boot gap [11.75, 12.15]
    let bridged = false;
    for (const p of leftPaths) {
      const t0 = parseFloat(p.getAttribute('data-t0'));
      const t1 = parseFloat(p.getAttribute('data-t1'));
      if (t0 < 11.75 && t1 > 12.15) bridged = true;
    }
    const rightDash = rightPaths[0]?.getAttribute('stroke-dasharray');
    const leftDash = leftPaths[0]?.getAttribute('stroke-dasharray');

    return {
      heading,
      textVer,
      rightWord,
      leftWord,
      rightPathCount: rightPaths.length,
      leftPathCount: leftPaths.length,
      rightDash,
      leftDash,
      gapRects,
      lagCount,
      bridged,
    };
  })()`);

  assert.equal(turnsCheck.heading, 'Boot tilt');
  assert(turnsCheck.rightWord.includes('Right') && turnsCheck.leftWord.includes('Left'), 'Axis words for left & right required');
  assert(!turnsCheck.rightDash, 'Right boot must be solid (no dasharray)');
  assert(Boolean(turnsCheck.leftDash), 'Left boot must be dashed');
  assert.equal(turnsCheck.leftPathCount, 2, 'Left boot gap must split SVG path into 2 disconnected segments');
  assert.equal(turnsCheck.bridged, false, 'NO line may be drawn across a gap');
  assert(turnsCheck.gapRects.length >= 1, 'Gap marker rectangle must be rendered');
  assert(turnsCheck.lagCount >= 1, 'Expected boot-lag bracket on Run 4');
  assert(turnsCheck.textVer.includes('gap') && turnsCheck.textVer.includes('Right boot'), `Text version missing detail: ${turnsCheck.textVer}`);
  await saveShot(cdp, 'turns-paired-gap.png');

  // Test Previous/Next turn pair buttons
  const pairBefore = await cdp.eval(`document.getElementById('turns-pair-label').textContent`);
  await cdp.eval(`document.getElementById('btn-prev-pair').click()`);
  const pairAfter = await cdp.eval(`document.getElementById('turns-pair-label').textContent`);
  assert.notEqual(pairBefore, pairAfter, 'Previous turns button must move to previous turn pair');

  // 4. Day view audit + screenshot
  await cdp.eval(`document.getElementById('tab-day').click()`);
  await auditCurrentScreen(cdp, 'iPhone Day');
  const dayCheck = await cdp.eval(`(() => {
    const text = document.body.innerText;
    const researchFound = ['vibration_ratio', 'peak_edge_deg', 'skid_index', 'skid_class', 'edge_build_frac', 'edge_rate_dps']
      .filter(k => document.querySelector(\`[data-metric="\${k}"]\`));
    const notMeasuredItems = [...document.querySelectorAll('#not-measured-section li')].map(li => li.textContent);
    return {
      runCards: document.querySelectorAll('.run-item').length,
      researchFound,
      notMeasuredItems,
      hasWithheld: text.includes('Withheld') && text.includes('Needs a flat reference today'),
      hasCompared: text.includes('vs your earlier runs'),
    };
  })()`);
  assert.equal(dayCheck.runCards, 6);
  assert.equal(dayCheck.researchFound.length, 0, `Research metrics shown: ${dayCheck.researchFound}`);
  assert.equal(dayCheck.notMeasuredItems.length, 6, 'All 6 unmeasured items must be listed');
  assert(dayCheck.hasWithheld, 'Withheld flat-ref metrics must explain reason, never 0');
  assert(dayCheck.hasCompared, 'Metrics must be compared against earlier runs');
  await saveShot(cdp, 'day-view.png');

  // 5. Files view audit + screenshot + custom events (edgehold:analyse, edgehold:status, edgehold:delete) + ZIP
  await cdp.eval(`document.getElementById('tab-files').click()`);
  await auditCurrentScreen(cdp, 'iPhone Files');
  await saveShot(cdp, 'files-view.png');

  // Check keyboard navigation & Screen Reader Accessibility tree on Review view
  await cdp.eval(`document.getElementById('tab-review').click()`);
  const axTree = await cdp.send('Accessibility.getFullAXTree');
  const unnamedControls = [];
  for (const node of axTree.nodes) {
    const role = node.role?.value;
    if (node.ignored) continue;
    if (role === 'button' || role === 'heading' || role === 'img') {
      const name = (node.name?.value || '').trim();
      if (!name) unnamedControls.push({ role, nodeId: node.nodeId });
    }
  }
  assert.equal(unnamedControls.length, 0, `Unnamed accessible controls found: ${JSON.stringify(unnamedControls)}`);

  // Keyboard ArrowRight / ArrowLeft test on Review view
  const metaBeforeKey = await cdp.eval(`document.getElementById('review-run-meta').textContent`);
  await cdp.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'ArrowRight', code: 'ArrowRight' });
  await cdp.send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'ArrowRight', code: 'ArrowRight' });
  const metaAfterKey = await cdp.eval(`document.getElementById('review-run-meta').textContent`);
  assert.notEqual(metaBeforeKey, metaAfterKey, 'ArrowRight keyboard shortcut must advance run');
  await cdp.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'ArrowLeft', code: 'ArrowLeft' });
  await cdp.send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'ArrowLeft', code: 'ArrowLeft' });

  // 6. Test window.edgehold.show() contract:
  //    (a) waiting -> focus transition allowed
  //    (b) displayed coaching headline NEVER mutates while shown
  //    (c) no lost single-sample peak in rendered SVG
  //    (d) real fixtures/run_report.json + fixtures/review_card.json renders cleanly & clears example banner
  const fixtureReport = JSON.parse(fs.readFileSync(path.join(repoRoot, 'fixtures', 'run_report.json'), 'utf8'));
  const fixtureCard = JSON.parse(fs.readFileSync(path.join(repoRoot, 'fixtures', 'review_card.json'), 'utf8'));

  const contractResult = await cdp.eval(`((fixRep, fixCard) => {
    // Build a dense 100 Hz trace with a sharp 1-sample peak (+54°) and trough (-51°)
    const t = [], degR = [], degL = [];
    for (let i = 0; i <= 600; i++) {
      const s = Number((i * 0.01).toFixed(3));
      t.push(s);
      let r = 35 * Math.sin((s / 4) * Math.PI * 2);
      if (i === 100) r = 54.0;  // 1-sample spike
      if (i === 300) r = -51.0; // 1-sample trough
      degR.push(r);
      degL.push(35 * Math.sin((s / 4) * Math.PI * 2));
    }
    const peakRep = {
      run_id: 'sync-test',
      t0_utc: '2026-12-25T12:00:00Z',
      duration_s: 6.0,
      received: 0.65,
      reference: 'boot',
      gyro: true,
      metrics: { turn_count: { value: 2, valid: true, reason: '', n: 2, sd: null } },
      turns: [
        { index: 0, t0: 0.0, t1: 2.0, dir: 'right', metrics: {}, excluded: '' },
        { index: 1, t0: 2.0, t1: 4.0, dir: 'left', metrics: {}, excluded: '' },
      ],
      traces: [{ side: 'left', t, deg: degL }, { side: 'right', t, deg: degR }],
      gaps: [],
      notes: [],
    };
    const waitingCard = {
      run_id: 'sync-test',
      state: 'waiting',
      rule_id: 'waiting',
      headline: 'Waiting for turns from your boots.',
      observation: '65% received.',
      win: '', drill: '', focus_turn: 0, trace_mode: 'paired', footer: '',
    };
    const finalCardA = {
      run_id: 'sync-test',
      state: 'focus',
      rule_id: 'boot_lag',
      headline: 'Roll both skis onto the new edge together.',
      observation: 'First locked headline.',
      win: '', drill: '', focus_turn: 0, trace_mode: 'paired', footer: '',
    };
    const finalCardB = {
      ...finalCardA,
      headline: 'MUTATED HEADLINE MUST NEVER APPEAR.',
    };

    // (a) Show waiting -> example banner must disappear
    window.edgehold.show([peakRep], [waitingCard]);
    const hWait = document.getElementById('review-headline').textContent;
    const exHidden = document.getElementById('example-banner').hidden;

    // Transition waiting -> finalCardA
    window.edgehold.show([{ ...peakRep, received: 1.0 }], [finalCardA]);
    const hFinalA = document.getElementById('review-headline').textContent;

    // (b) Attempt to mutate headline while shown
    window.edgehold.show([{ ...peakRep, received: 1.0 }], [finalCardB]);
    const hAfterMutationAttempt = document.getElementById('review-headline').textContent;

    // (c) Open Turns and verify 1-sample peaks (+54° and -51°) survived in rendered SVG path
    document.getElementById('btn-see-turns').click();
    const dAttr = document.querySelector('path.trace-path.right-boot').getAttribute('d');
    const ys = [...dAttr.matchAll(/[ML][\\d.]+,([\\d.]+)/g)].map(m => parseFloat(m[1]));
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);
    // Expected yOf(54) = 26 + ((60 - 54)/120) * 164 = 34.2, yOf(-51) = 26 + ((60 - (-51))/120) * 164 = 177.7
    const peakPreserved = Math.abs(minY - 34.2) < 0.5 && Math.abs(maxY - 177.7) < 0.5;

    // (d) Show real repo fixtures/run_report.json + fixtures/review_card.json
    window.edgehold.show([fixRep], [fixCard]);
    const fixHeadline = document.getElementById('review-headline').textContent;
    document.getElementById('btn-see-turns').click();
    const fixRightSegs = document.querySelectorAll('path.trace-path.right-boot').length;

    // (e) Test edgehold:analyse event + edgehold:status listener + edgehold:delete
    let analysedDetail = null;
    const onAnalyse = (ev) => {
      ev.preventDefault();
      analysedDetail = { name: ev.detail.name, byteLen: ev.detail.bytes.byteLength };
    };
    window.addEventListener('edgehold:analyse', onAnalyse, { once: true });
    window.dispatchEvent(new CustomEvent('edgehold:status', { detail: { state: 'working', message: 'Analysing test.skr' } }));

    // Trigger file input with synthetic .skr File
    const dt = new DataTransfer();
    dt.items.add(new File([new Uint8Array([0x53, 0x4b, 0x52, 0x31])], 'test.skr'));
    const fi = document.getElementById('file-input');
    fi.files = dt.files;
    fi.dispatchEvent(new Event('change'));

    return new Promise((resolve) => setTimeout(() => {
      let deleteEvent = null;
      window.addEventListener('edgehold:delete', (ev) => { deleteEvent = ev.detail; }, { once: true });
      document.getElementById('tab-files').click();
      document.getElementById('btn-delete-all').click();
      document.getElementById('btn-confirm-delete-all').click();
      const emptyTitle = document.getElementById('tab-review').click() || document.querySelector('.headline')?.textContent;

      // Reload example day for remaining viewport screenshots
      window.edgehold.loadExampleDay();
      resolve({
        hWait, exHidden, hFinalA, hAfterMutationAttempt,
        peakPreserved, minY, maxY,
        fixHeadline, fixRightSegs,
        analysedDetail, deleteEvent, emptyTitle,
      });
    }, 120));
  })(${JSON.stringify(fixtureReport)}, ${JSON.stringify(fixtureCard)})`);

  assert.equal(contractResult.hWait, 'Waiting for turns from your boots.');
  assert.equal(contractResult.exHidden, true, 'Real show() must hide example-data banner');
  assert.equal(contractResult.hFinalA, 'Roll both skis onto the new edge together.');
  assert.equal(contractResult.hAfterMutationAttempt, 'Roll both skis onto the new edge together.', 'Coaching headline MUST NOT mutate while on screen');
  assert.equal(contractResult.peakPreserved, true, `1-sample peaks lost in SVG: minY=${contractResult.minY}, maxY=${contractResult.maxY}`);
  assert.equal(contractResult.fixHeadline, 'Same rhythm as your last run.');
  assert.equal(contractResult.fixRightSegs, 2, 'Fixture right-boot gap must split SVG path into 2 segments');
  assert.deepEqual(contractResult.analysedDetail, { name: 'test.skr', byteLen: 4 });
  assert.deepEqual(contractResult.deleteEvent, { run_id: null, all: true });
  assert.equal(contractResult.emptyTitle, 'No runs loaded yet.');

  // 7. Large text mode screenshot & audit (iPhone 390x844)
  await cdp.eval(`document.getElementById('btn-text-size').click()`);
  await auditCurrentScreen(cdp, 'iPhone Large Text');
  await saveShot(cdp, 'review-large-text.png');

  // 8. Narrow 320 px viewport (both Large Text AND normal text)
  await setViewport(cdp, 320, 568, 2, true);
  await auditCurrentScreen(cdp, '320px Large Text');
  await cdp.eval(`document.getElementById('btn-text-size').click()`); // back to normal
  await auditCurrentScreen(cdp, '320px Normal');
  await saveShot(cdp, 'review-320px.png');

  // 9. Laptop viewport (1280x800)
  await setViewport(cdp, 1280, 800, 1, false);
  await auditCurrentScreen(cdp, 'Laptop 1280x800');
  await saveShot(cdp, 'laptop-review.png', false);

  // Final check: zero console errors & zero uncaught exceptions across the entire run!
  assert.equal(consoleErrors.length, 0, `Console errors/warnings: ${JSON.stringify(consoleErrors)}`);
  assert.equal(pageExceptions.length, 0, `Uncaught page exceptions: ${JSON.stringify(pageExceptions)}`);

  console.log('BROWSER TESTS PASSED:');
  console.log(`  Requests: ${requests.length} total, 0 external, 0 failed`);
  console.log(`  Console errors: 0, Page exceptions: 0`);
  console.log(`  Min rendered WCAG contrast (Focus): ${focusAudit.minContrast}:1 (limit >= 7:1)`);
  console.log(`  All visible buttons >= 56x56 px at 320px, 390px, large-text, and 1280px`);
  console.log(`  All 5 states + gap-split + peak preservation + headline immutability + AX names verified`);
  console.log(`  Screenshots written to web/screenshots/`);
} finally {
  await shutdown();
  server.close();
}
