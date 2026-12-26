/**
 * The review page: what is on screen, and the interface window.edgehold.
 *
 * Three sets of runs are kept apart, and only one is on screen:
 *   own      the skier's recordings, handed over by webengine/engine.js
 *   opened   saved reports (.json) opened from a file
 *   example  the built-in example day, or a recording whose header says source "example"
 * Deleting acts on the set on screen. Only "own" is ever reported to the engine, and only what the question named.
 *
 *   window.edgehold.show(reports, cards, opts?)     sorted here by t0_utc, oldest first
 *       isExample   these are examples: banner, and never mixed with own runs
 *       select      run_id to show now; without it a run being read stays on screen
 *       recordings  [{key, name, runs: [run_id]}] the files behind the runs, also those without a run
 *       stored      true if the app keeps those files: then deleting is for good, and the question says so
 *   event out 'edgehold:analyse' {name, key, bytes: ArrayBuffer}   the skier opened a .skr file; key is the same for the same content
 *   event out 'edgehold:delete'  {run_id, all, keys}               keys: the recordings that go. Never sent for examples or opened reports
 *   event in  'edgehold:status'  {state: 'loading'|'working'|'ready'|'error', message}
 */

import { S } from './strings.js';
import { createExampleDay } from './example-day.js';
import { buildTurnPairs, pairIndexForTurn } from './trace.js';
import { buildExportZip } from './zip.js';
import { contentId } from './content-id.js';
import { renderDayView, renderFilesView, renderReviewView, renderTurnsView } from './views.js';

const STORAGE_KEY_LARGE_TEXT = 'edgehold_large_text';

function readBoolPref(key) {
  try {
    return window.localStorage.getItem(key) === '1';
  } catch {
    return false;
  }
}

function writeBoolPref(key, val) {
  try {
    window.localStorage.setItem(key, val ? '1' : '0');
  } catch {
    // Ignore storage restriction in private/sandboxed web views
  }
}

/** A report that came without a card. Nothing is made up: no "waiting", no "no clear difference". */
function noCard(report) {
  return {
    run_id: report.run_id || 'run',
    state: 'no_card',
    rule_id: 'no_card',
    headline: S.states.no_card.defaultHeadline,
    observation: S.states.no_card.defaultObservation,
    win: '',
    drill: '',
    focus_turn: null,
    trace_mode: report.gyro && report.reference !== 'none' ? 'paired' : 'timing',
    footer: '',
  };
}

/** Reports with their cards, oldest first. Runs without a time keep their place at the front. */
function normalizePair(reportsInput, cardsInput) {
  const rawCards = Array.isArray(cardsInput) ? cardsInput : [];
  const byId = new Map(rawCards.filter((c) => c && c.run_id).map((c) => [c.run_id, c]));
  const pairs = (Array.isArray(reportsInput) ? reportsInput : []).filter(Boolean).map((report, i) => {
    const found = byId.get(report.run_id) || (rawCards[i] && !rawCards[i].run_id ? rawCards[i] : null);
    return { report: { ...report }, card: found ? { ...noCard(report), observation: '', ...found, run_id: report.run_id || found.run_id } : noCard(report), at: Date.parse(report.t0_utc) || 0 };
  });
  pairs.sort((x, y) => x.at - y.at);
  return { reports: pairs.map((p) => p.report), cards: pairs.map((p) => p.card) };
}

const blank = () => ({ reports: [], cards: [], recordings: [], stored: false, rawFiles: [] });
const sets = { own: blank(), opened: blank(), example: blank() };

const state = {
  kind: 'own',
  get reports() { return sets[this.kind].reports; },
  get cards() { return sets[this.kind].cards; },
  get rawFiles() { return sets[this.kind].rawFiles; },
  get isExample() { return this.kind === 'example'; },
  get ownCount() { return sets.own.reports.length; },
  get stored() { return sets[this.kind].stored; },
  get recordingCount() { return sets[this.kind].recordings.length; },
  view: 'review',
  chosen: false, // the skier asked for what is on screen, so nothing that arrives may replace it
  activeIndex: 0,
  turnPairIndex: 0,
  bootFilter: 'both',
  largeText: readBoolPref(STORAGE_KEY_LARGE_TEXT),
  confirm: null, // what a delete button asked, exactly as it will be carried out: {which, kind, runIds, keys, question}
  engineDetected: false,
  fresh: null, // set that has a new run while another run is being read
  progress: '',
  info: '',
  error: '',
  // While a finished card is on screen for a run, its headline must not change under the skier's eyes.
  shownLock: null, // { runId: string, card: ReviewCard } | null
};

const dom = {
  brand: document.getElementById('brand-name'),
  textSizeBtn: document.getElementById('btn-text-size'),
  exampleBanner: document.getElementById('example-banner'),
  exampleText: document.getElementById('example-text'),
  backToOwnBtn: document.getElementById('btn-back-own'),
  status: document.getElementById('page-status'),
  errorBox: document.getElementById('page-error'),
  errorText: document.getElementById('page-error-text'),
  errorBtn: document.getElementById('btn-close-error'),
  newRunBanner: document.getElementById('new-run-banner'),
  newRunText: document.getElementById('new-run-text'),
  openNewRunBtn: document.getElementById('btn-open-new-run'),
  nav: document.getElementById('main-nav'),
  tabs: {
    review: document.getElementById('tab-review'),
    turns: document.getElementById('tab-turns'),
    day: document.getElementById('tab-day'),
    files: document.getElementById('tab-files'),
  },
  root: document.getElementById('view-root'),
  srStatus: document.getElementById('sr-status'),
  fileInput: document.getElementById('file-input'),
};

function announce(msg) {
  if (!dom.srStatus) return;
  dom.srStatus.textContent = '';
  if (msg) dom.srStatus.textContent = msg;
}

function syncTextSizeUI() {
  document.documentElement.classList.toggle('large-text', state.largeText);
  dom.textSizeBtn.setAttribute('aria-pressed', String(state.largeText));
  dom.textSizeBtn.setAttribute('aria-label', state.largeText ? S.textSizeOn : S.textSizeOff);
  dom.textSizeBtn.textContent = S.textSizeShort;
}

function getDisplayedCard(idx) {
  const rep = state.reports[idx];
  const card = state.cards[idx];
  if (!rep || !card) return card;
  if (idx === state.activeIndex && state.shownLock && state.shownLock.runId === rep.run_id) {
    return state.shownLock.card;
  }
  return card;
}

function lockCurrentCardIfFinal() {
  const rep = state.reports[state.activeIndex];
  const card = state.cards[state.activeIndex];
  if (!rep || !card) {
    state.shownLock = null;
    return;
  }
  if (card.state === 'waiting') {
    // Waiting cards are explicitly allowed to transition when data arrives
    state.shownLock = null;
    return;
  }
  if (state.shownLock && state.shownLock.runId === rep.run_id) {
    // Already locked for this displayed run — preserve exact shown headline/card
    return;
  }
  state.shownLock = { runId: rep.run_id, card: { ...card } };
}

function syncFocusPairForCurrentRun() {
  const rep = state.reports[state.activeIndex];
  const card = getDisplayedCard(state.activeIndex);
  if (!rep) {
    state.turnPairIndex = 0;
    return;
  }
  const pairs = buildTurnPairs(rep.turns || []);
  state.turnPairIndex = pairIndexForTurn(pairs, card?.focus_turn ?? 0);
  state.bootFilter = 'both';
}

function syncStatus() {
  const text = state.progress || state.info;
  if (dom.status.textContent !== text) dom.status.textContent = text;
  dom.status.hidden = !text;
  if (dom.errorText.textContent !== state.error) dom.errorText.textContent = state.error;
  dom.errorBox.hidden = !state.error;
}

/**
 * Draw the view. top: go to the top of the page. focus: id of the button to stay on; 'heading' for the title of a new view.
 * Drawing replaces the buttons, so without this a keyboard or VoiceOver user is thrown back to the start of the page.
 */
function render({ top = false, focus = '' } = {}) {
  lockCurrentCardIfFinal();
  const held = focus || (dom.root.contains(document.activeElement) ? document.activeElement.id || 'heading' : '');

  // Whose runs are these, and the way back to one's own
  dom.exampleBanner.hidden = state.kind === 'own' || !state.reports.length;
  dom.exampleText.textContent = state.isExample ? S.exampleBadge : S.openedBadge;
  dom.backToOwnBtn.textContent = S.backToOwn;
  dom.backToOwnBtn.hidden = !state.ownCount;

  dom.newRunBanner.hidden = !state.fresh;
  dom.newRunText.textContent = state.fresh === 'example' ? S.newExampleReady : S.newRunReady;
  dom.openNewRunBtn.textContent = state.fresh === 'example' ? S.openNewExample : S.openNewRun;

  for (const [viewKey, btn] of Object.entries(dom.tabs)) {
    if (viewKey === state.view) btn.setAttribute('aria-current', 'page');
    else btn.removeAttribute('aria-current');
  }

  const draw = { review: renderReviewView, turns: renderTurnsView, day: renderDayView, files: renderFilesView }[state.view];
  dom.root.replaceChildren(draw(state, actions));
  const title = dom.root.querySelector('h1');
  title?.setAttribute('tabindex', '-1');
  syncStatus();

  if (held) {
    const same = held === 'heading' ? null : document.getElementById(held);
    (same && !same.disabled ? same : title)?.focus({ preventScroll: true });
  }
  if (top) window.scrollTo(0, 0);
}

/** Put a set on screen, at one run. */
function goTo(kind, index = sets[kind].reports.length - 1, { view = 'review', chosen = false, focus = '' } = {}) {
  state.kind = kind;
  state.chosen = chosen;
  state.activeIndex = Math.max(0, Math.min(index, state.reports.length - 1));
  state.shownLock = null;
  state.confirm = null;
  state.view = view;
  if (state.fresh === kind) state.fresh = null;
  syncFocusPairForCurrentRun();
  render({ top: true, focus });
}

/** window.edgehold.show(reports, cards, opts), described at the top of this file. */
function show(reportsInput, cardsInput, opts = {}) {
  const kind = opts.isExample ? 'example' : opts.opened ? 'opened' : 'own';
  const { reports, cards } = normalizePair(reportsInput, cardsInput);
  const wanted = opts.select ? reports.findIndex((r) => r.run_id === opts.select) : Number.isInteger(opts.selectIndex) ? opts.selectIndex : -1;
  const onScreen = kind === state.kind;
  if (kind === 'example' && onScreen && state.chosen && wanted < 0) return; // an example being read is not swapped for another one

  const set = sets[kind];
  const known = new Set(set.reports.map((r) => r.run_id));
  const reading = onScreen ? state.reports[state.activeIndex]?.run_id : undefined;
  const wasWaiting = onScreen && !state.shownLock && state.cards[state.activeIndex]?.state === 'waiting';
  const arrived = reports.some((r) => !known.has(r.run_id));
  Object.assign(set, { reports, cards, recordings: opts.recordings || [], stored: Boolean(opts.stored) });

  if (wanted >= 0) return goTo(kind, wanted, { chosen: Boolean(opts.chosen) });
  if (!onScreen) {
    // The example that the page starts with gives way to real runs. Anything the skier chose stays.
    if (reports.length && (!state.reports.length || (state.isExample && !state.chosen))) return goTo(kind);
    if (arrived) state.fresh = kind;
    return render();
  }
  const index = reports.findIndex((r) => r.run_id === reading);
  if (index < 0) {
    if (reports.length) return goTo(kind);
    state.activeIndex = 0;
    state.shownLock = null;
    return render();
  }
  // The run being read stays. A waiting card may turn into its result; a finished one keeps its words.
  state.activeIndex = index;
  if (wasWaiting) state.shownLock = null;
  if (arrived && index < reports.length - 1) state.fresh = kind;
  render();
}

function say(kind, message) {
  if (kind === 'error') Object.assign(state, { error: message, progress: '' });
  else Object.assign(state, { info: message, progress: '' });
  syncStatus();
}

async function handleFileSelection(file) {
  if (!file) return;
  state.error = '';
  const lower = file.name.toLowerCase();
  try {
    if (lower.endsWith('.skr')) {
      const bytes = await file.arrayBuffer();
      const copy = new Uint8Array(bytes.slice(0));
      const key = contentId(copy);
      if (!sets.own.rawFiles.some((f) => f.key === key)) sets.own.rawFiles.push({ key, name: file.name, bytes: copy });
      const ev = new CustomEvent('edgehold:analyse', { cancelable: true, detail: { name: file.name, key, bytes } });
      window.dispatchEvent(ev);
      if (!ev.defaultPrevented && !state.engineDetected) say('info', S.files.engineNoBackend(file.name));
    } else if (lower.endsWith('.json')) {
      const parsed = JSON.parse(await file.text());
      let reports, cards = [];
      if (Array.isArray(parsed)) reports = parsed;
      else if (Array.isArray(parsed?.reports)) [reports, cards] = [parsed.reports, parsed.cards || []];
      else if (parsed?.report) [reports, cards] = [[parsed.report], parsed.card ? [parsed.card] : []];
      else if (parsed?.metrics || parsed?.turns || parsed?.traces) reports = [parsed];
      if (!reports?.length || !reports.every((r) => r && typeof r === 'object' && (r.metrics || r.turns))) throw new Error(S.files.notAReport);
      const example = reports.every((r) => String(r.run_id).startsWith('example-'));
      show(reports, cards, { opened: !example, isExample: example, selectIndex: reports.length - 1, chosen: true });
      say('info', S.files.jsonLoaded(reports.length));
    } else {
      say('error', S.files.unsupportedFile);
    }
  } catch (err) {
    say('error', S.files.jsonError(err.message || String(err)));
  }
}

/** What a delete button would do, in numbers and in words. The question and the deed come from the same object. */
function deletionPlan(which) {
  const { kind } = state, set = sets[kind], run = state.reports[state.activeIndex], all = which === 'all';
  const runIds = all ? set.reports.map((r) => r.run_id) : [run.run_id];
  const holding = set.recordings.filter((f) => f.runs.includes(run?.run_id));
  const keys = all ? set.recordings.map((f) => f.key) : holding.filter((f) => f.runs.length === 1).map((f) => f.key);
  const q = S.files;
  const question = kind !== 'own' ? q.askClose(runIds.length)
    : !set.stored ? q.askRemove(runIds.length)
      : all ? q.askDeleteAll(keys.length)
        : keys.length ? q.askDeleteRun : q.askDeleteRunOnly;
  return { which, kind, runIds, keys, question, yes: kind === 'own' && set.stored ? q.deleteYes : q.removeYes };
}

const actions = {
  getDisplayedCard,
  setView(view, { focus = '' } = {}) {
    state.view = view;
    state.confirm = null;
    state.info = '';
    if (view === 'turns') syncFocusPairForCurrentRun();
    render({ top: true, focus });
  },
  selectRun(index, targetView = 'review', focus = 'heading') {
    if (index < 0 || index >= state.reports.length) return;
    if (index !== state.activeIndex) {
      state.activeIndex = index;
      state.shownLock = null;
      if (index === state.reports.length - 1 && state.fresh === state.kind) state.fresh = null;
      syncFocusPairForCurrentRun();
    }
    state.view = targetView;
    render({ top: true, focus });
  },
  prevRun() {
    if (state.activeIndex > 0) actions.selectRun(state.activeIndex - 1, state.view, 'btn-prev-run');
  },
  nextRun() {
    if (state.activeIndex < state.reports.length - 1) actions.selectRun(state.activeIndex + 1, state.view, 'btn-next-run');
  },
  openTurnsForCurrentRun() {
    actions.setView('turns', { focus: 'heading' });
  },
  prevTurnPair() {
    if (state.turnPairIndex > 0) {
      state.turnPairIndex -= 1;
      render({ focus: 'btn-prev-pair' });
    }
  },
  nextTurnPair() {
    const rep = state.reports[state.activeIndex];
    const pairs = buildTurnPairs(rep?.turns || []);
    if (state.turnPairIndex < pairs.length - 1) {
      state.turnPairIndex += 1;
      render({ focus: 'btn-next-pair' });
    }
  },
  setBootFilter(mode) {
    state.bootFilter = mode;
    render();
  },
  triggerFilePicker() {
    dom.fileInput.value = '';
    dom.fileInput.click();
  },
  loadExampleDay({ chosen = true } = {}) {
    const ex = createExampleDay();
    state.info = '';
    show(ex.reports, ex.cards, { isExample: true, selectIndex: ex.defaultIndex, chosen });
    announce(S.exampleBadge);
  },
  backToOwn() {
    goTo('own', undefined, { focus: 'heading' });
  },
  exportZip() {
    if (!state.reports.length) return null;
    const archive = zipOnScreen();
    const url = URL.createObjectURL(new Blob([archive.bytes], { type: 'application/zip' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = archive.filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    say('info', S.files.exportDone(archive.filename, archive.fileCount));
    return archive;
  },
  /** The example is only taken off the screen. Nothing is sent to anybody, and own runs come back. */
  clearExample() {
    sets.example = blank();
    goTo('own', undefined, { view: state.ownCount ? 'review' : 'files', focus: 'heading' });
    say('info', S.files.exampleCleared);
  },
  askDelete(which) {
    if (state.isExample) return;
    state.confirm = deletionPlan(which);
    render({ focus: 'btn-cancel-delete' });
  },
  cancelDelete() {
    const { which } = state.confirm || {};
    state.confirm = null;
    render({ focus: which === 'all' ? 'btn-delete-all' : 'btn-delete-current' });
  },
  confirmDelete() {
    const plan = state.confirm;
    if (!plan || plan.kind !== state.kind || plan.kind === 'example') return;
    const set = sets[plan.kind];
    const gone = new Set([...plan.runIds, ...set.recordings.filter((f) => plan.keys.includes(f.key)).flatMap((f) => f.runs)]);
    const keep = set.reports.map((r) => !gone.has(r.run_id));
    set.reports = set.reports.filter((_, i) => keep[i]);
    set.cards = set.cards.filter((_, i) => keep[i]);
    set.recordings = set.recordings.filter((f) => !plan.keys.includes(f.key)).map((f) => ({ ...f, runs: f.runs.filter((id) => !gone.has(id)) }));
    set.rawFiles = plan.which === 'all' ? [] : set.rawFiles.filter((f) => !plan.keys.includes(f.key));
    state.confirm = null;
    state.shownLock = null;
    state.activeIndex = Math.max(0, Math.min(state.activeIndex, state.reports.length - 1));
    if (plan.kind === 'own') {
      window.dispatchEvent(new CustomEvent('edgehold:delete', { detail: { run_id: plan.which === 'all' ? null : plan.runIds[0], all: plan.which === 'all', keys: plan.keys } }));
    }
    if (plan.kind === 'opened' && !state.reports.length && state.ownCount) goTo('own', undefined, { view: 'files' });
    else render({ focus: 'heading' });
    say('info', S.files.deletedStatus(plan.runIds.length));
  },
};

const zipOnScreen = () => buildExportZip({ reports: state.reports, cards: state.cards, rawFiles: state.rawFiles, isExample: state.isExample });

// Initialize static labels from strings.js
document.title = S.pageTitle;
dom.brand.textContent = S.brand;
dom.nav.setAttribute('aria-label', S.navLabel);
dom.tabs.review.textContent = S.tabs.review;
dom.tabs.turns.textContent = S.tabs.turns;
dom.tabs.day.textContent = S.tabs.day;
dom.tabs.files.textContent = S.tabs.files;
syncTextSizeUI();

// Wire UI chrome events
dom.textSizeBtn.addEventListener('click', () => {
  state.largeText = !state.largeText;
  writeBoolPref(STORAGE_KEY_LARGE_TEXT, state.largeText);
  syncTextSizeUI();
  announce(state.largeText ? S.textSizeOn : S.textSizeOff);
});

dom.openNewRunBtn.addEventListener('click', () => goTo(state.fresh || state.kind, undefined, { focus: 'heading' }));
dom.backToOwnBtn.addEventListener('click', actions.backToOwn);
dom.errorBtn.textContent = S.closeError;
dom.errorBtn.addEventListener('click', () => {
  state.error = '';
  syncStatus();
});

for (const [viewKey, btn] of Object.entries(dom.tabs)) {
  btn.addEventListener('click', () => actions.setView(viewKey));
}

dom.fileInput.addEventListener('change', (ev) => {
  handleFileSelection(ev.target.files?.[0]);
});

// Listen for analysis engine status updates from webengine/engine.js
window.addEventListener('edgehold:status', (ev) => {
  state.engineDetected = true;
  const { state: now, message = '' } = ev.detail || {};
  if (now === 'error') return say('error', String(message));
  if (now === 'ready') return say('info', String(message)); // an empty message clears "Getting ready"
  Object.assign(state, { progress: String(message), info: '' });
  syncStatus();
});

// Keyboard shortcuts for calm laptop/keyboard navigation (Left/Right arrows step runs or turn pairs)
window.addEventListener('keydown', (ev) => {
  if (ev.altKey || ev.ctrlKey || ev.metaKey) return;
  const tag = document.activeElement?.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
  if (ev.key === 'ArrowLeft') {
    if (state.view === 'turns') {
      ev.preventDefault();
      actions.prevTurnPair();
    } else if (state.view === 'review') {
      ev.preventDefault();
      actions.prevRun();
    }
  } else if (ev.key === 'ArrowRight') {
    if (state.view === 'turns') {
      ev.preventDefault();
      actions.nextTurnPair();
    } else if (state.view === 'review') {
      ev.preventDefault();
      actions.nextRun();
    }
  }
});

// Expose the documented interface for webengine/engine.js and Swift WKWebView
window.edgehold = {
  version: 1,
  show,
  loadExampleDay: () => actions.loadExampleDay(),
  buildExportZip: () => zipOnScreen(),
  getState: () => ({
    view: state.view,
    activeIndex: state.activeIndex,
    runCount: state.reports.length,
    isExample: state.isExample,
    kind: state.kind,
    ownCount: state.ownCount,
    largeText: state.largeText,
    shownLockRunId: state.shownLock?.runId || null,
  }),
};

// Boot directly into the clearly labelled Example Day so the page is immediately useful
actions.loadExampleDay({ chosen: false });
