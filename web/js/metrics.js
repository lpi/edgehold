/**
 * Metric visibility, policy enforcement, and skier-own-baseline comparison.
 * Strictly follows SPEC.md section 8 and src/edgehold/report.py:
 *   - Research metrics are NEVER shown to a skier.
 *   - Flat-reference metrics are NEVER shown as 0 when reference !== 'flat'.
 *   - Every change is compared against the skier's own earlier runs, never a fixed target.
 */

import { S } from './strings.js';

// Exact policies and smallest meaningful changes (MDC) from report.py
export const METRIC_POLICY = {
  turn_count:       { mdc: null, policy: 'show',  use: 'context',   order: 1 },
  turn_duration_s:  { mdc: 0.3,  policy: 'show',  use: 'context',   order: 2 },
  edge_travel_deg:  { mdc: 4.0,  policy: 'show',  use: 'context',   order: 3 },
  speed_mps:        { mdc: 1.0,  policy: 'show',  use: 'context',   order: 4 },
  turn_radius_m:    { mdc: null, policy: 'show',  use: 'context',   order: 5 },
  rhythm_cv:        { mdc: 0.10, policy: 'show',  use: 'technique', order: 6 },
  boot_lag_s:       { mdc: 0.06, policy: 'trend', use: 'technique', order: 7 },
  inside_ski_slope: { mdc: 0.3,  policy: 'trend', use: 'technique', order: 8 },
  wedge_deg:        { mdc: 5.0,  policy: 'flat',  use: 'technique', order: 9 },
  lr_edge_diff_deg: { mdc: 8.0,  policy: 'flat',  use: 'technique', order: 10 },
};

// Explicitly never displayed in the UI (research only)
export const RESEARCH_METRICS = new Set([
  'edge_build_frac',
  'edge_rate_dps',
  'skid_class',
  'skid_index',
  'vibration_ratio',
  'peak_edge_deg',
]);

export function median(nums) {
  if (!nums.length) return null;
  const sorted = [...nums].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/**
 * Format a single metric value cleanly for chairlift readability.
 */
export function formatMetricValue(key, value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—';
  const v = Number(value);
  switch (key) {
    case 'turn_count':
      return String(Math.round(v));
    case 'turn_duration_s':
      return `${v.toFixed(1)} s`;
    case 'edge_travel_deg':
      return `${Math.round(v)}°`;
    case 'speed_mps':
      return `${v.toFixed(1)} m/s`;
    case 'turn_radius_m':
      return `${Math.round(v)} m`;
    case 'rhythm_cv':
    case 'inside_ski_slope':
      return `${Math.round(v * 100)}%`; // the coaching card uses percent too
    case 'boot_lag_s':
      return `${Math.round(Math.abs(v) * 1000)} ms`; // the direction stands beside it in words, see lagDirection
    case 'wedge_deg':
      return `${Math.round(v)}°`;
    case 'lr_edge_diff_deg':
      return `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.round(Math.abs(v))}°`;
    default:
      return String(v);
  }
}

/** + means the boot on the inside of the new turn changed over later than the other one (report.py). Below 10 ms there is no direction to speak of. */
export function lagDirection(value) {
  const ms = Math.round(Number(value) * 1000);
  return ms >= 10 ? S.day.lagInside : ms <= -10 ? S.day.lagOutside : '';
}

/** What it was before, in words. Differences are written only where a sign cannot be misread; lag and shares name the earlier value. */
function changeText(key, value, delta) {
  const amount = Math.abs(delta), sign = delta > 0 ? '+' : '−';
  switch (key) {
    case 'turn_duration_s':
      return `${sign}${amount.toFixed(1)} s ${S.day.comparedToEarlier}`;
    case 'speed_mps':
      return `${sign}${amount.toFixed(1)} m/s ${S.day.comparedToEarlier}`;
    case 'edge_travel_deg':
    case 'wedge_deg':
    case 'lr_edge_diff_deg':
      return `${sign}${Math.round(amount)}° ${S.day.comparedToEarlier}`;
    default: {
      const before = value - delta, way = key === 'boot_lag_s' ? lagDirection(before) : '';
      return S.day.earlierWas(formatMetricValue(key, before) + (way ? `, ${way}` : ''));
    }
  }
}

/**
 * Determine whether two runs are comparable for a given metric.
 * Runs with different non-empty mount_id are never compared on tilt-based metrics.
 */
function areComparable(current, earlier, key) {
  const tiltMetric = key === 'edge_travel_deg' || key === 'wedge_deg' || key === 'lr_edge_diff_deg' || key === 'inside_ski_slope';
  if (tiltMetric && current.mount_id && earlier.mount_id && current.mount_id !== earlier.mount_id) {
    return false;
  }
  return true;
}

/**
 * Extract the strictly-allowed displayable metrics for a run,
 * compared against the skier's own earlier runs.
 */
export function buildRunMetrics(report, earlierReports = []) {
  const rawMetrics = report?.metrics || {};
  const rows = [];

  const orderedKeys = Object.keys(METRIC_POLICY).sort(
    (a, b) => METRIC_POLICY[a].order - METRIC_POLICY[b].order
  );

  for (const key of orderedKeys) {
    if (RESEARCH_METRICS.has(key)) continue;
    const m = rawMetrics[key];
    if (!m) continue;

    const pol = METRIC_POLICY[key];
    const meta = S.day.metrics[key];

    // Enforce flat-reference rule: NEVER show 0 when reference !== 'flat'
    if (pol.policy === 'flat' && (report.reference !== 'flat' || !m.valid || m.value === null)) {
      rows.push({
        key,
        label: meta.label,
        kind: pol.use,
        policy: pol.policy,
        valid: false,
        displayValue: S.day.withheldValue,
        comparison: m.reason || S.day.needsFlatRef,
        meaningful: false,
      });
      continue;
    }

    if (!m.valid || m.value === null || !Number.isFinite(Number(m.value))) {
      if (m.reason) {
        rows.push({
          key,
          label: meta.label,
          kind: pol.use,
          policy: pol.policy,
          valid: false,
          displayValue: S.day.withheldValue,
          comparison: m.reason,
          meaningful: false,
        });
      }
      continue;
    }

    const val = Number(m.value);
    const change = report?.changes?.[key];
    const level = report?.levels?.[key];
    const said = [];
    let moved = false;

    // A level that is there in every run never shows as a change, so it is said first: the coach may be speaking about it.
    // Whether this run itself still shows it is decided in one place, analysis/metrics.py level(); the coach reads the same state.
    const present = level?.state === 'present';
    if (present) said.push(S.day.levelPresent(formatMetricValue(key, level.value), level.runs?.length || 1));
    if (change?.state) {
      if ((change.state === 'up' || change.state === 'down') && Number.isFinite(Number(change.delta))) {
        said.push(changeText(key, val, Number(change.delta)));
        moved = true;
      } else if (!said.length) {
        said.push(change.state === 'same' ? S.day.steadyTag : change.reason || S.day.baselineTag);
      }
    } else if (!said.length && level?.state) {
      said.push(level.state === 'absent' ? S.day.steadyTag : level.reason || S.day.trendNote);
    } else if (!said.length) {
      // A report without comparisons (turn count and radius never have one): the skier's own earlier runs, as they are here
      const same = earlierReports.filter((r) => areComparable(report, r, key));
      const values = same.filter((r) => pol.policy !== 'flat' || r.reference === 'flat').map((r) => r?.metrics?.[key]).filter((x) => x?.valid && Number.isFinite(Number(x.value ?? NaN))).map((x) => Number(x.value));
      const delta = values.length ? val - median(values) : 0;
      if (pol.policy === 'trend' && values.length < 2) said.push(S.day.trendNote);
      else if (!values.length) said.push(same.length < earlierReports.length ? S.day.diffMountNote : S.day.baselineTag);
      else if (pol.mdc === null) said.push(S.day.earlierWas(formatMetricValue(key, median(values))));
      else if (Math.abs(delta) >= pol.mdc) { said.push(changeText(key, val, delta)); moved = true; }
      else said.push(S.day.steadyTag);
    }
    const way = key === 'boot_lag_s' ? lagDirection(val) : '';
    const about = key === 'inside_ski_slope' ? S.day.ofOutside : way && way[0].toUpperCase() + way.slice(1);
    const comparison = [about, ...said].filter(Boolean).join('. ');
    const meaningful = pol.use === 'technique' && (moved || present); // what only describes the run is never highlighted

    rows.push({
      key,
      label: meta.label,
      kind: pol.use,
      policy: pol.policy,
      valid: true,
      value: val,
      displayValue: formatMetricValue(key, val),
      comparison,
      meaningful,
    });
  }

  return rows;
}
