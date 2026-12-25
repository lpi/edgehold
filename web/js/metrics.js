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
      return v.toFixed(2);
    case 'boot_lag_s':
      return `${Math.round(Math.abs(v) * 1000)} ms`;
    case 'inside_ski_slope':
      return v.toFixed(2);
    case 'wedge_deg':
      return `${Math.round(v)}°`;
    case 'lr_edge_diff_deg':
      return `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.round(Math.abs(v))}°`;
    default:
      return String(v);
  }
}

function formatDelta(key, delta) {
  const sign = delta > 0 ? '+' : '−';
  const abs = Math.abs(delta);
  switch (key) {
    case 'turn_duration_s':
      return `${sign}${abs.toFixed(1)} s`;
    case 'edge_travel_deg':
    case 'wedge_deg':
    case 'lr_edge_diff_deg':
      return `${sign}${Math.round(abs)}°`;
    case 'speed_mps':
      return `${sign}${abs.toFixed(1)} m/s`;
    case 'rhythm_cv':
    case 'inside_ski_slope':
      return `${sign}${abs.toFixed(2)}`;
    case 'boot_lag_s':
      return `${sign}${Math.round(abs * 1000)} ms`;
    default:
      return `${sign}${abs.toFixed(1)}`;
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
    const valForDelta = key === 'boot_lag_s' ? Math.abs(val) : val;

    // Collect valid earlier values from the skier's own comparable runs
    const earlierVals = [];
    let skippedMount = false;
    for (const prev of earlierReports) {
      if (!areComparable(report, prev, key)) {
        skippedMount = true;
        continue;
      }
      const pm = prev?.metrics?.[key];
      if (!pm || !pm.valid || pm.value === null || !Number.isFinite(Number(pm.value))) continue;
      if (pol.policy === 'flat' && prev.reference !== 'flat') continue;
      earlierVals.push(key === 'boot_lag_s' ? Math.abs(Number(pm.value)) : Number(pm.value));
    }

    let comparison = '';
    let meaningful = false;
    const repChange = report?.changes?.[key];
    const repLevel = report?.levels?.[key];

    if (repChange && repChange.state) {
      if ((repChange.state === 'up' || repChange.state === 'down') && Number.isFinite(Number(repChange.delta))) {
        comparison = `${formatDelta(key, Number(repChange.delta))} ${S.day.comparedToEarlier}`;
        meaningful = true;
      } else if (repChange.state === 'same') {
        comparison = S.day.steadyTag;
      } else if (repChange.reason) {
        comparison = repChange.reason;
      } else {
        comparison = S.day.baselineTag;
      }
    } else if (repLevel && repLevel.state) {
      if (repLevel.state === 'present' && Array.isArray(repLevel.runs) && repLevel.runs.length) {
        comparison = `Seen across ${repLevel.runs.length} runs`;
        meaningful = true;
      } else if (repLevel.state === 'absent') {
        comparison = S.day.steadyTag;
      } else if (repLevel.reason) {
        comparison = repLevel.reason;
      } else {
        comparison = S.day.trendNote;
      }
    } else if (pol.policy === 'trend' && earlierVals.length < 2) {
      comparison = S.day.trendNote;
    } else if (!earlierVals.length) {
      comparison = skippedMount ? S.day.diffMountNote : S.day.baselineTag;
    } else if (pol.mdc !== null) {
      const base = median(earlierVals);
      const delta = valForDelta - base;
      if (Math.abs(delta) >= pol.mdc) {
        comparison = `${formatDelta(key, delta)} ${S.day.comparedToEarlier}`;
        meaningful = true;
      } else {
        comparison = S.day.steadyTag;
      }
    } else {
      const base = median(earlierVals);
      comparison = `Earlier median ${formatMetricValue(key, base)}`;
    }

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
