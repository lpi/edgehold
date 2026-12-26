/**
 * Pure DOM & SVG view renderers for Review, Turns, Day, and Files.
 * Uses textContent and explicit DOM nodes for user/report data (no unsafe HTML injection).
 */

import { S } from './strings.js';
import {
  buildBootSamples,
  buildTurnPairs,
  computeLagBrackets,
  describeTurnPairText,
  frameTurnPair,
  mergeGaps,
  pairTitle,
  pickLag,
  reduceTrace,
  tiltRange,
} from './trace.js';
import { buildRunMetrics } from './metrics.js';

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'className') node.className = v;
    else if (k === 'text') node.textContent = v;
    else if (k === 'disabled') node.disabled = Boolean(v);
    else if (k.startsWith('on') && typeof v === 'function') {
      node.addEventListener(k.slice(2).toLowerCase(), v);
    } else {
      node.setAttribute(k, String(v));
    }
  }
  for (const child of Array.isArray(children) ? children : [children]) {
    if (child === null || child === undefined || child === false) continue;
    node.appendChild(typeof child === 'string' ? document.createTextNode(child) : child);
  }
  return node;
}

const SVG_NS = 'http://www.w3.org/2000/svg';
function svgEl(tag, attrs = {}, children = []) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined) continue;
    if (k === 'text') node.textContent = v;
    else node.setAttribute(k, String(v));
  }
  for (const child of Array.isArray(children) ? children : [children]) {
    if (child === null || child === undefined || child === false) continue;
    node.appendChild(child);
  }
  return node;
}

const two = (n) => String(n).padStart(2, '0');

/** Date and time where the phone is, not in UTC. */
export function localTime(iso) {
  const d = new Date(iso || NaN);
  if (Number.isNaN(d.getTime())) return { day: '', heading: S.day.unknownDate, short: '', clock: '' };
  const weekday = S.day.weekdays[d.getDay()], month = S.day.months[d.getMonth()]; // written out here, because browsers put commas in different places
  return {
    day: `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`,
    heading: `${weekday} ${d.getDate()} ${month} ${d.getFullYear()}`,
    short: `${weekday.slice(0, 3)} ${d.getDate()} ${month.slice(0, 3)}`,
    clock: `${two(d.getHours())}:${two(d.getMinutes())}`,
  };
}

/** Where each run stands in its own day: "Run 2 of 5". Reports come sorted by time. */
export function placeRuns(reports) {
  const when = reports.map((r) => localTime(r.t0_utc)), total = {}, seen = {};
  for (const w of when) total[w.day] = (total[w.day] || 0) + 1;
  return when.map((w) => {
    seen[w.day] = (seen[w.day] || 0) + 1;
    return { ...w, run: S.review.runOf(seen[w.day], total[w.day]) };
  });
}

function stateMeta(state) {
  return S.states[state] || S.states.steady;
}

/**
 * 1. REVIEW VIEW: headline first, one observation, optional win, "See turns", previous & next run.
 */
export function renderReviewView(state, actions) {
  const root = document.createDocumentFragment();
  const total = state.reports.length;

  if (!total) {
    root.appendChild(
      el('section', { className: 'card', 'aria-label': S.tabs.review }, [
        el('h1', { className: 'headline', text: S.review.emptyTitle }),
        el('p', { className: 'observation', text: S.review.emptyBody }),
        el('div', { className: 'btn-stack' }, [
          el('button', {
            id: 'btn-empty-open',
            className: 'btn btn-primary',
            type: 'button',
            text: S.review.openFileCta,
            onClick: actions.triggerFilePicker,
          }),
          el('button', {
            id: 'btn-empty-example',
            className: 'btn',
            type: 'button',
            text: S.review.loadExampleCta,
            onClick: () => actions.loadExampleDay(),
          }),
        ]),
      ])
    );
    return root;
  }

  const idx = state.activeIndex;
  const report = state.reports[idx];
  const card = actions.getDisplayedCard(idx);
  const meta = stateMeta(card.state);
  const place = placeRuns(state.reports)[idx];
  const runLabel = [place.short, place.run, place.clock].filter(Boolean).join(' · ');

  const cardChildren = [
    el('div', { className: 'meta-row' }, [
      el('span', { id: 'review-run-meta', text: runLabel }),
      el('span', {
        id: 'review-state-badge',
        className: `badge badge-${card.state}`,
        text: meta.badge,
      }),
    ]),
    // Headline FIRST
    el('h1', {
      id: 'review-headline',
      className: 'headline',
      text: card.headline || meta.defaultHeadline,
    }),
  ];

  // One observation right below headline
  const obsText = card.observation || meta.defaultObservation;
  if (obsText) {
    cardChildren.push(
      el('p', {
        id: 'review-observation',
        className: 'observation',
        text: obsText,
      })
    );
  }

  // No percentage: report.received describes the part that is here, and nobody knows how much is still to come
  if (card.state === 'waiting') cardChildren.push(el('p', { className: 'subtext', text: S.review.waitingHint }));

  // Optional win (shown only when present, never for context)
  if (card.win) {
    cardChildren.push(
      el('p', {
        id: 'review-win',
        className: 'win-box',
        text: `${S.review.winPrefix}${card.win}`,
      })
    );
  }

  // Optional short drill
  if (card.drill) {
    cardChildren.push(
      el('p', { id: 'review-drill', className: 'drill-box' }, [
        el('span', { className: 'drill-label', text: S.review.drillLabel }),
        card.drill,
      ])
    );
  }

  // Footer: what the card says about its own basis, or else what zero means. Half a run has neither
  const basis = !report.gyro ? S.review.noGyroNote : report.reference === 'flat' ? S.review.flatRefNote : report.reference === 'boot' ? S.review.bootRefNote : S.review.noneRefNote;
  if (card.state !== 'waiting') cardChildren.push(el('p', { id: 'review-footer', className: 'footer-note', text: card.footer || basis }));

  root.appendChild(
    el('section', {
      className: 'card card-surface',
      'data-state': card.state,
      'aria-labelledby': 'review-headline',
    }, cardChildren)
  );

  // Primary CTA: See turns
  const hasTurnsOrTraces = (report.turns && report.turns.length > 0) || (report.traces && report.traces.length > 0);
  root.appendChild(
    el('button', {
      id: 'btn-see-turns',
      className: 'btn btn-primary',
      type: 'button',
      text: S.review.seeTurns,
      disabled: !hasTurnsOrTraces,
      onClick: actions.openTurnsForCurrentRun,
    })
  );

  // Previous / Next run navigation
  root.appendChild(
    el('div', { className: 'btn-row', role: 'group', 'aria-label': 'Switch run' }, [
      el('button', {
        id: 'btn-prev-run',
        className: 'btn',
        type: 'button',
        text: S.review.prevRun,
        disabled: idx <= 0,
        onClick: actions.prevRun,
      }),
      el('button', {
        id: 'btn-next-run',
        className: 'btn',
        type: 'button',
        text: S.review.nextRun,
        disabled: idx >= total - 1,
        onClick: actions.nextRun,
      }),
    ])
  );

  return root;
}

/**
 * Render the SVG paired boot-tilt trace (or timing-only strip when angles are withheld).
 */
function buildTraceSvg({
  report,
  turns,
  pairIndices,
  windowFrame,
  rightReduced,
  leftReduced,
  visibleGaps,
  lag,
  range,
  bootFilter,
  anglesWithheld,
  ariaLabel,
}) {
  const W = 340;
  const padL = 42;
  const padR = 12;
  const pw = W - padL - padR;
  const xOf = (t) => padL + ((t - windowFrame.startSec) / windowFrame.spanSec) * pw;

  if (anglesWithheld) {
    const H = 128;
    const tPadL = 14;
    const tPadR = 14;
    const tPw = W - tPadL - tPadR;
    const txOf = (t) => tPadL + ((t - windowFrame.startSec) / windowFrame.spanSec) * tPw;
    const svg = svgEl('svg', {
      class: 'trace-svg',
      viewBox: `0 0 ${W} ${H}`,
      role: 'img',
      'aria-label': ariaLabel,
    });
    svg.appendChild(
      svgEl('rect', {
        x: tPadL,
        y: 12,
        width: tPw,
        height: 84,
        rx: 8,
        fill: '#F1F5F9',
        stroke: '#0B0F14',
        'stroke-width': 2,
      })
    );
    svg.appendChild(
      svgEl('line', {
        x1: tPadL,
        y1: 54,
        x2: W - tPadR,
        y2: 54,
        stroke: '#94A3B8',
        'stroke-width': 1,
        'stroke-dasharray': '4 4',
      })
    );

    for (const idx of pairIndices) {
      const turn = turns[idx];
      if (!turn) continue;
      const x0 = Math.max(tPadL + 4, txOf(turn.t0));
      const x1 = Math.min(W - tPadR - 4, txOf(turn.t1));
      const w = Math.max(12, x1 - x0);
      const isRight = turn.dir === 'right';
      svg.appendChild(
        svgEl('rect', {
          class: 'timing-block',
          x: x0.toFixed(1),
          y: isRight ? 20 : 62,
          width: w.toFixed(1),
          height: 26,
          rx: 5,
          fill: isRight ? '#0B0F14' : '#003380',
        })
      );
      svg.appendChild(
        svgEl('text', {
          x: (x0 + w / 2).toFixed(1),
          y: isRight ? 37 : 79,
          'text-anchor': 'middle',
          'font-size': 11,
          'font-weight': 800,
          fill: '#FFFFFF',
          text: `${isRight ? S.turns.turnRight : S.turns.turnLeft} ${(turn.t1 - turn.t0).toFixed(1)}s`,
        })
      );
    }

    svg.appendChild(
      svgEl('text', {
        x: tPadL,
        y: 114,
        'font-size': 11,
        'font-weight': 700,
        fill: '#1E293B',
        text: `${windowFrame.startSec.toFixed(1)} s`,
      })
    );
    svg.appendChild(
      svgEl('text', {
        x: W - tPadR,
        y: 114,
        'text-anchor': 'end',
        'font-size': 11,
        'font-weight': 700,
        fill: '#1E293B',
        text: `${windowFrame.endSec.toFixed(1)} s`,
      })
    );
    return svg;
  }

  const H = 224;
  const padT = 26;
  const padB = 34;
  const ph = H - padT - padB;
  const yOf = (deg) => padT + ((range - deg) / (2 * range)) * ph;

  const svg = svgEl('svg', {
    class: 'trace-svg',
    viewBox: `0 0 ${W} ${H}`,
    role: 'img',
    'aria-label': ariaLabel,
  });

  // Top & bottom direction words on the shared axis (SPEC section 3: + right, - left)
  svg.appendChild(
    svgEl('text', {
      class: 'axis-word-right',
      x: padL,
      y: 15,
      'font-size': 11,
      'font-weight': 800,
      fill: '#0B0F14',
      text: S.turns.axisRight,
    })
  );
  svg.appendChild(
    svgEl('text', {
      class: 'axis-word-left',
      x: padL,
      y: H - 16,
      'font-size': 11,
      'font-weight': 800,
      fill: '#0B0F14',
      text: S.turns.axisLeft,
    })
  );

  for (const deg of [90, 45, 0, -45, -90].filter((d) => Math.abs(d) < range)) {
    const y = yOf(deg);
    svg.appendChild(
      svgEl('line', {
        x1: padL,
        y1: y.toFixed(1),
        x2: W - padR,
        y2: y.toFixed(1),
        stroke: deg === 0 ? '#0B0F14' : '#94A3B8',
        'stroke-width': deg === 0 ? 2 : 1,
      })
    );
    const label = deg > 0 ? `+${deg}°` : deg < 0 ? `−${Math.abs(deg)}°` : report.reference === 'flat' ? S.turns.axisZero : S.turns.axisMiddle;
    svg.appendChild(
      svgEl('text', {
        x: padL - 6,
        y: (y + 4).toFixed(1),
        'text-anchor': 'end',
        'font-size': 11,
        'font-weight': 800,
        fill: '#0B0F14',
        text: label,
      })
    );
  }

  // Turn switch boundary vertical markers
  const seenSwitches = new Set();
  for (const idx of pairIndices) {
    const turn = turns[idx];
    if (!turn) continue;
    for (const edgeT of [turn.t0, turn.t1]) {
      const key = edgeT.toFixed(2);
      if (seenSwitches.has(key)) continue;
      seenSwitches.add(key);
      if (edgeT >= windowFrame.startSec && edgeT <= windowFrame.endSec) {
        const x = xOf(edgeT);
        svg.appendChild(
          svgEl('line', {
            x1: x.toFixed(1),
            y1: padT,
            x2: x.toFixed(1),
            y2: H - padB,
            stroke: '#475569',
            'stroke-width': 1.25,
            'stroke-dasharray': '4 4',
          })
        );
      }
    }
  }

  // Gap markers (drawn as clear blank bands, NEVER connected)
  for (const [g0, g1] of visibleGaps) {
    const x0 = xOf(g0);
    const x1 = xOf(g1);
    const width = Math.max(8, x1 - x0);
    svg.appendChild(
      svgEl('rect', {
        class: 'gap-marker',
        'data-g0': g0.toFixed(3),
        'data-g1': g1.toFixed(3),
        x: x0.toFixed(1),
        y: padT,
        width: width.toFixed(1),
        height: ph,
        fill: '#E2E8F0',
        stroke: '#0B0F14',
        'stroke-width': 1.5,
        'stroke-dasharray': '4 3',
      })
    );
    svg.appendChild(
      svgEl('text', {
        x: (x0 + width / 2).toFixed(1),
        y: padT + 15,
        'text-anchor': 'middle',
        'font-size': 10,
        'font-weight': 900,
        fill: '#0B0F14',
        text: S.turns.gapTag,
      })
    );
  }

  const toPathD = (pts) =>
    pts.map((p, idx) => `${idx === 0 ? 'M' : 'L'}${xOf(p.t).toFixed(1)},${yOf(p.deg).toFixed(1)}`).join(' ');

  // Draw right boot (SOLID dark ink) — one <path> per gap-free segment
  if (bootFilter === 'both' || bootFilter === 'right') {
    for (const seg of rightReduced.paths) {
      if (seg.length === 1) {
        svg.appendChild(
          svgEl('circle', {
            class: 'trace-point right-boot',
            cx: xOf(seg[0].t).toFixed(1),
            cy: yOf(seg[0].deg).toFixed(1),
            r: 2.5,
            fill: '#0B0F14',
          })
        );
      } else {
        svg.appendChild(
          svgEl('path', {
            class: 'trace-path right-boot',
            'data-side': 'right',
            'data-t0': seg[0].t.toFixed(3),
            'data-t1': seg[seg.length - 1].t.toFixed(3),
            d: toPathD(seg),
            fill: 'none',
            stroke: '#0B0F14',
            'stroke-width': 3.2,
            'stroke-linecap': 'round',
            'stroke-linejoin': 'round',
          })
        );
      }
    }
  }

  // Draw left boot (DASHED deep blue) — one <path> per gap-free segment
  if (bootFilter === 'both' || bootFilter === 'left') {
    for (const seg of leftReduced.paths) {
      if (seg.length === 1) {
        svg.appendChild(
          svgEl('circle', {
            class: 'trace-point left-boot',
            cx: xOf(seg[0].t).toFixed(1),
            cy: yOf(seg[0].deg).toFixed(1),
            r: 2.5,
            fill: '#003380',
          })
        );
      } else {
        svg.appendChild(
          svgEl('path', {
            class: 'trace-path left-boot',
            'data-side': 'left',
            'data-t0': seg[0].t.toFixed(3),
            'data-t1': seg[seg.length - 1].t.toFixed(3),
            d: toPathD(seg),
            fill: 'none',
            stroke: '#003380',
            'stroke-width': 2.8,
            'stroke-dasharray': '8 5',
            'stroke-linecap': 'round',
            'stroke-linejoin': 'round',
          })
        );
      }
    }
  }

  // Boot-to-boot lag bracket drawn AFTER trace paths so the white-backed pill stays crisp and unobstructed.
  if (bootFilter === 'both' && lag) {
    for (const br of [lag]) {
      const x0 = xOf(br.startSec);
      const x1 = xOf(br.endSec);
      const cx = Math.min(W - padR - 30, Math.max(padL + 30, (x0 + x1) / 2));
      const placeBelow = br.dir === 'L->R';
      const yTick = placeBelow ? yOf(0) + 18 : yOf(0) - 18;
      const pillY = placeBelow ? yTick + 6 : yTick - 22;
      const label = `${br.lagMs} ms`;
      const pillW = 54;
      const g = svgEl('g', { class: 'lag-bracket', 'data-lag-ms': br.lagMs });
      g.appendChild(svgEl('line', { x1: x0.toFixed(1), y1: yOf(0).toFixed(1), x2: x0.toFixed(1), y2: yTick.toFixed(1), stroke: '#881313', 'stroke-width': 2 }));
      g.appendChild(svgEl('line', { x1: x1.toFixed(1), y1: yOf(0).toFixed(1), x2: x1.toFixed(1), y2: yTick.toFixed(1), stroke: '#881313', 'stroke-width': 2 }));
      g.appendChild(svgEl('line', { x1: x0.toFixed(1), y1: yTick.toFixed(1), x2: x1.toFixed(1), y2: yTick.toFixed(1), stroke: '#881313', 'stroke-width': 2.5 }));
      g.appendChild(
        svgEl('rect', {
          x: (cx - pillW / 2).toFixed(1),
          y: pillY.toFixed(1),
          width: pillW,
          height: 18,
          rx: 4,
          fill: '#FFFFFF',
          stroke: '#881313',
          'stroke-width': 1.5,
        })
      );
      g.appendChild(
        svgEl('text', {
          x: cx.toFixed(1),
          y: (pillY + 13).toFixed(1),
          'text-anchor': 'middle',
          'font-size': 11,
          'font-weight': 800,
          fill: '#881313',
          text: label,
        })
      );
      svg.appendChild(g);
    }
  }

  // X-axis window timestamps
  svg.appendChild(
    svgEl('text', {
      x: padL,
      y: H - 2,
      'font-size': 10,
      'font-weight': 700,
      fill: '#1E293B',
      text: `${windowFrame.startSec.toFixed(1)} s`,
    })
  );
  svg.appendChild(
    svgEl('text', {
      x: W - padR,
      y: H - 2,
      'text-anchor': 'end',
      'font-size': 10,
      'font-weight': 700,
      fill: '#1E293B',
      text: `${windowFrame.endSec.toFixed(1)} s`,
    })
  );

  return svg;
}

/**
 * 2. TURNS VIEW: one left-right pair at a time, both boots on one axis, solid vs dashed,
 * gaps drawn as gaps, "Boot tilt" label, previous & next buttons, and text version.
 */
export function renderTurnsView(state, actions) {
  const root = document.createDocumentFragment();
  if (!state.reports.length) {
    root.appendChild(
      el('section', { className: 'card' }, [
        el('h1', { className: 'section-title', text: S.turns.heading }),
        el('p', { className: 'subtext', text: S.turns.noTurns }),
      ])
    );
    return root;
  }

  const report = state.reports[state.activeIndex];
  const card = actions.getDisplayedCard(state.activeIndex);
  const turns = report.turns || [];
  const pairs = buildTurnPairs(turns);
  const safePairIdx = Math.max(0, Math.min(pairs.length - 1, state.turnPairIndex));
  const pairIndices = pairs[safePairIdx] || [];
  const windowFrame = frameTurnPair(turns, pairIndices, { durationSec: report.duration_s });

  const rightTrace = (report.traces || []).find((t) => t.side === 'right');
  const leftTrace = (report.traces || []).find((t) => t.side === 'left');
  const rightBuilt = buildBootSamples(rightTrace, report.gaps);
  const leftBuilt = buildBootSamples(leftTrace, report.gaps);

  const hasAngleData = rightBuilt.samples.some((s) => s.deg !== null) || leftBuilt.samples.some((s) => s.deg !== null);
  const anglesWithheld =
    !report.gyro ||
    report.reference === 'none' ||
    card.trace_mode === 'timing' ||
    card.trace_mode === 'none' ||
    !hasAngleData;

  const plotPx = 286;
  const rightReduced = anglesWithheld
    ? { paths: [], gaps: [] }
    : reduceTrace(rightBuilt.samples, windowFrame.startSec, windowFrame.endSec, plotPx, rightBuilt.gapLimitSec);
  const leftReduced = anglesWithheld
    ? { paths: [], gaps: [] }
    : reduceTrace(leftBuilt.samples, windowFrame.startSec, windowFrame.endSec, plotPx, leftBuilt.gapLimitSec);

  const bootFilter = state.bootFilter || 'both';
  const activeGapLists = [];
  if (!anglesWithheld) {
    if (bootFilter === 'both' || bootFilter === 'right') activeGapLists.push(rightReduced.gaps);
    if (bootFilter === 'both' || bootFilter === 'left') activeGapLists.push(leftReduced.gaps);
  }
  // Ignore trivial edge margins when the trace simply starts/ends near window bounds unless inside an explicit gap
  const interiorGaps = mergeGaps(activeGapLists, windowFrame.startSec, windowFrame.endSec).filter(([g0, g1]) => {
    const touchesStart = g0 <= windowFrame.startSec + 0.05;
    const touchesEnd = g1 >= windowFrame.endSec - 0.05;
    const isExplicit = (report.gaps || []).some(([eg0, eg1]) => g1 >= eg0 && g0 <= eg1);
    return isExplicit || (!touchesStart && !touchesEnd) || (g1 - g0) > 0.35;
  });

  // Marked only when the analysis trusts the two clocks and the two boots enough to give a lag for the run
  const lag = anglesWithheld || !report.metrics?.boot_lag_s?.valid
    ? null
    : pickLag(
        computeLagBrackets(leftBuilt.samples, rightBuilt.samples, windowFrame.startSec, windowFrame.endSec, Math.max(leftBuilt.gapLimitSec, rightBuilt.gapLimitSec)),
        windowFrame,
        turns
      );
  const count = report.metrics?.turn_count;

  const refSub = anglesWithheld
    ? S.turns.refSubtitle.none
    : S.turns.refSubtitle[report.reference] || S.turns.refSubtitle.boot;

  const textSummary = describeTurnPairText({
    turns,
    pairIndices,
    rightSamples: rightBuilt.samples,
    leftSamples: leftBuilt.samples,
    windowFrame,
    gaps: interiorGaps,
    lag,
    anglesWithheld,
  });

  const headerCard = [
    el('div', { className: 'meta-row' }, [
      el('h1', {
        id: 'turns-heading',
        className: 'section-title',
        text: anglesWithheld ? S.turns.headingTimingOnly : S.turns.heading,
      }),
      el('span', { className: 'badge', text: placeRuns(state.reports)[state.activeIndex].run }),
    ]),
    el('p', { id: 'turns-ref-sub', className: 'subtext', text: refSub }),
    el('p', { id: 'turns-pair-label', className: 'subtext', text: pairTitle(turns, pairIndices, count?.valid ? count.value : null) }),
  ];

  // Solid vs Dashed legend when angles are shown
  if (!anglesWithheld) {
    const legendItems = [];
    if (bootFilter === 'both' || bootFilter === 'right') {
      legendItems.push(
        el('span', { className: 'legend-item' }, [
          el('span', { className: 'legend-line legend-line-right', 'aria-hidden': 'true' }),
          S.turns.legendRight,
        ])
      );
    }
    if (bootFilter === 'both' || bootFilter === 'left') {
      legendItems.push(
        el('span', { className: 'legend-item' }, [
          el('span', { className: 'legend-line legend-line-left', 'aria-hidden': 'true' }),
          S.turns.legendLeft,
        ])
      );
    }
    headerCard.push(el('div', { className: 'legend-row', id: 'turns-legend' }, legendItems));
  }

  // SVG plot frame
  headerCard.push(
    el('div', { className: 'svg-frame', id: 'trace-svg-host' }, [
      buildTraceSvg({
        report,
        turns,
        pairIndices,
        windowFrame,
        rightReduced,
        leftReduced,
        visibleGaps: interiorGaps,
        lag,
        range: tiltRange(rightBuilt.samples, leftBuilt.samples),
        bootFilter,
        anglesWithheld,
        ariaLabel: `${anglesWithheld ? S.turns.headingTimingOnly : S.turns.heading}. ${textSummary}`,
      }),
    ])
  );

  if (!anglesWithheld && interiorGaps.length) {
    headerCard.push(el('p', { className: 'subtext', text: S.turns.gapNote }));
  }

  // Optional boot filter buttons when both traces exist and angles are shown
  if (!anglesWithheld && rightTrace && leftTrace && card.trace_mode === 'single') {
    headerCard.push(
      el('div', { className: 'btn-row-3', role: 'group', 'aria-label': 'Which boot to show' }, [
        el('button', {
          className: 'btn btn-compact',
          type: 'button',
          'aria-pressed': String(bootFilter === 'both'),
          text: S.turns.modeBoth,
          onClick: () => actions.setBootFilter('both'),
        }),
        el('button', {
          className: 'btn btn-compact',
          type: 'button',
          'aria-pressed': String(bootFilter === 'right'),
          text: S.turns.modeRight,
          onClick: () => actions.setBootFilter('right'),
        }),
        el('button', {
          className: 'btn btn-compact',
          type: 'button',
          'aria-pressed': String(bootFilter === 'left'),
          text: S.turns.modeLeft,
          onClick: () => actions.setBootFilter('left'),
        }),
      ])
    );
  }

  // Plain-English text version directly beneath the chart
  headerCard.push(
    el('section', { className: 'text-version', 'aria-labelledby': 'text-version-heading' }, [
      el('h3', { id: 'text-version-heading', text: S.turns.textVersionHeading }),
      el('p', { id: 'turns-text-version', text: textSummary }),
    ])
  );

  root.appendChild(el('section', { className: 'card', 'aria-labelledby': 'turns-heading' }, headerCard));

  // Previous / Next turn pair buttons (>= 56 px)
  root.appendChild(
    el('div', { className: 'btn-row', role: 'group', 'aria-label': 'Step turns' }, [
      el('button', {
        id: 'btn-prev-pair',
        className: 'btn',
        type: 'button',
        text: S.turns.prevPair,
        disabled: safePairIdx <= 0,
        onClick: actions.prevTurnPair,
      }),
      el('button', {
        id: 'btn-next-pair',
        className: 'btn',
        type: 'button',
        text: S.turns.nextPair,
        disabled: safePairIdx >= pairs.length - 1,
        onClick: actions.nextTurnPair,
      }),
    ])
  );

  root.appendChild(
    el('button', {
      id: 'btn-back-review',
      className: 'btn',
      type: 'button',
      text: S.turns.backToReview,
      onClick: () => actions.setView('review', { focus: 'heading' }),
    })
  );

  return root;
}

/**
 * 3. DAY VIEW: list of runs with the few shown metrics against the skier's own earlier runs,
 * plus an honest list of what is NOT measured.
 */
export function renderDayView(state, actions) {
  const root = document.createDocumentFragment();

  root.appendChild(
    el('section', { className: 'card card-surface', 'aria-labelledby': 'day-heading' }, [
      el('h1', { id: 'day-heading', className: 'section-title', text: S.day.heading }),
      el('p', { className: 'subtext', text: S.day.subtitle }),
    ])
  );

  if (!state.reports.length) {
    root.appendChild(
      el('section', { className: 'card' }, [
        el('p', { className: 'subtext', text: S.day.noRuns }),
      ])
    );
  } else {
    // Newest first, for a quick look on the lift; one heading per day
    const places = placeRuns(state.reports);
    let list;
    for (let i = state.reports.length - 1; i >= 0; i--) {
      if (!list || places[i].day !== places[i + 1].day) {
        list = el('ol', { className: 'run-list', 'aria-label': `${S.day.runsHeading}, ${places[i].heading}` });
        root.appendChild(el('h2', { className: 'day-heading', text: places[i].heading }));
        root.appendChild(list);
      }
      list.appendChild(dayRun(state, actions, i, places[i]));
    }
  }

  // Honest list of what is NOT measured (SPEC section 8 & report.py NOT_MEASURED)
  root.appendChild(
    el('section', { className: 'card', id: 'not-measured-section', 'aria-labelledby': 'not-measured-heading' }, [
      el('h2', { id: 'not-measured-heading', className: 'section-title', text: S.day.notMeasuredHeading }),
      el('p', { className: 'subtext', text: S.day.notMeasuredIntro }),
      el(
        'ul',
        { className: 'not-measured-list' },
        S.day.notMeasuredItems.map((item) => el('li', { text: item }))
      ),
    ])
  );

  return root;
}

function dayRun(state, actions, i, place) {
  const report = state.reports[i], card = actions.getDisplayedCard(i), meta = stateMeta(card.state);
  const rows = card.state === 'waiting' ? [] : buildRunMetrics(report, state.reports.slice(0, i));
  const groups = ['context', 'technique'].map((kind) => [kind, rows.filter((m) => m.kind === kind)]).filter(([, list]) => list.length);
  return el('li', { className: `run-item${i === state.activeIndex ? ' is-active' : ''}`, 'data-run-id': report.run_id }, [
    el('div', { className: 'meta-row' }, [
      el('strong', { text: [place.run, place.clock].filter(Boolean).join(' · ') }),
      el('span', { className: `badge badge-${card.state}`, text: meta.badge }),
    ]),
    el('p', { className: 'run-headline', text: card.headline || meta.defaultHeadline }),
    !rows.length && card.state === 'waiting' && el('p', { className: 'subtext', text: S.day.waitingNote }),
    ...groups.flatMap(([kind, list]) => [
      el('h3', { className: 'metric-group', text: S.day.metricKindLabels[kind] }),
      el('ul', { className: 'metric-list', 'data-kind': kind }, list.map((m) =>
        el('li', { className: 'metric-row', 'data-metric': m.key }, [
          el('div', { className: 'metric-top' }, [
            el('span', { className: 'metric-name', text: m.label }),
            el('span', { className: m.valid ? 'metric-val' : 'metric-val-withheld', text: m.displayValue }),
          ]),
          el('span', { className: m.meaningful ? 'metric-cmp metric-cmp-change' : 'metric-cmp', text: m.comparison }),
        ])
      )),
    ]),
    el('button', { className: 'btn', type: 'button', text: `${S.day.tapToReview}: ${place.run}`, onClick: () => actions.selectRun(i, 'review') }),
  ]);
}

/**
 * 4. FILES VIEW: open a .skr or example day, export everything as a zip, delete.
 */
export function renderFilesView(state, actions) {
  const root = document.createDocumentFragment();

  root.appendChild(
    el('section', { className: 'card card-surface', 'aria-labelledby': 'files-heading' }, [
      el('h1', { id: 'files-heading', className: 'section-title', text: S.files.heading }),
      el('p', { className: 'subtext', text: S.files.intro }),
    ])
  );

  // Open .skr / .json or Example Day
  root.appendChild(
    el('section', { className: 'card', 'aria-labelledby': 'files-open-h' }, [
      el('h2', { id: 'files-open-h', className: 'section-title', text: S.files.openHeading }),
      el('button', {
        id: 'btn-open-file',
        className: 'btn btn-primary',
        type: 'button',
        text: S.files.openBtn,
        onClick: actions.triggerFilePicker,
      }),
      el('p', { className: 'subtext', text: S.files.openHint }),
      el('button', {
        id: 'btn-load-example',
        className: 'btn',
        type: 'button',
        text: S.files.exampleBtn,
        onClick: () => actions.loadExampleDay(),
      }),
      el('p', { className: 'subtext', text: S.files.exampleHint }),
    ])
  );

  // Export everything as a zip
  root.appendChild(
    el('section', { className: 'card', 'aria-labelledby': 'files-export-h' }, [
      el('h2', { id: 'files-export-h', className: 'section-title', text: S.files.exportHeading }),
      el('button', {
        id: 'btn-export-zip',
        className: 'btn',
        type: 'button',
        text: S.files.exportBtn,
        disabled: !state.reports.length,
        onClick: actions.exportZip,
      }),
      el('p', { className: 'subtext', text: S.files.exportHint }),
    ])
  );

  root.appendChild(el('section', { className: 'card', 'aria-labelledby': 'files-delete-h' }, deleteSection(state, actions)));
  return root;
}

function deleteSection(state, actions) {
  const button = (id, text, onClick, more = {}) => el('button', { id, className: 'btn btn-danger', type: 'button', text, onClick, ...more });
  const heading = el('h2', { id: 'files-delete-h', className: 'section-title', text: S.files.deleteHeading });

  if (state.isExample) {
    return [heading, button('btn-delete-all', S.files.clearExampleBtn, actions.clearExample), el('p', { className: 'subtext', text: S.files.clearExampleHint })];
  }
  if (state.confirm) {
    return [
      heading,
      el('div', { className: 'confirm-box', id: 'delete-confirm-box', role: 'alertdialog', 'aria-labelledby': 'delete-question' }, [
        el('p', { id: 'delete-question', text: state.confirm.question }),
        el('div', { className: 'btn-row' }, [
          button('btn-confirm-delete', state.confirm.yes, actions.confirmDelete, { className: 'btn btn-danger-solid' }),
          button('btn-cancel-delete', S.files.deleteCancel, actions.cancelDelete, { className: 'btn' }),
        ]),
      ]),
    ];
  }
  const kept = state.kind === 'own' && state.stored;
  return [
    heading,
    button('btn-delete-current', kept ? S.files.deleteCurrentBtn : S.files.removeCurrentBtn, () => actions.askDelete('one'), { disabled: !state.reports.length }),
    button('btn-delete-all', kept ? S.files.deleteAllBtn : S.files.removeAllBtn, () => actions.askDelete('all'), { disabled: !state.reports.length && !state.recordingCount }),
  ];
}
