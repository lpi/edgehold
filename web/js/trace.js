/**
 * Gap-honest, peak-preserving boot-tilt trace utilities.
 *
 * Sign convention (SPEC.md section 3 & report.py):
 *   Positive deg = tipped right (Right turn, right edge in snow).
 *   Negative deg = tipped left  (Left turn, left edge in snow).
 * Times are seconds (host clock), matching RunReport.traces and RunReport.turns.
 */

import { S } from './strings.js';

/**
 * Infer a sensible gap threshold in seconds from a trace's timestamps.
 * SPEC section 5: a step more than 3 periods from the expected one is a gap.
 */
export function inferGapLimitSec(times) {
  if (!Array.isArray(times) || times.length < 2) return 0.35;
  const diffs = [];
  for (let i = 1; i < times.length; i++) {
    const dt = times[i] - times[i - 1];
    if (Number.isFinite(dt) && dt > 0) diffs.push(dt);
  }
  if (!diffs.length) return 0.35;
  diffs.sort((a, b) => a - b);
  const medianDt = diffs[Math.floor(diffs.length / 2)];
  return Math.max(medianDt * 3.05, 0.015);
}

/**
 * Convert a RunReport Trace ({side, t, deg}) + RunReport.gaps ([t0, t1, side])
 * into ordered samples [{t, deg, breakBefore}] where gaps are NEVER bridged.
 */
export function buildBootSamples(trace, reportGaps = []) {
  if (!trace || !Array.isArray(trace.t) || !Array.isArray(trace.deg)) {
    return { samples: [], gapLimitSec: 0.35, explicitGaps: [] };
  }
  const side = trace.side;
  const sideGaps = (Array.isArray(reportGaps) ? reportGaps : [])
    .filter((g) => Array.isArray(g) && g.length >= 2 && (!g[2] || g[2] === side))
    .map(([g0, g1]) => [Number(g0), Number(g1)])
    .filter(([g0, g1]) => Number.isFinite(g0) && Number.isFinite(g1) && g1 > g0)
    .sort((a, b) => a[0] - b[0]);

  const gapLimitSec = inferGapLimitSec(trace.t);
  const len = Math.min(trace.t.length, trace.deg.length);
  const samples = [];
  let prevValidT = null;

  for (let i = 0; i < len; i++) {
    const t = Number(trace.t[i]);
    if (!Number.isFinite(t)) continue;
    const raw = trace.deg[i];
    const inExplicitGap = sideGaps.some(([g0, g1]) => t >= g0 && t <= g1);
    const deg = raw === null || raw === undefined || inExplicitGap ? null : Number(raw);

    let breakBefore = false;
    if (prevValidT !== null && deg !== null) {
      // Did an explicit gap lie strictly between prevValidT and t?
      if (sideGaps.some(([g0, g1]) => g0 >= prevValidT && g1 <= t)) {
        breakBefore = true;
      } else if (t - prevValidT > gapLimitSec) {
        breakBefore = true;
      }
    }

    samples.push({
      t,
      deg: Number.isFinite(deg) ? deg : null,
      breakBefore,
    });
    if (Number.isFinite(deg)) {
      prevValidT = t;
    } else {
      prevValidT = null;
    }
  }

  return { samples, gapLimitSec, explicitGaps: sideGaps };
}

/**
 * Split paths at explicit nulls, breakBefore flags, or timestamp jumps > gapLimitSec
 * BEFORE pixel-column min/max/first/last decimation.
 *
 * Guarantees:
 *   1. Zero lines ever drawn across a gap.
 *   2. Zero single-sample extrema (peaks/valleys) ever dropped.
 *   3. Strictly increasing timestamps within every output path segment.
 */
export function reduceTrace(samples, startSec, endSec, widthPx, gapLimitSec) {
  if (!(startSec < endSec && Number.isInteger(widthPx) && widthPx > 0 && gapLimitSec > 0)) {
    throw new RangeError('Check time range, plot width, and gap limit');
  }

  const paths = [];
  const gaps = [];
  let previousT = -Infinity;
  let lastValid = null;
  let path = null;
  let bucket = null;
  let column = -1;

  function flush() {
    if (!bucket || !path) return;
    const { first, low, high, final } = bucket;
    const unique = [...new Set([first, low, high, final])].sort((a, b) => a.t - b.t);
    for (const pt of unique) {
      if (!path.length || pt.t > path[path.length - 1].t) {
        path.push(pt);
      }
    }
    bucket = null;
  }

  for (const sample of samples) {
    const { t, deg } = sample;
    if (!Number.isFinite(t) || t < previousT) {
      throw new RangeError('Unordered timestamps in trace');
    }
    if (t === previousT) continue;
    previousT = t;

    if (t < startSec || t > endSec) continue;

    const valid = deg !== null && deg !== undefined && Number.isFinite(deg);
    const jumped = lastValid !== null && t - lastValid.t > gapLimitSec;
    if (!valid || sample.breakBefore || jumped) {
      flush();
      path = null;
      if (!valid) continue;
    }

    if (!path) {
      if (lastValid) {
        gaps.push([lastValid.t, t]);
      } else if (t - startSec > gapLimitSec) {
        gaps.push([startSec, t]);
      }
      path = [];
      paths.push(path);
      column = -1;
    }

    const x = Math.min(widthPx - 1, Math.max(0, Math.floor(((t - startSec) * widthPx) / (endSec - startSec))));
    if (x !== column) {
      flush();
      column = x;
    }

    if (!bucket) {
      bucket = { first: sample, low: sample, high: sample, final: sample };
    } else {
      if (deg < bucket.low.deg) bucket.low = sample;
      if (deg > bucket.high.deg) bucket.high = sample;
      bucket.final = sample;
    }
    lastValid = sample;
  }

  flush();
  if (!lastValid) {
    gaps.push([startSec, endSec]);
  } else if (endSec - lastValid.t > gapLimitSec) {
    gaps.push([lastValid.t, endSec]);
  }

  return {
    paths: paths.filter((p) => p.length > 0),
    gaps,
  };
}

/**
 * Merge overlapping or adjacent gap intervals [t0, t1] within a window.
 */
export function mergeGaps(gapLists, startSec, endSec) {
  const flat = [];
  for (const list of gapLists) {
    for (const [a, b] of list) {
      const g0 = Math.max(startSec, a);
      const g1 = Math.min(endSec, b);
      if (g1 > g0) flat.push([g0, g1]);
    }
  }
  flat.sort((a, b) => a[0] - b[0]);
  const merged = [];
  for (const [g0, g1] of flat) {
    const prev = merged[merged.length - 1];
    if (prev && g0 <= prev[1] + 0.02) {
      prev[1] = Math.max(prev[1], g1);
    } else {
      merged.push([g0, g1]);
    }
  }
  return merged;
}

/**
 * Build left-right turn pairs for stepping cleanly one pair at a time.
 * Every turn belongs to a pair (or a final solo turn if odd).
 */
export function buildTurnPairs(turns) {
  if (!Array.isArray(turns) || !turns.length) return [];
  const pairs = [];
  let i = 0;
  while (i < turns.length) {
    const cur = turns[i];
    const next = turns[i + 1];
    if (next && next.dir !== cur.dir) {
      pairs.push([i, i + 1]);
      i += 2;
    } else {
      pairs.push([i]);
      i += 1;
    }
  }
  return pairs;
}

/**
 * Find the pair index that contains a given focus turn index.
 */
export function pairIndexForTurn(pairs, focusTurnIndex) {
  if (!pairs.length) return 0;
  if (focusTurnIndex === null || focusTurnIndex === undefined) return 0;
  const idx = pairs.findIndex((p) => p.includes(focusTurnIndex));
  return idx >= 0 ? idx : 0;
}

/**
 * Frame one left-right turn pair with gentle margins so the pair is never sliced
 * and visual density stays calm and readable on a 320–430 px screen.
 */
export function frameTurnPair(turns, pairIndices, opts = {}) {
  const { padSec = 0.45, minSpanSec = 3.6, durationSec = null } = opts;
  if (!Array.isArray(turns) || !turns.length || !pairIndices || !pairIndices.length) {
    const end = durationSec && durationSec > 0 ? Math.min(durationSec, 8.0) : 6.0;
    return { startSec: 0, endSec: Math.max(end, 1.0), spanSec: Math.max(end, 1.0), indices: [] };
  }
  const selected = pairIndices.map((idx) => turns[idx]).filter(Boolean);
  let startSec = Math.min(...selected.map((t) => t.t0)) - padSec;
  let endSec = Math.max(...selected.map((t) => t.t1)) + padSec;
  startSec = Math.max(0, startSec);
  if (durationSec && Number.isFinite(durationSec)) {
    endSec = Math.min(durationSec, endSec);
  }
  if (endSec - startSec < minSpanSec) {
    const deficit = minSpanSec - (endSec - startSec);
    startSec = Math.max(0, startSec - deficit / 2);
    endSec = startSec + minSpanSec;
    if (durationSec && endSec > durationSec) {
      endSec = durationSec;
      startSec = Math.max(0, endSec - minSpanSec);
    }
  }
  return {
    startSec,
    endSec,
    spanSec: Math.max(0.5, endSec - startSec),
    indices: pairIndices,
  };
}

/**
 * Find clean zero-crossings (edge switches) without ever bridging a gap.
 * Positive = right turn, negative = left turn.
 */
export function findEdgeSwitches(samples, startSec, endSec, gapLimitSec, deadbandDeg = 3) {
  const switches = [];
  let prevValid = null;
  let lastSide = 0;
  let pendingZero = null;

  for (const s of samples) {
    if (s.t < startSec || s.t > endSec) continue;
    const valid = s.deg !== null && s.deg !== undefined && Number.isFinite(s.deg);
    if (!valid || s.breakBefore || (prevValid && s.t - prevValid.t > gapLimitSec)) {
      prevValid = null;
      lastSide = 0;
      pendingZero = null;
      continue;
    }

    if (prevValid && ((prevValid.deg <= 0 && s.deg > 0) || (prevValid.deg >= 0 && s.deg < 0))) {
      const dDeg = s.deg - prevValid.deg;
      const frac = Math.abs(dDeg) > 1e-6 ? Math.min(1, Math.max(0, (0 - prevValid.deg) / dDeg)) : 0.5;
      pendingZero = prevValid.t + frac * (s.t - prevValid.t);
    }

    const side = s.deg >= deadbandDeg ? 1 : s.deg <= -deadbandDeg ? -1 : 0;
    if (side !== 0) {
      if (lastSide !== 0 && side !== lastSide && prevValid) {
        const tZero = pendingZero !== null ? pendingZero : s.t;
        switches.push({
          tSec: tZero,
          dir: side > 0 ? 'L->R' : 'R->L',
        });
      }
      lastSide = side;
      pendingZero = null;
    }
    prevValid = s;
  }
  return switches;
}

/**
 * Pair matching edge switches across left and right boots to highlight boot-to-boot lag.
 */
export function computeLagBrackets(leftSamples, rightSamples, startSec, endSec, gapLimitSec, opts = {}) {
  const { maxPairWindowSec = 0.6, minLagSec = 0.08 } = opts;
  const lSw = findEdgeSwitches(leftSamples, startSec, endSec, gapLimitSec);
  const rSw = findEdgeSwitches(rightSamples, startSec, endSec, gapLimitSec);
  const brackets = [];

  for (const l of lSw) {
    let best = null;
    let bestAbs = Infinity;
    for (const r of rSw) {
      if (r.dir !== l.dir) continue;
      const diff = Math.abs(l.tSec - r.tSec);
      if (diff <= maxPairWindowSec && diff < bestAbs) {
        best = r;
        bestAbs = diff;
      }
    }
    if (best && bestAbs >= minLagSec) {
      brackets.push({
        startSec: Math.min(l.tSec, best.tSec),
        endSec: Math.max(l.tSec, best.tSec),
        lagMs: Math.round(bestAbs * 1000),
        firstBoot: l.tSec < best.tSec ? 'Left' : 'Right',
        dir: l.dir,
      });
    }
  }
  return brackets;
}

/**
 * The one switch that is marked. Chart and text both ask here, so they speak of the same turn: the one nearest the middle of the window,
 * with room for its label.
 */
export function pickLag(brackets, frame, turns) {
  const lo = frame.startSec + 0.055 * frame.spanSec, hi = frame.endSec - 0.085 * frame.spanSec, mid = (frame.startSec + frame.endSec) / 2;
  const at = (b) => (b.startSec + b.endSec) / 2;
  const best = brackets.filter((b) => b.startSec >= lo && b.endSec <= hi).sort((a, b) => Math.abs(at(a) - mid) - Math.abs(at(b) - mid))[0];
  if (!best) return null;
  const dir = best.dir === 'L->R' ? 'right' : 'left';
  const near = turns.map((t, i) => [Math.abs(t.t0 - at(best)), i]).filter(([d, i]) => d < 0.8 && turns[i].dir === dir).sort((a, b) => a[0] - b[0])[0];
  return { ...best, lagMs: Math.round(best.lagMs / 10) * 10, turnIndex: near ? near[1] : null };
}

/** Half the way from one side to the other, as in the metric of the same name. It needs no zero, so it is right also when zero is only the middle of the range. */
export function tiltTravel(samples, startSec, endSec) {
  const deg = samples.filter((s) => s.t >= startSec && s.t <= endSec && Number.isFinite(s.deg ?? NaN)).map((s) => s.deg);
  if (!deg.length) return null;
  const hi = Math.max(...deg), lo = Math.min(...deg);
  return hi > 0 && lo < 0 ? Math.round((hi - lo) / 2) : null;
}

/** Largest tilt that the chart must hold, in steps of 15 degrees and at least 60: the same for the whole run, so that turns can be compared by eye. */
export function tiltRange(...sampleLists) {
  let top = 0;
  for (const list of sampleLists) for (const s of list) if (Number.isFinite(s.deg ?? NaN)) top = Math.max(top, Math.abs(s.deg));
  return Math.max(60, Math.ceil((top + 4) / 15) * 15);
}

/** "turn 7", or what an uncounted swing is. Older reports have no numbers; there the place in the list is the number, if that agrees with the count. */
export function turnName(turns, i) {
  const t = turns[i];
  if (t.number === null) return S.turns.notCounted[t.excluded] || S.turns.notCounted.other;
  return `turn ${t.number ?? i + 1}`;
}

/** The heading of a pair: "Turns 7–8 of 18 · Right, Left". The total is the metric turn_count, the only number of turns shown anywhere. */
export function pairTitle(turns, pairIndices, turnCount) {
  if (!pairIndices.length) return S.turns.noTurns;
  const numbers = pairIndices.map((i) => (turns[i].number === undefined ? i + 1 : turns[i].number)).filter((n) => n !== null);
  const known = turns.some((t) => t.number !== undefined) || turnCount === turns.length;
  const names = pairIndices.filter((i) => turns[i].number === null).map((i) => turnName(turns, i));
  const title = [numbers.length ? S.turns.turnOf(numbers, known ? turnCount : null) : '', ...names].filter(Boolean).join(' and ');
  return `${title[0].toUpperCase()}${title.slice(1)} · ${pairIndices.map((i) => (turns[i].dir === 'right' ? S.turns.turnRight : S.turns.turnLeft)).join(', ')}`;
}

/**
 * Generate a plain-English, screen-reader-friendly text version of the current turn pair.
 */
export function describeTurnPairText({ turns, pairIndices, rightSamples, leftSamples, windowFrame, gaps, lag, anglesWithheld }) {
  if (!turns || !turns.length || !pairIndices || !pairIndices.length) {
    return S.turns.noTurns;
  }
  const parts = [];
  for (const i of pairIndices) {
    const t = turns[i], name = turnName(turns, i);
    const why = t.excluded && t.number !== null ? ` (${S.turns.excludedLabels[t.excluded] || t.excluded})` : '';
    parts.push(`${name[0].toUpperCase()}${name.slice(1)}: ${t.dir === 'right' ? S.turns.turnRight : S.turns.turnLeft}, ${(t.t1 - t.t0).toFixed(1)} s${why}.`);
  }

  if (anglesWithheld) {
    parts.push(S.turns.timingWithheldExplain);
  } else {
    parts.push(S.turns.travelText('Right', tiltTravel(rightSamples, windowFrame.startSec, windowFrame.endSec)));
    parts.push(S.turns.travelText('Left', tiltTravel(leftSamples, windowFrame.startSec, windowFrame.endSec)));
    if (lag) parts.push(S.turns.lagText(lag.lagMs, lag.firstBoot, lag.turnIndex === null ? 'this turn' : turnName(turns, lag.turnIndex)));
  }

  if (gaps && gaps.length === 1) {
    const ms = Math.round((gaps[0][1] - gaps[0][0]) * 1000);
    parts.push(S.turns.gapTextSingle(ms));
  } else if (gaps && gaps.length > 1) {
    parts.push(S.turns.gapTextPlural(gaps.length));
  }

  return parts.join(' ');
}

/**
 * sRGB relative luminance & WCAG 2.x contrast ratio (exported for tests).
 */
export function srgbLuminance(hex) {
  const clean = hex.replace('#', '');
  const full = clean.length === 3 ? clean.split('').map((c) => c + c).join('') : clean;
  const r = parseInt(full.slice(0, 2), 16) / 255;
  const g = parseInt(full.slice(2, 4), 16) / 255;
  const b = parseInt(full.slice(4, 6), 16) / 255;
  const lin = (c) => (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

export function contrastRatio(fgHex, bgHex) {
  const y1 = srgbLuminance(fgHex);
  const y2 = srgbLuminance(bgHex);
  const hi = Math.max(y1, y2);
  const lo = Math.min(y1, y2);
  return (hi + 0.05) / (lo + 0.05);
}
