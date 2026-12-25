/**
 * Built-in Example Day (labelled everywhere as example data, not real skiing).
 *
 * Follows SPEC.md section 3 & src/edgehold/report.py exact schema and signs:
 *   Positive deg = tipped right (Right turn).
 *   Negative deg = tipped left  (Left turn).
 *
 * Covers all 5 ReviewCard states:
 *   1. warmup     (08:45) — learning boots
 *   2. steady     (09:12) — clean linked turns + one short right-boot gap
 *   3. not_enough (09:40) — rough snow, angles withheld (reference: 'none', timing only)
 *   4. focus      (10:15) — boot-to-boot lag (~170 ms) + rhythm win + left-boot gap
 *   5. focus      (10:48) — inside-ski match + lag win + flat reference passed
 *   6. waiting    (11:20) — 78% received, cue held while right boot finishes syncing
 */

function makeTurnSeries({
  turnCount = 12,
  turnDur = 2.2,
  durJitter = [],
  peakDeg = 42,
  lagSec = 0,
  insideRatio = 1.0,
  gapWindows = [], // [{t0, t1, side}]
  excludedMap = {},
  includeAngles = true,
  dt = 0.02, // 50 Hz clean display trace
}) {
  const turns = [];
  let cursor = 0.8;
  for (let i = 0; i < turnCount; i++) {
    const dir = i % 2 === 0 ? 'right' : 'left';
    const d = Number((turnDur + (durJitter[i] || 0)).toFixed(2));
    const t0 = Number(cursor.toFixed(2));
    const t1 = Number((cursor + d).toFixed(2));
    const tMetrics = {
      turn_duration_s: { value: d, valid: true, reason: '', n: 1, sd: null },
    };
    if (includeAngles) {
      tMetrics.edge_travel_deg = { value: peakDeg, valid: true, reason: '', n: 1, sd: null };
    }
    turns.push({
      index: i,
      t0,
      t1,
      dir,
      metrics: tMetrics,
      excluded: excludedMap[i] || '',
    });
    cursor = t1;
  }

  const duration_s = Number((cursor + 0.8).toFixed(2));
  if (!includeAngles) {
    return { turns, traces: [], gaps: gapWindows.map((g) => [g.t0, g.t1, g.side]), duration_s };
  }

  // Evaluate smooth piecewise turn waveform at time t (positive = right turn, negative = left turn)
  function evalBaseAngle(tSec) {
    for (const turn of turns) {
      if (tSec >= turn.t0 && tSec <= turn.t1) {
        const u = (tSec - turn.t0) / (turn.t1 - turn.t0);
        const sign = turn.dir === 'right' ? 1 : -1;
        return sign * peakDeg * Math.sin(Math.PI * u);
      }
    }
    return 0;
  }

  const leftT = [];
  const leftDeg = [];
  const rightT = [];
  const rightDeg = [];

  for (let k = 0; k <= Math.round(duration_s / dt); k++) {
    const t = Number((k * dt).toFixed(3));
    const rBase = evalBaseAngle(t);
    const lBase = evalBaseAngle(Math.max(0, t - lagSec));

    // Inside ski is right ski during a right turn (+deg), left ski during a left turn (-deg)
    const rVal = rBase > 0 ? rBase * insideRatio : rBase;
    const lVal = lBase < 0 ? lBase * insideRatio : lBase;

    const rInGap = gapWindows.some((g) => g.side === 'right' && t >= g.t0 && t <= g.t1);
    const lInGap = gapWindows.some((g) => g.side === 'left' && t >= g.t0 && t <= g.t1);

    rightT.push(t);
    rightDeg.push(rInGap ? null : Number(rVal.toFixed(1)));
    leftT.push(t);
    leftDeg.push(lInGap ? null : Number(lVal.toFixed(1)));
  }

  return {
    turns,
    traces: [
      { side: 'left', t: leftT, deg: leftDeg },
      { side: 'right', t: rightT, deg: rightDeg },
    ],
    gaps: gapWindows.map((g) => [g.t0, g.t1, g.side]),
    duration_s,
  };
}

export function createExampleDay() {
  // Run 1: Warm-up
  const r1Data = makeTurnSeries({
    turnCount: 10,
    turnDur: 2.3,
    durJitter: [0.3, -0.2, 0.2, -0.3, 0.4, -0.1, 0.2, -0.2, 0.1, -0.1],
    peakDeg: 36,
    lagSec: 0.16,
    excludedMap: { 0: 'entry', 9: 'exit' },
  });

  // Run 2: Steady + one short gap on right boot
  const r2Data = makeTurnSeries({
    turnCount: 12,
    turnDur: 2.2,
    durJitter: [0.2, -0.1, 0.1, -0.2, 0.2, -0.1, 0.1, -0.1, 0.2, -0.1, 0.1, -0.1],
    peakDeg: 39,
    lagSec: 0.165,
    gapWindows: [{ t0: 7.45, t1: 7.75, side: 'right' }],
    excludedMap: { 0: 'entry' },
  });

  // Run 3: Not enough clean turns (rough snow, angles withheld)
  const r3Data = makeTurnSeries({
    turnCount: 8,
    turnDur: 1.9,
    durJitter: [0.5, -0.4, 0.6, -0.5, 0.4, -0.3, 0.5, -0.4],
    includeAngles: false,
    excludedMap: { 0: 'entry', 2: 'rough', 3: 'rough', 5: 'rough', 6: 'rough', 7: 'exit' },
  });

  // Run 4: Focus — boot-to-boot lag over 3 runs + steadier rhythm win + gap on left boot
  const r4Data = makeTurnSeries({
    turnCount: 14,
    turnDur: 2.1,
    durJitter: [0.05, -0.05, 0.04, -0.04, 0.05, -0.04, 0.03, -0.04, 0.05, -0.03, 0.04, -0.04, 0.03, -0.03],
    peakDeg: 43,
    lagSec: 0.17,
    gapWindows: [{ t0: 11.75, t1: 12.15, side: 'left' }],
    excludedMap: { 0: 'entry', 13: 'exit' },
  });

  // Run 5: Focus — inside ski flatter than outside + flat reference passed + lag win
  const r5Data = makeTurnSeries({
    turnCount: 14,
    turnDur: 2.1,
    durJitter: [0.04, -0.04, 0.05, -0.03, 0.04, -0.05, 0.04, -0.03, 0.04, -0.04, 0.05, -0.04, 0.03, -0.03],
    peakDeg: 45,
    lagSec: 0.055,
    insideRatio: 0.62,
    excludedMap: { 0: 'entry', 13: 'exit' },
  });

  // Run 6: Waiting — 78% received, right boot still syncing
  const r6Data = makeTurnSeries({
    turnCount: 8,
    turnDur: 2.1,
    peakDeg: 44,
    gapWindows: [{ t0: 5.5, t1: 6.3, side: 'right' }],
  });

  const reports = [
    {
      run_id: 'example-run-1',
      t0_utc: '2026-12-25T08:45:00Z',
      duration_s: r1Data.duration_s,
      received: 1.0,
      reference: 'boot',
      gyro: true,
      mount_id: 'clip-a',
      slope_deg: 14.0,
      metrics: {
        turn_count: { value: 10, valid: true, reason: '', n: 10, sd: null },
        turn_duration_s: { value: 2.3, valid: true, reason: '', n: 8, sd: 0.24 },
        edge_travel_deg: { value: 36.0, valid: true, reason: '', n: 8, sd: 2.1 },
        speed_mps: { value: 9.2, valid: true, reason: '', n: 8, sd: 0.8 },
        turn_radius_m: { value: 16.0, valid: true, reason: '', n: 8, sd: null },
        rhythm_cv: { value: 0.24, valid: true, reason: '', n: 8, sd: null },
        boot_lag_s: { value: 0.16, valid: true, reason: '', n: 8, sd: 0.03 },
        inside_ski_slope: { value: 0.96, valid: true, reason: '', n: 8, sd: null },
        wedge_deg: { value: null, valid: false, reason: 'Needs a flat reference today', n: 0, sd: null },
        lr_edge_diff_deg: { value: null, valid: false, reason: 'Needs a flat reference today', n: 0, sd: null },
      },
      turns: r1Data.turns,
      traces: r1Data.traces,
      gaps: r1Data.gaps,
      notes: ['Example data: synthetic warm-up run, not real skiing.'],
      changes: {},
      levels: {},
    },
    {
      run_id: 'example-run-2',
      t0_utc: '2026-12-25T09:12:00Z',
      duration_s: r2Data.duration_s,
      received: 0.992,
      reference: 'boot',
      gyro: true,
      mount_id: 'clip-a',
      slope_deg: 15.0,
      metrics: {
        turn_count: { value: 12, valid: true, reason: '', n: 12, sd: null },
        turn_duration_s: { value: 2.2, valid: true, reason: '', n: 11, sd: 0.18 },
        edge_travel_deg: { value: 39.0, valid: true, reason: '', n: 11, sd: 1.9 },
        speed_mps: { value: 9.8, valid: true, reason: '', n: 11, sd: 0.7 },
        turn_radius_m: { value: 15.0, valid: true, reason: '', n: 11, sd: null },
        rhythm_cv: { value: 0.21, valid: true, reason: '', n: 11, sd: null },
        boot_lag_s: { value: 0.165, valid: true, reason: '', n: 11, sd: 0.02 },
        inside_ski_slope: { value: 0.95, valid: true, reason: '', n: 11, sd: null },
        wedge_deg: { value: null, valid: false, reason: 'Needs a flat reference today', n: 0, sd: null },
        lr_edge_diff_deg: { value: null, valid: false, reason: 'Needs a flat reference today', n: 0, sd: null },
      },
      turns: r2Data.turns,
      traces: r2Data.traces,
      gaps: r2Data.gaps,
      notes: ['Example data: synthetic steady run with one 300 ms right-boot gap.'],
      changes: {
        rhythm_cv: { state: 'same', delta: -0.03, limit: 0.1, runs: ['example-run-1'], reason: '' },
      },
      levels: {
        boot_lag_s: { state: 'unknown', value: null, limit: 0.06, runs: ['example-run-1', 'example-run-2'], reason: 'Needs 3+ comparable runs' },
      },
    },
    {
      run_id: 'example-run-3',
      t0_utc: '2026-12-25T09:40:00Z',
      duration_s: r3Data.duration_s,
      received: 0.96,
      reference: 'none',
      gyro: false,
      mount_id: 'clip-a',
      slope_deg: 21.0,
      metrics: {
        turn_count: { value: 8, valid: true, reason: '', n: 8, sd: null },
        turn_duration_s: { value: 1.9, valid: true, reason: '', n: 3, sd: 0.45 },
        edge_travel_deg: { value: null, valid: false, reason: 'No gyro on this run', n: 0, sd: null },
        speed_mps: { value: 7.4, valid: true, reason: '', n: 8, sd: 1.2 },
        rhythm_cv: { value: 0.28, valid: false, reason: 'Too few clean turns', n: 3, sd: null },
        wedge_deg: { value: null, valid: false, reason: 'Boot tilt withheld', n: 0, sd: null },
        lr_edge_diff_deg: { value: null, valid: false, reason: 'Boot tilt withheld', n: 0, sd: null },
      },
      turns: r3Data.turns,
      traces: r3Data.traces,
      gaps: r3Data.gaps,
      notes: ['Example data: rough terrain with boot tilt withheld (timing only).'],
      changes: {},
      levels: {},
    },
    {
      run_id: 'example-run-4',
      t0_utc: '2026-12-25T10:15:00Z',
      duration_s: r4Data.duration_s,
      received: 0.985,
      reference: 'boot',
      gyro: true,
      mount_id: 'clip-a',
      slope_deg: 15.0,
      metrics: {
        turn_count: { value: 14, valid: true, reason: '', n: 14, sd: null },
        turn_duration_s: { value: 2.1, valid: true, reason: '', n: 12, sd: 0.09 },
        edge_travel_deg: { value: 43.0, valid: true, reason: '', n: 12, sd: 1.8 },
        speed_mps: { value: 10.1, valid: true, reason: '', n: 12, sd: 0.6 },
        turn_radius_m: { value: 14.0, valid: true, reason: '', n: 12, sd: null },
        rhythm_cv: { value: 0.08, valid: true, reason: '', n: 12, sd: null },
        boot_lag_s: { value: 0.17, valid: true, reason: '', n: 12, sd: 0.02 },
        inside_ski_slope: { value: 0.94, valid: true, reason: '', n: 12, sd: null },
        wedge_deg: { value: null, valid: false, reason: 'Needs a flat reference today', n: 0, sd: null },
        lr_edge_diff_deg: { value: null, valid: false, reason: 'Needs a flat reference today', n: 0, sd: null },
        // Include a research metric in the raw fixture to prove the UI never renders it
        vibration_ratio: { value: 1.42, valid: true, reason: '', n: 12, sd: null },
        peak_edge_deg: { value: 47.2, valid: true, reason: '', n: 12, sd: null },
      },
      turns: r4Data.turns,
      traces: r4Data.traces,
      gaps: r4Data.gaps,
      notes: ['Example data: synthetic paired-boot lag run with a 400 ms gap on turn 6.'],
      changes: {
        rhythm_cv: { state: 'down', delta: -0.145, limit: 0.1, runs: ['example-run-1', 'example-run-2'], reason: '' },
      },
      levels: {
        boot_lag_s: { state: 'present', value: 0.165, limit: 0.06, runs: ['example-run-1', 'example-run-2', 'example-run-4'], reason: '' },
      },
    },
    {
      run_id: 'example-run-5',
      t0_utc: '2026-12-25T10:48:00Z',
      duration_s: r5Data.duration_s,
      received: 1.0,
      reference: 'flat',
      gyro: true,
      mount_id: 'clip-a',
      slope_deg: 15.0,
      metrics: {
        turn_count: { value: 14, valid: true, reason: '', n: 14, sd: null },
        turn_duration_s: { value: 2.1, valid: true, reason: '', n: 12, sd: 0.08 },
        edge_travel_deg: { value: 45.0, valid: true, reason: '', n: 12, sd: 1.6 },
        speed_mps: { value: 10.4, valid: true, reason: '', n: 12, sd: 0.6 },
        turn_radius_m: { value: 14.0, valid: true, reason: '', n: 12, sd: null },
        rhythm_cv: { value: 0.08, valid: true, reason: '', n: 12, sd: null },
        boot_lag_s: { value: 0.055, valid: true, reason: '', n: 12, sd: 0.02 },
        inside_ski_slope: { value: 0.62, valid: true, reason: '', n: 12, sd: null },
        wedge_deg: { value: 2.0, valid: true, reason: '', n: 12, sd: 1.1 },
        lr_edge_diff_deg: { value: 3.0, valid: true, reason: '', n: 12, sd: 1.5 },
      },
      turns: r5Data.turns,
      traces: r5Data.traces,
      gaps: r5Data.gaps,
      notes: ['Example data: synthetic inside-ski flatness run with flat reference.'],
      changes: {
        boot_lag_s: { state: 'down', delta: -0.11, limit: 0.06, runs: ['example-run-1', 'example-run-2', 'example-run-4'], reason: '' },
      },
      levels: {
        inside_ski_slope: { state: 'present', value: 0.62, limit: 0.7, runs: ['example-run-2', 'example-run-4', 'example-run-5'], reason: '' },
      },
    },
    {
      run_id: 'example-run-6',
      t0_utc: '2026-12-25T11:20:00Z',
      duration_s: r6Data.duration_s,
      received: 0.78,
      reference: 'boot',
      gyro: true,
      mount_id: 'clip-a',
      slope_deg: 15.0,
      metrics: {
        turn_count: { value: 8, valid: true, reason: '', n: 8, sd: null },
        turn_duration_s: { value: 2.1, valid: true, reason: '', n: 8, sd: 0.1 },
      },
      turns: r6Data.turns,
      traces: r6Data.traces,
      gaps: r6Data.gaps,
      notes: ['Example data: simulated chairlift sync still in progress (78%).'],
      changes: {},
      levels: {},
    },
  ];

  const cards = [
    {
      run_id: 'example-run-1',
      state: 'warmup',
      rule_id: 'warmup',
      headline: 'Learning your boots.',
      observation: '10 turns recorded, about 2.3 s each. Coaching starts once we have your baseline.',
      win: '',
      drill: '',
      focus_turn: 2,
      trace_mode: 'paired',
      footer: 'Example data · 10 turns · 2 excluded (entry, exit) · Warm-up run.',
    },
    {
      run_id: 'example-run-2',
      state: 'steady',
      rule_id: 'steady',
      headline: 'Same rhythm as your last run.',
      observation: '12 turns, about 2.2 s each. One short gap on the right boot.',
      win: '',
      drill: '',
      focus_turn: 2,
      trace_mode: 'paired',
      footer: 'Example data · 12 turns · 1 excluded (entry) · 1 short gap on right boot.',
    },
    {
      run_id: 'example-run-3',
      state: 'not_enough',
      rule_id: 'rough_snow',
      headline: 'Not enough steady turns to compare.',
      observation: '8 turns recorded, 4 skipped on rough snow. Boot tilt withheld on this run.',
      win: '',
      drill: '',
      focus_turn: 0,
      trace_mode: 'timing',
      footer: 'Example data · 8 turns · 4 rough, 2 entry/exit · Turn timing only.',
    },
    {
      run_id: 'example-run-4',
      state: 'focus',
      rule_id: 'boot_lag',
      headline: 'Roll both skis onto the new edge together.',
      observation: 'Left boot switched ~170 ms after right boot across 3 comparable runs.',
      win: 'Steadier rhythm than your first two runs (spread 0.08 vs 0.23).',
      drill: 'On six easy turns, feel both edges catch the snow at the same instant.',
      focus_turn: 4,
      trace_mode: 'paired',
      footer: 'Example data · 14 turns · 2 excluded · 1 gap on left boot (marked, never bridged).',
    },
    {
      run_id: 'example-run-5',
      state: 'focus',
      rule_id: 'inside_ski',
      headline: 'Tip both skis onto matched edges.',
      observation: 'Inside boot tipped less than the outside boot across 3 comparable runs.',
      win: 'Boot-to-boot lag dropped from ~165 ms to 55 ms.',
      drill: 'Leave two matched tracks through six groomed turns.',
      focus_turn: 4,
      trace_mode: 'paired',
      footer: 'Example data · 14 turns · 2 excluded · Flat reference passed today.',
    },
    {
      run_id: 'example-run-6',
      state: 'waiting',
      rule_id: 'waiting',
      headline: 'Waiting for turns from your boots.',
      observation: '78% received from the right boot. Advice stays held until complete.',
      win: '',
      drill: '',
      focus_turn: 2,
      trace_mode: 'paired',
      footer: 'Example data · Syncing · Previous runs stay ready to read.',
    },
  ];

  // Default initial index = 3 (Run 4, the rich paired-lag Focus card with gap & win)
  return { reports, cards, defaultIndex: 3 };
}
