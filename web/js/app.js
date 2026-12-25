/**
 * Chairlift Review UI entry point & documented window.edgehold interface.
 *
 * Public interface (agreed with b1-phone on board #302 / #308):
 *   - window.edgehold.show(reports, cards, opts?)
 *       reports: Array<RunReport JSON> (newest last)
 *       cards:   Array<ReviewCard JSON> (matching reports, newest last)
 *       opts?:   { isExample?: boolean, selectIndex?: number }
 *   - Dispatches CustomEvent('edgehold:analyse', { cancelable: true, detail: { name, bytes: ArrayBuffer } })
 *     when the skier opens a .skr file.
 *   - Listens to CustomEvent('edgehold:status', { detail: { state: 'loading'|'working'|'ready'|'error', message } })
 *     from webengine/engine.js.
 *   - Dispatches CustomEvent('edgehold:delete', { detail: { run_id: string|null, all: boolean } })
 *     when the skier deletes a run or clears all data.
 */

import { S } from './strings.js';
import { createExampleDay } from './example-day.js';
import { buildTurnPairs, pairIndexForTurn } from './trace.js';
import { buildExportZip } from './zip.js';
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

function fallbackCardForReport(report) {
  const received = Number(report?.received);
  if (Number.isFinite(received) && received < 1) {
    return {
      run_id: report.run_id || 'run',
      state: 'waiting',
      rule_id: 'waiting',
      headline: S.states.waiting.defaultHeadline,
      observation: S.states.waiting.defaultObservation,
      win: '',
      drill: '',
      focus_turn: 0,
      trace_mode: report.gyro && report.reference !== 'none' ? 'paired' : 'timing',
      footer: '',
    };
  }
  return {
    run_id: report?.run_id || 'run',
    state: 'steady',
    rule_id: 'steady',
    headline: S.states.steady.defaultHeadline,
    observation: S.states.steady.defaultObservation,
    win: '',
    drill: '',
    focus_turn: 0,
    trace_mode: report?.gyro && report?.reference !== 'none' ? 'paired' : 'timing',
    footer: '',
  };
}

function normalizePair(reportsInput, cardsInput) {
  const reports = Array.isArray(reportsInput) ? reportsInput.map((r) => ({ ...r })) : [];
  const rawCards = Array.isArray(cardsInput) ? cardsInput : [];
  const cardsById = new Map();
  for (const c of rawCards) {
    if (c && c.run_id) cardsById.set(c.run_id, { ...c });
  }
  const cards = reports.map((rep, i) => {
    const matched = (rep.run_id && cardsById.get(rep.run_id)) || (rawCards[i] ? { ...rawCards[i] } : null);
    return matched ? { ...fallbackCardForReport(rep), ...matched, run_id: rep.run_id || matched.run_id } : fallbackCardForReport(rep);
  });
  return { reports, cards };
}

const state = {
  view: 'review',
  reports: [],
  cards: [],
  rawFiles: [],
  isExample: false,
  activeIndex: 0,
  turnPairIndex: 0,
  bootFilter: 'both',
  largeText: readBoolPref(STORAGE_KEY_LARGE_TEXT),
  confirmDeleteAll: false,
  engineDetected: false,
  pendingOpen: false,
  newRunAvailable: false,
  fileStatus: { kind: 'info', message: '' },
  // Headline immutability lock: while a non-waiting card is shown on screen for a run_id,
  // its coaching headline must never mutate beneath the skier's eyes.
  shownLock: null, // { runId: string, card: ReviewCard } | null
};

const dom = {
  brand: document.getElementById('brand-name'),
  textSizeBtn: document.getElementById('btn-text-size'),
  exampleBanner: document.getElementById('example-banner'),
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

function render() {
  lockCurrentCardIfFinal();

  // Example data banner
  dom.exampleBanner.hidden = !(state.isExample && state.reports.length > 0);
  dom.exampleBanner.textContent = S.exampleBadge;

  // New run available banner (when background show() added a newer run while skier reads an earlier one)
  dom.newRunBanner.hidden = !state.newRunAvailable;
  dom.newRunText.textContent = S.newRunReady;
  dom.openNewRunBtn.textContent = S.openNewRun;

  // Tab states
  for (const [viewKey, btn] of Object.entries(dom.tabs)) {
    if (viewKey === state.view) btn.setAttribute('aria-current', 'page');
    else btn.removeAttribute('aria-current');
  }

  // Render active view
  dom.root.replaceChildren();
  let frag;
  if (state.view === 'review') frag = renderReviewView(state, actions);
  else if (state.view === 'turns') frag = renderTurnsView(state, actions);
  else if (state.view === 'day') frag = renderDayView(state, actions);
  else frag = renderFilesView(state, actions);
  dom.root.appendChild(frag);
}

/**
 * Public API: window.edgehold.show(reports, cards, opts)
 */
function show(reportsInput, cardsInput, opts = {}) {
  const { reports, cards } = normalizePair(reportsInput, cardsInput);
  const incomingIsExample = Boolean(opts.isExample);
  const prevActiveRep = state.reports[state.activeIndex];
  const prevActiveId = prevActiveRep?.run_id || null;
  const prevLock = state.shownLock;
  const wasWaiting = Boolean(prevActiveRep && !prevLock && state.cards[state.activeIndex]?.state === 'waiting');
  const prevLen = state.reports.length;
  const switchedSource = state.isExample !== incomingIsExample;

  state.reports = reports;
  state.cards = cards;
  state.isExample = incomingIsExample;
  state.confirmDeleteAll = false;

  if (!reports.length) {
    state.activeIndex = 0;
    state.shownLock = null;
    state.newRunAvailable = false;
    state.pendingOpen = false;
    render();
    return;
  }

  const sameRunNewIndex = prevActiveId ? reports.findIndex((r) => r.run_id === prevActiveId) : -1;

  if (Number.isInteger(opts.selectIndex) && opts.selectIndex >= 0 && opts.selectIndex < reports.length) {
    // Explicit selection (e.g., initial example day load)
    state.activeIndex = opts.selectIndex;
    state.shownLock = null;
    state.newRunAvailable = false;
  } else if (state.pendingOpen || switchedSource || prevLen === 0 || sameRunNewIndex < 0) {
    // New dataset, first load, or user just opened a file -> show newest run in Review
    state.activeIndex = reports.length - 1;
    state.shownLock = null;
    state.newRunAvailable = false;
    state.view = 'review';
  } else if (wasWaiting) {
    // Waiting card for the currently shown run MAY transition to its finished result
    state.activeIndex = sameRunNewIndex;
    state.shownLock = null;
    state.newRunAvailable = false;
  } else {
    // Skier is currently reading a completed run whose run_id is still present:
    // NEVER mutate its coaching headline while it stays on screen.
    state.activeIndex = sameRunNewIndex;
    state.shownLock = prevLock;
    if (reports.length > prevLen && sameRunNewIndex < reports.length - 1) {
      state.newRunAvailable = true;
    }
  }

  state.pendingOpen = false;
  syncFocusPairForCurrentRun();
  render();
}

function handleFileSelection(file) {
  if (!file) return;
  const lower = file.name.toLowerCase();

  if (lower.endsWith('.skr')) {
    file.arrayBuffer().then((bytes) => {
      state.rawFiles.push({ name: file.name, bytes: new Uint8Array(bytes.slice(0)) });
      state.pendingOpen = true;
      const ev = new CustomEvent('edgehold:analyse', {
        cancelable: true,
        detail: { name: file.name, bytes },
      });
      window.dispatchEvent(ev);

      if (ev.defaultPrevented || state.engineDetected) {
        state.fileStatus = { kind: 'info', message: S.files.engineWorking(file.name) };
      } else {
        state.pendingOpen = false;
        state.fileStatus = { kind: 'info', message: S.files.engineNoBackend(file.name) };
      }
      announce(state.fileStatus.message);
      render();
    }).catch((err) => {
      state.fileStatus = { kind: 'error', message: S.files.jsonError(err.message || String(err)) };
      render();
    });
    return;
  }

  if (lower.endsWith('.json')) {
    file.text().then((text) => {
      const parsed = JSON.parse(text);
      let reports = [];
      let cards = [];
      if (Array.isArray(parsed)) {
        reports = parsed;
      } else if (parsed && Array.isArray(parsed.reports)) {
        reports = parsed.reports;
        cards = Array.isArray(parsed.cards) ? parsed.cards : [];
      } else if (parsed && parsed.report) {
        reports = [parsed.report];
        cards = parsed.card ? [parsed.card] : [];
      } else if (parsed && parsed.run_id && (parsed.metrics || parsed.turns || parsed.traces)) {
        reports = [parsed];
      } else {
        throw new Error('Expected RunReport JSON or {reports, cards}.');
      }
      state.pendingOpen = true;
      state.fileStatus = { kind: 'info', message: S.files.jsonLoaded(reports.length) };
      show(reports, cards, { isExample: false });
      announce(state.fileStatus.message);
    }).catch((err) => {
      state.fileStatus = { kind: 'error', message: S.files.jsonError(err.message || String(err)) };
      render();
    });
    return;
  }

  state.fileStatus = { kind: 'error', message: S.files.unsupportedFile };
  render();
}

const actions = {
  getDisplayedCard,
  setView(view) {
    state.view = view;
    state.confirmDeleteAll = false;
    if (view === 'turns') syncFocusPairForCurrentRun();
    render();
  },
  selectRun(index, targetView = 'review') {
    if (index < 0 || index >= state.reports.length) return;
    if (index !== state.activeIndex) {
      state.activeIndex = index;
      state.shownLock = null;
      if (index === state.reports.length - 1) state.newRunAvailable = false;
      syncFocusPairForCurrentRun();
    }
    state.view = targetView;
    render();
  },
  prevRun() {
    if (state.activeIndex > 0) actions.selectRun(state.activeIndex - 1, state.view);
  },
  nextRun() {
    if (state.activeIndex < state.reports.length - 1) actions.selectRun(state.activeIndex + 1, state.view);
  },
  openTurnsForCurrentRun() {
    syncFocusPairForCurrentRun();
    state.view = 'turns';
    render();
  },
  prevTurnPair() {
    if (state.turnPairIndex > 0) {
      state.turnPairIndex -= 1;
      render();
    }
  },
  nextTurnPair() {
    const rep = state.reports[state.activeIndex];
    const pairs = buildTurnPairs(rep?.turns || []);
    if (state.turnPairIndex < pairs.length - 1) {
      state.turnPairIndex += 1;
      render();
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
  loadExampleDay() {
    const ex = createExampleDay();
    state.rawFiles = [];
    state.fileStatus = { kind: 'info', message: '' };
    state.view = 'review';
    show(ex.reports, ex.cards, { isExample: true, selectIndex: ex.defaultIndex });
    announce(S.exampleBadge);
  },
  exportZip() {
    if (!state.reports.length) {
      state.fileStatus = { kind: 'info', message: S.files.exportEmpty };
      render();
      return null;
    }
    const archive = buildExportZip({
      reports: state.reports,
      cards: state.cards,
      rawFiles: state.rawFiles,
      isExample: state.isExample,
    });
    const blob = new Blob([archive.bytes], { type: 'application/zip' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = archive.filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);

    state.fileStatus = { kind: 'info', message: S.files.exportDone(archive.filename, archive.fileCount) };
    announce(state.fileStatus.message);
    render();
    return archive;
  },
  deleteCurrentRun() {
    if (!state.reports.length) return;
    const removed = state.reports[state.activeIndex];
    state.reports.splice(state.activeIndex, 1);
    state.cards.splice(state.activeIndex, 1);
    state.shownLock = null;
    state.activeIndex = Math.max(0, Math.min(state.activeIndex, state.reports.length - 1));
    if (!state.reports.length) {
      state.isExample = false;
      state.rawFiles = [];
    }
    window.dispatchEvent(
      new CustomEvent('edgehold:delete', { detail: { run_id: removed.run_id || null, all: false } })
    );
    state.fileStatus = { kind: 'info', message: S.files.deletedOneStatus(removed.run_id || '') };
    announce(state.fileStatus.message);
    render();
  },
  askDeleteAll() {
    state.confirmDeleteAll = true;
    render();
  },
  cancelDeleteAll() {
    state.confirmDeleteAll = false;
    render();
  },
  confirmDeleteAll() {
    state.reports = [];
    state.cards = [];
    state.rawFiles = [];
    state.isExample = false;
    state.activeIndex = 0;
    state.turnPairIndex = 0;
    state.shownLock = null;
    state.newRunAvailable = false;
    state.confirmDeleteAll = false;
    window.dispatchEvent(
      new CustomEvent('edgehold:delete', { detail: { run_id: null, all: true } })
    );
    state.fileStatus = { kind: 'info', message: S.files.deletedAllStatus };
    announce(state.fileStatus.message);
    render();
  },
};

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

dom.openNewRunBtn.addEventListener('click', () => {
  actions.selectRun(state.reports.length - 1, 'review');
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
  const detail = ev.detail || {};
  const kind = detail.state === 'error' ? 'error' : 'info';
  if (detail.message) {
    state.fileStatus = { kind, message: String(detail.message) };
    announce(state.fileStatus.message);
    if (state.view === 'files') render();
  }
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
  loadExampleDay: actions.loadExampleDay,
  buildExportZip: () =>
    buildExportZip({
      reports: state.reports,
      cards: state.cards,
      rawFiles: state.rawFiles,
      isExample: state.isExample,
    }),
  getState: () => ({
    view: state.view,
    activeIndex: state.activeIndex,
    runCount: state.reports.length,
    isExample: state.isExample,
    largeText: state.largeText,
    shownLockRunId: state.shownLock?.runId || null,
  }),
};

// Boot directly into the clearly labelled Example Day so the page is immediately useful
actions.loadExampleDay();
